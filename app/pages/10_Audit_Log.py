import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.core import auth  # noqa: E402
from app.core.audit import get_log  # noqa: E402

conn, user, case = ui.start("Audit Log", need_case=False)
st.title("Audit log")
if not auth.is_privileged(user):
    st.error("Only a supervisor or administrator can view the audit log.")
    st.stop()
scope = st.radio("Show", ["Current case", "Everything"], horizontal=True, key="audit_scope")
rows = get_log(conn, case["case_id"] if (scope == "Current case" and case) else None, limit=1000)
df = ui.table([{"time (UTC)": r["logged_at"], "user": r["username"], "case id": r["case_id"], "action": r["action"], "detail": r["target"]} for r in rows])
actions = sorted(df["action"].unique()) if len(df) else []
if actions:
    pick = st.multiselect("Filter by action", actions, key="audit_actions")
    if pick:
        ui.table(df[df["action"].isin(pick)])
    st.download_button("Download as CSV", df.to_csv(index=False), file_name="audit_log.csv", mime="text/csv", key="dl_audit")
