import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.analysis.anomalies import Params, persist_flags, review_flag, run_all  # noqa: E402

conn, user, case = ui.start("Flags")
cid = case["case_id"]
st.title("Flags for review")
st.info("A flag marks a pattern worth a look. It is not a finding and says nothing about intent. "
        "Mark each one relevant or not relevant after you have examined it.")

with st.expander("Detection settings (illustrative defaults)"):
    d = Params()
    c = st.columns(3)
    burst_min = c[0].number_input("Burst: calls within window", 5, 200, d.burst_min_calls, key="p_burst_min")
    burst_h = c[0].number_input("Burst window (hours)", 1, 72, int(d.burst_window_h), key="p_burst_h")
    thr = c[1].number_input("Structuring threshold (NGN)", 100_000, 100_000_000, int(d.structuring_threshold), step=100_000, key="p_thr")
    s_min = c[1].number_input("Structuring: minimum transfers", 2, 20, d.structuring_min_txns, key="p_smin")
    pt_amt = c[2].number_input("Pass-through: minimum amount (NGN)", 10_000, 50_000_000, int(d.passthrough_min_amount), step=50_000, key="p_ptamt")
    pt_gap = c[2].number_input("Pass-through: max hours between hops", 1, 240, int(d.passthrough_max_gap_h), key="p_ptgap")
    st.caption("The structuring threshold is a setting, not a statement of any regulation. Use the limit that applies.")

if st.button("Run analysis", key="run_analysis"):
    with st.spinner("Analysing..."):
        p = Params(burst_min_calls=int(burst_min), burst_window_h=burst_h, structuring_threshold=float(thr),
                   structuring_min_txns=int(s_min), passthrough_min_amount=float(pt_amt), passthrough_max_gap_h=pt_gap)
        n = persist_flags(conn, cid, run_all(conn, cid, p), user["user_id"])
    st.success(f"{n} flags stored. Flags you already reviewed were kept.")

c1, c2 = st.columns(2)
types = [r[0] for r in conn.execute("SELECT DISTINCT flag_type FROM flags WHERE case_id=? ORDER BY 1", (cid,))]
ftype = c1.multiselect("Type (leave empty to show all)", types, key="f_types")
status = c2.selectbox("Status", ["unreviewed", "relevant", "not_relevant"], key="f_status")
rows = conn.execute("SELECT f.flag_id, f.flag_type, f.score, f.details, e.value FROM flags f LEFT JOIN entities e ON e.entity_id=f.entity_id "
                    "WHERE f.case_id=? AND f.review_status=? ORDER BY f.score DESC", (cid, status)).fetchall()
rows = [r for r in rows if not ftype or r["flag_type"] in ftype]
st.write(f"{len(rows)} flag(s)")
for r in rows[:60]:
    with st.expander(f"{r['flag_type']}  {r['score'] or 0:.2f}  {r['value'] or ''}"):
        st.write(r["details"])
        b = st.columns([1, 1, 1, 3])
        if status != "relevant" and b[0].button("Relevant", key=f"rel_{r['flag_id']}"):
            review_flag(conn, r["flag_id"], user["user_id"], "relevant")
            st.rerun()
        if status != "not_relevant" and b[1].button("Not relevant", key=f"nrel_{r['flag_id']}"):
            review_flag(conn, r["flag_id"], user["user_id"], "not_relevant")
            st.rerun()
        if status != "unreviewed" and b[2].button("Reopen", key=f"reo_{r['flag_id']}"):
            review_flag(conn, r["flag_id"], user["user_id"], "unreviewed")
            st.rerun()
if len(rows) > 60:
    st.caption("Showing the 60 highest-scoring flags. Use the filters to narrow down.")
