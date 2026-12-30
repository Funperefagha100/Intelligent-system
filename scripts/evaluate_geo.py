"""
Check the location logic against the generator's true locations.

    python scripts/evaluate_geo.py --root data/synthetic --case DEMO-001
Synthetic cell sites are drawn at random per call within a person's city/cities, so this validates the
pipeline's handling of locations, not real-world cell-tower accuracy. Real data will be noisier.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.analysis import geo  # noqa: E402
from app.analysis.cdr_analysis import load_cdr  # noqa: E402
from app.core.db import connect  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--root", default="data/synthetic")
ap.add_argument("--case", default="DEMO-001")
ap.add_argument("--min-events", type=int, default=10)
a = ap.parse_args()
key = json.loads((Path(a.root) / "eval" / "answer_key.json").read_text())
conn = connect()
cid = conn.execute("SELECT case_id FROM cases WHERE case_ref=?", (a.case,)).fetchone()["case_id"]
cdr, sites = load_cdr(conn, cid), geo.load_sites(conn)

owners = {}
for p in key["people"]:
    for m in p["msisdns"]:
        owners.setdefault(m, []).append(p)
unique = {m: ps[0] for m, ps in owners.items() if len(ps) == 1}       # numbers that never changed hands
counts = cdr.dropna(subset=["cell_site_id"]).groupby("a_number").size()
ev = counts[counts >= a.min_events].index

bg = ok_bg = net = ok_net = 0
for m in ev:
    p = unique.get(m)
    if not p:
        continue
    area, share = geo.home_area(cdr, sites, m)
    if p["role"] is None:
        bg += 1
        ok_bg += area == p["city"]
    else:
        net += 1
        top2 = [x for x, _ in Counter(geo.located_events(cdr, sites, [m])["area"]).most_common(2)]
        ok_net += all(t in p["cities"] for t in top2)
print(f"Numbers with at least {a.min_events} located events and a single owner: {bg + net}")
print(f"Most frequent area = true home city (background people): {ok_bg}/{bg} ({ok_bg / max(1, bg):.0%})")
print(f"Top-2 areas are within the true route cities (network members): {ok_net}/{net} ({ok_net / max(1, net):.0%})")

def share_implausible(nums):
    t = n = 0
    for m in nums:
        legs = geo.movement_legs(cdr, sites, m)
        t += len(legs)
        n += int(legs["implausible"].sum()) if len(legs) else 0
    return n, t

bgn = [m for m in ev if unique.get(m) and unique[m]["role"] is None]
nwn = [m for m in ev if unique.get(m) and unique[m]["role"] is not None]
for label, nums in (("background", bgn), ("network members", nwn)):
    n, t = share_implausible(nums)
    print(f"Legs faster than 250 km/h, {label}: {n}/{t} ({n / max(1, t):.0%})")
print("(Synthetic sites are drawn at random per call, so fast legs here are a data artefact, not travel.)")
