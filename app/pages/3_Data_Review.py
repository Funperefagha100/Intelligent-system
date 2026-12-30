import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from app.core.audit import log_action  # noqa: E402
from app.ingestion.loader import read_original, verify_original  # noqa: E402

conn, user, case = ui.start("Data Review")
st.title("Data review")
st.caption("What happened to every uploaded row: cleaned and loaded, rejected (with the reason), or merged as a duplicate.")
files = conn.execute("SELECT * FROM source_files WHERE case_id=? ORDER BY file_id DESC", (case["case_id"],)).fetchall()
if not files:
    st.info("No files uploaded yet.")
    st.stop()
labels = {f"#{f['file_id']}  {f['original_name']} ({f['file_type']})": f["file_id"] for f in files}
fid = labels[st.selectbox("File", list(labels), key="review_file")]
f = conn.execute("SELECT * FROM source_files WHERE file_id=?", (fid,)).fetchone()
notes = json.loads(f["validation_notes"] or "{}")
s = notes.get("summary", {})
c = st.columns(5)
c[0].metric("Rows in file", f"{s.get('rows_in', f['row_count']):,}")
c[1].metric("Loaded", f"{s.get('rows_clean', 0):,}")
c[2].metric("Rejected", f"{s.get('rows_rejected', 0):,}")
c[3].metric("Duplicates removed", f"{s.get('duplicates_removed', 0):,}")
c[4].metric("Reformatted dates", f"{s.get('dates_reformatted', 0):,}")
for w in notes.get("warnings", []):
    st.caption("Note: " + w)

t1, t2, t3 = st.tabs(["Rejected rows", "Duplicates", "Original file"])
with t1:
    rej = conn.execute("SELECT source_row, reason, raw_json FROM rejected_rows WHERE file_id=? ORDER BY source_row", (fid,)).fetchall()
    ui.table([{"row in file": r["source_row"], "reason": r["reason"],
               "values as uploaded": ", ".join(f"{k}={v}" for k, v in json.loads(r["raw_json"]).items() if v != "")} for r in rej])
with t2:
    ui.table(conn.execute("SELECT source_row AS 'duplicate row', duplicate_of AS 'kept row' FROM duplicate_rows "
                          "WHERE file_id=? ORDER BY source_row", (fid,)).fetchall())
with t3:
    st.write(f"SHA-256: `{f['sha256']}`")
    if st.button("Check the stored original has not been altered", key="verify"):
        ok = verify_original(conn, fid)
        (st.success if ok else st.error)("Matches the hash recorded at upload." if ok else "MISMATCH: the stored file differs from what was uploaded.")
    if st.button("Prepare download of the original", key="prep_dl"):
        log_action(conn, user["user_id"], case["case_id"], "download_original", f["original_name"])
        conn.commit()
        st.download_button("Download original", read_original(conn, fid), file_name=f["original_name"], key="dl_original")
