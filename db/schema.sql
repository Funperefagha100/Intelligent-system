-- Investigative analysis system: SQLite schema (prototype, dummy data only)
-- Run with: sqlite3 investigations.db < schema.sql
PRAGMA foreign_keys = ON;

-- ---------- Access and case management ----------
CREATE TABLE users (
    user_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    username       TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,                       -- bcrypt hash, never plain text
    role           TEXT NOT NULL CHECK (role IN ('admin','supervisor','investigator')),
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE cases (
    case_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    case_ref       TEXT NOT NULL UNIQUE,                -- e.g. DEMO-2026-001
    title          TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed','archived')),
    created_by     INTEGER NOT NULL REFERENCES users(user_id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Case-level access restriction
CREATE TABLE case_access (
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    user_id        INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    granted_by     INTEGER REFERENCES users(user_id),
    granted_at     TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (case_id, user_id)
);

CREATE TABLE audit_log (
    log_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER REFERENCES users(user_id),
    case_id        INTEGER REFERENCES cases(case_id),
    action         TEXT NOT NULL,                       -- login, upload, view, run_analysis, verify_match, export
    target         TEXT,                                -- file name, entity, report id, etc.
    logged_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------- Traceability: original files are preserved ----------
CREATE TABLE source_files (
    file_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    file_type      TEXT NOT NULL CHECK (file_type IN ('CDR','FINANCIAL')),
    original_name  TEXT NOT NULL,
    sha256         TEXT NOT NULL,                       -- detects tampering and duplicate uploads
    storage_path   TEXT NOT NULL,                       -- path to the encrypted original
    row_count      INTEGER,
    validation_status TEXT NOT NULL DEFAULT 'pending'
                   CHECK (validation_status IN ('pending','passed','failed')),
    validation_notes  TEXT,
    uploaded_by    INTEGER NOT NULL REFERENCES users(user_id),
    uploaded_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (case_id, sha256)
);

-- ---------- Reference data ----------
CREATE TABLE cell_sites (
    site_id        TEXT PRIMARY KEY,
    latitude       REAL NOT NULL,
    longitude      REAL NOT NULL,
    area           TEXT
);

-- ---------- Cleaned records (each row traces to file_id + source_row) ----------
CREATE TABLE cdr_records (
    cdr_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    file_id        INTEGER NOT NULL REFERENCES source_files(file_id) ON DELETE CASCADE,
    source_row     INTEGER NOT NULL,
    a_number       TEXT NOT NULL,                       -- standardized, e.g. 2348031234567
    b_number       TEXT NOT NULL,
    start_time     TEXT NOT NULL,                       -- ISO 8601
    duration_sec   INTEGER,
    record_type    TEXT NOT NULL CHECK (record_type IN ('VOICE','SMS')),
    direction      TEXT CHECK (direction IN ('IN','OUT')),
    imei           TEXT,
    imsi           TEXT,
    cell_site_id   TEXT REFERENCES cell_sites(site_id),
    UNIQUE (file_id, source_row)
);

CREATE TABLE accounts (
    account_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    account_number TEXT NOT NULL,
    bank           TEXT,
    holder_name    TEXT,
    UNIQUE (case_id, account_number, bank)
);

CREATE TABLE transactions (
    txn_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    file_id        INTEGER NOT NULL REFERENCES source_files(file_id) ON DELETE CASCADE,
    source_row     INTEGER NOT NULL,
    sender_account      TEXT NOT NULL,
    beneficiary_account TEXT NOT NULL,
    amount_ngn     REAL NOT NULL CHECK (amount_ngn >= 0),
    txn_time       TEXT NOT NULL,                       -- ISO 8601
    channel        TEXT,                                -- bank transfer, POS, mobile money, cash deposit
    narration      TEXT,
    UNIQUE (file_id, source_row)
);

-- ---------- Entities and matching ----------
-- A phone number is not a person: numbers, SIMs, handsets, accounts and people are separate entities.
CREATE TABLE entities (
    entity_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    entity_type    TEXT NOT NULL CHECK (entity_type IN ('MSISDN','IMSI','IMEI','ACCOUNT','PERSON')),
    value          TEXT NOT NULL,
    UNIQUE (case_id, entity_type, value)
);

-- One number registered to different subscribers over time
CREATE TABLE subscriber_registrations (
    reg_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    msisdn         TEXT NOT NULL,
    subscriber_name TEXT,
    valid_from     TEXT,
    valid_to       TEXT,
    source_file_id INTEGER REFERENCES source_files(file_id)
);

CREATE TABLE match_candidates (
    match_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    entity_a       INTEGER NOT NULL REFERENCES entities(entity_id),
    entity_b       INTEGER NOT NULL REFERENCES entities(entity_id),
    tier           TEXT NOT NULL CHECK (tier IN ('CONFIRMED','PROBABLE','NEEDS_REVIEW')),
    score          REAL NOT NULL CHECK (score BETWEEN 0 AND 1),
    reason         TEXT NOT NULL,                       -- why the system proposed this match
    status         TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','rejected')),
    reviewed_by    INTEGER REFERENCES users(user_id),
    reviewed_at    TEXT,
    CHECK (entity_a <> entity_b)
);

-- Links that come from outside the data: bank/telco KYC records, or an investigator's own finding
-- (for example "this account belongs to this phone number"). Never created by the system itself.
CREATE TABLE entity_links (
    link_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    entity_a       INTEGER NOT NULL REFERENCES entities(entity_id),
    entity_b       INTEGER NOT NULL REFERENCES entities(entity_id),
    link_type      TEXT NOT NULL CHECK (link_type IN ('KYC','INVESTIGATOR')),
    note           TEXT,
    created_by     INTEGER REFERENCES users(user_id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (entity_a <> entity_b),
    UNIQUE (case_id, entity_a, entity_b, link_type)
);

-- ---------- Outputs ----------
CREATE TABLE flags (
    flag_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    flag_type      TEXT NOT NULL,                       -- CALL_BURST, SIM_CHANGE, STRUCTURING, RAPID_PASS_THROUGH ...
    entity_id      INTEGER REFERENCES entities(entity_id),
    score          REAL,
    details        TEXT,                                -- plain-language explanation for the investigator
    review_status  TEXT NOT NULL DEFAULT 'unreviewed'
                   CHECK (review_status IN ('unreviewed','relevant','not_relevant')),
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE reports (
    report_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id        INTEGER NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    analysis_mode  TEXT NOT NULL CHECK (analysis_mode IN ('CDR','FINANCIAL','COMBINED')),
    selection      TEXT,                                -- numbers/accounts the investigator selected
    file_path      TEXT NOT NULL,
    generated_by   INTEGER NOT NULL REFERENCES users(user_id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------- Row-level audit of what standardization refused or merged ----------
CREATE TABLE rejected_rows (
    reject_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id        INTEGER NOT NULL REFERENCES source_files(file_id) ON DELETE CASCADE,
    source_row     INTEGER NOT NULL,
    reason         TEXT NOT NULL,
    raw_json       TEXT NOT NULL                        -- the row exactly as uploaded
);

CREATE TABLE duplicate_rows (
    file_id        INTEGER NOT NULL REFERENCES source_files(file_id) ON DELETE CASCADE,
    source_row     INTEGER NOT NULL,                    -- the duplicate that was dropped
    duplicate_of   INTEGER NOT NULL,                    -- the row that was kept
    PRIMARY KEY (file_id, source_row)
);

-- ---------- Indexes for the queries analysis will run most ----------
CREATE INDEX idx_cdr_case_a   ON cdr_records(case_id, a_number);
CREATE INDEX idx_cdr_case_b   ON cdr_records(case_id, b_number);
CREATE INDEX idx_cdr_time     ON cdr_records(case_id, start_time);
CREATE INDEX idx_cdr_imei     ON cdr_records(case_id, imei);
CREATE INDEX idx_txn_sender   ON transactions(case_id, sender_account);
CREATE INDEX idx_txn_benef    ON transactions(case_id, beneficiary_account);
CREATE INDEX idx_txn_time     ON transactions(case_id, txn_time);
CREATE INDEX idx_audit_case   ON audit_log(case_id, logged_at);
CREATE INDEX idx_match_status ON match_candidates(case_id, status);
CREATE INDEX idx_rejected_file ON rejected_rows(file_id);
