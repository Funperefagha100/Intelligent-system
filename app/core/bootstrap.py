"""
First start on a fresh host (for example Streamlit Community Cloud): if there are no users and a
DEMO_PASSWORD secret is set, create the demo users and load the synthetic demo case.
Nothing happens without that secret, so no published default password ever goes online.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from app.core import config, db


def seed_if_empty(password: str) -> str:
    """Returns '' on success or when users already exist, otherwise a message for the screen."""
    conn = db.init_db()
    has_users = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    conn.close()
    if has_users:
        return ""
    if len(password or "") < 10:
        return "Set DEMO_PASSWORD (at least 10 characters) in the app secrets to create the demo users."
    env = {**os.environ, "DEMO_PASSWORD": password, "PYTHONPATH": str(config.ROOT)}
    with tempfile.TemporaryDirectory() as tmp:
        for args in (["scripts/generate_data.py", "--out", tmp],
                     ["scripts/init_db.py", "--reference", str(Path(tmp) / "data"), "--demo"]):
            run = subprocess.run([sys.executable, str(config.ROOT / args[0]), *args[1:]], env=env,
                                 cwd=config.ROOT, capture_output=True, text=True)
            if run.returncode:
                print(run.stderr, file=sys.stderr)
                return "Demo setup failed. See the app logs."
    return ""
