import json

import pandas as pd
import pytest
from cryptography.fernet import Fernet

from app.core.audit import get_log
from app.core.db import init_db
from app.core.security import decrypt_bytes, encrypt_bytes, hash_password, verify_password
from app.ingestion.loader import (create_case, ingest_upload, load_cell_sites, read_original, verify_original)

CDR = (b"a_number,b_number,start_time,duration_sec,record_type,imei,imsi,cell_site_id\n"
       b"+2348031234567,08061234567,2026-10-05 14:30:15,60,VOICE,123456789012345,621201234567890,LAG-01\n"
       b"08031234567,8061234567,2026-10-05 14:30:15,60,voice,123456789012345,621201234567890,lag-01\n"  # row 1 in other formats -> duplicate after cleaning
       b"08031234567,8061234567,2026-10-06 09:00:00,0,SMS,,,LAG-01\n"
       b"08031234567,,2026-10-06 10:00:00,5,VOICE,,,LAG-01\n"                  # blank B-number -> rejected
       b"08031234567,8061234567,2026-10-06 11:00:00,5,VOICE,,,ZZZ-99\n")       # unknown site -> NULL location


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("INVESTIGATOR_KEY", Fernet.generate_key().decode())
    conn = init_db(tmp_path / "t.db")
    uid = conn.execute("INSERT INTO users (username,password_hash,role) VALUES ('inv',?, 'investigator')",
                       (hash_password("x"),)).lastrowid
    conn.commit()
    load_cell_sites(conn, pd.DataFrame([{"site_id": "LAG-01", "latitude": "6.5", "longitude": "3.4", "area": "Lagos"}]))
    cid = create_case(conn, "T-1", "Test case", uid)
    return conn, uid, cid, tmp_path / "store"


def test_schema_has_all_tables(env):
    conn = env[0]
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"cases", "source_files", "cdr_records", "transactions", "rejected_rows", "duplicate_rows"} <= names


def test_case_creator_gets_access_and_audit_entry(env):
    conn, uid, cid, _ = env
    assert conn.execute("SELECT 1 FROM case_access WHERE case_id=? AND user_id=?", (cid, uid)).fetchone()
    assert get_log(conn, cid)[0]["action"] == "create_case"


def test_ingest_cdr_end_to_end(env):
    conn, uid, cid, store = env
    r = ingest_upload(conn, cid, uid, CDR, "calls.csv", "CDR", storage_dir=store)
    assert r.ok and r.report.rows_in == 5 and r.report.rows_rejected == 1 and r.report.duplicates_removed == 1
    rows = conn.execute("SELECT * FROM cdr_records WHERE file_id=? ORDER BY source_row", (r.file_id,)).fetchall()
    assert [x["source_row"] for x in rows] == [1, 3, 5]
    assert rows[0]["a_number"] == "2348031234567" and rows[0]["start_time"] == "2026-10-05 14:30:15"
    assert rows[2]["cell_site_id"] is None and any("cell sites" in w for w in r.warnings)
    rej = conn.execute("SELECT source_row, reason, raw_json FROM rejected_rows WHERE file_id=?", (r.file_id,)).fetchall()
    assert len(rej) == 1 and rej[0]["source_row"] == 4 and "b_number" in rej[0]["reason"]
    assert json.loads(rej[0]["raw_json"])["a_number"] == "08031234567"
    dup = conn.execute("SELECT source_row, duplicate_of FROM duplicate_rows WHERE file_id=?", (r.file_id,)).fetchone()
    assert (dup["source_row"], dup["duplicate_of"]) == (2, 1)
    assert get_log(conn, cid)[0]["action"] == "upload"


def test_original_is_encrypted_preserved_and_verifiable(env):
    conn, uid, cid, store = env
    r = ingest_upload(conn, cid, uid, CDR, "calls.csv", "CDR", storage_dir=store)
    path = next(store.rglob("*.enc"))
    assert b"2348031234567" not in path.read_bytes() and b"08031234567" not in path.read_bytes()
    assert read_original(conn, r.file_id) == CDR and verify_original(conn, r.file_id)
    path.write_bytes(encrypt_bytes(CDR + b"tampered"))          # someone swaps the stored file
    assert not verify_original(conn, r.file_id)


def test_same_file_cannot_be_uploaded_twice(env):
    conn, uid, cid, store = env
    ingest_upload(conn, cid, uid, CDR, "calls.csv", "CDR", storage_dir=store)
    again = ingest_upload(conn, cid, uid, CDR, "renamed.csv", "CDR", storage_dir=store)
    assert not again.ok and "already been uploaded" in again.errors[0]
    assert conn.execute("SELECT COUNT(*) FROM source_files").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM cdr_records").fetchone()[0] == 3


def test_rejected_file_stores_nothing_but_is_audited(env):
    conn, uid, cid, store = env
    r = ingest_upload(conn, cid, uid, b"a_number,b_number\n1,2\n", "bad.csv", "CDR", storage_dir=store)
    assert not r.ok and conn.execute("SELECT COUNT(*) FROM source_files").fetchone()[0] == 0
    assert not list(store.rglob("*.enc")) if store.exists() else True
    assert get_log(conn, cid)[0]["action"] == "upload_rejected"


def test_ingest_transactions(env):
    conn, uid, cid, store = env
    fin = (b'sender_account,beneficiary_account,amount_ngn,txn_time,channel\n'
           b'742761707,5876036690,"\xe2\x82\xa635,200.00",10-Nov-2026 10:53 PM,POS\n')
    r = ingest_upload(conn, cid, uid, fin, "t.csv", "FINANCIAL", storage_dir=store)
    row = conn.execute("SELECT * FROM transactions").fetchone()
    assert r.ok and row["sender_account"] == "0742761707" and row["amount_ngn"] == 35200.0
    assert row["txn_time"] == "2026-11-10 22:53:00"


def test_password_and_encryption_helpers(monkeypatch):
    monkeypatch.setenv("INVESTIGATOR_KEY", Fernet.generate_key().decode())
    h = hash_password("secret")
    assert verify_password("secret", h) and not verify_password("wrong", h) and h != "secret"
    assert decrypt_bytes(encrypt_bytes(b"abc")) == b"abc"
