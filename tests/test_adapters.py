"""Made-up rows in the two provider layouts."""
import io

import openpyxl

from app.ingestion.standardize import standardize
from app.ingestion.validate import validate_upload

STATEMENT_HEAD = ["Trans. Date", "Value Date", "Description", "Debit(₦)", "Credit(₦)", "Balance After(₦)",
                  "Channel", "Transaction Reference"]


def _xlsx(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_bank_statement():
    def line(desc, debit, credit, ref):
        return ["01 Jan 2026 10:00:00", "01 Jan 2026", desc, debit, credit, "0.00", "Mobile", ref]
    data = _xlsx([["Wallet Account Statement"], ["Account Name", "TEST PERSON", "Account Number", "8000000001"],
                  [], [], [], [], STATEMENT_HEAD,
                  line("Transfer from A NAME | Bank | 8000000002 | x", "--", "1,000.00", "1"),
                  line("Transfer to B Name ", "500.00", "--", "2"),
                  line("USSD Charge ", "10.00", "--", "3")])
    res = validate_upload(data, "s.xlsx", "FINANCIAL")
    assert res.ok, res.errors
    clean, rep = standardize(res.df, "FINANCIAL")
    assert clean[["sender_account", "beneficiary_account", "amount_ngn"]].values.tolist() == [
        ["8000000002", "8000000001", 1000.0], ["8000000001", "NAME:B NAME", 500.0]]
    assert rep.rows_rejected == 1


def test_cdr_export():
    head = ["ORIGINATING_NUMBER", "CDR_TS", "TERMINATING_NUMBER", "CALL_DURATION", "IMEI_ORIGINATING", "CALL_TYPE",
            "ORIGINATING_SITENAME", "ORIGINATING_LATITUDE", "ORIGINATING_LONGITUDE", "CALLING_NUMBER"]
    data = _xlsx([head, ["2348000000001", "2026-01-01 10:00:00", "2348000000002", 5, "000000000000001",
                         "Voice Terminating", "Test site", 9.0, 7.0, 0]])
    res = validate_upload(data, "c.xlsx", "CDR")
    assert res.ok, res.errors
    clean, _ = standardize(res.df, "CDR")
    row = clean.iloc[0]
    assert (row.a_number, row.record_type, row.cell_site_id) == ("2348000000001", "VOICE", "TEST SITE@9.0000,7.0000")


def test_sms_legs_merged_but_calls_kept():
    head = ["ORIGINATING_NUMBER", "CDR_TS", "TERMINATING_NUMBER", "CALL_DURATION", "CALL_TYPE"]
    a, b = "2348000000001", "2348000000002"
    data = _xlsx([head,
                  [a, "2026-01-01 10:00:00", b, 0, "SMS Originating"],
                  [a, "2026-01-01 10:00:02", b, 0, "SMS Terminating"],
                  [a, "2026-01-01 10:00:03", b, 0, "SMS Terminating"],
                  [a, "2026-01-01 11:00:00", b, 5, "Voice Originating"],
                  [a, "2026-01-01 11:00:02", b, 5, "Voice Terminating"]])
    clean, rep = standardize(validate_upload(data, "c.xlsx", "CDR").df, "CDR")
    assert rep.duplicates.values.tolist() == [[2, 1]]
    assert len(clean) == 4
