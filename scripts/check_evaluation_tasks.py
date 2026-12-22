"""
Prove the evaluation tasks are fair: load a dataset into the system as a new case, then check that what the
system shows gives the same answers as the independent answer key (computed with plain pandas).

    python scripts/check_evaluation_tasks.py --root data/evalA
Uses a throw-away database; your real database is untouched.
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def check(root, workdir):
    os.environ.pop("INVESTIGATOR_KEY", None)
    import pandas as pd

    import make_evaluation_tasks as met
    from app.analysis import geo
    from app.analysis.anomalies import Params, detect_call_bursts, detect_pass_through, detect_structuring
    from app.analysis.cdr_analysis import load_cdr, shared_contacts, top_contacts
    from app.analysis.financial_analysis import load_transactions
    from app.analysis.graph_builder import build_graph
    from app.core import config
    from app.core.db import init_db
    from app.core.security import hash_password
    from app.ingestion.loader import create_case, ingest_upload, load_cell_sites, load_kyc_links

    import re
    nums_in = lambda t: list(dict.fromkeys(re.findall(r"\b234\d{10}\b", t)))      # numbers in a task text, in order, no repeats  # noqa: E731
    config.DB_PATH, config.STORAGE_DIR, config.KEY_PATH = Path(workdir) / "chk.db", Path(workdir) / "store", Path(workdir) / "k.key"
    ans, text, key = met.build(root, "chk")
    d = Path(root) / "data"
    conn = init_db(reset=True)
    uid = conn.execute("INSERT INTO users (username,password_hash,role) VALUES ('chk',?, 'investigator')", (hash_password("x"),)).lastrowid
    conn.commit()
    load_cell_sites(conn, pd.read_csv(d / "cell_sites.csv", dtype=str))
    cid = create_case(conn, "CHK", "check", uid)
    r1 = ingest_upload(conn, cid, uid, (d / "cdr_messy.csv").read_bytes(), "cdr_messy.csv", "CDR")
    r2 = ingest_upload(conn, cid, uid, (d / "transactions_messy.csv").read_bytes(), "transactions_messy.csv", "FINANCIAL")
    load_kyc_links(conn, cid, pd.read_csv(d / "kyc_links.csv", dtype=str), uid)
    cdr, txn, p = load_cdr(conn, cid), load_transactions(conn, cid), Params()
    res = {}

    res["T1 usable records"] = (r1.report.rows_clean == ans["T1"], f"system {r1.report.rows_clean:,} vs key {ans['T1']:,}")
    X = nums_in(text["T2"])[0]
    sys_top = set(top_contacts(cdr, X, 3)["contact"])
    res["T2 top 3 contacts"] = (sys_top == {n for n, _ in ans["T2"]}, f"system {sorted(sys_top)}")
    nums = nums_in(text["T3"])
    res["T3 shared contacts"] = (len(shared_contacts(cdr, nums, 2)) == ans["T3"], f"system {len(shared_contacts(cdr, nums, 2))} vs key {ans['T3']}")
    sb = {frozenset(b["numbers"]) for b in detect_call_bursts(cdr, p)}
    res["T4 bursts"] = (sb == {frozenset((a, b)) for a, b, _, _ in ans["T4"]}, f"system {len(sb)} pairs vs key {len(ans['T4'])}")
    h = next(s for s in key["scenarios"] if s["type"] == "MULTI_HOP_TRAIL" and s["hops"][0]["beneficiary_account"] in text["T5"])["hops"][0]
    first = (h["sender_account"], h["beneficiary_account"], round(float(h["amount_ngn"])))
    chain = next((c for c in detect_pass_through(txn, p) if first in c["txns"]), None)
    res["T5 follow the money"] = (chain is not None and (chain["accounts"][-1], chain["hops"]) == ans["T5"], f"system {(chain['accounts'][-1], chain['hops']) if chain else None} vs key {ans['T5']}")
    ss = {(s["sender"], s["beneficiary"]) for s in detect_structuring(txn, p)}
    res["T6 structuring"] = (ss == {(s, b) for s, b, _, _ in ans["T6"]}, f"system {len(ss)} pairs vs key {len(ans['T6'])}")
    acct = ans["T7"][0]
    G = build_graph(conn, cid, accounts=[acct], depth=1, include_calls=False, include_matches="none")
    nbrs = sorted(((G[acct][n].get("transfers", 0), n) for n in G[acct] if "transfer" in G[acct][n]["kinds"]), reverse=True)[:2]
    owns = [n for n in G[acct] if "owns" in G[acct][n]["kinds"]]
    res["T7 phone-account link and counterparties"] = (set(owns) == set(nums_in(text["T7"])) and
                                                       [c for c, _ in nbrs] == [c for _, c in ans["T7"][1]],
                                                       f"system link {owns}, top transfers {nbrs}")
    sites = geo.load_sites(conn)
    Xn = nums_in(text["T8"])
    area, share = geo.home_area(cdr, sites, Xn[0])
    meetings, _ = geo.co_locations(cdr, sites, [Xn[0], Xn[1]], 30)
    days = meetings["start"].dt.date.nunique() if len(meetings) else 0
    res["T8 area and co-location days"] = ((area, days) == (ans["T8"][0], ans["T8"][2]), f"system {(area, days)} vs key {(ans['T8'][0], ans['T8'][2])}")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        out = check(a.root, tmp)
    bad = 0
    for k, (ok, note) in out.items():
        print(f"{'PASS' if ok else 'FAIL'}  {k}: {note}")
        bad += not ok
    print(f"\n{len(out) - bad}/{len(out)} tasks give the same answer in the system as in the key")
    sys.exit(1 if bad else 0)
