import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.core import auth  # noqa: E402
from app.ingestion.loader import (ingest_upload, load_accounts, load_cell_sites, load_kyc_links,  # noqa: E402
                                  load_subscriber_registrations)

conn, user, case = ui.start("Upload")
st.title("Upload files")
st.caption(f"Case {case['case_ref']}. Originals are stored encrypted and never changed; every cleaned row keeps "
           "its file and row number.")
if case["status"] != "open":
    st.warning("This case is not open. Reopen it on the Cases page to add files.")
    st.stop()

ftype_label = st.radio("What kind of file is this?", ["Call records (CDR)", "Financial transactions"], horizontal=True)
ftype = "CDR" if ftype_label.startswith("Call") else "FINANCIAL"
req = {"CDR": "a_number, b_number, start_time (optional: duration_sec, record_type, imei, imsi, cell_site_id)",
       "FINANCIAL": "sender_account, beneficiary_account, amount_ngn, txn_time (optional: channel, narration)"}[ftype]
st.caption(f"Required columns: {req}. Common alternative headers are recognised. PDF works for bordered tables only (not scans).")
files = st.file_uploader("Choose one or more files", type=["csv", "xlsx", "pdf"], accept_multiple_files=True, key="files")

if st.button("Validate and load", key="load_files", disabled=not files):
    for f in files:
        res = ingest_upload(conn, case["case_id"], user["user_id"], f.getvalue(), f.name, ftype)
        if res.ok:
            r = res.report
            st.success(f"{f.name}: {r.rows_clean:,} rows loaded, {r.rows_rejected:,} rejected, "
                       f"{r.duplicates_removed:,} duplicates removed (of {r.rows_in:,}).")
            for w in res.warnings:
                st.caption("Note: " + w)
        else:
            st.error(f"{f.name}: not loaded. " + " ".join(res.errors))

st.subheader("Files in this case")
rows = conn.execute("SELECT file_id, original_name, file_type, row_count, uploaded_at, sha256 FROM source_files "
                    "WHERE case_id=? ORDER BY file_id DESC", (case["case_id"],)).fetchall()
ui.table([{**dict(r), "sha256": r["sha256"][:12] + "..."} for r in rows])

with st.expander("Reference data (optional)"):
    st.caption("Cell sites apply to the whole system and can only be loaded by a supervisor or administrator.")
    kind = st.selectbox("Reference file", ["Accounts (account_number, bank, holder_name)",
                                           "Subscriber registrations (msisdn, subscriber_name, valid_from, valid_to)",
                                           "KYC links (account_number, msisdn)",
                                           "Cell sites (site_id, latitude, longitude, area)"], key="ref_kind")
    ref = st.file_uploader("CSV file", type=["csv"], key="ref_file")
    if st.button("Load reference file", key="load_ref", disabled=ref is None):
        df = pd.read_csv(ref, dtype=str, keep_default_na=False)
        df.columns = [c.strip().lower() for c in df.columns]
        need = {"Accounts": ["account_number", "bank", "holder_name"],
                "Subscriber": ["msisdn", "subscriber_name", "valid_from", "valid_to"],
                "KYC": ["account_number", "msisdn"], "Cell": ["site_id", "latitude", "longitude", "area"]}[kind.split()[0]]
        missing = [c for c in need if c not in df.columns]
        if missing:
            st.error("Missing column(s): " + ", ".join(missing))
        elif kind.startswith("Cell") and not auth.is_privileged(user):
            st.error("Only a supervisor or administrator can load cell sites.")
        else:
            cid = case["case_id"]
            if kind.startswith("Accounts"):
                n = load_accounts(conn, cid, df)
            elif kind.startswith("Subscriber"):
                n = load_subscriber_registrations(conn, cid, df)
            elif kind.startswith("KYC"):
                n = load_kyc_links(conn, cid, df, user["user_id"])
            else:
                n = load_cell_sites(conn, df)
            st.success(f"Loaded: {n}")
