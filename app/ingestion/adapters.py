"""
Converters for two provider export layouts. Each returns (df, extras, notes) using the system's
standard column names, or None if the file is not that layout (so the generic reader handles it).

  CDR export      one sheet: ORIGINATING_NUMBER, CDR_TS, ..., coordinates and subscriber names per row
  Bank statement  one account per file, header below an account block, Debit/Credit columns,
                  one or more sheets (wallet, savings)
"""
from __future__ import annotations

import io
import re
import warnings

import pandas as pd

INTERNAL = re.compile(r"(?i)^(owealth|auto-?save|spend ?& ?save|safebox)")
TRANSFER = re.compile(r"(?i)^transfer (from|to)\s+(.*)$")


def _sheets(data: bytes) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=str,
                             keep_default_na=False, engine="openpyxl")


def counterparty(description: str):
    """(identifier, name, bank) for a 'Transfer from/to ...' line, else None.
    Without a full account number the identifier is marked PARTIAL or NAME: it is not proof of identity."""
    m = TRANSFER.match(description.strip())
    if not m:
        return None
    parts = [" ".join(p.split()) for p in m.group(2).split("|")]
    name = parts[0].upper()
    if name == "BANK" and not (len(parts) > 2 and re.fullmatch(r"\d{10}", parts[2])):
        return None  # "Transfer to Bank" names no counterparty
    bank = parts[1] if len(parts) > 2 else ""
    number = parts[2] if len(parts) > 2 else ""
    if re.fullmatch(r"\d{10}", number):
        return number, name, bank
    if "*" in number:
        return f"PARTIAL:{bank.upper()}:{number}:{name}", name, bank
    return (f"NAME:{name}", name, bank) if name else None


def bank_statement(sheets: dict):
    rows, accounts, found = [], {}, []
    for title, raw in sheets.items():
        head = next((i for i in range(min(len(raw), 30)) if str(raw.iat[i, 0]).strip() == "Trans. Date"), None)
        if head is None:
            continue
        info = {}
        for r in raw.iloc[:head].itertuples(index=False, name=None):
            info.update({str(k).strip(): str(v).strip() for k, v in zip(r, r[1:]) if str(k).strip()})
        holder = re.sub(r"\D", "", info.get("Account Number", ""))
        if not holder:
            continue
        accounts[holder] = (holder, "", info.get("Account Name", ""))
        cols = [str(c).strip() for c in raw.iloc[head]]
        body = raw.iloc[head + 1:].set_axis(cols, axis=1)
        found.append(f"{title}: data rows start at source_row {len(rows) + 1}")
        for excel_row, r in zip(range(head + 2, len(raw) + 1), body.to_dict("records")):
            desc = r.get("Description", "").strip()
            debit = next((v for k, v in r.items() if k.startswith("Debit")), "").strip()
            credit = next((v for k, v in r.items() if k.startswith("Credit")), "").strip()
            if not (desc or r.get("Trans. Date", "").strip()):
                continue
            out = debit not in ("", "--")
            other, skip = counterparty(desc), ""
            if INTERNAL.match(desc):
                skip = "movement between the holder's own wallet and savings"
            elif other is None:
                skip = "no counterparty: charge, purchase, refund or unnamed transfer"
            elif other[0].isdigit() and other[1]:
                accounts.setdefault(other[0], (other[0], other[2], other[1]))
            cp = "" if skip else other[0]
            rows.append({
                "sender_account": holder if out else cp, "beneficiary_account": cp if out else holder,
                "amount_ngn": debit if out else credit, "txn_time": r.get("Trans. Date", "").strip(),
                "channel": r.get("Channel", "").strip(),
                "narration": f"{desc} | ref {r.get('Transaction Reference', '').strip()}",
                "skip_reason": skip, "sheet": title, "excel_row": str(excel_row)})
    if not rows:
        return None
    extras = {"accounts": pd.DataFrame(accounts.values(), columns=["account_number", "bank", "holder_name"])}
    notes = ["Bank statement layout recognised. " + "; ".join(found) + ".",
             "Only transfers are loaded. Other lines are listed as rejected, with the reason."]
    return pd.DataFrame(rows), extras, notes


def cdr_export(sheets: dict):
    raw = next(iter(sheets.values()))
    if raw.empty:
        return None
    cols = [str(c).strip().upper() for c in raw.iloc[0]]
    if not {"ORIGINATING_NUMBER", "TERMINATING_NUMBER", "CDR_TS"} <= set(cols):
        return None
    d = raw.iloc[1:].set_axis(cols, axis=1).reset_index(drop=True)

    def col(name):
        return d[name].astype(str).str.strip() if name in d else pd.Series("", index=d.index)

    lat = pd.to_numeric(col("ORIGINATING_LATITUDE"), errors="coerce")
    lon = pd.to_numeric(col("ORIGINATING_LONGITUDE"), errors="coerce")
    located = lat.between(-90, 90) & lon.between(-180, 180)
    site = pd.Series([f"{n.upper()}@{a:.4f},{o:.4f}" if ok else "" for n, a, o, ok in
                      zip(col("ORIGINATING_SITENAME"), lat, lon, located)], index=d.index)
    df = pd.DataFrame({
        "a_number": col("ORIGINATING_NUMBER"), "b_number": col("TERMINATING_NUMBER"),
        "start_time": col("CDR_TS").str.replace(r"\.\d+$", "", regex=True),
        "duration_sec": col("CALL_DURATION"),
        "record_type": col("CALL_TYPE").str.extract(r"(?i)^(voice|sms)", expand=False).fillna(""),
        "imei": col("IMEI_ORIGINATING"),  # the caller's handset only, so it belongs to a_number
        "cell_site_id": site,
        "leg": col("CALL_TYPE").str.extract(r"(?i)(originating|terminating)", expand=False).fillna("")})

    sites = pd.DataFrame({"site_id": site, "latitude": lat, "longitude": lon,
                          "area": (col("ORIGINATING_CITY") + ", " + col("ORIGINATING_STATE")).str.strip(", ")})
    names = pd.concat([
        pd.DataFrame({"msisdn": col("ORIGINATING_NUMBER"), "name": col("CALLING_SUBSCRIBER_NAME")}),
        pd.DataFrame({"msisdn": col("TERMINATING_NUMBER"), "name": col("CALLED_SUBSCRIBER_NAME")})])
    extras = {"sites": sites[located].drop_duplicates("site_id"), "names": names[names["name"] != ""]}
    notes = ["CDR export layout recognised. Location and handset are taken from the originating side.",
             "An SMS recorded by both sides (within 5 seconds) is counted once. Calls are not merged."]
    return df, extras, notes


def adapt(data: bytes, file_type: str):
    try:
        sheets = _sheets(data)
        return (cdr_export if file_type == "CDR" else bank_statement)(sheets)
    except Exception:  # unreadable or unexpected shape: let the generic reader report it
        return None
