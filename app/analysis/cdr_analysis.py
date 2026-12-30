"""Call-record analysis for the investigator: who talks to whom, how often, and when."""
from __future__ import annotations

import pandas as pd


def load_cdr(conn, case_id: int, numbers=None) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT a_number, b_number, start_time, duration_sec, record_type, imei, imsi, cell_site_id "
        "FROM cdr_records WHERE case_id=?", conn, params=(case_id,))
    df["time"] = pd.to_datetime(df["start_time"])
    if numbers:
        df = df[df["a_number"].isin(numbers) | df["b_number"].isin(numbers)]
    return df.reset_index(drop=True)


def _events_for(cdr: pd.DataFrame, msisdn: str) -> pd.DataFrame:
    out = cdr[cdr["a_number"] == msisdn].assign(other=lambda d: d["b_number"], is_out=True)
    inn = cdr[cdr["b_number"] == msisdn].assign(other=lambda d: d["a_number"], is_out=False)
    return pd.concat([out, inn], ignore_index=True)


def top_contacts(cdr: pd.DataFrame, msisdn: str, n: int = 10) -> pd.DataFrame:
    """Most frequent counterparts of one number, both directions."""
    ev = _events_for(cdr, msisdn)
    cols = ["contact", "events", "voice_calls", "sms", "minutes", "outgoing", "incoming", "first", "last"]
    if ev.empty:
        return pd.DataFrame(columns=cols)
    ev = ev.assign(is_voice=ev["record_type"].eq("VOICE"),
                   is_sms=ev["record_type"].eq("SMS"), is_in=~ev["is_out"].astype(bool),
                   dur=pd.to_numeric(ev["duration_sec"], errors="coerce").fillna(0))
    g = ev.groupby("other")
    res = pd.DataFrame({
        "events": g.size(), "voice_calls": g["is_voice"].sum(), "sms": g["is_sms"].sum(),
        "minutes": (g["dur"].sum() / 60).round(1), "outgoing": g["is_out"].sum(),
        "incoming": g["is_in"].sum(), "first": g["time"].min(), "last": g["time"].max()})
    res.index.name = "contact"
    return res.sort_values("events", ascending=False).head(n).reset_index()


def contact_timeline(cdr: pd.DataFrame, msisdn: str, freq: str = "D") -> pd.Series:
    """Number of call/SMS events per day (freq='D') or hour (freq='h')."""
    ev = _events_for(cdr, msisdn)
    if ev.empty:
        return pd.Series(dtype=int)
    return ev.set_index("time").sort_index().resample(freq).size().rename("events")


def shared_contacts(cdr: pd.DataFrame, numbers: list, min_numbers: int = 2) -> pd.DataFrame:
    """Contacts that appear for at least `min_numbers` of the investigator's selected numbers."""
    rows = []
    for num in numbers:
        for other in set(_events_for(cdr, num)["other"]) - set(numbers):
            rows.append((other, num))
    if not rows:
        return pd.DataFrame(columns=["contact", "linked_to", "count"])
    df = pd.DataFrame(rows, columns=["contact", "number"])
    out = df.groupby("contact")["number"].agg(linked_to=lambda s: sorted(s), count="size").reset_index()
    return out[out["count"] >= min_numbers].sort_values("count", ascending=False).reset_index(drop=True)
