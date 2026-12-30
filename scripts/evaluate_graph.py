"""
How well do communities in the graph recover the planted networks?  Compares four graphs:
calls only, transfers only, combined (calls + transfers + KYC links), combined + system-confirmed matches.

    python scripts/evaluate_graph.py --root data/synthetic --case DEMO-001
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.analysis.graph_builder import build_graph, centrality, communities  # noqa: E402
from app.core.db import connect  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--root", default="data/synthetic")
ap.add_argument("--case", default="DEMO-001")
ap.add_argument("--min-events", type=int, default=3)
a = ap.parse_args()
key = json.loads((Path(a.root) / "eval" / "answer_key.json").read_text())
conn = connect()
cid = conn.execute("SELECT case_id FROM cases WHERE case_ref=?", (a.case,)).fetchone()["case_id"]
nets = {n["network_id"]: {x for m in n["members"] for x in m["msisdns"] + m["accounts"]} for n in key["networks"]}
members_all = set().union(*nets.values())

variants = {
    "calls only": dict(include_transfers=False, include_links=False, include_matches="none"),
    "transfers only": dict(include_calls=False, include_links=False, include_matches="none"),
    "combined (calls+transfers+KYC)": dict(include_matches="none"),
    "combined, amount-weighted transfers": dict(include_matches="none", transfer_weight="amount"),
    "combined + confirmed matches": dict(include_matches="confirmed+accepted"),
}
print(f"{'graph':<34}{'nodes':>6}{'edges':>7}{'comms':>6}{'recall':>8}{'precision':>10}{'F1':>6}{'recovered':>11}")
for name, kw in variants.items():
    G = build_graph(conn, cid, min_events=a.min_events, **kw)
    comms = communities(G)
    rs, ps = [], []
    for nid, members in nets.items():
        present = members & set(G.nodes)
        if not present:
            continue
        best = max(comms, key=lambda c: len(c & present))
        ov = len(best & present)
        rs.append(ov / len(present))
        ps.append(ov / len(best))
    r, p = sum(rs) / len(rs), sum(ps) / len(ps)
    f1 = 2 * r * p / (r + p) if r + p else 0
    print(f"{name:<34}{G.number_of_nodes():>6}{G.number_of_edges():>7}{len(comms):>6}{r:>8.2f}{p:>10.2f}{f1:>6.2f}"
          f"{sum(x >= 0.8 for x in rs):>8}/{len(rs)}")
    if name.startswith("combined (") :
        cent = centrality(G, comms).head(10)
        hit = sum(n in members_all for n in cent["node"])
        base = len(members_all & set(G.nodes)) / G.number_of_nodes()
        print(f"   top-10 by betweenness: {hit} are planted-network members (base rate {base:.0%})")
print("\nrecall/precision = best-overlapping community per planted network, averaged; recovered = networks with recall >= 0.8")
