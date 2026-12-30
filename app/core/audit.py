"""Audit log. log_action() does not commit; the caller's transaction decides."""


def log_action(conn, user_id, case_id, action, target=None) -> None:
    conn.execute("INSERT INTO audit_log (user_id, case_id, action, target) VALUES (?,?,?,?)",
                 (user_id, case_id, action, target))


def get_log(conn, case_id=None, limit=200):
    sql = ("SELECT l.logged_at, u.username, l.case_id, l.action, l.target FROM audit_log l "
           "LEFT JOIN users u ON u.user_id = l.user_id")
    args = []
    if case_id is not None:
        sql += " WHERE l.case_id = ?"
        args.append(case_id)
    sql += " ORDER BY l.log_id DESC LIMIT ?"
    return conn.execute(sql, (*args, limit)).fetchall()
