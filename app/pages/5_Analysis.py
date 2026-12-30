import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.analysis.cdr_analysis import contact_timeline, load_cdr, shared_contacts, top_contacts  # noqa: E402
from app.analysis.financial_analysis import (account_summary, connected_accounts, follow_the_money,  # noqa: E402
                                             load_transactions)

conn, user, case = ui.start("Analysis")
cid = case["case_id"]
st.title("Analysis")
st.caption(ui.PROPOSAL_NOTE)
n_cdr = conn.execute("SELECT COUNT(*) FROM cdr_records WHERE case_id=?", (cid,)).fetchone()[0]
n_txn = conn.execute("SELECT COUNT(*) FROM transactions WHERE case_id=?", (cid,)).fetchone()[0]
m = st.columns(3)
m[0].metric("Call/SMS records", f"{n_cdr:,}")
m[1].metric("Transactions", f"{n_txn:,}")
m[2].metric("Open flags", conn.execute("SELECT COUNT(*) FROM flags WHERE case_id=? AND review_status='unreviewed'", (cid,)).fetchone()[0])
if not (n_cdr or n_txn):
    st.info("Upload call or financial records first.")
    st.stop()

calls, money = st.tabs(["Calls", "Money"])
with calls:
    if not n_cdr:
        st.info("No call records in this case.")
    else:
        nums = ui.pick_numbers(conn, cid, "an_num")
        if nums:
            cdr = load_cdr(conn, cid, nums)
            for num in nums:
                st.subheader(num)
                ui.table(top_contacts(cdr, num, 10))
                tl = contact_timeline(cdr, num)
                if len(tl):
                    st.line_chart(tl)
            if len(nums) > 1:
                st.subheader("Contacts shared by the selected numbers")
                ui.table(shared_contacts(cdr, nums))
        else:
            st.caption("Choose or paste one or more numbers.")
with money:
    if not n_txn:
        st.info("No transactions in this case.")
    else:
        accs = ui.pick_accounts(conn, cid, "an_acc")
        if accs:
            txn = load_transactions(conn, cid)
            ui.table([account_summary(txn, a) for a in accs])
            a0 = st.selectbox("Follow the money from", accs, key="ftm_acc")
            c = st.columns(3)
            hops = c[0].slider("Maximum hops", 1, 8, 4, key="ftm_hops")
            gap = c[1].slider("Max hours between hops", 1, 240, 72, key="ftm_gap")
            depth = c[2].slider("Connected-accounts depth", 1, 3, 2, key="ca_depth")
            st.subheader("Where the money went")
            ui.table(follow_the_money(txn, a0, max_hops=hops, max_gap_hours=gap).drop(columns=["txn_id", "parent"]))
            st.subheader("Accounts connected within %d step(s)" % depth)
            ui.table(connected_accounts(txn, a0, depth))
        else:
            st.caption("Choose or paste one or more accounts.")
