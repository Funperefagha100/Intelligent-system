import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.core import auth  # noqa: E402
from app.core.audit import log_action  # noqa: E402
from app.ingestion.loader import create_case  # noqa: E402

conn, user, case = ui.start("Cases", need_case=False)
st.title("Cases")

cases = auth.visible_cases(conn, user)
if cases:
    ui.table([{"case_ref": c["case_ref"], "title": c["title"], "status": c["status"], "created": c["created_at"]}
              for c in cases])
    labels = {f"{c['case_ref']}: {c['title']}": c["case_id"] for c in cases}
    pick = st.selectbox("Open an existing case", list(labels), key="case_pick")
    if st.button("Open case", key="open_case"):
        st.session_state["case_id"] = labels[pick]
        log_action(conn, user["user_id"], labels[pick], "open_case")
        conn.commit()
        st.rerun()
else:
    st.info("You have no cases yet. Create one below.")

st.subheader("Create a case")
with st.form("new_case"):
    ref = st.text_input("Case reference (unique)", placeholder="NDLEA-2026-014")
    title = st.text_input("Title")
    if st.form_submit_button("Create case"):
        if not ref.strip() or not title.strip():
            st.error("Enter both a reference and a title.")
        else:
            try:
                st.session_state["case_id"] = create_case(conn, ref.strip(), title.strip(), user["user_id"])
                st.rerun()
            except sqlite3.IntegrityError:
                st.error("That case reference already exists.")

if auth.is_privileged(user) and cases:
    with st.expander("Manage access and status (supervisor / admin)"):
        labels = {f"{c['case_ref']}: {c['title']}": c["case_id"] for c in cases}
        target = labels[st.selectbox("Case", list(labels), key="manage_case")]
        users = [u for u in auth.list_users(conn) if u["is_active"]]
        names = {f"{u['username']} ({u['role']})": u["user_id"] for u in users}
        who = st.multiselect("Give access to", list(names), key="grant_users")
        if st.button("Grant access", key="grant") and who:
            for w in who:
                auth.grant_access(conn, user, target, names[w])
            st.success("Access granted.")
        current = conn.execute("SELECT status FROM cases WHERE case_id=?", (target,)).fetchone()["status"]
        new = st.selectbox("Status", ["open", "closed", "archived"], index=["open", "closed", "archived"].index(current))
        if st.button("Update status", key="set_status") and new != current:
            with conn:
                conn.execute("UPDATE cases SET status=? WHERE case_id=?", (new, target))
                log_action(conn, user["user_id"], target, "case_status", new)
            st.rerun()
