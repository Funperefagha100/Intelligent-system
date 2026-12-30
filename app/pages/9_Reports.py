import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.core.audit import log_action  # noqa: E402
from app.reports.pdf_report import build_report, list_reports  # noqa: E402

conn, user, case = ui.start("Reports")
cid = case["case_id"]
st.title("Reports")
st.info("The report collects what you have examined into a PDF: sources, selected numbers/accounts, flags with their review "
        "status, matches you accepted, and the link graph. " + ui.PROPOSAL_NOTE)

mode_label = st.radio("Analysis", ["Combined (calls and money)", "Calls only", "Money only"], horizontal=True, key="rep_mode")
mode = {"Combined (calls and money)": "COMBINED", "Calls only": "CDR", "Money only": "FINANCIAL"}[mode_label]
nums, accs = [], []
if mode in ("COMBINED", "CDR"):
    nums = ui.pick_numbers(conn, cid, "rep_num")
if mode in ("COMBINED", "FINANCIAL"):
    accs = ui.pick_accounts(conn, cid, "rep_acc")
if not (nums or accs):
    st.caption("No selection: the report covers the whole case (flags and graph only).")
c = st.columns(2)
statuses = c[0].multiselect("Include flags that are", ["unreviewed", "relevant", "not_relevant"],
                            default=["unreviewed", "relevant"], key="rep_status")
graph = c[1].checkbox("Include link graph", True, key="rep_graph")

mask = st.checkbox("Mask numbers in link charts (alias key printed below each)", True, key="rep_mask")

if st.button("Generate report", key="gen_report"):
    with st.spinner("Building the PDF..."):
        path, rid = build_report(conn, cid, user, mode=mode, numbers=nums, accounts=accs, include_graph=graph, mask_charts=mask,
                                 flag_statuses=tuple(statuses))
    st.success(f"Report #{rid} created: {path.name}")

st.subheader("Reports for this case")
for r in list_reports(conn, cid):
    p = Path(r["file_path"])
    cols = st.columns([4, 2, 2])
    cols[0].write(f"**#{r['report_id']}** {r['analysis_mode'].title()}, {r['created_at'][:16]} UTC by {r['username']}")
    cols[1].caption((r["selection"] or "")[:40])
    if p.exists():
        if cols[2].download_button("Download", p.read_bytes(), file_name=p.name, mime="application/pdf", key=f"dl_rep_{r['report_id']}"):
            log_action(conn, user["user_id"], cid, "download_report", p.name)
            conn.commit()
    else:
        cols[2].caption("file missing")
