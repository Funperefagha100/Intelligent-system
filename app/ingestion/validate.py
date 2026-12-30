"""
Upload validation: runs BEFORE any cleaning and never changes the data.

    result = validate_upload(file_bytes, "calls.csv", "CDR")
    if result.ok: df = result.df          # raw strings, normalised headers, 1-based source_row

Checks: extension and size, readable file, not empty, required columns present
(after mapping common header aliases), file-type mismatch hint, blank required
values, exact duplicate rows. Errors block the upload; warnings do not.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
from dataclasses import dataclass, field

import pandas as pd
import pdfplumber

from app.ingestion.adapters import adapt

class PdfLayoutError(ValueError):
    pass


MAX_BYTES = 50 * 1024 * 1024
ALLOWED_EXT = {".csv", ".xlsx", ".pdf"}

SCHEMAS = {
    "CDR": {
        "required": ["a_number", "b_number", "start_time"],
        "optional": ["duration_sec", "record_type", "imei", "imsi", "cell_site_id"],
    },
    "FINANCIAL": {
        "required": ["sender_account", "beneficiary_account", "amount_ngn", "txn_time"],
        "optional": ["channel", "narration"],
    },
}

# Alternative header names seen in provider exports (keys are already normalised).
ALIASES = {
    "CDR": {
        "a_party": "a_number", "calling_number": "a_number", "caller": "a_number", "msisdn": "a_number",
        "b_party": "b_number", "called_number": "b_number", "callee": "b_number", "receiver": "b_number",
        "datetime": "start_time", "date_time": "start_time", "call_time": "start_time", "timestamp": "start_time",
        "duration": "duration_sec", "call_duration": "duration_sec", "duration_seconds": "duration_sec",
        "type": "record_type", "call_type": "record_type",
        "cell_id": "cell_site_id", "cell_site": "cell_site_id", "site_id": "cell_site_id", "tower_id": "cell_site_id",
    },
    "FINANCIAL": {
        "sender": "sender_account", "from_account": "sender_account", "debit_account": "sender_account",
        "originator": "sender_account",
        "beneficiary": "beneficiary_account", "to_account": "beneficiary_account",
        "credit_account": "beneficiary_account", "receiver_account": "beneficiary_account",
        "amount": "amount_ngn",
        "date": "txn_time", "transaction_date": "txn_time", "txn_date": "txn_time", "value_date": "txn_time",
        "remarks": "narration", "description": "narration",
    },
}


@dataclass
class ValidationResult:
    ok: bool
    filename: str
    file_type: str
    sha256: str = ""
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    renamed_columns: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    df: pd.DataFrame | None = None
    extras: dict = field(default_factory=dict)


def normalise_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h).strip().lower()).strip("_")


def _read_pdf(data: bytes) -> pd.DataFrame:
    """Tables with drawn cell borders, one column layout across pages. Scanned pages are not read."""
    header, rows = None, []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                table = [[" ".join(str(c or "").split()) for c in row] for row in table]
                if header is None:
                    header, table = table[0], table[1:]
                elif table and table[0] == header:
                    table = table[1:]
                if table and len(table[0]) != len(header):
                    raise PdfLayoutError
                rows += [r for r in table if any(r)]
    if header is None:
        raise PdfLayoutError
    return pd.DataFrame(rows, columns=header)


def _read(data: bytes, ext: str) -> pd.DataFrame:
    if ext == ".csv":
        try:
            return pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding="utf-8-sig")
        except UnicodeDecodeError:
            return pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding="latin-1")
    if ext == ".pdf":
        return _read_pdf(data)
    return pd.read_excel(io.BytesIO(data), dtype=str, keep_default_na=False, engine="openpyxl")


def validate_upload(data: bytes, filename: str, file_type: str) -> ValidationResult:
    res = ValidationResult(ok=False, filename=filename, file_type=file_type,
                           sha256=hashlib.sha256(data).hexdigest())
    if file_type not in SCHEMAS:
        res.errors.append(f"Unknown file type '{file_type}'. Choose CDR or FINANCIAL.")
        return res

    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        res.errors.append(f"Unsupported file type '{ext or 'none'}'. Allowed: .csv, .xlsx, .pdf.")
    if len(data) > MAX_BYTES:
        res.errors.append(f"File is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    if res.errors:
        return res

    try:
        adapted = adapt(data, file_type) if ext == ".xlsx" else None
        if adapted:
            df, res.extras, notes = adapted
            res.warnings.extend(notes)
        else:
            df = _read(data, ext)
    except PdfLayoutError:
        res.errors.append("No usable table found in the PDF. It needs bordered tables with the same columns on "
                          "every page; scanned pages are not read. Export as CSV or Excel instead.")
        return res
    except pd.errors.EmptyDataError:
        res.errors.append("The file has no data rows.")
        return res
    except Exception as exc:  # unreadable, corrupt or password-protected
        res.errors.append(f"The file could not be read ({type(exc).__name__}). It may be corrupt or protected.")
        return res
    if df.empty:
        res.errors.append("The file has no data rows.")
        return res

    # normalise headers, then map known aliases (only to columns this file type uses)
    schema = SCHEMAS[file_type]
    known = set(schema["required"]) | set(schema["optional"])
    if res.extras:
        known |= {"skip_reason", "sheet", "excel_row", "leg"}
    new_cols, seen = [], set()
    for original in df.columns:
        name = normalise_header(original)
        target = name if name in known else ALIASES[file_type].get(name, name)
        if target in seen:
            res.warnings.append(f"Column '{original}' duplicates '{target}' and was ignored.")
            target = f"_ignored_{len(new_cols)}"
        seen.add(target)
        if target != str(original):
            res.renamed_columns[str(original)] = target
        new_cols.append(target)
    df.columns = new_cols
    df = df.loc[:, [c for c in df.columns if not c.startswith("_ignored_")]]
    df = df.apply(lambda c: c.astype(str).str.strip())

    missing = [c for c in schema["required"] if c not in df.columns]
    if missing:
        res.errors.append("Missing required column(s): " + ", ".join(missing) + ".")
        other = SCHEMAS["FINANCIAL" if file_type == "CDR" else "CDR"]["required"]
        if all(c in df.columns for c in other):
            res.errors.append("This file looks like a "
                              + ("financial" if file_type == "CDR" else "CDR")
                              + " file. Check the file type you selected.")
        return res

    extras = [c for c in df.columns if c not in known]
    if extras:
        res.warnings.append("Unrecognised column(s) will be ignored: " + ", ".join(extras) + ".")
    absent = [c for c in schema["optional"] if c not in df.columns]
    if absent:
        res.warnings.append("Optional column(s) not found: " + ", ".join(absent) + ".")

    blanks = {c: int((df[c] == "").sum()) for c in schema["required"]}
    for c, n in blanks.items():
        if n:
            res.warnings.append(f"{n} row(s) have a blank {c}; they will be rejected during standardization.")
    dup_rows = int(df.duplicated().sum())
    if dup_rows:
        res.warnings.append(f"{dup_rows} exact duplicate row(s) found; duplicates are removed after standardization.")

    df.insert(0, "source_row", range(1, len(df) + 1))
    res.df = df
    res.stats = {"rows": len(df), "columns": len(df.columns) - 1, "blank_required": blanks,
                 "exact_duplicate_rows": dup_rows}
    res.ok = True
    return res
