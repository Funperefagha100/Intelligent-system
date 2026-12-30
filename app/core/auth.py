"""Login, roles and case access.

Roles: admin (everything, manages users), supervisor (sees all cases, grants access, audit log),
investigator (sees only cases granted to them). After LOCK_AFTER failed logins within LOCK_MINUTES
an account is locked for the rest of that window. Every login, failure and access change is audit-logged.
"""
from __future__ import annotations

import sqlite3

from app.core import config
from app.core.audit import log_action
from app.core.security import hash_password, verify_password

LOCK_AFTER, LOCK_MINUTES, MIN_PASSWORD = 5, 15, 8


def authenticate(conn, username: str, password: str):
    """Returns (user_dict | None, status) where status is 'ok', 'invalid' or 'locked'."""
    username = (username or "").strip()
    row = conn.execute("SELECT * FROM users WHERE username=? AND is_active=1", (username,)).fetchone()
    last_ok = "1970-01-01 00:00:00"
    if row:
        r = conn.execute("SELECT MAX(logged_at) FROM audit_log WHERE action='login' AND user_id=?",
                         (row["user_id"],)).fetchone()
        last_ok = r[0] or last_ok
    fails = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='login_failed' AND target=? "
                         "AND logged_at > ? AND logged_at >= datetime('now', ?)",
                         (username, last_ok, f"-{LOCK_MINUTES} minutes")).fetchone()[0]
    if fails >= LOCK_AFTER:
        return None, "locked"
    if row and verify_password(password or "", row["password_hash"]):
        log_action(conn, row["user_id"], None, "login")
        conn.commit()
        return {"user_id": row["user_id"], "username": row["username"], "role": row["role"]}, "ok"
    log_action(conn, row["user_id"] if row else None, None, "login_failed", username)
    conn.commit()
    return None, "invalid"


def is_privileged(user) -> bool:
    return user["role"] in ("admin", "supervisor")


def visible_cases(conn, user):
    if is_privileged(user):
        return conn.execute("SELECT * FROM cases ORDER BY created_at DESC, case_id DESC").fetchall()
    return conn.execute("SELECT c.* FROM cases c JOIN case_access a ON a.case_id=c.case_id WHERE a.user_id=? "
                        "ORDER BY c.created_at DESC, c.case_id DESC", (user["user_id"],)).fetchall()


def can_access_case(conn, user, case_id: int) -> bool:
    if is_privileged(user):
        return conn.execute("SELECT 1 FROM cases WHERE case_id=?", (case_id,)).fetchone() is not None
    return conn.execute("SELECT 1 FROM case_access WHERE case_id=? AND user_id=?", (case_id, user["user_id"])).fetchone() is not None


def list_users(conn):
    return conn.execute("SELECT user_id, username, role, is_active, created_at FROM users ORDER BY username").fetchall()


def create_user(conn, acting_user, username: str, password: str, role: str):
    if acting_user["role"] != "admin":
        return False, "Only an administrator can create users."
    username = (username or "").strip()
    if not username or role not in config.ROLES:
        return False, "Enter a username and choose a role."
    if len(password or "") < MIN_PASSWORD:
        return False, f"Password must be at least {MIN_PASSWORD} characters."
    try:
        with conn:
            conn.execute("INSERT INTO users (username, password_hash, role) VALUES (?,?,?)",
                         (username, hash_password(password), role))
            log_action(conn, acting_user["user_id"], None, "create_user", f"{username} ({role})")
    except sqlite3.IntegrityError:
        return False, "That username already exists."
    return True, f"User '{username}' created."


def grant_access(conn, acting_user, case_id: int, user_id: int):
    if not is_privileged(acting_user):
        return False
    with conn:
        conn.execute("INSERT OR IGNORE INTO case_access (case_id, user_id, granted_by) VALUES (?,?,?)",
                     (case_id, user_id, acting_user["user_id"]))
        log_action(conn, acting_user["user_id"], case_id, "grant_access", f"user_id {user_id}")
    return True
