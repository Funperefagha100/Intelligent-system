import io

import pandas as pd
import pytest

from app.ingestion.validate import validate_upload

GOOD = (b"a_number,b_number,start_time,duration_sec\n"
        b"08031234567,08061234567,2026-10-05 14:30:15,60\n"
        b"08031234567,08061234567,2026-10-05 14:30:15,60\n"
        b"08031234567,,2026-10-05 15:00:00,10\n")


def test_good_csv_passes_with_warnings():
    r = validate_upload(GOOD, "calls.csv", "CDR")
    assert r.ok and r.stats["rows"] == 3 and list(r.df["source_row"]) == [1, 2, 3]
    assert len(r.sha256) == 64
    assert any("duplicate" in w for w in r.warnings)
    assert any("blank b_number" in w for w in r.warnings)


def test_missing_required_column_is_rejected():
    r = validate_upload(b"a_number,b_number\n0803,0806\n", "x.csv", "CDR")
    assert not r.ok and "start_time" in r.errors[0]


def test_wrong_file_type_hint():
    fin = b"sender_account,beneficiary_account,amount_ngn,txn_time\n1,2,3,4\n"
    r = validate_upload(fin, "x.csv", "CDR")
    assert not r.ok and any("financial" in e for e in r.errors)


def test_header_aliases_and_case():
    csv = b"Calling Number,Called-Number,Date Time\n08031234567,08061234567,2026-10-05 14:30:15\n"
    r = validate_upload(csv, "x.csv", "CDR")
    assert r.ok and {"a_number", "b_number", "start_time"} <= set(r.df.columns)
    assert r.renamed_columns["Calling Number"] == "a_number"


@pytest.mark.parametrize("name,data,msg", [
    ("x.pdf", b"%PDF-1.4", "could not be read"), ("x.txt", b"hello", "Unsupported"),
    ("x.csv", b"", "no data"), ("x.csv", b"a_number,b_number,start_time\n", "no data"),
])
def test_rejected_inputs(name, data, msg):
    r = validate_upload(data, name, "CDR")
    assert not r.ok and msg in " ".join(r.errors)


def test_unknown_type():
    assert not validate_upload(GOOD, "x.csv", "BANANA").ok


def test_excel_upload():
    pytest.importorskip("openpyxl")
    buf = io.BytesIO()
    pd.DataFrame({"a_number": ["08031234567"], "b_number": ["08061234567"],
                  "start_time": ["2026-10-05 14:30:15"]}).to_excel(buf, index=False)
    r = validate_upload(buf.getvalue(), "calls.xlsx", "CDR")
    assert r.ok and r.stats["rows"] == 1


def test_originals_are_not_modified():
    r = validate_upload(b"a_number,b_number,start_time\n +2348031234567 ,x,y\n", "x.csv", "CDR")
    assert r.df.loc[0, "b_number"] == "x"          # no cleaning at this stage


def test_pdf_table_is_read():
    import io

    from reportlab.platypus import SimpleDocTemplate, Table

    buf = io.BytesIO()
    rows = [["a_number", "b_number", "start_time"], ["08030000001", "08030000002", "2026-01-01 10:00:00"]]
    SimpleDocTemplate(buf).build([Table(rows, style=[("GRID", (0, 0), (-1, -1), 1, "black")])])
    res = validate_upload(buf.getvalue(), "calls.pdf", "CDR")
    assert res.ok, res.errors
    assert res.df["a_number"].tolist() == ["08030000001"]
