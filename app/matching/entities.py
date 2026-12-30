"""Build the entity list for a case: MSISDN (number), IMSI (SIM), IMEI (handset), ACCOUNT.

A phone number is NOT a person, so numbers, SIMs and handsets are separate entities. v1 resolves
identity at identifier level; a person-level view comes from the matches an investigator accepts.
Safe to run repeatedly (INSERT OR IGNORE).
"""

_SOURCES = {
    "MSISDN": ("SELECT a_number FROM cdr_records WHERE case_id=? UNION "
               "SELECT b_number FROM cdr_records WHERE case_id=? UNION "
               "SELECT msisdn FROM subscriber_registrations WHERE case_id=?", 3),
    "IMSI": ("SELECT imsi FROM cdr_records WHERE case_id=? AND imsi IS NOT NULL", 1),
    "IMEI": ("SELECT imei FROM cdr_records WHERE case_id=? AND imei IS NOT NULL", 1),
    "ACCOUNT": ("SELECT sender_account FROM transactions WHERE case_id=? UNION "
                "SELECT beneficiary_account FROM transactions WHERE case_id=? UNION "
                "SELECT account_number FROM accounts WHERE case_id=?", 3),
}


def build_entities(conn, case_id: int) -> dict:
    with conn:
        for etype, (sql, n) in _SOURCES.items():
            values = [r[0] for r in conn.execute(sql, (case_id,) * n)]
            conn.executemany("INSERT OR IGNORE INTO entities (case_id, entity_type, value) VALUES (?,?,?)",
                             [(case_id, etype, v) for v in values])
    return entity_counts(conn, case_id)


def entity_counts(conn, case_id: int) -> dict:
    return {r[0]: r[1] for r in conn.execute(
        "SELECT entity_type, COUNT(*) FROM entities WHERE case_id=? GROUP BY entity_type", (case_id,))}


def entity_ids(conn, case_id: int, entity_type: str) -> dict:
    """value -> entity_id"""
    return {r["value"]: r["entity_id"] for r in conn.execute(
        "SELECT entity_id, value FROM entities WHERE case_id=? AND entity_type=?", (case_id, entity_type))}
