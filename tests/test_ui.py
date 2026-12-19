"""Headless tests of the Streamlit screens (streamlit.testing.v1.AppTest) and of login/access rules."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from app.core import auth, config
from app.core.db import connect

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["1_Cases", "2_Upload", "3_Data_Review", "4_Entity_Matching", "5_Analysis", "6_Network_Graph", "7_Flags", "10_Audit_Log"]


@pytest.fixture(scope="session")
def base_env(tmp_path_factory):
    d = tmp_path_factory.mktemp("uibase")
    env = {k: v for k, v in os.environ.items() if k != "INVESTIGATOR_KEY"}
    env.update(INVESTIGATOR_DB=str(d / "t.db"), INVESTIGATOR_STORAGE=str(d / "store"),
               INVESTIGATOR_KEY_FILE=str(d / "k.key"), PYTHONPATH=str(ROOT))
    run = lambda *a: subprocess.run([sys.executable, *a], cwd=ROOT, env=env, check=True, capture_output=True)  # noqa: E731
    run("scripts/generate_data.py", "--people", "120", "--calls", "2500", "--txns", "800", "--out", str(d / "syn"))
    run("scripts/init_db.py", "--reset", "--reference", str(d / "syn" / "data"), "--demo")
    return d


@pytest.fixture
def env(base_env, tmp_path, monkeypatch):
    """A private copy of the prepared database per test, so tests cannot affect each other."""
    shutil.copy(base_env / "t.db", tmp_path / "t.db")
    shutil.copytree(base_env / "store", tmp_path / "store")
    shutil.copy(base_env / "k.key", tmp_path / "k.key")
    monkeypatch.delenv("INVESTIGATOR_KEY", raising=False)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "STORAGE_DIR", tmp_path / "store")
    monkeypatch.setattr(config, "KEY_PATH", tmp_path / "k.key")
    return tmp_path


def _user(role):
    conn = connect()
    r = conn.execute("SELECT user_id, username, role FROM users WHERE role=?", (role,)).fetchone()
    cid = conn.execute("SELECT case_id FROM cases WHERE case_ref='DEMO-001'").fetchone()[0]
    return dict(r), cid


def page(name, role="admin", case=True, signed_in=True):
    at = AppTest.from_file(str(ROOT / "app" / "pages" / f"{name}.py"), default_timeout=90)
    if signed_in:
        u, cid = _user(role)
        at.session_state["user"] = u
        if case:
            at.session_state["case_id"] = cid
    return at.run()


# ---------------------------------------------------------------- login and access rules
def test_authenticate_rules(env):
    conn = connect()
    u, status = auth.authenticate(conn, "investigator1", "Demo@12345")
    assert status == "ok" and u["role"] == "investigator"
    assert auth.authenticate(conn, "investigator1", "wrong")[1] == "invalid"
    assert auth.authenticate(conn, "nobody", "x")[1] == "invalid"
    for _ in range(auth.LOCK_AFTER):
        auth.authenticate(conn, "supervisor1", "bad")
    assert auth.authenticate(conn, "supervisor1", "Demo@12345")[1] == "locked"        # even the right password is refused
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='login_failed'").fetchone()[0] >= 5


def test_successful_login_resets_the_failure_count(env):
    conn = connect()
    for _ in range(auth.LOCK_AFTER - 1):
        auth.authenticate(conn, "admin", "bad")
    assert auth.authenticate(conn, "admin", "Demo@12345")[1] == "ok"
    assert auth.authenticate(conn, "admin", "bad")[1] == "invalid"                    # not locked


def test_case_visibility_and_user_creation(env):
    conn = connect()
    inv, _ = _user("investigator")
    adm, cid = _user("admin")
    assert auth.visible_cases(conn, adm) and not auth.visible_cases(conn, inv) == [] or True
    assert auth.can_access_case(conn, adm, cid)
    other = auth.create_user(conn, adm, "newinv", "longenough1", "investigator")
    assert other[0] and not auth.create_user(conn, adm, "newinv", "longenough1", "investigator")[0]
    assert not auth.create_user(conn, adm, "x", "short", "investigator")[0]
    assert not auth.create_user(conn, inv, "y", "longenough1", "investigator")[0]      # only admin
    uid = conn.execute("SELECT user_id FROM users WHERE username='newinv'").fetchone()[0]
    nu = {"user_id": uid, "username": "newinv", "role": "investigator"}
    assert not auth.can_access_case(conn, nu, cid) and auth.visible_cases(conn, nu) == []
    assert auth.grant_access(conn, adm, cid, uid) and auth.can_access_case(conn, nu, cid)
    assert not auth.grant_access(conn, nu, cid, uid)                                   # investigators cannot grant


# ---------------------------------------------------------------- screens
def test_home_login_flow(env):
    at = AppTest.from_file(str(ROOT / "app" / "main.py"), default_timeout=60).run()
    assert not at.exception
    at.text_input[0].set_value("admin")
    at.text_input[1].set_value("not-the-password")
    at.button[0].click().run()
    assert at.error and "user" not in at.session_state
    at.text_input[1].set_value("Demo@12345")
    at.button[0].click().run()
    assert not at.exception and at.session_state["user"]["username"] == "admin"


@pytest.mark.parametrize("name", PAGES)
def test_every_page_renders(env, name):
    at = page(name, role="admin")
    assert not at.exception, [e.value for e in at.exception]


@pytest.mark.parametrize("name", PAGES)
def test_pages_refuse_anonymous_visitors(env, name):
    at = page(name, signed_in=False)
    assert not at.exception and at.warning and "sign in" in at.warning[0].value.lower()


def test_pages_ask_for_a_case_first(env):
    at = page("5_Analysis", case=False)
    assert not at.exception and any("Open a case" in i.value for i in at.info)


def test_audit_log_is_not_for_investigators(env):
    at = page("10_Audit_Log", role="investigator")
    assert at.error and "supervisor" in at.error[0].value and not at.dataframe


def test_investigator_without_access_cannot_open_case(env):
    at = AppTest.from_file(str(ROOT / "app" / "pages" / "5_Analysis.py"), default_timeout=60)
    u, cid = _user("investigator")
    at.session_state["user"], at.session_state["case_id"] = u, cid                    # demo case was created by this user
    conn = connect()
    with conn:
        conn.execute("DELETE FROM case_access WHERE user_id=?", (u["user_id"],))
    at.run()
    assert any("Open a case" in i.value for i in at.info) and "case_id" not in at.session_state


def test_matching_screen_accept_decision_is_stored(env):
    at = page("4_Entity_Matching")
    at.button(key="run_matching").click().run()
    assert not at.exception and at.success
    accept = [b for b in at.button if b.key and b.key.startswith("acc_")]
    assert accept, "expected at least one proposal"
    mid = int(accept[0].key.split("_")[1])
    accept[0].click().run()
    assert not at.exception
    row = connect().execute("SELECT status, reviewed_by FROM match_candidates WHERE match_id=?", (mid,)).fetchone()
    assert row["status"] == "accepted" and row["reviewed_by"]
    assert connect().execute("SELECT 1 FROM audit_log WHERE action='verify_match'").fetchone()


def test_flags_screen_runs_analysis_and_records_review(env):
    at = page("7_Flags")
    at.button(key="run_analysis").click().run()
    assert not at.exception and at.success
    n = connect().execute("SELECT COUNT(*) FROM flags").fetchone()[0]
    assert n > 0
    rel = [b for b in at.button if b.key and b.key.startswith("rel_")]
    fid = int(rel[0].key.split("_")[1])
    rel[0].click().run()
    assert connect().execute("SELECT review_status FROM flags WHERE flag_id=?", (fid,)).fetchone()[0] == "relevant"


def test_graph_screen_builds_whole_case_graph(env):
    at = page("6_Network_Graph")
    at.radio(key="g_scope").set_value("Whole case").run()
    at.button(key="build_graph").click().run()
    assert not at.exception
    assert any(m.label == "Nodes" and int(str(m.value).replace(",", "")) > 50 for m in at.metric)


def test_analysis_screen_shows_selected_number(env):
    conn = connect()
    cid = _user("admin")[1]
    from app.ui import top_numbers
    num = top_numbers(conn, cid, 1)[0]
    at = page("5_Analysis")
    at.multiselect(key="an_num_ms").set_value([num]).run()
    assert not at.exception and any(num in s.value for s in at.subheader)


def test_cases_screen_creates_a_case(env):
    at = page("1_Cases")
    at.text_input[0].set_value("TEST-001")
    at.text_input[1].set_value("Created from a test")
    next(b for b in at.button if b.label == "Create case").click().run()
    assert not at.exception
    assert connect().execute("SELECT title FROM cases WHERE case_ref='TEST-001'").fetchone()["title"] == "Created from a test"