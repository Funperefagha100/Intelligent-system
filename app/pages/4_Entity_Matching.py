import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.matching.entities import entity_counts  # noqa: E402
from app.matching.matcher import reset_match, review_match, run_matching  # noqa: E402

conn, user, case = ui.start("Entity Matching")
cid = case["case_id"]
st.title("Entity matching")
st.info("The system only proposes links. A phone number is not a person, and similar names or repeated contacts do not "
        "prove two records are the same. Accept a link only when you are satisfied; your decisions are kept and logged.")

if st.button("Build entities and run matching", key="run_matching"):
    with st.spinner("Matching..."):
        res = run_matching(conn, cid, user["user_id"])
    st.success(f"{res['candidates']} proposals ({res['by_tier']}); {res['number_reuse_flags']} number-reuse warnings; "
               f"{res['kept_reviewed_pairs']} earlier decisions kept.")
counts = entity_counts(conn, cid)
if counts:
    st.caption("Entities in this case: " + ", ".join(f"{k} {v:,}" for k, v in counts.items()))

reuse = conn.execute("SELECT f.score, f.details, e.value FROM flags f JOIN entities e ON e.entity_id=f.entity_id "
                     "WHERE f.case_id=? AND f.flag_type='NUMBER_REUSED' ORDER BY f.score DESC", (cid,)).fetchall()
if reuse:
    with st.expander(f"Numbers that appear to have changed hands ({len(reuse)})"):
        st.caption("Do not merge activity on these numbers across the change date.")
        for r in reuse:
            st.write(f"**{r['value']}** (score {r['score']:.2f}): {r['details']}")

c1, c2 = st.columns(2)
status = c1.selectbox("Show", ["pending", "accepted", "rejected"], key="m_status")
tiers = c2.multiselect("Tier", ["CONFIRMED", "PROBABLE", "NEEDS_REVIEW"], default=["CONFIRMED", "PROBABLE", "NEEDS_REVIEW"], key="m_tiers")
rows = conn.execute(
    "SELECT m.match_id, m.tier, m.score, m.reason, ea.entity_type t, ea.value a, eb.value b FROM match_candidates m "
    "JOIN entities ea ON ea.entity_id=m.entity_a JOIN entities eb ON eb.entity_id=m.entity_b "
    "WHERE m.case_id=? AND m.status=? ORDER BY m.score DESC", (cid, status)).fetchall()
rows = [r for r in rows if r["tier"] in tiers]
st.write(f"{len(rows)} proposal(s)")
PAGE = 20
pages = max(1, -(-len(rows) // PAGE))
page = st.number_input("Page", 1, pages, 1, key="m_page") if pages > 1 else 1
for r in rows[(page - 1) * PAGE: page * PAGE]:
    kind = "same handset / number change" if r["t"] == "MSISDN" else "same account holder"
    with st.expander(f"{r['tier']} {r['score']:.2f}: {r['a']}  <->  {r['b']}  ({kind})"):
        st.write(r["reason"])
        b1, b2, _ = st.columns([1, 1, 4])
        if status == "pending":
            if b1.button("Accept", key=f"acc_{r['match_id']}"):
                review_match(conn, r["match_id"], user["user_id"], True)
                st.rerun()
            if b2.button("Reject", key=f"rej_{r['match_id']}"):
                review_match(conn, r["match_id"], user["user_id"], False)
                st.rerun()
        elif b1.button("Return to review", key=f"undo_{r['match_id']}"):
            reset_match(conn, r["match_id"], user["user_id"])
            st.rerun()
