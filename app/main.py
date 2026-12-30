"""Home: sign in, workflow overview, (admin) user management.   Run:  streamlit run app/main.py"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.core import auth, bootstrap, config, db  # noqa: E402

st.set_page_config(page_title="Investigative Analysis System", layout="wide")


def _secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, "")) or os.environ.get(name, "")
    except FileNotFoundError:  # no secrets file (local run)
        return os.environ.get(name, "")


@st.cache_resource(show_spinner="Setting up the demo (first start only)...")
def _first_start(password: str, key: str) -> str:
    if key:
        os.environ["INVESTIGATOR_KEY"] = key
    return bootstrap.seed_if_empty(password)


setup_problem = _first_start(_secret("DEMO_PASSWORD"), _secret("INVESTIGATOR_KEY"))
conn = db.init_db()
st.title("Investigative Analysis System")
st.caption("Prototype for call and transaction record analysis. Dummy data only.")

user = st.session_state.get("user")
if not user:
    if not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        st.error("No users exist yet. " + (setup_problem or "Run `bash scripts/setup_demo.sh` first."))
        st.stop()
    with st.form("login"):
        st.subheader("Sign in")
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        go = st.form_submit_button("Sign in")
    if go:
        u, status = auth.authenticate(conn, username, password)
        if u:
            st.session_state["user"] = u
            st.rerun()
        elif status == "locked":
            st.error(f"Too many failed attempts. Try again in {auth.LOCK_MINUTES} minutes.")
        else:
            st.error("Wrong username or password.")
    st.stop()

with st.sidebar:
    st.markdown(f"**{user['username']}**  \n{user['role']}")
    if st.button("Sign out", key="logout"):
        from app.core.audit import log_action
        log_action(conn, user["user_id"], None, "logout")
        conn.commit()
        st.session_state.clear()
        st.rerun()

st.success(f"Signed in as {user['username']} ({user['role']}).")
st.markdown("""
**Workflow**
1. **Cases**: create or open an investigation case.
2. **Upload**: add call (CDR) and financial files (CSV or Excel). Originals are kept encrypted and untouched.
3. **Data Review**: see what was cleaned, rejected or merged as a duplicate, and why.
4. **Entity Matching**: review proposed links (same handset, same account holder). You decide; nothing is automatic.
5. **Analysis**: contacts, timelines, shared contacts, account summaries, follow the money.
6. **Network Graph**: interactive link picture of numbers and accounts.
7. **Flags**: unusual patterns for review. Mark each relevant or not relevant.
""")
st.info(ui.PROPOSAL_NOTE)

cid = st.session_state.get("case_id")
if cid and auth.can_access_case(conn, user, cid):
    c = conn.execute("SELECT * FROM cases WHERE case_id=?", (cid,)).fetchone()
    st.write(f"Current case: **{c['case_ref']}** ({c['title']}, {c['status']})")
else:
    st.write("No case open yet. Go to **Cases**.")

if user["role"] == "admin":
    with st.expander("Admin: create a user"):
        with st.form("new_user"):
            nu = st.text_input("Username")
            npw = st.text_input("Password (min %d characters)" % auth.MIN_PASSWORD, type="password")
            nr = st.selectbox("Role", config.ROLES, index=2)
            if st.form_submit_button("Create user"):
                ok, msg = auth.create_user(conn, user, nu, npw, nr)
                (st.success if ok else st.error)(msg)
