"""Shared Streamlit helpers: page setup, login check, case check, selection widgets."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from app.core import auth, db
from app.ingestion.standardize import standardize_account, standardize_phone

PROPOSAL_NOTE = ("Matches, graphs and flags are proposals for you to examine. "
                 "They do not establish identity, guilt or intent.")


def start(title: str, need_case: bool = True):
    """Page header + sign-in check (+ case check). Returns (conn, user, case_row_or_None)."""
    st.set_page_config(page_title=f"{title} | Investigative Analysis", layout="wide")
    conn = db.init_db()
    user = st.session_state.get("user")
    if not user:
        st.warning("Please sign in on the Home page first.")
        st.stop()
    case = None
    with st.sidebar:
        st.markdown(f"**{user['username']}**  \n{user['role']}")
        if st.button("Sign out", key="logout"):
            from app.core.audit import log_action
            log_action(conn, user["user_id"], None, "logout")
            conn.commit()
            st.session_state.clear()
            st.rerun()
        st.divider()
    cid = st.session_state.get("case_id")
    if cid and auth.can_access_case(conn, user, cid):
        case = conn.execute("SELECT * FROM cases WHERE case_id=?", (cid,)).fetchone()
        st.sidebar.markdown(f"**Case:** {case['case_ref']}  \n{case['title']}")
    elif cid:
        st.session_state.pop("case_id", None)
    if need_case and case is None:
        st.info("Open a case on the **Cases** page first.")
        st.stop()
    return conn, user, case


def top_numbers(conn, case_id: int, n: int = 500) -> list:
    return [r[0] for r in conn.execute("SELECT a_number FROM cdr_records WHERE case_id=? GROUP BY a_number "
                                       "ORDER BY COUNT(*) DESC LIMIT ?", (case_id, n))]


def top_accounts(conn, case_id: int, n: int = 500) -> list:
    return [r[0] for r in conn.execute(
        "SELECT acc FROM (SELECT sender_account acc FROM transactions WHERE case_id=? UNION ALL "
        "SELECT beneficiary_account FROM transactions WHERE case_id=?) GROUP BY acc ORDER BY COUNT(*) DESC LIMIT ?",
        (case_id, case_id, n))]


def pick_numbers(conn, case_id: int, key: str, label: str = "Phone numbers") -> list:
    chosen = st.multiselect(f"{label} (most active shown first)", top_numbers(conn, case_id), key=f"{key}_ms")
    pasted = st.text_area(f"...or paste {label.lower()} (any format, one per line)", key=f"{key}_paste", height=70)
    extra = [standardize_phone(x) for x in pasted.replace(",", "\n").splitlines() if x.strip()]
    bad = sum(x is None for x in extra)
    if bad:
        st.caption(f"{bad} pasted value(s) were not recognised as Nigerian mobile numbers and were ignored.")
    return sorted(set(chosen) | {x for x in extra if x})


def pick_accounts(conn, case_id: int, key: str, label: str = "Accounts") -> list:
    chosen = st.multiselect(f"{label} (most active shown first)", top_accounts(conn, case_id), key=f"{key}_ms")
    pasted = st.text_area(f"...or paste {label.lower()} (one per line)", key=f"{key}_paste", height=70)
    extra = [standardize_account(x) for x in pasted.replace(",", "\n").splitlines() if x.strip()]
    bad = sum(x is None for x in extra)
    if bad:
        st.caption(f"{bad} pasted value(s) were not recognised as account numbers and were ignored.")
    return sorted(set(chosen) | {x for x in extra if x})


def table(rows, **kw):
    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame([dict(r) for r in rows])
    if df.empty:
        st.caption("Nothing to show.")
    else:
        st.dataframe(df, hide_index=True, **kw)
    return df
