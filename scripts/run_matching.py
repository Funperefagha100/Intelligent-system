"""Build entities and run matching for a case.   python scripts/run_matching.py --case DEMO-001"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.db import connect  # noqa: E402
from app.matching.entities import entity_counts  # noqa: E402
from app.matching.matcher import run_matching  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--case", default="DEMO-001")
ap.add_argument("--show", type=int, default=5, help="how many example candidates to print per tier")
a = ap.parse_args()

conn = connect()
row = conn.execute("SELECT case_id FROM cases WHERE case_ref=?", (a.case,)).fetchone()
if not row:
    sys.exit(f"Case {a.case} not found. Run scripts/init_db.py --reset --reference ... --demo first.")
cid = row["case_id"]
res = run_matching(conn, cid)
print("Entities:", entity_counts(conn, cid))
print("Result:  ", res)
for tier in ("CONFIRMED", "PROBABLE", "NEEDS_REVIEW"):
    print(f"\n-- {tier} (examples) --")
    for r in conn.execute(
            "SELECT m.score, m.reason, ea.value a, eb.value b FROM match_candidates m "
            "JOIN entities ea ON ea.entity_id=m.entity_a JOIN entities eb ON eb.entity_id=m.entity_b "
            "WHERE m.case_id=? AND m.tier=? ORDER BY m.score DESC LIMIT ?", (cid, tier, a.show)):
        print(f"  {r['score']:.2f}  {r['a']} <-> {r['b']}\n        {r['reason']}")
print("\n-- NUMBER_REUSED flags --")
for r in conn.execute("SELECT f.score, f.details, e.value FROM flags f JOIN entities e ON e.entity_id=f.entity_id "
                      "WHERE f.case_id=? AND f.flag_type='NUMBER_REUSED'", (cid,)):
    print(f"  {r['score']:.2f}  {r['value']}\n        {r['details']}")
