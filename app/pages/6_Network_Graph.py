import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402
import streamlit.components.v1 as components  # noqa: E402

from app import ui  # noqa: E402
from app.analysis.cdr_analysis import load_cdr  # noqa: E402
from app.analysis.graph_builder import (build_graph, centrality, communities, community_table,  # noqa: E402
                                        connection_paths, to_pyvis_html)
from app.analysis.financial_analysis import load_transactions  # noqa: E402
from app.analysis.link_chart import link_chart_png, top_callers, top_partners  # noqa: E402

conn, user, case = ui.start("Network Graph")
cid = case["case_id"]
st.title("Network graph")
LEGEND = ("Circle = phone number, square = account, colour = group of tightly connected nodes, red outline = has flags. "
           "Dashed lines are links or matches rather than observed calls/transfers. ")
st.caption(ui.PROPOSAL_NOTE)

st.subheader("Link chart: contacts and money")
numbers = ui.top_numbers(conn, cid)
# start on the number that receives the most records, usually the subscriber the CDR was requested for
busiest = conn.execute("SELECT b_number FROM cdr_records WHERE case_id=? GROUP BY b_number "
                       "ORDER BY COUNT(*) DESC LIMIT 1", (cid,)).fetchone()
start = numbers.index(busiest[0]) if busiest and busiest[0] in numbers else None
subscriber = st.selectbox("Subscriber number", numbers, index=start, key="lc_number")
account = st.selectbox("Account", ui.top_accounts(conn, cid), index=None, key="lc_account")
masked = st.checkbox("Mask numbers", True, key="lc_mask")
if subscriber or account:
    n = 8 if subscriber and account else 10
    callers = top_callers(load_cdr(conn, cid, [subscriber]), subscriber, n) if subscriber else None
    partners = top_partners(load_transactions(conn, cid), account, n) if account else None
    if not sum(len(t) for t in (callers, partners) if t is not None):
        st.caption("No calls, SMS or transfers for this selection.")
    else:
        png = link_chart_png(callers, subscriber or "", masked, partners, account or "")
        st.image(png)
        st.download_button("Download chart (PNG)", png, file_name=f"{case['case_ref']}_link_chart.png",
                           mime="image/png", key="lc_download")
        if masked:
            with st.expander("Alias key (not included in the downloaded chart)"):
                for table in (callers, partners):
                    if table is not None and len(table):
                        ui.table(table)

with st.sidebar:
    st.subheader("Graph options")
    min_events = st.slider("Minimum calls/SMS per link", 1, 20, 3, key="g_min_events")
    use_calls = st.checkbox("Show calls", True, key="g_calls")
    use_txn = st.checkbox("Show transfers", True, key="g_txn")
    use_links = st.checkbox("Show KYC / investigator links", True, key="g_links")
    mode = st.selectbox("Matches to include", ["Only ones I accepted", "Accepted + system-confirmed", "All suggestions", "None"], key="g_matches")
mode_key = {"Only ones I accepted": "accepted", "Accepted + system-confirmed": "confirmed+accepted",
            "All suggestions": "all", "None": "none"}[mode]

st.subheader("Interactive network graph")
st.caption(LEGEND)
scope = st.radio("Scope", ["Around numbers/accounts I select", "Whole case"], horizontal=True, key="g_scope")
nums, accs, depth = [], [], 1
if scope.startswith("Around"):
    nums = ui.pick_numbers(conn, cid, "g_num")
    accs = ui.pick_accounts(conn, cid, "g_acc")
    depth = st.slider("Steps away from the selection", 1, 3, 2, key="g_depth")

if st.button("Build graph", key="build_graph"):
    if scope.startswith("Around") and not (nums or accs):
        st.error("Select at least one number or account, or choose Whole case.")
    else:
        G = build_graph(conn, cid, numbers=nums or None, accounts=accs or None, depth=depth, min_events=min_events,
                        include_matches=mode_key, include_links=use_links, include_calls=use_calls, include_transfers=use_txn)
        comms = communities(G)
        st.session_state["graph"] = (G, comms)

if "graph" in st.session_state:
    G, comms = st.session_state["graph"]
    if G.graph.get("case_id") != cid:
        st.session_state.pop("graph")
        st.stop()
    c = st.columns(4)
    c[0].metric("Nodes", G.number_of_nodes())
    c[1].metric("Links", G.number_of_edges())
    c[2].metric("Groups", len(comms))
    c[3].metric("Flagged nodes", sum(d["flags"] > 0 for _, d in G.nodes(data=True)))
    if G.number_of_nodes() == 0:
        st.info("Nothing to draw with these options.")
        st.stop()
    if G.number_of_nodes() > 400:
        st.warning("Large graph: the picture may be slow. Select numbers/accounts or raise the minimum calls per link.")
    html = to_pyvis_html(G, comms)
    components.html(html, height=720, scrolling=True)
    st.download_button("Download interactive graph (HTML)", html, file_name=f"{case['case_ref']}_graph.html", mime="text/html", key="dl_graph")
    t1, t2, t3 = st.tabs(["Groups", "Most central", "How are two connected?"])
    with t1:
        ui.table(community_table(G, comms))
    with t2:
        st.caption("Betweenness: how often a node lies on the shortest routes between others. High values can mark go-betweens, "
                   "but also ordinary busy contacts.")
        ui.table(centrality(G, comms).head(20))
    with t3:
        nodes = sorted(G.nodes)
        a = st.selectbox("From", nodes, key="path_a")
        b = st.selectbox("To", nodes, index=min(1, len(nodes) - 1), key="path_b")
        for i, path in enumerate(connection_paths(G, a, b), 1):
            st.write(f"**Route {i}:** " + "  ".join(f"{s['node']}" if s["via"] is None else f"-[{s['via']}]-> {s['node']}" for s in path))
        if not connection_paths(G, a, b):
            st.caption("No route found with these options.")
