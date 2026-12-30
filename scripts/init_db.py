"""
Create the database, seed demo users, optionally load reference data and a demo case.

    python scripts/init_db.py --reset                                   # empty database + users
    python scripts/init_db.py --reset --reference data/synthetic/data --demo
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from app.core.db import init_db  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.ingestion.loader import (create_case, ingest_upload, load_accounts, load_cell_sites,  # noqa: E402
                                  load_kyc_links, load_subscriber_registrations)

USERS = [("admin", "admin"), ("supervisor1", "supervisor"), ("investigator1", "investigator")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="delete and recreate the database")
    ap.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", "Demo@12345"), help="password for the demo users")
    ap.add_argument("--reference", help="folder with the generated data files (cell_sites.csv ...)")
    ap.add_argument("--demo", action="store_true", help="create DEMO-001 and load the clean synthetic files")
    a = ap.parse_args()

    conn = init_db(reset=a.reset)
    with conn:
        for name, role in USERS:
            conn.execute("INSERT OR IGNORE INTO users (username, password_hash, role) VALUES (?,?,?)",
                         (name, hash_password(a.password), role))
    print("Users:", ", ".join(f"{n} ({r})" for n, r in USERS), f"| password: {a.password}  (demo only, change it)")

    if a.reference:
        ref = Path(a.reference)
        n = load_cell_sites(conn, pd.read_csv(ref / "cell_sites.csv", dtype=str))
        print(f"Loaded {n} cell sites")
        if a.demo:
            uid = conn.execute("SELECT user_id FROM users WHERE username='investigator1'").fetchone()[0]
            case = conn.execute("SELECT case_id FROM cases WHERE case_ref='DEMO-001'").fetchone()
            if case:
                print("DEMO-001 already exists; use --reset to rebuild it.")
            else:
                cid = create_case(conn, "DEMO-001", "Demo case (synthetic data)", uid)
                for fname, ftype in (("cdr_clean.csv", "CDR"), ("transactions_clean.csv", "FINANCIAL")):
                    r = ingest_upload(conn, cid, uid, (ref / fname).read_bytes(), fname, ftype)
                    s = r.report.summary() if r.ok else r.errors
                    print(f"{fname}: ok={r.ok}", {k: s[k] for k in ("rows_in", "rows_clean", "rows_rejected",
                                                                    "duplicates_removed")} if r.ok else s)
                load_accounts(conn, cid, pd.read_csv(ref / "accounts.csv", dtype=str))
                load_subscriber_registrations(conn, cid, pd.read_csv(ref / "subscriber_registrations.csv",
                                                                     dtype=str, keep_default_na=False))
                print("Loaded accounts and subscriber registrations into DEMO-001")
                if (ref / "kyc_links.csv").exists():
                    print("KYC links:", load_kyc_links(conn, cid, pd.read_csv(ref / "kyc_links.csv", dtype=str), uid))
    print("Database ready.")


if __name__ == "__main__":
    main()
