"""Transaction analysis: summaries, connected accounts, and following the money."""
from __future__ import annotations

from collections import deque

import pandas as pd


def load_transactions(conn, case_id: int) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT sender_account, beneficiary_account, amount_ngn, txn_time, channel, narration "
        "FROM transactions WHERE case_id=?", conn, params=(case_id,))
    df["time"] = pd.to_datetime(df["txn_time"])
    return df.reset_index(drop=True)


def account_summary(txn: pd.DataFrame, account: str) -> dict:
    out, inn = txn[txn["sender_account"] == account], txn[txn["beneficiary_account"] == account]
    both = pd.concat([out["time"], inn["time"]])
    return {"account": account, "n_out": len(out), "total_out": float(out["amount_ngn"].sum()),
            "n_in": len(inn), "total_in": float(inn["amount_ngn"].sum()),
            "counterparties": len(set(out["beneficiary_account"]) | set(inn["sender_account"])),
            "first": both.min() if len(both) else None, "last": both.max() if len(both) else None}


def connected_accounts(txn: pd.DataFrame, account: str, depth: int = 2) -> pd.DataFrame:
    """Accounts within `depth` transfers of the given account (either direction)."""
    nbrs: dict = {}
    for s, b in txn[["sender_account", "beneficiary_account"]].drop_duplicates().itertuples(index=False, name=None):
        nbrs.setdefault(s, set()).add(b)
        nbrs.setdefault(b, set()).add(s)
    seen, queue = {account: 0}, deque([account])
    while queue:
        cur = queue.popleft()
        if seen[cur] >= depth:
            continue
        for nxt in nbrs.get(cur, ()):
            if nxt not in seen:
                seen[nxt] = seen[cur] + 1
                queue.append(nxt)
    return pd.DataFrame([(a, d) for a, d in seen.items() if a != account], columns=["account", "distance"]) \
        .sort_values(["distance", "account"]).reset_index(drop=True)


def follow_the_money(txn: pd.DataFrame, start_account: str, start_time=None, max_hops: int = 5,
                     max_gap_hours: float = 72) -> pd.DataFrame:
    """Where did money leaving `start_account` go? Each next hop must leave the receiving account
    within `max_gap_hours` of arriving. Returns one row per transfer with its hop number and parent."""
    tx = txn.sort_values("time")
    by_sender = {k: g for k, g in tx.groupby("sender_account")}
    start = pd.Timestamp(start_time) if start_time is not None else tx["time"].min()
    gap = pd.Timedelta(hours=max_gap_hours)
    queue, seen, rows = deque([(start_account, start, None, 0)]), set(), []
    while queue:
        acct, since, parent, hop = queue.popleft()
        if hop >= max_hops or acct not in by_sender:
            continue
        g = by_sender[acct]
        sel = g[(g["time"] >= since) & ((g["time"] <= since + gap) if parent is not None else True)]
        for idx, r in sel.iterrows():
            if idx in seen:
                continue
            seen.add(idx)
            rows.append({"txn_id": idx, "hop": hop + 1, "parent": parent, "sender": r["sender_account"],
                         "beneficiary": r["beneficiary_account"], "amount_ngn": r["amount_ngn"], "time": r["time"]})
            queue.append((r["beneficiary_account"], r["time"], idx, hop + 1))
    return pd.DataFrame(rows, columns=["txn_id", "hop", "parent", "sender", "beneficiary", "amount_ngn", "time"])
