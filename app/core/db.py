"""SQLite connection and database creation (standard-library sqlite3)."""
import sqlite3
from pathlib import Path

from . import config


def connect(path=None) -> sqlite3.Connection:
    p = Path(path or config.DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path=None, schema_path=None, reset=False) -> sqlite3.Connection:
    """Open the database, creating the tables from schema.sql if they do not exist yet."""
    p = Path(path or config.DB_PATH)
    if reset and p.exists():
        p.unlink()
    conn = connect(p)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cases'").fetchone():
        conn.executescript(Path(schema_path or config.SCHEMA_PATH).read_text())
        conn.execute("PRAGMA foreign_keys = ON")
    return conn
