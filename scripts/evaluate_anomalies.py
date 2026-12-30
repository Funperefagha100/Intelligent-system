"""
Score the anomaly detectors against the generator's answer key.

    python scripts/evaluate_anomalies.py --root data/synthetic --case DEMO-001
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.analysis.anomalies import (Params, detect_call_bursts, detect_pass_through, detect_structuring,  # noqa: E402
                                    detect_unusual_accounts, detect_unusual_numbers)
from app.analysis.cdr_analysis import load_cdr  # noqa: E402
from app.analysis.financial_analysis import load_transactions  # noqa: E402
from app.core.db import connect  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--root", default="data/synthetic")
ap.add_argument("--case", default="DEMO-001")
a = ap.parse_args()
key = json.loads((Path(a.root) / "eval" / "answer_key.json").read_text())
conn = connect()
cid = conn.execute("SELECT case_id FROM cases WHERE case_ref=?", (a.case,)).fetchone()["case_id"]
cdr, txn, p = load_cdr(conn, cid), load_transactions(conn, cid), Params()
sc = lambda t: [s for s in key["scenarios"] if s["type"] == t]  # noqa: E731


def line(name, truth_n, found_n, hit_n, extra=""):
    prec = hit_n["precision"] / found_n if found_n else 0.0
    rec = hit_n["recall"] / truth_n if truth_n else 0.0
    print(f"{name:<34}truth {truth_n:>3} | flagged {found_n:>3} | precision {prec:.2f} | recall {rec:.2f} {extra}")


print("Planted-pattern detection (thresholds are in Params; defaults shown in README)\n")

# call bursts
bursts = detect_call_bursts(cdr, p)
truth = [(frozenset(s["numbers"]), pd.Timestamp(s["burst_end"])) for s in sc("CALL_BURST_BEFORE_TRANSFER")]
def burst_match(b, t):
    return frozenset(b["numbers"]) == t[0] and abs((b["end"] - t[1]).total_seconds()) <= 24 * 3600
tp_found = sum(any(burst_match(b, t) for t in truth) for b in bursts)
tp_truth = sum(any(burst_match(b, t) for b in bursts) for t in truth)
line("Call bursts", len(truth), len(bursts), {"precision": tp_found, "recall": tp_truth})

# structuring
st = detect_structuring(txn, p)
truth = {(d["sender_account"], d["beneficiary_account"]) for s in sc("STRUCTURING") for d in s["deposits"]}
found = {(f["sender"], f["beneficiary"]) for f in st}
line("Structuring (sender->beneficiary)", len(truth), len(found), {"precision": len(found & truth), "recall": len(found & truth)})

# pass-through chains
def hopset(s):
    return {(h["sender_account"], h["beneficiary_account"], round(float(h["amount_ngn"]))) for h in s["hops"]}
trails = [hopset(s) for s in sc("MULTI_HOP_TRAIL")]
total_hops = sum(len(t) for t in trails)
for label, groups in (("no bridging", None), ("bridging same-holder accounts (upper bound*)", {})):
    if groups is not None:   # simulate an investigator having accepted every true same-holder pair
        by_pid = {}
        for r in key["accounts_by_person"]:
            by_pid.setdefault(r["pid"], []).append(r["account_number"])
        groups = {acc: pid for pid, accs in by_pid.items() if len(accs) > 1 for acc in accs}
    chains = detect_pass_through(txn, p, groups)
    covered = detected = 0
    for t in trails:
        best = max((len(t & set(c["txns"])) for c in chains), default=0)
        covered += best
        detected += best >= 3
    explained = sum(any(len(t & set(c["txns"])) >= 2 for t in trails) for c in chains)
    print(f"Pass-through, {label:<42} trails found {detected}/{len(trails)} | hops covered {covered}/{total_hops} "
          f"| chains {len(chains)} ({explained} match a planted trail)")
print("  * uses the answer key to simulate investigator-accepted account matches; shown only to bound the effect.\n")

# isolation forest (exploratory: do network members stand out?)
members_acc = {x for n in key["networks"] for m in n["members"] for x in m["accounts"]}
members_num = {x for n in key["networks"] for m in n["members"] for x in m["msisdns"]}
ua, un = detect_unusual_accounts(txn, p), detect_unusual_numbers(cdr, p)
all_acc = set(txn["sender_account"]) | set(txn["beneficiary_account"])
all_num = set(cdr["a_number"]) | set(cdr["b_number"])
for name, rows, field, members, universe in (("Unusual accounts", ua, "account", members_acc, all_acc),
                                              ("Unusual numbers", un, "number", members_num, all_num)):
    hit = sum(r[field] in members for r in rows)
    base = len(members & universe) / len(universe)
    print(f"{name:<34}flagged {len(rows):>3} | planted-network members among them {hit} ({hit / max(1, len(rows)):.0%}) "
          f"vs {base:.0%} base rate")
print("\nIsolation Forest is exploratory: it ranks unusual profiles for review, it does not identify networks.")
