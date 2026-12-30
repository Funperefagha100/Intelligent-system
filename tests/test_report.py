import json
from pathlib import Path

import pdfplumber
import pytest

from app.analysis.anomalies import persist_flags, review_flag, run_all
from app.core.db import connect
from app.matching.matcher import review_match, run_matching
from app.reports.pdf_report import build_report, list_reports
from app.ui import top_accounts, top_numbers


def _ctx():
    conn = connect()
    user = dict(conn.execute("SELECT user_id, username, role FROM users WHERE role='investigator'").fetchone())
    cid = conn.execute("SELECT case_id FROM cases WHERE case_ref='DEMO-001'").fetchone()[0]
    return conn, user, cid


def _text(path):
    with pdfplumber.open(path) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages), len(pdf.pages)


def test_combined_report_contains_the_expected_sections(env):
    conn, user, cid = _ctx()
    run_matching(conn, cid, user["user_id"])
    persist_flags(conn, cid, run_all(conn, cid), user["user_id"])
    num, acc = top_numbers(conn, cid, 1)[0], top_accounts(conn, cid, 1)[0]
    path, rid = build_report(conn, cid, user, mode="COMBINED", numbers=[num], accounts=[acc])
    text, pages = _text(path)
    assert path.read_bytes().startswith(b"%PDF") and pages >= 2
    flat = " ".join(text.split())                                  # line wrapping must not matter
    for needle in ("Investigative Analysis Report", "DEMO-001", "Data sources", num, acc, "Flags for review",
                   "Locations of the selected numbers", "Most frequent area", "Matches accepted by an investigator", "Link graph", "Methods", "Limitations", "Reviewed by",
                   "do not establish identity, guilt or intent"):
        assert needle in flat, needle
    assert "\u20a6" not in text                                    # naira sign replaced by NGN
    row = connect().execute("SELECT * FROM reports WHERE report_id=?", (rid,)).fetchone()
    assert row["generated_by"] == user["user_id"] and Path(row["file_path"]) == path
    assert connect().execute("SELECT target FROM audit_log WHERE action='export_report'").fetchone()[0].startswith(path.name)
    assert len(list_reports(conn, cid)) == 1


def test_two_reports_in_the_same_second_do_not_overwrite_each_other(env):
    conn, user, cid = _ctx()
    p1, r1 = build_report(conn, cid, user, mode="CDR", include_graph=False)
    p2, r2 = build_report(conn, cid, user, mode="CDR", include_graph=False)
    assert p1 != p2 and p1.exists() and p2.exists() and r1 != r2


def test_modes_restrict_the_content(env):
    conn, user, cid = _ctx()
    num, acc = top_numbers(conn, cid, 1)[0], top_accounts(conn, cid, 1)[0]
    calls_only, _ = build_report(conn, cid, user, mode="CDR", numbers=[num], accounts=[acc], include_graph=False)
    money_only, _ = build_report(conn, cid, user, mode="FINANCIAL", numbers=[num], accounts=[acc], include_graph=False)
    t1, t2 = _text(calls_only)[0], _text(money_only)[0]
    assert num in t1 and acc not in t1 and acc in t2 and num not in t2
    assert "Link graph" not in t1
    with pytest.raises(ValueError):
        build_report(conn, cid, user, mode="EVERYTHING")


def test_accepted_matches_shown_pending_only_counted(env):
    conn, user, cid = _ctx()
    run_matching(conn, cid, user["user_id"])
    rows = conn.execute("SELECT m.match_id, ea.value a FROM match_candidates m JOIN entities ea ON ea.entity_id=m.entity_a "
                        "WHERE m.tier='CONFIRMED' AND ea.entity_type='MSISDN' ORDER BY m.match_id").fetchall()
    accepted, pending = rows[0], rows[1]
    review_match(conn, accepted["match_id"], user["user_id"], True)
    path, _ = build_report(conn, cid, user, mode="CDR", include_graph=False)
    text = _text(path)[0].replace("\n", " ")
    assert accepted["a"] in text and "awaiting review" in text and "not treated as links" in text
    assert pending["a"] not in text.split("Matches accepted by an investigator")[1].split("Methods")[0]


def test_flag_status_filter_and_review_status_shown(env):
    conn, user, cid = _ctx()
    persist_flags(conn, cid, run_all(conn, cid), user["user_id"])
    fid, details = conn.execute("SELECT flag_id, details FROM flags WHERE flag_type='CALL_BURST' LIMIT 1").fetchone()
    review_flag(conn, fid, user["user_id"], "not_relevant")
    marker = details.split(" between ")[0]                         # e.g. "37 calls/SMS"
    default, _ = build_report(conn, cid, user, mode="CDR", include_graph=False)
    with_nr, _ = build_report(conn, cid, user, mode="CDR", include_graph=False,
                              flag_statuses=("relevant", "unreviewed", "not_relevant"))
    assert details[:60].replace("\n", " ") not in _text(default)[0].replace("\n", " ")
    assert "not relevant" in _text(with_nr)[0]


def test_empty_case_still_produces_a_valid_report(env):
    conn, user, _ = _ctx()
    from app.ingestion.loader import create_case
    cid = create_case(conn, "EMPTY-1", "Nothing uploaded", user["user_id"])
    path, _ = build_report(conn, cid, user)
    text, _ = _text(path)
    assert "No files have been uploaded" in text and "No matches have been accepted" in text
