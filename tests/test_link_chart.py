import pandas as pd

from app.analysis.link_chart import link_chart_png, top_callers, top_partners


def test_top_contacts_counts_both_directions():
    cdr = pd.DataFrame({"a_number": ["B", "B", "C", "A", "A"], "b_number": ["A", "A", "A", "B", "D"]})
    out = top_callers(cdr, "A")
    assert out[["number", "records", "incoming", "outgoing"]].values.tolist() == [
        ["B", 3, 2, 1], ["C", 1, 1, 0], ["D", 1, 0, 1]]
    assert link_chart_png(out, "A").startswith(b"\x89PNG")


def test_combined_chart():
    txn = pd.DataFrame({"sender_account": ["X", "Y", "X"], "beneficiary_account": ["Y", "X", "Z"],
                        "amount_ngn": [10.0, 5.0, 1.0]})
    partners = top_partners(txn, "X")
    assert partners[["number", "records", "amount"]].values.tolist() == [["Y", 2, 15.0], ["Z", 1, 1.0]]
    callers = top_callers(pd.DataFrame({"a_number": ["B"], "b_number": ["A"]}), "A")
    assert link_chart_png(callers, "A", False, partners, "X").startswith(b"\x89PNG")
