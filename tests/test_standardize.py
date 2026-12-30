import pandas as pd
import pytest

from app.ingestion.standardize import (
    parse_amount, parse_datetimes, standardize_account, standardize_cdr,
    standardize_phone, standardize_transactions,
)

CANON = "2348031234567"


@pytest.mark.parametrize("raw", [
    "+2348031234567", "2348031234567", "08031234567", "8031234567",
    "0803 123 4567", "+234-803-123-4567", " 08031234567 ", "002348031234567",
])
def test_phone_variants_become_one_format(raw):
    assert standardize_phone(raw) == CANON


@pytest.mark.parametrize("raw", [None, "", "nan", "12345", "0803123456", "+1 202 555 0143", "2341234567890", "abc"])
def test_invalid_phones_are_rejected_not_guessed(raw):
    assert standardize_phone(raw) is None


def test_dates_mixed_formats():
    s = pd.Series(["2026-10-05 14:30:15", "05/10/2026 14:30", "05-Oct-2026 02:30 PM", "garbage", ""])
    out = parse_datetimes(s)
    assert out.iloc[0] == pd.Timestamp("2026-10-05 14:30:15")
    assert out.iloc[1] == out.iloc[2] == pd.Timestamp("2026-10-05 14:30:00")
    assert out.iloc[3:].isna().all()


def test_slash_dates_are_day_first():
    assert parse_datetimes(pd.Series(["03/11/2026 09:00"])).iloc[0] == pd.Timestamp("2026-11-03 09:00")


@pytest.mark.parametrize("raw,expected", [
    ("\u20a61,250,000", 1250000.0), ("NGN 1250000", 1250000.0), ("1,250,000.50", 1250000.5),
    ("1250000.00", 1250000.0), ("N5000", 5000.0), ("5000 NGN", 5000.0),
])
def test_amount_formats(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "abc", "-5", "12,3x"])
def test_bad_amounts(raw):
    assert parse_amount(raw) is None


def test_accounts_restore_lost_zeros():
    assert standardize_account("0742761707") == "0742761707"
    assert standardize_account("742761707") == "0742761707"
    assert standardize_account("742761707.0") == "0742761707"
    assert standardize_account("123") is None
    assert standardize_account("12345678901") is None


def _cdr(rows):
    cols = ["source_row", "a_number", "b_number", "start_time", "duration_sec", "record_type", "imei", "imsi", "cell_site_id"]
    return pd.DataFrame(rows, columns=cols)


def test_cdr_pipeline_cleans_rejects_and_dedups():
    df = _cdr([
        [1, "+2348031234567", "08061234567", "2026-10-05 14:30:15", "60", "VOICE", "123456789012345", "621201234567890", "lag-01"],
        [2, "08031234567", "8061234567", "2026-10-05 14:30:15", "60", "voice", "123456789012345", "621201234567890", "LAG-01"],  # duplicate of 1
        [3, "08031234567", "", "2026-10-05 14:30:15", "10", "SMS", "", "", ""],          # blank b_number
        [4, "12345", "08061234567", "05/10/2026 15:00", "0", "SMS", "", "", ""],         # bad a_number
        [5, "08031234567", "08061234567", "not a date", "5", "VOICE", "", "", ""],       # bad date
        [6, "08031234567", "08061234567", "05/10/2026 15:00", "", "", "", "", ""],      # type inferred
    ])
    clean, rep = standardize_cdr(df)
    assert list(clean["source_row"]) == [1, 6]
    assert rep.rows_in == 6 and rep.rows_rejected == 3 and rep.duplicates_removed == 1
    assert rep.duplicates.iloc[0].to_dict() == {"source_row": 2, "duplicate_of": 1}
    assert clean.loc[0, "a_number"] == CANON and clean.loc[0, "cell_site_id"] == "LAG-01"
    assert clean.loc[1, "start_time"] == "2026-10-05 15:00:00"
    assert clean.loc[1, "record_type"] == "SMS" and rep.record_type_inferred == 1
    assert set(rep.rejected["source_row"]) == {3, 4, 5}
    assert "b_number" in rep.rejected.set_index("source_row").loc[3, "reason"]


def test_transactions_pipeline():
    df = pd.DataFrame([
        [1, "0742761707", "5876036690", "35,200.00", "10-Nov-2026 10:53 PM", "POS", ""],
        [2, "742761707", "5876036690", "NGN 35200", "10/11/2026 22:53", "POS", ""],   # same txn, different format
        [3, "0742761707", "5876036690", "", "2026-11-10 22:53:00", "POS", ""],        # blank amount
    ], columns=["source_row", "sender_account", "beneficiary_account", "amount_ngn", "txn_time", "channel", "narration"])
    clean, rep = standardize_transactions(df)
    assert len(clean) == 1 and rep.rows_rejected == 1 and rep.duplicates_removed == 1
    assert clean.loc[0, "sender_account"] == "0742761707" and clean.loc[0, "amount_ngn"] == 35200.0
    assert rep.accounts_zero_padded == 1  # only row 2's sender lost a leading zero
