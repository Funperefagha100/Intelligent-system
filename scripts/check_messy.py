"""
Run the messy synthetic files through validation + standardization and score the result
against the generator's log. Usage (from repo root):

    python scripts/check_messy.py --root data/synthetic
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from app.ingestion.standardize import standardize  # noqa: E402
from app.ingestion.validate import validate_upload  # noqa: E402


def load(path, ftype):
    return validate_upload(Path(path).read_bytes(), Path(path).name, ftype)


def minute_keys(df, cols, tcol):
    t = pd.to_datetime(df[tcol]).dt.strftime("%Y-%m-%d %H:%M")
    return set(zip(*[df[c].astype(str) for c in cols], t))


def score(name, res, ftype, log, clean_path, cols, tcol, blank_key):
    print(f"\n== {name} ==")
    for w in res.warnings:
        print("  warning:", w)
    clean, rep = standardize(res.df, ftype)
    print("  ", rep.summary())
    expected = log["source_rows"] - log[blank_key]
    print(f"   rows_clean {rep.rows_clean} vs expected {expected}: {'PASS' if rep.rows_clean == expected else 'CHECK'}")
    truth = pd.read_csv(clean_path, dtype=str)
    if "amount_ngn" in cols:
        truth["amount_ngn"] = truth["amount_ngn"].astype(float).round(2).astype(str)
        clean = clean.assign(amount_ngn=clean["amount_ngn"].astype(float).round(2).astype(str))
    a, b = minute_keys(truth, cols, tcol), minute_keys(clean, cols, tcol)
    recall, precision = len(a & b) / len(a), len(a & b) / len(b)
    print(f"   recovery vs clean file: recall {recall:.3f} (max possible {expected / log['source_rows']:.3f}), "
          f"precision {precision:.3f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="data/synthetic")
    root = Path(ap.parse_args().root)
    d, log = root / "data", json.loads((root / "eval" / "messy_log.json").read_text())

    r = load(d / "cdr_messy.csv", "CDR")
    score("CDR messy", r, "CDR", log["cdr_messy"], d / "cdr_clean.csv",
          ["a_number", "b_number"], "start_time", "rows_with_blank_b_number")
    r = load(d / "transactions_messy.csv", "FINANCIAL")
    score("Transactions messy", r, "FINANCIAL", log["transactions_messy"], d / "transactions_clean.csv",
          ["sender_account", "beneficiary_account", "amount_ngn"], "txn_time", "rows_with_blank_amount")
    r = load(d / "cdr_missing_column.csv", "CDR")
    print("\n== CDR missing column ==\n   rejected:", not r.ok, "|", r.errors)


if __name__ == "__main__":
    main()
