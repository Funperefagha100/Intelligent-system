import networkx as nx
import pandas as pd
import pytest
from cryptography.fernet import Fernet

from app.analysis.graph_builder import (build_graph, centrality, communities, community_table, connection_paths,
                                        to_pyvis_html)
from app.core.db import init_db
from app.core.security import hash_password
from app.ingestion.loader import add_investigator_link, create_case, ingest_upload, load_kyc_links
from app.matching.entities import build_entities, entity_ids

A, B, C, D = "2348031111111", "2348032222222", "2348033333333", "2348034444444"
X, Y, Z = "0111111111", "0222222222", "0333333333"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("INVESTIGATOR_KEY", Fernet.generate_key().decode())
    conn = init_db(tmp_path / "t.db")
    uid = conn.execute("INSERT INTO users (username,password_hash,role) VALUES ('u',?, 'investigator')",
                       (hash_password("x"),)).lastrowid
    conn.commit()
    cid = create_case(conn, "T", "t", uid)
    store = tmp_path / "s"
    cdr = "a_number,b_number,start_time\n" + "".join(
        f"{a},{b},2026-10-0{i + 1} 10:00:00\n" for a, b, n in [(A, B, 4), (B, A, 0), (A, C, 3), (C, D, 2)]
        for i in range(n))
    assert ingest_upload(conn, cid, uid, cdr.encode(), "c.csv", "CDR", storage_dir=store).ok
    fin = "sender_account,beneficiary_account,amount_ngn,txn_time\n" + (
        f"{X},{Y},1000,2026-10-01 10:00:00\n{Y},{X},500,2026-10-02 10:00:00\n{Y},{Z},900,2026-10-03 10:00:00\n")
    assert ingest_upload(conn, cid, uid, fin.encode(), "f.csv", "FINANCIAL", storage_dir=store).ok
    build_entities(conn, cid)
    return conn, uid, cid


def test_call_edges_aggregate_and_respect_min_events(env):
    conn, _, cid = env
    G = build_graph(conn, cid, include_transfers=False)
    assert G.has_edge(A, B) and G[A][B]["events"] == 4 and G[A][B]["kinds"] == ["call"]
    assert G.has_edge(A, C) and G[A][C]["events"] == 3
    assert not G.has_edge(C, D)                                   # only 2 calls < min_events=3
    assert build_graph(conn, cid, include_transfers=False, min_events=2).has_edge(C, D)


def test_transfers_merge_both_directions(env):
    conn, _, cid = env
    G = build_graph(conn, cid, include_calls=False)
    assert G[X][Y]["transfers"] == 2 and G[X][Y]["amount_ngn"] == 1500 and G.nodes[X]["type"] == "account"


def test_kyc_link_connects_phone_and_money_worlds(env):
    conn, uid, cid = env
    assert nx.number_connected_components(build_graph(conn, cid)) == 2
    res = load_kyc_links(conn, cid, pd.DataFrame([{"account_number": X, "msisdn": A}, {"account_number": "0999999999", "msisdn": A}]), uid)
    assert res == {"loaded": 1, "skipped": 1}
    G = build_graph(conn, cid)
    assert G[A][X]["kinds"] == ["owns"] and G[A][X]["link_type"] == "KYC"
    assert nx.has_path(G, B, Z)                                    # phone world -> money world
    assert not build_graph(conn, cid, include_links=False).has_edge(A, X)


def test_transfer_weight_modes(env):
    conn, _, cid = env
    by_count = build_graph(conn, cid, include_calls=False)
    by_amount = build_graph(conn, cid, include_calls=False, transfer_weight="amount")
    assert by_count[X][Y]["weight"] != by_amount[X][Y]["weight"] or by_count[Y][Z]["weight"] != by_amount[Y][Z]["weight"]
    with pytest.raises(ValueError):
        build_graph(conn, cid, transfer_weight="vibes")


def test_investigator_link(env):
    conn, uid, cid = env
    assert add_investigator_link(conn, cid, uid, A, X, "bank reply 12 Oct")
    assert build_graph(conn, cid)[A][X]["link_type"] == "INVESTIGATOR"
    assert not add_investigator_link(conn, cid, uid, A, "not-an-entity")


def _match(conn, cid, a, b, tier, status):
    ids = {**entity_ids(conn, cid, "MSISDN"), **entity_ids(conn, cid, "ACCOUNT")}
    conn.execute("INSERT INTO match_candidates (case_id, entity_a, entity_b, tier, score, reason, status) VALUES (?,?,?,?,?,?,?)",
                 (cid, ids[a], ids[b], tier, 0.9, "same handset", status))
    conn.commit()


def test_suggested_matches_are_not_facts_unless_requested(env):
    conn, _, cid = env
    _match(conn, cid, B, D, "CONFIRMED", "pending")      # system suggestion
    _match(conn, cid, X, Z, "PROBABLE", "accepted")      # investigator accepted
    _match(conn, cid, A, D, "CONFIRMED", "rejected")     # investigator rejected
    g = build_graph(conn, cid)
    assert not g.has_edge(B, D) and g.has_edge(X, Z) and g[X][Z]["kinds"][0] == "same_holder"
    assert build_graph(conn, cid, include_matches="confirmed+accepted").has_edge(B, D)
    assert build_graph(conn, cid, include_matches="all").has_edge(B, D)
    assert not build_graph(conn, cid, include_matches="all").has_edge(A, D)       # rejected never shown
    assert not build_graph(conn, cid, include_matches="none").has_edge(X, Z)
    with pytest.raises(ValueError):
        build_graph(conn, cid, include_matches="whatever")


def test_ego_graph_and_depth(env):
    conn, _, cid = env
    one = build_graph(conn, cid, numbers=[B], depth=1, min_events=2)
    two = build_graph(conn, cid, numbers=[B], depth=2, min_events=2)
    assert set(one.nodes) == {A, B} and set(two.nodes) == {A, B, C}


def test_flags_are_counted_on_nodes(env):
    conn, _, cid = env
    eid = entity_ids(conn, cid, "ACCOUNT")[Y]
    conn.execute("INSERT INTO flags (case_id, flag_type, entity_id, score, details) VALUES (?,?,?,?,?)", (cid, "X", eid, .9, "d"))
    conn.commit()
    assert build_graph(conn, cid).nodes[Y]["flags"] == 1


def _two_groups():
    G = nx.Graph()
    for grp in ("a", "b"):
        for i in range(4):
            for j in range(i + 1, 4):
                G.add_edge(f"{grp}{i}", f"{grp}{j}", weight=5.0, kinds=["call"])
    G.add_edge("a0", "bridge", weight=1.0, kinds=["call"])
    G.add_edge("bridge", "b0", weight=1.0, kinds=["call"])
    for n in G.nodes:
        G.nodes[n].update(type="number", label=n, flags=0)
    return G


def test_communities_and_centrality_find_groups_and_bridge():
    G = _two_groups()
    comms = communities(G)
    sets = [frozenset(c) for c in comms]
    assert frozenset({"a0", "a1", "a2", "a3"}) in sets or frozenset({"a0", "a1", "a2", "a3", "bridge"}) in sets
    cent = centrality(G, comms)
    assert cent.loc[0, "node"] in ("bridge", "a0", "b0")
    assert cent.set_index("node").loc["bridge", "betweenness"] > cent.set_index("node").loc["a1", "betweenness"]
    assert len(community_table(G, comms)) == len(comms)


def test_connection_paths():
    G = _two_groups()
    paths = connection_paths(G, "a1", "b1")
    assert paths and paths[0][0] == {"node": "a1", "via": None} and paths[0][-1]["node"] == "b1"
    assert {s["node"] for s in paths[0]} >= {"bridge"}
    assert connection_paths(G, "a1", "nope") == []
    G.add_node("lonely", type="number", label="lonely", flags=0)
    assert connection_paths(G, "a1", "lonely") == []


def test_pyvis_html(env):
    conn, _, cid = env
    G = build_graph(conn, cid)
    out = to_pyvis_html(G, communities(G))
    assert "<html" in out.lower() and A[-6:] in out and "vis" in out.lower()
