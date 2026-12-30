"""
Score matching against the generator's answer key (precision / recall by tier).

    python scripts/evaluate_matching.py --root data/synthetic --case DEMO-001
The answer key is read here only; the app never loads it.
"""
import argparse
import itertools
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.db import connect  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--root", default="data/synthetic")
ap.add_argument("--case", default="DEMO-001")
a = ap.parse_args()

key = json.loads((Path(a.root) / "eval" / "answer_key.json").read_text())
conn = connect()
cid = conn.execute("SELECT case_id FROM cases WHERE case_ref=?", (a.case,)).fetchone()["case_id"]

# ground truth
t_msisdn = {frozenset((c["old_msisdn"], c["new_msisdn"])) for c in key["identity_changes"]}
by_pid = defaultdict(list)
for r in key["accounts_by_person"]:
    by_pid[r["pid"]].append(r["account_number"])
t_acct = {frozenset(p) for accs in by_pid.values() if len(accs) > 1 for p in itertools.combinations(accs, 2)}
t_reuse = {s["msisdn"] for s in key["scenarios"] if s["type"] == "REUSED_NUMBER"}

pred = defaultdict(dict)   # kind -> {frozenset(values): tier}
for r in conn.execute("SELECT m.tier, ea.entity_type t, ea.value a, eb.value b FROM match_candidates m "
                      "JOIN entities ea ON ea.entity_id=m.entity_a JOIN entities eb ON eb.entity_id=m.entity_b "
                      "WHERE m.case_id=?", (cid,)):
    pred[r["t"]][frozenset((r["a"], r["b"]))] = r["tier"]
flagged = {r["value"] for r in conn.execute(
    "SELECT e.value FROM flags f JOIN entities e ON e.entity_id=f.entity_id "
    "WHERE f.case_id=? AND f.flag_type='NUMBER_REUSED'", (cid,))}

RANK = {"CONFIRMED": 3, "PROBABLE": 2, "NEEDS_REVIEW": 1}


def report(title, truth, found):
    print(f"\n== {title} (ground truth: {len(truth)}) ==")
    print(f"{'level':<22}{'predicted':>10}{'correct':>9}{'precision':>11}{'recall':>8}{'F1':>7}")
    for label, floor in (("any tier", 1), ("PROBABLE and above", 2), ("CONFIRMED only", 3)):
        p = {k for k, tier in found.items() if RANK[tier] >= floor}
        tp = len(p & truth)
        prec, rec = (tp / len(p) if p else 0.0), (tp / len(truth) if truth else 0.0)
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        print(f"{label:<22}{len(p):>10}{tp:>9}{prec:>11.2f}{rec:>8.2f}{f1:>7.2f}")
    missed = truth - set(found)
    if missed:
        print(f"   not found: {len(missed)}")


report("Same person, different number (handset links)", t_msisdn, pred["MSISDN"])
report("Same holder, different account (name + counterparties)", t_acct, pred["ACCOUNT"])
tp = len(flagged & t_reuse)
print(f"\n== Reused numbers (ground truth: {len(t_reuse)}) ==\n   flagged {len(flagged)}, correct {tp}, "
      f"precision {tp / len(flagged) if flagged else 0:.2f}, recall {tp / len(t_reuse) if t_reuse else 0:.2f}")
