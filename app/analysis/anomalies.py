"""
Anomaly flags: patterns that deserve an investigator's attention. A flag is NOT a finding,
and nothing here predicts criminal conduct. Every flag carries a plain-language explanation.

Detectors (all thresholds live in Params, so they are visible, adjustable and reportable)
  CALL_BURST          many calls between the same two numbers inside a short window
  STRUCTURING         repeated transfers just under a reporting threshold (threshold is ILLUSTRATIVE)
  PASS_THROUGH        large amounts moved on almost in full, quickly, across several accounts
  UNUSUAL_ACCOUNT /   Isolation Forest on activity profiles; explained by which features are extreme
  UNUSUAL_NUMBER

Pass-through chains are broken when someone moves money between two of their OWN accounts.
Pass `groups` (account -> holder id, see load_holder_groups) to bridge accounts an investigator
has accepted as the same holder.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from app.analysis.cdr_analysis import load_cdr
from app.analysis.financial_analysis import load_transactions
from app.core.audit import log_action
from app.matching.entities import build_entities, entity_ids

FLAG_TYPES = ("CALL_BURST", "STRUCTURING", "PASS_THROUGH", "UNUSUAL_ACCOUNT", "UNUSUAL_NUMBER")


@dataclass
class Params:
    burst_window_h: float = 24
    burst_min_calls: int = 20
    structuring_threshold: float = 5_000_000   # illustrative, not a statement of any regulation
    structuring_band: float = 0.90             # amounts from 90% of the threshold up to the threshold
    structuring_min_txns: int = 3
    structuring_window_h: float = 72
    passthrough_min_amount: float = 500_000
    passthrough_retention: tuple = (0.90, 1.00)  # share of the amount sent on
    passthrough_max_gap_h: float = 48
    passthrough_min_txns: int = 3              # transfers in the chain (so at least 4 accounts)
    outlier_contamination: float = 0.03
    outlier_min_events: int = 3


def _secs(s: pd.Series) -> np.ndarray:
    return ((s - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)).to_numpy(dtype="int64")


def _best_windows(times: np.ndarray, window_s: float, min_count: int):
    """Greedy: repeatedly take the densest window, remove it, look again. Yields (start_idx_time, end_time, count)."""
    times = np.sort(times)
    found = []
    while len(times) >= min_count:
        ends = np.searchsorted(times, times + window_s, side="right")
        counts = ends - np.arange(len(times))
        i = int(counts.argmax())
        if counts[i] < min_count:
            break
        found.append((int(times[i]), int(times[ends[i] - 1]), int(counts[i])))
        times = np.concatenate([times[:i], times[ends[i]:]])
    return found


def _ts(sec: int) -> pd.Timestamp:
    return pd.Timestamp(sec, unit="s")


def _naira(x: float) -> str:
    return f"\u20a6{x:,.0f}"


# ------------------------------------------------------------------ call bursts
def detect_call_bursts(cdr: pd.DataFrame, p: Params) -> list:
    d = cdr.assign(lo=np.where(cdr["a_number"] < cdr["b_number"], cdr["a_number"], cdr["b_number"]),
                   hi=np.where(cdr["a_number"] < cdr["b_number"], cdr["b_number"], cdr["a_number"]))
    out = []
    for (lo, hi), g in d.groupby(["lo", "hi"]):
        if len(g) < p.burst_min_calls:
            continue
        secs = _secs(g["time"])
        span_days = max(1.0, (secs.max() - secs.min()) / 86400)
        typical = len(g) / span_days
        for start, end, n in _best_windows(secs, p.burst_window_h * 3600, p.burst_min_calls):
            out.append({"type": "CALL_BURST", "numbers": (lo, hi), "count": n, "start": _ts(start), "end": _ts(end),
                        "score": round(min(1.0, 0.5 + n / 80), 3),
                        "details": f"{n} calls/SMS between {lo} and {hi} within {p.burst_window_h:g} hours "
                                   f"({_ts(start):%Y-%m-%d %H:%M} to {_ts(end):%Y-%m-%d %H:%M}); "
                                   f"their usual rate is about {typical:.1f} per day."})
    return out


# ------------------------------------------------------------------ structuring
def detect_structuring(txn: pd.DataFrame, p: Params) -> list:
    T = p.structuring_threshold
    band = txn[(txn["amount_ngn"] >= p.structuring_band * T) & (txn["amount_ngn"] < T)]
    out = []
    for (s, b), g in band.groupby(["sender_account", "beneficiary_account"]):
        g = g.sort_values("time")
        secs, amts = _secs(g["time"]), g["amount_ngn"].to_numpy()
        ends = np.searchsorted(secs, secs + p.structuring_window_h * 3600, side="right")
        counts = ends - np.arange(len(secs))
        i = int(counts.argmax())
        if counts[i] >= p.structuring_min_txns:
            n, total = int(counts[i]), float(amts[i:ends[i]].sum())
            out.append({"type": "STRUCTURING", "sender": s, "beneficiary": b, "count": n, "total": total,
                        "start": _ts(secs[i]), "end": _ts(secs[ends[i] - 1]),
                        "score": round(min(1.0, 0.5 + 0.1 * n), 3),
                        "details": f"{n} transfers from {s} to {b} of {_naira(amts[i:ends[i]].min())} to "
                                   f"{_naira(amts[i:ends[i]].max())}, each just under {_naira(T)}, within "
                                   f"{p.structuring_window_h:g} hours; total {_naira(total)}. "
                                   "(Threshold is illustrative; set it to the relevant reporting limit.)"})
    return out


# ------------------------------------------------------------------ pass-through chains
def detect_pass_through(txn: pd.DataFrame, p: Params, groups: dict | None = None) -> list:
    grp = (lambda a: groups.get(a, a)) if groups else (lambda a: a)
    tx = txn[txn["amount_ngn"] >= p.passthrough_min_amount].sort_values("time").reset_index(drop=True)
    if tx.empty:
        return []
    t, amt = _secs(tx["time"]), tx["amount_ngn"].to_numpy()
    snd, ben = tx["sender_account"].tolist(), tx["beneficiary_account"].tolist()
    sg, bg = [grp(a) for a in snd], [grp(a) for a in ben]
    by_sender = defaultdict(list)
    for j, g in enumerate(sg):
        by_sender[g].append(j)
    lo, hi = p.passthrough_retention
    nxt = {}
    for i in range(len(tx)):
        best = None
        for j in by_sender.get(bg[i], ()):
            if j == i or not (0 < t[j] - t[i] <= p.passthrough_max_gap_h * 3600) or bg[j] == sg[i]:
                continue
            if lo <= amt[j] / amt[i] <= hi and (best is None or t[j] < t[best]):
                best = j
        if best is not None:
            nxt[i] = best
    has_prev, seen, out = set(nxt.values()), set(), []
    for start in sorted(nxt, key=lambda k: t[k]):
        if start in has_prev or start in seen:
            continue
        chain, cur = [start], start
        while cur in nxt and nxt[cur] not in chain and nxt[cur] not in seen:
            cur = nxt[cur]
            chain.append(cur)
        seen.update(chain)
        if len(chain) < p.passthrough_min_txns:
            continue
        accounts = [snd[chain[0]]] + [ben[k] for k in chain]
        hours = (t[chain[-1]] - t[chain[0]]) / 3600
        out.append({"type": "PASS_THROUGH", "accounts": accounts, "hops": len(chain),
                    "txns": [(snd[k], ben[k], round(float(amt[k]))) for k in chain],
                    "amount_start": float(amt[chain[0]]), "amount_end": float(amt[chain[-1]]), "hours": round(hours, 1),
                    "start": _ts(t[chain[0]]), "end": _ts(t[chain[-1]]),
                    "score": round(min(1.0, 0.4 + 0.15 * len(chain)), 3),
                    "details": f"{_naira(amt[chain[0]])} moved through {len(accounts)} accounts in {hours:.0f} hours "
                               f"({' -> '.join(accounts)}); {_naira(amt[chain[-1]])} "
                               f"({amt[chain[-1]] / amt[chain[0]]:.0%}) reached the last account."})
    return out


# ------------------------------------------------------------------ unusual profiles (Isolation Forest)
def _percentiles(df: pd.DataFrame) -> pd.DataFrame:
    return df.rank(pct=True, method="average")


def _explain(row_raw: pd.Series, row_pct: pd.Series, labels: dict, fmt: dict) -> str:
    ranked = row_pct.sort_values(ascending=False)
    top = [c for c in ranked.index if ranked[c] >= 0.90][:3] or list(ranked.index[:2])
    return "; ".join(f"{labels[c]} {fmt[c](row_raw[c])} (top {max(1, round((1 - row_pct[c]) * 100))}%)" for c in top)


def _isolation(features: pd.DataFrame, p: Params) -> pd.DataFrame:
    X = np.log1p(features.clip(lower=0).to_numpy(dtype=float))
    model = IsolationForest(n_estimators=200, contamination=p.outlier_contamination, random_state=42).fit(X)
    raw = -model.score_samples(X)
    return pd.DataFrame({"flag": model.predict(X) == -1, "score": pd.Series(raw, index=features.index).rank(pct=True)})


def detect_unusual_accounts(txn: pd.DataFrame, p: Params) -> list:
    if txn.empty:
        return []
    night = txn["time"].dt.hour.isin([22, 23, 0, 1, 2, 3, 4]).astype(int)
    out_g = txn.groupby("sender_account").agg(n_out=("amount_ngn", "size"), total_out=("amount_ngn", "sum"),
                                              max_amount=("amount_ngn", "max"), recipients=("beneficiary_account", "nunique"))
    in_g = txn.groupby("beneficiary_account").agg(n_in=("amount_ngn", "size"), total_in=("amount_ngn", "sum"),
                                                  senders=("sender_account", "nunique"))
    n1 = txn.assign(night=night).groupby("sender_account")["night"].sum()
    n2 = txn.assign(night=night).groupby("beneficiary_account")["night"].sum()
    f = out_g.join(in_g, how="outer").join(n1.rename("n1"), how="left").join(n2.rename("n2"), how="left").fillna(0)
    f["night_txns"] = f["n1"] + f["n2"]
    f = f.drop(columns=["n1", "n2"])
    f["max_amount"] = f["max_amount"].where(f["max_amount"] > 0, 0)
    f = f[(f["n_out"] + f["n_in"]) >= p.outlier_min_events]
    if len(f) < 20:
        return []
    res, pct = _isolation(f, p), _percentiles(f)
    labels = {"n_out": "outgoing transfers", "total_out": "total sent", "max_amount": "largest transfer",
              "recipients": "distinct recipients", "n_in": "incoming transfers", "total_in": "total received",
              "senders": "distinct senders", "night_txns": "night-time transfers"}
    money = lambda v: _naira(v)  # noqa: E731
    plain = lambda v: f"{v:,.0f}"  # noqa: E731
    fmt = {c: (money if c in ("total_out", "max_amount", "total_in") else plain) for c in f.columns}
    out = []
    for acct in res.index[res["flag"]]:
        out.append({"type": "UNUSUAL_ACCOUNT", "account": acct, "score": round(float(res.loc[acct, "score"]), 3),
                    "details": "Unusual account profile: " + _explain(f.loc[acct], pct.loc[acct], labels, fmt) + "."})
    return sorted(out, key=lambda r: -r["score"])


def detect_unusual_numbers(cdr: pd.DataFrame, p: Params) -> list:
    if cdr.empty:
        return []
    ev = pd.concat([cdr.assign(num=cdr["a_number"], out=1), cdr.assign(num=cdr["b_number"], out=0)])
    base = ev.groupby("num").size().rename("events").to_frame()
    pairs = pd.concat([cdr[["a_number", "b_number"]].rename(columns={"a_number": "num", "b_number": "other"}),
                       cdr[["b_number", "a_number"]].rename(columns={"b_number": "num", "a_number": "other"})])
    base["contacts"] = pairs.groupby("num")["other"].nunique()
    o = cdr.assign(night=cdr["time"].dt.hour.isin([22, 23, 0, 1, 2, 3, 4]).astype(int),
                   sms=cdr["record_type"].eq("SMS").astype(int),
                   dur=pd.to_numeric(cdr["duration_sec"], errors="coerce").fillna(0))
    og = o.groupby("a_number").agg(sent=("time", "size"), night_events=("night", "sum"), sms_sent=("sms", "sum"),
                                   talk_minutes=("dur", lambda s: s.sum() / 60), cell_sites=("cell_site_id", "nunique"))
    f = base.join(og, how="left").fillna(0)
    f = f[f["events"] >= p.outlier_min_events]
    if len(f) < 20:
        return []
    res, pct = _isolation(f, p), _percentiles(f)
    labels = {"events": "calls and SMS", "contacts": "distinct contacts", "sent": "outgoing events",
              "night_events": "night-time events", "sms_sent": "SMS sent", "talk_minutes": "talk time (min)",
              "cell_sites": "cell sites used"}
    fmt = {c: (lambda v: f"{v:,.0f}") for c in f.columns}
    out = []
    for num in res.index[res["flag"]]:
        out.append({"type": "UNUSUAL_NUMBER", "number": num, "score": round(float(res.loc[num, "score"]), 3),
                    "details": "Unusual calling profile: " + _explain(f.loc[num], pct.loc[num], labels, fmt) + "."})
    return sorted(out, key=lambda r: -r["score"])


# ------------------------------------------------------------------ orchestration
def load_holder_groups(conn, case_id: int, statuses=("accepted",)) -> dict:
    """account -> holder id, built from ACCOUNT matches whose status is in `statuses`
    (default: only matches an investigator accepted)."""
    parent: dict = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    q = ("SELECT ea.value a, eb.value b FROM match_candidates m JOIN entities ea ON ea.entity_id=m.entity_a "
         "JOIN entities eb ON eb.entity_id=m.entity_b WHERE m.case_id=? AND ea.entity_type='ACCOUNT' "
         f"AND m.status IN ({','.join('?' * len(statuses))})")
    for r in conn.execute(q, (case_id, *statuses)):
        parent[find(r["a"])] = find(r["b"])
    return {k: find(k) for k in list(parent)}


def run_all(conn, case_id: int, p: Params | None = None, groups: dict | None = None) -> list:
    p = p or Params()
    cdr, txn = load_cdr(conn, case_id), load_transactions(conn, case_id)
    if groups is None:
        groups = load_holder_groups(conn, case_id)
    return (detect_call_bursts(cdr, p) + detect_structuring(txn, p) + detect_pass_through(txn, p, groups)
            + detect_unusual_accounts(txn, p) + detect_unusual_numbers(cdr, p))


def persist_flags(conn, case_id: int, flags: list, user_id: int | None = None) -> int:
    """Replace this case's UNREVIEWED anomaly flags; flags an investigator already marked are kept."""
    build_entities(conn, case_id)
    msisdn, account = entity_ids(conn, case_id, "MSISDN"), entity_ids(conn, case_id, "ACCOUNT")
    rows = []
    for f in flags:
        if f["type"] == "CALL_BURST":
            eid = msisdn.get(f["numbers"][0])
        elif f["type"] == "STRUCTURING":
            eid = account.get(f["sender"])
        elif f["type"] == "PASS_THROUGH":
            eid = account.get(f["accounts"][0])
        elif f["type"] == "UNUSUAL_ACCOUNT":
            eid = account.get(f["account"])
        else:
            eid = msisdn.get(f["number"])
        rows.append((case_id, f["type"], eid, f["score"], f["details"]))
    with conn:
        conn.execute(f"DELETE FROM flags WHERE case_id=? AND review_status='unreviewed' AND flag_type IN "
                     f"({','.join('?' * len(FLAG_TYPES))})", (case_id, *FLAG_TYPES))
        conn.executemany("INSERT INTO flags (case_id, flag_type, entity_id, score, details) VALUES (?,?,?,?,?)", rows)
        log_action(conn, user_id, case_id, "run_analysis", f"{len(rows)} flags stored")
    return len(rows)


def review_flag(conn, flag_id: int, user_id: int, status: str) -> None:
    """Investigator verdict on a flag: 'relevant', 'not_relevant' or 'unreviewed'."""
    if status not in ("relevant", "not_relevant", "unreviewed"):
        raise ValueError("status must be relevant, not_relevant or unreviewed")
    with conn:
        row = conn.execute("SELECT case_id FROM flags WHERE flag_id=?", (flag_id,)).fetchone()
        conn.execute("UPDATE flags SET review_status=? WHERE flag_id=?", (status, flag_id))
        log_action(conn, user_id, row["case_id"], "review_flag", f"flag {flag_id}: {status}")
