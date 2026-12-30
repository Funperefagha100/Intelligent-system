import pandas as pd
import pytest
from cryptography.fernet import Fernet

from app.core.db import init_db
from app.core.security import hash_password
from app.ingestion.loader import (create_case, ingest_upload, load_accounts, load_cell_sites,
                                  load_subscriber_registrations)
from app.matching.entities import build_entities, entity_counts
from app.matching.matcher import name_similarity, review_match, run_matching, tier_for

IMEI_A, IMEI_B = "111111111111111", "222222222222222"
OLD, NEW, C1, C2, C3 = "08031111111", "08032222222", "08061000001", "08061000002", "08061000003"


def _cdr(rows):
    head = "a_number,b_number,start_time,duration_sec,record_type,imei,imsi\n"
    return (head + "".join(f"{a},{b},{t},30,VOICE,{i},{'621200000000001'}\n" for a, b, t, i in rows)).encode()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("INVESTIGATOR_KEY", Fernet.generate_key().decode())
    conn = init_db(tmp_path / "t.db")
    uid = conn.execute("INSERT INTO users (username,password_hash,role) VALUES ('u',?, 'investigator')",
                       (hash_password("x"),)).lastrowid
    conn.commit()
    cid = create_case(conn, "T", "t", uid)
    return conn, uid, cid, tmp_path / "s"


def _upload_cdr(env, rows):
    conn, uid, cid, store = env
    assert ingest_upload(conn, cid, uid, _cdr(rows), "c.csv", "CDR", storage_dir=store).ok


def _tiers(conn, cid):
    return [r["tier"] for r in conn.execute("SELECT tier FROM match_candidates WHERE case_id=?", (cid,))]


def test_name_similarity():
    assert name_similarity("Musa Bello", "Bello Musa") == 1.0
    assert name_similarity("MUSA BELLO", "musa bello") == 1.0
    assert name_similarity("Musa Bello", "Musa Bell") > 0.9
    assert name_similarity("M. Bello", "Musa Bello") == 0.90          # initial: capped
    assert name_similarity("Musa Bello", "Chioma Eze") < 0.5


def test_tiers():
    assert tier_for(0.85) == "CONFIRMED" and tier_for(0.849) == "PROBABLE"
    assert tier_for(0.60) == "PROBABLE" and tier_for(0.40) == "NEEDS_REVIEW" and tier_for(0.39) is None


def test_sim_swap_with_shared_contacts_is_confirmed(env):
    conn, uid, cid, _ = env
    _upload_cdr(env, [(OLD, c, f"2026-10-0{d} 10:00:00", IMEI_A) for d, c in zip((1, 2, 3), (C1, C2, C3))]
                + [(NEW, c, f"2026-10-1{d} 10:00:00", IMEI_A) for d, c in zip((1, 2, 3), (C1, C2, C3))])
    run_matching(conn, cid, uid)
    row = conn.execute("SELECT tier, score, reason FROM match_candidates").fetchone()
    assert row["tier"] == "CONFIRMED" and row["score"] >= 0.85
    assert "same handset" in row["reason"] and "no overlap" in row["reason"] and "shared contact" in row["reason"]


def test_sim_swap_without_corroboration_is_only_probable(env):
    conn, uid, cid, _ = env
    _upload_cdr(env, [(OLD, C1, "2026-10-01 10:00:00", IMEI_A), (NEW, C2, "2026-10-11 10:00:00", IMEI_A)])
    run_matching(conn, cid, uid)
    assert _tiers(conn, cid) == ["PROBABLE"]


def test_simultaneous_use_of_one_handset_needs_review(env):
    conn, uid, cid, _ = env
    _upload_cdr(env, [(OLD, C1, "2026-10-01 10:00:00", IMEI_A), (NEW, C2, "2026-10-01 11:00:00", IMEI_A),
                      (OLD, C1, "2026-10-09 10:00:00", IMEI_A), (NEW, C2, "2026-10-09 11:00:00", IMEI_A)])
    run_matching(conn, cid, uid)
    assert _tiers(conn, cid) == ["NEEDS_REVIEW"]


def test_different_handsets_make_no_match(env):
    conn, uid, cid, _ = env
    _upload_cdr(env, [(OLD, C1, "2026-10-01 10:00:00", IMEI_A), (NEW, C1, "2026-10-11 10:00:00", IMEI_B)])
    run_matching(conn, cid, uid)
    assert _tiers(conn, cid) == []


def _tx(env, rows):
    conn, uid, cid, store = env
    body = "sender_account,beneficiary_account,amount_ngn,txn_time\n" + "".join(f"{s},{b},1000,2026-10-0{i + 1} 10:00:00\n" for i, (s, b) in enumerate(rows))
    assert ingest_upload(conn, cid, uid, body.encode(), "t.csv", "FINANCIAL", storage_dir=store).ok


def _accounts(conn, cid, rows):
    load_accounts(conn, cid, pd.DataFrame(rows, columns=["account_number", "bank", "holder_name"]))


def test_name_variant_with_shared_counterparty_is_probable_never_confirmed(env):
    conn, uid, cid, _ = env
    _accounts(conn, cid, [("0111111111", "GTBank", "Musa Bello"), ("0222222222", "Opay", "Bello Musa")])
    _tx(env, [("0111111111", "0333333333"), ("0222222222", "0333333333")])
    run_matching(conn, cid, uid)
    row = conn.execute("SELECT tier, score FROM match_candidates").fetchone()
    assert row["tier"] == "PROBABLE" and row["score"] <= 0.84


def test_same_name_alone_is_never_surfaced(env):
    conn, uid, cid, _ = env
    _accounts(conn, cid, [("0111111111", "GTBank", "Musa Bello"), ("0222222222", "Opay", "Musa Bello")])
    _tx(env, [("0111111111", "0333333333"), ("0222222222", "0444444444")])
    run_matching(conn, cid, uid)
    assert _tiers(conn, cid) == []


def test_number_reuse_is_flagged_and_not_matched(env):
    conn, uid, cid, _ = env
    rows = ([(OLD, c, f"2026-09-0{d} 10:00:00", IMEI_A) for d, c in zip((1, 2, 3), (C1, C2, C3))]
            + [(OLD, c, f"2026-10-2{d} 10:00:00", IMEI_B) for d, c in zip((1, 2, 3), ("08099000001", "08099000002", "08099000003"))])
    _upload_cdr(env, rows)
    load_subscriber_registrations(conn, cid, pd.DataFrame([
        {"msisdn": "2348031111111", "subscriber_name": "Ada Okoro", "valid_from": "2026-09-01", "valid_to": "2026-10-15"},
        {"msisdn": "2348031111111", "subscriber_name": "Yusuf Garba", "valid_from": "2026-10-15", "valid_to": ""}]))
    res = run_matching(conn, cid, uid)
    f = conn.execute("SELECT f.score, f.details, e.value FROM flags f JOIN entities e USING(entity_id)").fetchall()
    assert res["number_reuse_flags"] == 1 and f[0]["value"] == "2348031111111" and f[0]["score"] >= 0.9
    assert "Do not merge" in f[0]["details"] and "handset" in f[0]["details"]


def test_rerun_keeps_investigator_decisions_and_does_not_duplicate(env):
    conn, uid, cid, _ = env
    _upload_cdr(env, [(OLD, C1, "2026-10-01 10:00:00", IMEI_A), (NEW, C2, "2026-10-11 10:00:00", IMEI_A)])
    run_matching(conn, cid, uid)
    mid = conn.execute("SELECT match_id FROM match_candidates").fetchone()[0]
    review_match(conn, mid, uid, accept=False)
    res = run_matching(conn, cid, uid)
    rows = conn.execute("SELECT status FROM match_candidates").fetchall()
    assert [r["status"] for r in rows] == ["rejected"] and res["candidates"] == 0 and res["kept_reviewed_pairs"] == 1
    assert conn.execute("SELECT 1 FROM audit_log WHERE action='verify_match'").fetchone()


def test_entities_built_once(env):
    conn, uid, cid, _ = env
    _upload_cdr(env, [(OLD, C1, "2026-10-01 10:00:00", IMEI_A)])
    first = build_entities(conn, cid)
    assert first["MSISDN"] == 2 and first["IMEI"] == 1 and first["IMSI"] == 1
    assert build_entities(conn, cid) == first
