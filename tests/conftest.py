"""Shared fixtures: a small synthetic demo case, built once per test run and copied for every test."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.core import config

ROOT = Path(__file__).resolve().parents[1]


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
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path / "reports")
    return tmp_path
