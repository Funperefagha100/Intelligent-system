"""Run all anomaly detectors for a case and store the flags.   python scripts/run_analysis.py --case DEMO-001"""
import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.analysis.anomalies import persist_flags, run_all  # noqa: E402
from app.core.db import connect  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--case", default="DEMO-001")
ap.add_argument("--show", type=int, default=2, help="examples to print per flag type")
a = ap.parse_args()

conn = connect()
row = conn.execute("SELECT case_id FROM cases WHERE case_ref=?", (a.case,)).fetchone()
if not row:
    sys.exit(f"Case {a.case} not found.")
flags = run_all(conn, row["case_id"])
n = persist_flags(conn, row["case_id"], flags)
print(f"{n} flags stored:", dict(Counter(f["type"] for f in flags)))
shown = Counter()
for f in sorted(flags, key=lambda f: -f["score"]):
    if shown[f["type"]] < a.show:
        shown[f["type"]] += 1
        print(f"\n[{f['type']}] score {f['score']:.2f}\n  {f['details']}")
