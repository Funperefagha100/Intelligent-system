"""
Combined link graph: phone numbers and bank accounts as nodes, calls and transfers as edges.

    G = build_graph(conn, case_id)                       # whole case
    G = build_graph(conn, case_id, numbers=[n], depth=2) # around numbers the investigator selected
    centrality(G); communities(G); connection_paths(G, a, b); to_pyvis_html(G)

What connects the phone world to the money world
  * KYC / investigator links (table entity_links)  -> edge kind "owns"
  * Matches: ONLY ones the investigator accepted, by default. System suggestions are shown only if you
    ask for them (include_matches="confirmed+accepted" or "all"), because a suggestion is not a fact.
Edge kinds: call, transfer, owns, same_handset (two numbers, one handset), same_holder (two accounts).

Weights (used for communities and centrality): each layer is divided by its own median, so a typical
call edge and a typical transfer edge count the same; links and matches weigh LINK_WEIGHT.
transfer_weight="amount" weights transfer edges by money moved (capped at 10x the median) instead of count.
A graph shows who is connected to whom. It does not show who is guilty of anything.
"""
from __future__ import annotations

import html

import networkx as nx
import numpy as np
import pandas as pd

from app.analysis.cdr_analysis import load_cdr
from app.analysis.financial_analysis import load_transactions

LINK_WEIGHT = 5.0
KIND_PRIORITY = ["owns", "same_handset", "same_holder", "transfer", "call"]
KIND_COLOR = {"call": "#9aa0a6", "transfer": "#2e7d32", "owns": "#1565c0",
              "same_handset": "#ef6c00", "same_holder": "#6a1b9a"}
PALETTE = ["#4e79a7", "#f28e2b", "#59a14f", "#e15759", "#76b7b2", "#edc948",
           "#b07aa1", "#ff9da7", "#9c755f", "#bab0ac", "#1b9e77", "#d95f02"]


def _add_edge(G: nx.Graph, a, b, a_type, b_type, kind, weight, **attrs):
    for node, typ in ((a, a_type), (b, b_type)):
        if node not in G:
            G.add_node(node, type=typ, label=node, flags=0)
    if G.has_edge(a, b):
        e = G[a][b]
        e["kinds"].add(kind)
        e["weight"] += weight
        for k, v in attrs.items():
            e[k] = e.get(k, 0) + v if isinstance(v, (int, float)) and k in ("events", "voice_calls", "minutes",
                                                                           "transfers", "amount_ngn") else v
    else:
        G.add_edge(a, b, kinds={kind}, weight=weight, **attrs)


def _undirected(df: pd.DataFrame, a: str, b: str) -> pd.DataFrame:
    return df.assign(lo=np.where(df[a] < df[b], df[a], df[b]), hi=np.where(df[a] < df[b], df[b], df[a]))


def build_graph(conn, case_id: int, *, numbers=None, accounts=None, depth: int = 1, min_events: int = 3,
                min_transfers: int = 1, include_matches: str = "accepted", include_links: bool = True,
                include_calls: bool = True, include_transfers: bool = True,
                transfer_weight: str = "count") -> nx.Graph:
    if transfer_weight not in ("count", "amount"):
        raise ValueError("transfer_weight must be 'count' or 'amount'")
    if include_matches not in ("accepted", "confirmed+accepted", "all", "none"):
        raise ValueError("include_matches must be 'accepted', 'confirmed+accepted', 'all' or 'none'")
    G = nx.Graph(case_id=case_id)

    if include_calls:
        cdr = _undirected(load_cdr(conn, case_id), "a_number", "b_number")
        cdr["dur"] = pd.to_numeric(cdr["duration_sec"], errors="coerce").fillna(0)
        cdr["is_voice"] = cdr["record_type"].eq("VOICE").astype(int)
        g = cdr.groupby(["lo", "hi"]).agg(events=("time", "size"), voice_calls=("is_voice", "sum"),
                                          minutes=("dur", lambda s: round(s.sum() / 60, 1)),
                                          first=("time", "min"), last=("time", "max")).reset_index()
        g = g[g["events"] >= min_events]
        med = float(g["events"].median()) if len(g) else 1.0
        for r in g.itertuples(index=False):
            _add_edge(G, r.lo, r.hi, "number", "number", "call", r.events / med, events=int(r.events),
                      voice_calls=int(r.voice_calls), minutes=float(r.minutes),
                      first=str(r.first)[:16], last=str(r.last)[:16])

    if include_transfers:
        txn = _undirected(load_transactions(conn, case_id), "sender_account", "beneficiary_account")
        g = txn.groupby(["lo", "hi"]).agg(transfers=("time", "size"), amount_ngn=("amount_ngn", "sum"),
                                          first=("time", "min"), last=("time", "max")).reset_index()
        g = g[g["transfers"] >= min_transfers]
        if transfer_weight == "amount":     # big money counts more; capped so one edge cannot dominate
            med = float(g["amount_ngn"].median()) if len(g) else 1.0
            g["w"] = (g["amount_ngn"] / med).clip(upper=10)
        else:
            g["w"] = g["transfers"] / (float(g["transfers"].median()) if len(g) else 1.0)
        for r in g.itertuples(index=False):
            _add_edge(G, r.lo, r.hi, "account", "account", "transfer", r.w, transfers=int(r.transfers),
                      amount_ngn=float(r.amount_ngn), first=str(r.first)[:16], last=str(r.last)[:16])

    if include_matches != "none":
        cond = {"accepted": "m.status='accepted'",
                "confirmed+accepted": "(m.status='accepted' OR (m.status='pending' AND m.tier='CONFIRMED'))",
                "all": "m.status!='rejected'"}[include_matches]
        q = ("SELECT ea.value a, eb.value b, ea.entity_type t, m.tier, m.score, m.status, m.reason "
             "FROM match_candidates m JOIN entities ea ON ea.entity_id=m.entity_a "
             f"JOIN entities eb ON eb.entity_id=m.entity_b WHERE m.case_id=? AND {cond}")
        for r in conn.execute(q, (case_id,)):
            kind, typ = ("same_handset", "number") if r["t"] == "MSISDN" else ("same_holder", "account")
            _add_edge(G, r["a"], r["b"], typ, typ, kind, LINK_WEIGHT, tier=r["tier"], score=r["score"],
                      match_status=r["status"], reason=r["reason"])

    if include_links:
        q = ("SELECT ea.value a, eb.value b, l.link_type, l.note FROM entity_links l "
             "JOIN entities ea ON ea.entity_id=l.entity_a JOIN entities eb ON eb.entity_id=l.entity_b "
             "WHERE l.case_id=? AND ea.entity_type='MSISDN' AND eb.entity_type='ACCOUNT'")
        for r in conn.execute(q, (case_id,)):
            _add_edge(G, r["a"], r["b"], "number", "account", "owns", LINK_WEIGHT, link_type=r["link_type"],
                      note=r["note"] or "")

    for row in conn.execute("SELECT e.value v, COUNT(*) c FROM flags f JOIN entities e ON e.entity_id=f.entity_id "
                            "WHERE f.case_id=? GROUP BY e.value", (case_id,)):
        if row["v"] in G:
            G.nodes[row["v"]]["flags"] = row["c"]

    seeds = [s for s in set(numbers or []) | set(accounts or []) if s in G]
    if numbers or accounts:
        keep = set()
        for s in seeds:
            keep |= set(nx.ego_graph(G, s, radius=depth).nodes)
        G = G.subgraph(keep).copy()

    for _, _, e in G.edges(data=True):          # sets -> sorted lists (stable, easy to serialise)
        e["kinds"] = sorted(e["kinds"], key=KIND_PRIORITY.index)
    return G


# ------------------------------------------------------------------ analysis
def communities(G: nx.Graph, seed: int = 42) -> list:
    """Groups of tightly connected nodes (Louvain on edge weights), largest first."""
    if G.number_of_nodes() == 0:
        return []
    comms = nx.community.louvain_communities(G, weight="weight", seed=seed)
    return sorted((set(c) for c in comms), key=lambda c: (-len(c), sorted(c)[0]))


def community_table(G: nx.Graph, comms: list) -> pd.DataFrame:
    rows = []
    for i, c in enumerate(comms, 1):
        sub = G.subgraph(c)
        top = sorted(c, key=lambda n: -G.degree(n))[:3]
        rows.append({"community": i, "size": len(c),
                     "numbers": sum(G.nodes[n]["type"] == "number" for n in c),
                     "accounts": sum(G.nodes[n]["type"] == "account" for n in c),
                     "internal_edges": sub.number_of_edges(), "flagged_nodes": sum(G.nodes[n]["flags"] > 0 for n in c),
                     "most_connected": ", ".join(top)})
    return pd.DataFrame(rows)


def centrality(G: nx.Graph, comms: list | None = None) -> pd.DataFrame:
    """Who sits at the centre or between groups. Betweenness = how often a node lies on shortest paths."""
    cols = ["node", "type", "degree", "weighted_degree", "betweenness", "pagerank", "community", "flags"]
    if G.number_of_nodes() == 0:
        return pd.DataFrame(columns=cols)
    n = G.number_of_nodes()
    btw = nx.betweenness_centrality(G, k=min(n, 300), seed=42)      # sampled above 300 nodes
    pr = nx.pagerank(G, weight="weight")
    cid = {node: i for i, c in enumerate(comms or [], 1) for node in c}
    df = pd.DataFrame({"node": list(G.nodes), "type": [G.nodes[x]["type"] for x in G.nodes],
                       "degree": [G.degree(x) for x in G.nodes],
                       "weighted_degree": [round(G.degree(x, weight="weight"), 2) for x in G.nodes],
                       "betweenness": [round(btw[x], 4) for x in G.nodes], "pagerank": [round(pr[x], 4) for x in G.nodes],
                       "community": [cid.get(x) for x in G.nodes], "flags": [G.nodes[x]["flags"] for x in G.nodes]})
    return df.sort_values("betweenness", ascending=False).reset_index(drop=True)


def connection_paths(G: nx.Graph, a: str, b: str, max_paths: int = 3, max_len: int = 6) -> list:
    """How are two numbers/accounts connected? Shortest routes, each step with the kind of link."""
    if a not in G or b not in G:
        return []
    out = []
    try:
        for path in nx.shortest_simple_paths(G, a, b):
            if len(path) - 1 > max_len or len(out) >= max_paths:
                break
            out.append([{"node": path[0], "via": None}] +
                       [{"node": path[i + 1], "via": "+".join(G[path[i]][path[i + 1]]["kinds"])}
                        for i in range(len(path) - 1)])
    except nx.NetworkXNoPath:
        return []
    return out


# ------------------------------------------------------------------ interactive picture
def to_pyvis_html(G: nx.Graph, comms: list | None = None, height: str = "650px") -> str:
    """Self-contained interactive HTML. Circle = phone number, square = account, colour = community,
    red outline = has anomaly flags, dashed = suggested/linked rather than observed."""
    from pyvis.network import Network

    net = Network(height=height, width="100%", bgcolor="#ffffff", font_color="#222222",
                  cdn_resources="in_line", notebook=False)
    cid = {node: i for i, c in enumerate(comms or []) for node in c}
    for n, d in G.nodes(data=True):
        col = PALETTE[cid.get(n, 0) % len(PALETTE)] if cid else "#4e79a7"
        tip = f"{n}\n{'Phone number' if d['type'] == 'number' else 'Account'}\nconnections: {G.degree(n)}"
        if d["flags"]:
            tip += f"\nanomaly flags: {d['flags']}"
        net.add_node(n, label=n[-6:], title=tip, shape="dot" if d["type"] == "number" else "square",
                     size=8 + min(22, 2 * G.degree(n)), borderWidth=4 if d["flags"] else 1,
                     color={"background": col, "border": "#d32f2f" if d["flags"] else "#555555"})
    for u, v, e in G.edges(data=True):
        kind = e["kinds"][0]
        tip = "+".join(e["kinds"])
        if "events" in e:
            tip += f"\n{e['events']} calls/SMS"
        if "transfers" in e:
            tip += f"\n{e['transfers']} transfers, \u20a6{e['amount_ngn']:,.0f}"
        if "reason" in e:
            tip += f"\n{e['reason']}"
        net.add_edge(u, v, color=KIND_COLOR[kind], value=max(0.5, min(6, e["weight"])), title=html.unescape(tip),
                     dashes=kind in ("same_handset", "same_holder", "owns"))
    net.toggle_physics(True)
    return net.generate_html(notebook=False)
