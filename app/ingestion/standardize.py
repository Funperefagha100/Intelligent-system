"""
Standardization of validated uploads.

Input : the raw string DataFrame produced by validate.validate_upload()
        (normalised headers, a 1-based `source_row` column, nothing altered).
Output: (clean_df, report)
        clean_df  one row per usable record, columns match the database tables,
                  `source_row` kept so every row traces to the original file.
        report    counts plus `rejected` and `duplicates` tables, so nothing
                  is silently dropped.

Conventions
  * Phone numbers  -> 234XXXXXXXXXX (Nigerian mobile, 13 digits)
  * Timestamps     -> YYYY-MM-DD HH:MM:SS. Slash dates are read DAY FIRST (dd/mm/yyyy).
  * Amounts        -> float in naira, 2 d.p.
  * Accounts       -> 10 digits; lost leading zeros are restored
Known limitation: international and short-code numbers are rejected, not guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

PHONE_OK = re.compile(r"^234[789]\d{9}$")
ISO_FULL = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"
NULLS = {"", "nan", "none", "null", "n/a", "na", "-"}

DATE_FORMATS = [
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
    "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
    "%d-%b-%Y %I:%M %p", "%d-%b-%Y %H:%M",
    "%d/%m/%Y", "%Y-%m-%d", "%d %b %Y %H:%M:%S",
]


# ---------------------------------------------------------------- single values
def standardize_phone(raw) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if s.lower() in NULLS:
        return None
    d = re.sub(r"\D", "", s)
    if d.startswith("00234"):
        d = d[2:]
    if d.startswith("234") and len(d) == 13:
        pass
    elif d.startswith("0") and len(d) == 11:
        d = "234" + d[1:]
    elif len(d) == 10:
        d = "234" + d
    else:
        return None
    return d if PHONE_OK.match(d) else None


def parse_amount(raw) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if s.lower() in NULLS:
        return None
    s = re.sub(r"(?i)^\s*(ngn|\u20a6|n)\s*", "", s)
    s = re.sub(r"(?i)\s*(ngn|naira)\s*$", "", s)
    s = s.replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    return round(float(s), 2)


def standardize_account(raw) -> str | None:
    if raw is None:
        return None
    if str(raw).startswith(("NAME:", "PARTIAL:")):  # statement counterparty with no full account number
        return str(raw)
    s = re.sub(r"\.0+$", "", str(raw).strip())  # spreadsheet "742761707.0"
    d = re.sub(r"\D", "", s)
    if not 6 <= len(d) <= 10:
        return None
    return d.zfill(10)


# ---------------------------------------------------------------- whole columns
def parse_datetimes(s: pd.Series) -> pd.Series:
    """Try each known format in turn; unparseable values become NaT."""
    s = s.astype(str).str.strip()
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    todo = ~s.str.lower().isin(NULLS)
    for fmt in DATE_FORMATS:
        if not todo.any():
            break
        parsed = pd.to_datetime(s[todo], format=fmt, errors="coerce")
        hit = parsed[parsed.notna()]
        if len(hit):
            out.loc[hit.index] = hit.astype("datetime64[ns]")
            todo.loc[hit.index] = False
    return out


def _col(df: pd.DataFrame, name: str) -> pd.Series:
    """Column as stripped strings, or blanks if the optional column is absent."""
    if name in df.columns:
        return df[name].astype(str).str.strip()
    return pd.Series("", index=df.index)


def _digits_of_length(s: pd.Series, length: int) -> pd.Series:
    d = s.str.replace(r"\D", "", regex=True)
    return d.where(d.str.len() == length, None)


def _add_reason(reasons: pd.Series, mask: pd.Series, text: str) -> None:
    reasons.loc[mask] = reasons.loc[mask].map(lambda r: f"{r}; {text}" if r else text)


# ---------------------------------------------------------------- report
@dataclass
class StandardizationReport:
    file_type: str
    rows_in: int = 0
    rows_clean: int = 0
    rows_rejected: int = 0
    duplicates_removed: int = 0
    phones_reformatted: int = 0
    accounts_zero_padded: int = 0
    dates_reformatted: int = 0
    amounts_reformatted: int = 0
    record_type_inferred: int = 0
    invalid_optional_values: int = 0
    rejected: pd.DataFrame = field(default_factory=pd.DataFrame)    # raw rows + reason
    duplicates: pd.DataFrame = field(default_factory=pd.DataFrame)  # source_row, duplicate_of

    def summary(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if not isinstance(v, pd.DataFrame)}


def _finish(df, out, bad, reasons, key_cols, rep):
    rep.rejected = df.loc[bad].assign(reason=reasons[bad])
    rep.rows_rejected = int(bad.sum())
    clean = out.loc[~bad].copy()
    tmp = clean.copy()
    tmp[key_cols] = tmp[key_cols].astype(object).where(tmp[key_cols].notna(), "").astype(str)
    first = tmp.groupby(key_cols)["source_row"].transform("min")
    dup = tmp["source_row"] != first
    rep.duplicates = pd.DataFrame({"source_row": clean.loc[dup, "source_row"], "duplicate_of": first[dup]})
    rep.duplicates_removed = int(dup.sum())
    clean = clean.loc[~dup].reset_index(drop=True)
    rep.rows_clean = len(clean)
    return clean, rep


# ---------------------------------------------------------------- CDR
def standardize_cdr(df: pd.DataFrame):
    rep = StandardizationReport("CDR", rows_in=len(df))
    out = pd.DataFrame({"source_row": df["source_row"].astype(int)})
    reasons = pd.Series("", index=df.index)

    raw_a, raw_b = _col(df, "a_number"), _col(df, "b_number")
    out["a_number"], out["b_number"] = raw_a.map(standardize_phone), raw_b.map(standardize_phone)
    _add_reason(reasons, out["a_number"].isna(), "invalid or blank a_number")
    _add_reason(reasons, out["b_number"].isna(), "invalid or blank b_number")

    raw_t = _col(df, "start_time")
    t = parse_datetimes(raw_t)
    _add_reason(reasons, t.isna(), "invalid or blank start_time")
    out["start_time"] = t.dt.strftime("%Y-%m-%d %H:%M:%S")

    dur = pd.to_numeric(_col(df, "duration_sec"), errors="coerce")
    dur = dur.where(dur >= 0)
    out["duration_sec"] = dur.round().astype("Int64")

    rtype = _col(df, "record_type").str.upper().map(
        {"VOICE": "VOICE", "CALL": "VOICE", "V": "VOICE", "SMS": "SMS", "TEXT": "SMS", "S": "SMS"})
    missing = rtype.isna()
    inferred = (dur.fillna(0) > 0).map({True: "VOICE", False: "SMS"})
    out["record_type"] = rtype.where(~missing, inferred)
    rep.record_type_inferred = int(missing.sum())

    raw_imei, raw_imsi = _col(df, "imei"), _col(df, "imsi")
    out["imei"], out["imsi"] = _digits_of_length(raw_imei, 15), _digits_of_length(raw_imsi, 15)
    site = _col(df, "cell_site_id").str.upper()
    out["cell_site_id"] = site.where(site != "", None)
    rep.invalid_optional_values = int(((raw_imei != "") & out["imei"].isna()).sum()
                                      + ((raw_imsi != "") & out["imsi"].isna()).sum())

    bad = reasons != ""
    ok = ~bad
    rep.phones_reformatted = int((raw_a[ok] != out["a_number"][ok]).sum() + (raw_b[ok] != out["b_number"][ok]).sum())
    rep.dates_reformatted = int((~raw_t[ok].str.fullmatch(ISO_FULL)).sum())
    key = ["a_number", "b_number", "start_time", "duration_sec", "record_type", "imei", "imsi", "cell_site_id"]
    clean, rep = _finish(df, out, bad, reasons, key, rep)
    if "leg" in df:
        clean = _merge_sms_legs(clean, df.set_index("source_row")["leg"], rep)
    return clean, rep


def _merge_sms_legs(clean: pd.DataFrame, leg: pd.Series, rep, window_sec: int = 5) -> pd.DataFrame:
    """One SMS recorded by both sides: pair an Originating with a Terminating row (same numbers, at most
    `window_sec` apart, each used once) and keep the Originating one. Calls are left alone."""
    sms = clean[clean["record_type"] == "SMS"].assign(t=lambda d: pd.to_datetime(d["start_time"]),
                                                      leg=lambda d: d["source_row"].map(leg).str.lower())
    drop = {}
    for _, g in sms.groupby(["a_number", "b_number"]):
        sent = [(r.t, r.source_row) for r in g[g["leg"] == "originating"].sort_values("t").itertuples()]
        for r in g[g["leg"] == "terminating"].sort_values("t").itertuples():
            near = [(abs((r.t - t).total_seconds()), row, t) for t, row in sent]
            near = [n for n in near if n[0] <= window_sec]
            if near:
                _, row, t = min(near)
                drop[r.source_row] = row
                sent.remove((t, row))
    if drop:
        more = pd.DataFrame({"source_row": list(drop), "duplicate_of": list(drop.values())})
        rep.duplicates = pd.concat([rep.duplicates, more], ignore_index=True)
        rep.duplicates_removed += len(drop)
        clean = clean[~clean["source_row"].isin(drop)].reset_index(drop=True)
        rep.rows_clean = len(clean)
    return clean


# ---------------------------------------------------------------- financial
def standardize_transactions(df: pd.DataFrame):
    rep = StandardizationReport("FINANCIAL", rows_in=len(df))
    out = pd.DataFrame({"source_row": df["source_row"].astype(int)})
    reasons = pd.Series("", index=df.index)

    raw_s, raw_b = _col(df, "sender_account"), _col(df, "beneficiary_account")
    out["sender_account"], out["beneficiary_account"] = raw_s.map(standardize_account), raw_b.map(standardize_account)
    _add_reason(reasons, out["sender_account"].isna(), "invalid or blank sender_account")
    _add_reason(reasons, out["beneficiary_account"].isna(), "invalid or blank beneficiary_account")

    raw_amt = _col(df, "amount_ngn")
    out["amount_ngn"] = raw_amt.map(parse_amount)
    _add_reason(reasons, out["amount_ngn"].isna(), "invalid or blank amount")

    raw_t = _col(df, "txn_time")
    t = parse_datetimes(raw_t)
    _add_reason(reasons, t.isna(), "invalid or blank txn_time")
    out["txn_time"] = t.dt.strftime("%Y-%m-%d %H:%M:%S")

    chan, narr = _col(df, "channel"), _col(df, "narration")
    out["channel"], out["narration"] = chan.where(chan != "", None), narr.where(narr != "", None)

    skip = _col(df, "skip_reason")
    reasons = reasons.where(skip == "", skip)

    bad = reasons != ""
    ok = ~bad
    rep.accounts_zero_padded = int((raw_s[ok].str.replace(r"\D", "", regex=True).str.len() < 10).sum()
                                   + (raw_b[ok].str.replace(r"\D", "", regex=True).str.len() < 10).sum())
    rep.amounts_reformatted = int((raw_amt[ok] != out["amount_ngn"][ok].map(lambda v: f"{v:.2f}")).sum())
    rep.dates_reformatted = int((~raw_t[ok].str.fullmatch(ISO_FULL)).sum())
    key = ["sender_account", "beneficiary_account", "amount_ngn", "txn_time", "channel", "narration"]
    return _finish(df, out, bad, reasons, key, rep)


def standardize(df: pd.DataFrame, file_type: str):
    if file_type == "CDR":
        return standardize_cdr(df)
    if file_type == "FINANCIAL":
        return standardize_transactions(df)
    raise ValueError(f"Unknown file type: {file_type}")
