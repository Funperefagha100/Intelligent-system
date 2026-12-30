"""Paths and settings. Override with environment variables when needed."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("INVESTIGATOR_DB", ROOT / "db" / "investigations.db"))
SCHEMA_PATH = ROOT / "db" / "schema.sql"
STORAGE_DIR = Path(os.environ.get("INVESTIGATOR_STORAGE", ROOT / "storage" / "originals"))
REPORTS_DIR = Path(os.environ.get("INVESTIGATOR_REPORTS", ROOT / "storage" / "reports"))
KEY_PATH = Path(os.environ.get("INVESTIGATOR_KEY_FILE", ROOT / "storage" / ".secret.key"))

ROLES = ("admin", "supervisor", "investigator")
