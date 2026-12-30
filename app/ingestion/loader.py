"""
Loader: turns an upload into stored, traceable data.

    case_id = create_case(conn, "CASE-001", "Demo case", user_id)
    result  = ingest_upload(conn, case_id, user_id, file_bytes, "calls.csv", "CDR")

What ingest_upload does, in order
  1. validate (nothing stored if the file is rejected; the rejection is audit-logged)
  2. refuse a byte-identical re-upload to the same case (SHA-256)
  3. standardize, remove duplicates, collect rejected rows
  4. save the ORIGINAL file encrypted, untouched
  5. in ONE transaction: source_files row, clean rows (file_id + source_row), rejected rows,
     duplicate rows, audit entry. Either everything is saved or nothing is.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.core import config
from app.core.audit import log_action
from app.core.security import decrypt_bytes, encrypt_bytes
from app.ingestion.standardize import (StandardizationReport, standardize, standardize_account,  # noqa: E402
                                       standardize_phone)
from app.matching.entities import build_entities, entity_ids
from app.ingestion.validate import ValidationResult, validate_upload


@dataclass
class IngestResult:
    ok: bool
    file_id: int | None
    validation: ValidationResult
    report: StandardizationReport | None = None
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)


def _py(v):
    """pandas/numpy value -> plain Python value (NA becomes None) for sqlite3."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v.item() if hasattr(v, "item") else v


def _rows(df: pd.DataFrame, cols: list[str]):
    return [tuple(_py(v) for v in row) for row in df[cols].itertuples(index=False, name=None)]


# ------------------------------------------------------------------ cases
def create_case(conn, case_ref: str, title: str, user_id: int) -> int:
    with conn:
        cur = conn.execute("INSERT INTO cases (case_ref, title, created_by) VALUES (?,?,?)",
                           (case_ref, title, user_id))
        case_id = cur.lastrowid
        conn.execute("INSERT INTO case_access (case_id, user_id, granted_by) VALUES (?,?,?)",
                     (case_id, user_id, user_id))
        log_action(conn, user_id, case_id, "create_case", case_ref)
    return case_id


# ------------------------------------------------------------------ extras carried inside some exports
def _save_extras(conn, case_id: int, file_id: int, extras: dict) -> None:
    """Cell sites, account holders and subscriber names. Runs inside the upload transaction."""
    if "sites" in extras:
        conn.executemany("INSERT OR IGNORE INTO cell_sites (site_id, latitude, longitude, area) VALUES (?,?,?,?)",
                         _rows(extras["sites"], ["site_id", "latitude", "longitude", "area"]))
    if "accounts" in extras:
        for number, bank, holder in _rows(extras["accounts"], ["account_number", "bank", "holder_name"]):
            number = standardize_account(number)
            if number and not conn.execute("SELECT 1 FROM accounts WHERE case_id=? AND account_number=?",
                                           (case_id, number)).fetchone():
                conn.execute("INSERT INTO accounts (case_id, account_number, bank, holder_name) VALUES (?,?,?,?)",
                             (case_id, number, bank, holder))
    if "names" in extras and len(extras["names"]):
        names = extras["names"].assign(msisdn=extras["names"]["msisdn"].map(standardize_phone)).dropna()
        # one undated name per number: undated alternatives would look like a number changing hands
        have = {r[0] for r in conn.execute("SELECT msisdn FROM subscriber_registrations WHERE case_id=?", (case_id,))}
        for msisdn, g in names.groupby("msisdn"):
            if msisdn not in have:
                conn.execute("INSERT INTO subscriber_registrations (case_id, msisdn, subscriber_name, source_file_id) "
                             "VALUES (?,?,?,?)", (case_id, msisdn, g["name"].mode().iat[0], file_id))


# ------------------------------------------------------------------ uploads
def ingest_upload(conn, case_id: int, user_id: int, data: bytes, filename: str, file_type: str,
                  storage_dir=None) -> IngestResult:
    storage_dir = Path(storage_dir or config.STORAGE_DIR)

    def reject(val, errors, action="upload_rejected"):
        log_action(conn, user_id, case_id, action, f"{filename}: {'; '.join(errors)}")
        conn.commit()
        return IngestResult(False, None, val, errors=errors)

    val = validate_upload(data, filename, file_type)
    if not val.ok:
        return reject(val, val.errors)

    if conn.execute("SELECT 1 FROM source_files WHERE case_id=? AND sha256=?", (case_id, val.sha256)).fetchone():
        return reject(val, ["This exact file has already been uploaded to this case."])

    clean, rep = standardize(val.df, file_type)
    if clean.empty:
        return reject(val, ["No usable rows remain after standardization. See the rejected-row reasons."])

    warnings = list(val.warnings)
    if file_type == "CDR":
        known = {r[0] for r in conn.execute("SELECT site_id FROM cell_sites")}
        if "sites" in val.extras:
            known |= set(val.extras["sites"]["site_id"])
        unknown = clean["cell_site_id"].notna() & ~clean["cell_site_id"].isin(known)
        if unknown.any():
            warnings.append(f"{int(unknown.sum())} row(s) reference cell sites not in the cell-site table; "
                            "they were loaded without a location.")
            clean.loc[unknown, "cell_site_id"] = None

    path = storage_dir / str(case_id) / f"{val.sha256}.enc"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt_bytes(data))  # the original, byte for byte, encrypted

    notes = json.dumps({"warnings": warnings, "summary": rep.summary()})
    try:
        with conn:
            file_id = conn.execute(
                "INSERT INTO source_files (case_id, file_type, original_name, sha256, storage_path, row_count, "
                "validation_status, validation_notes, uploaded_by) VALUES (?,?,?,?,?,?,?,?,?)",
                (case_id, file_type, filename, val.sha256, str(path), rep.rows_in, "passed", notes, user_id),
            ).lastrowid
            clean = clean.assign(case_id=case_id, file_id=file_id)
            _save_extras(conn, case_id, file_id, val.extras)
            if file_type == "CDR":
                cols = ["case_id", "file_id", "source_row", "a_number", "b_number", "start_time",
                        "duration_sec", "record_type", "imei", "imsi", "cell_site_id"]
                conn.executemany(f"INSERT INTO cdr_records ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                 _rows(clean, cols))
            else:
                cols = ["case_id", "file_id", "source_row", "sender_account", "beneficiary_account",
                        "amount_ngn", "txn_time", "channel", "narration"]
                conn.executemany(f"INSERT INTO transactions ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                 _rows(clean, cols))
            conn.executemany(
                "INSERT INTO rejected_rows (file_id, source_row, reason, raw_json) VALUES (?,?,?,?)",
                [(file_id, int(r["source_row"]), r["reason"],
                  json.dumps({k: v for k, v in r.items() if k not in ("source_row", "reason")}))
                 for r in rep.rejected.to_dict("records")])
            conn.executemany("INSERT INTO duplicate_rows (file_id, source_row, duplicate_of) VALUES (?,?,?)",
                             [(file_id, int(a), int(b)) for a, b in
                              rep.duplicates[["source_row", "duplicate_of"]].itertuples(index=False, name=None)])
            log_action(conn, user_id, case_id, "upload",
                       f"{filename} ({file_type}): {rep.rows_clean} loaded, {rep.rows_rejected} rejected, "
                       f"{rep.duplicates_removed} duplicates")
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return IngestResult(True, file_id, val, rep, warnings=warnings)


# ------------------------------------------------------------------ originals
def read_original(conn, file_id: int) -> bytes:
    row = conn.execute("SELECT storage_path FROM source_files WHERE file_id=?", (file_id,)).fetchone()
    return decrypt_bytes(Path(row["storage_path"]).read_bytes())


def verify_original(conn, file_id: int) -> bool:
    """True if the stored original still matches the hash recorded at upload (tamper check)."""
    row = conn.execute("SELECT sha256 FROM source_files WHERE file_id=?", (file_id,)).fetchone()
    try:
        return hashlib.sha256(read_original(conn, file_id)).hexdigest() == row["sha256"]
    except Exception:
        return False


# ------------------------------------------------------------------ reference data
def load_cell_sites(conn, df: pd.DataFrame) -> int:
    with conn:
        conn.executemany("INSERT OR REPLACE INTO cell_sites (site_id, latitude, longitude, area) VALUES (?,?,?,?)",
                         _rows(df, ["site_id", "latitude", "longitude", "area"]))
    return len(df)


def load_accounts(conn, case_id: int, df: pd.DataFrame) -> int:
    df = df.copy()
    df["account_number"] = df["account_number"].astype(str).map(standardize_account)
    df = df.dropna(subset=["account_number"]).assign(case_id=case_id)
    with conn:
        conn.executemany("INSERT OR IGNORE INTO accounts (case_id, account_number, bank, holder_name) VALUES (?,?,?,?)",
                         _rows(df, ["case_id", "account_number", "bank", "holder_name"]))
    return len(df)


def load_subscriber_registrations(conn, case_id: int, df: pd.DataFrame) -> int:
    df = df.assign(case_id=case_id)
    df = df.assign(valid_from=df["valid_from"].replace("", None), valid_to=df["valid_to"].replace("", None))
    with conn:
        conn.executemany("INSERT INTO subscriber_registrations (case_id, msisdn, subscriber_name, valid_from, valid_to) "
                         "VALUES (?,?,?,?,?)",
                         _rows(df, ["case_id", "msisdn", "subscriber_name", "valid_from", "valid_to"]))
    return len(df)


# ------------------------------------------------------------------ links from outside the data
def load_kyc_links(conn, case_id: int, df: pd.DataFrame, user_id=None) -> dict:
    """Load account <-> phone-number links from KYC records (columns: account_number, msisdn).
    Links to identifiers that do not appear in this case's data are skipped and counted."""
    build_entities(conn, case_id)
    nums, accts = entity_ids(conn, case_id, "MSISDN"), entity_ids(conn, case_id, "ACCOUNT")
    rows, skipped = [], 0
    for acc, num in df[["account_number", "msisdn"]].itertuples(index=False, name=None):
        a, m = standardize_account(acc), standardize_phone(num)
        if a in accts and m in nums:
            rows.append((case_id, nums[m], accts[a], "KYC", "KYC record", user_id))
        else:
            skipped += 1
    with conn:
        conn.executemany("INSERT OR IGNORE INTO entity_links (case_id, entity_a, entity_b, link_type, note, created_by) "
                         "VALUES (?,?,?,?,?,?)", rows)
        log_action(conn, user_id, case_id, "load_kyc_links", f"{len(rows)} links, {skipped} skipped")
    return {"loaded": len(rows), "skipped": skipped}


def add_investigator_link(conn, case_id: int, user_id: int, value_a: str, value_b: str, note: str = "") -> bool:
    """Record a link the investigator established (for example from a bank reply). Returns False if either
    identifier is not an entity in this case."""
    def find(v):
        r = conn.execute("SELECT entity_id FROM entities WHERE case_id=? AND value=?", (case_id, v)).fetchone()
        return r[0] if r else None
    a, b = find(value_a), find(value_b)
    if a is None or b is None or a == b:
        return False
    with conn:
        conn.execute("INSERT OR IGNORE INTO entity_links (case_id, entity_a, entity_b, link_type, note, created_by) "
                     "VALUES (?,?,?,?,?,?)", (case_id, a, b, "INVESTIGATOR", note, user_id))
        log_action(conn, user_id, case_id, "add_link", f"{value_a} <-> {value_b}: {note}")
    return True
