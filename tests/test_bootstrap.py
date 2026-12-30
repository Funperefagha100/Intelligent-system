from app.core import auth, bootstrap, config, db


def test_seed_only_with_a_password(tmp_path, monkeypatch):
    for name, value in (("DB_PATH", "t.db"), ("STORAGE_DIR", "originals"), ("KEY_PATH", "k")):
        monkeypatch.setattr(config, name, tmp_path / value)
    monkeypatch.setenv("INVESTIGATOR_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("INVESTIGATOR_STORAGE", str(tmp_path / "originals"))
    monkeypatch.setenv("INVESTIGATOR_KEY_FILE", str(tmp_path / "k"))
    assert "DEMO_PASSWORD" in bootstrap.seed_if_empty("")
    assert bootstrap.seed_if_empty("a-long-test-password") == ""
    conn = db.connect()
    assert auth.authenticate(conn, "admin", "a-long-test-password")[1] == "ok"
    assert conn.execute("SELECT COUNT(*) FROM cdr_records").fetchone()[0] > 1000
