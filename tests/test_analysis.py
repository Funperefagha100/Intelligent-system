import numpy as np
import pandas as pd

from app.analysis.anomalies import (Params, detect_call_bursts, detect_pass_through, detect_structuring,
                                    detect_unusual_accounts)
from app.analysis.cdr_analysis import contact_timeline, shared_contacts, top_contacts
from app.analysis.financial_analysis import account_summary, connected_accounts, follow_the_money

A, B, C, D = "2348031111111", "2348032222222", "2348033333333", "2348034444444"


def cdr(rows):
    df = pd.DataFrame(rows, columns=["a_number", "b_number", "start_time"])
    df["time"] = pd.to_datetime(df["start_time"])
    df["duration_sec"], df["record_type"], df["imei"], df["cell_site_id"] = 60, "VOICE", None, None
    return df


def txn(rows):
    df = pd.DataFrame(rows, columns=["sender_account", "beneficiary_account", "amount_ngn", "txn_time"])
    df["time"] = pd.to_datetime(df["txn_time"])
    return df


def test_top_contacts_and_timeline():
    d = cdr([(A, B, "2026-10-01 10:00:00"), (B, A, "2026-10-01 11:00:00"), (A, C, "2026-10-02 09:00:00")])
    top = top_contacts(d, A)
    assert list(top["contact"]) == [B, C] and top.loc[0, "events"] == 2 and top.loc[0, "outgoing"] == 1 and top.loc[0, "incoming"] == 1
    tl = contact_timeline(d, A)
    assert list(tl) == [2, 1]
    assert top_contacts(d, "unknown").empty


def test_shared_contacts():
    d = cdr([(A, C, "2026-10-01 10:00:00"), (B, C, "2026-10-01 11:00:00"), (A, D, "2026-10-01 12:00:00")])
    sc = shared_contacts(d, [A, B])
    assert list(sc["contact"]) == [C] and sc.loc[0, "linked_to"] == [A, B]


def test_call_burst_detected_but_steady_traffic_is_not():
    burst = [(A, B, f"2026-10-05 {h:02d}:{m:02d}:00") for h in (10, 11) for m in range(0, 60, 3)]   # 40 calls in 2 h
    steady = [(A, C, f"2026-10-{d:02d} 10:00:00") for d in range(1, 29)]                                # 1 per day
    out = detect_call_bursts(cdr(burst + steady), Params())
    assert len(out) == 1 and set(out[0]["numbers"]) == {A, B} and out[0]["count"] == 40
    assert "usual rate" in out[0]["details"]


def test_structuring_band_and_threshold():
    rows = [("S", "R", 4_800_000, "2026-10-01 09:00:00"), ("S", "R", 4_900_000, "2026-10-01 15:00:00"),
            ("S", "R", 4_700_000, "2026-10-02 10:00:00"),
            ("X", "R", 4_800_000, "2026-10-01 09:00:00"), ("X", "R", 6_000_000, "2026-10-01 10:00:00"),  # only 1 in band
            ("Y", "R", 100_000, "2026-10-01 09:00:00")]
    out = detect_structuring(txn(rows), Params())
    assert [(o["sender"], o["count"]) for o in out] == [("S", 3)]
    assert detect_structuring(txn(rows), Params(structuring_threshold=10_000_000)) == []


P4 = Params(passthrough_min_txns=4)   # these tests use 4-transfer chains


def test_pass_through_chain_and_bridging():
    rows = [("A1", "B1", 3_000_000, "2026-10-01 10:00:00"), ("B1", "C1", 2_950_000, "2026-10-01 20:00:00"),
            ("C1", "D1", 2_900_000, "2026-10-02 08:00:00"), ("D1", "E1", 2_850_000, "2026-10-02 18:00:00")]
    out = detect_pass_through(txn(rows), P4)
    assert len(out) == 1 and out[0]["accounts"] == ["A1", "B1", "C1", "D1", "E1"] and out[0]["hops"] == 4
    # money leaves a DIFFERENT account of the same person at hop 2 -> chain breaks unless bridged
    broken = [rows[0], ("B2", "C1", 2_950_000, "2026-10-01 20:00:00"), rows[2], rows[3]]
    assert detect_pass_through(txn(broken), P4) == []
    bridged = detect_pass_through(txn(broken), P4, groups={"B1": "p", "B2": "p"})
    assert len(bridged) == 1 and bridged[0]["hops"] == 4


def test_pass_through_ignores_small_slow_or_partial_moves():
    slow = [("A1", "B1", 3_000_000, "2026-10-01 10:00:00"), ("B1", "C1", 2_950_000, "2026-10-05 20:00:00"),
            ("C1", "D1", 2_900_000, "2026-10-06 08:00:00"), ("D1", "E1", 2_850_000, "2026-10-06 18:00:00")]
    partial = [("A1", "B1", 3_000_000, "2026-10-01 10:00:00"), ("B1", "C1", 1_000_000, "2026-10-01 20:00:00"),
               ("C1", "D1", 990_000, "2026-10-02 08:00:00"), ("D1", "E1", 980_000, "2026-10-02 18:00:00")]
    small = [(a, b, v // 100, t) for a, b, v, t in partial]
    assert detect_pass_through(txn(slow), P4) == []
    assert detect_pass_through(txn(partial), P4) == []
    assert detect_pass_through(txn(small), P4) == []


def test_follow_the_money_and_summaries():
    t = txn([("A1", "B1", 100, "2026-10-01 10:00:00"), ("B1", "C1", 90, "2026-10-01 12:00:00"),
             ("B1", "X9", 5, "2026-10-09 12:00:00"), ("C1", "D1", 80, "2026-10-01 15:00:00")])
    trace = follow_the_money(t, "A1", max_gap_hours=48)
    assert list(trace["beneficiary"]) == ["B1", "C1", "D1"] and list(trace["hop"]) == [1, 2, 3]   # late B1->X9 excluded
    s = account_summary(t, "B1")
    assert s["n_in"] == 1 and s["n_out"] == 2 and s["counterparties"] == 3
    ca = connected_accounts(t, "A1", depth=2)
    assert dict(zip(ca["account"], ca["distance"])) == {"B1": 1, "C1": 2, "X9": 2}


def test_unusual_accounts_flags_the_extreme_one_with_reason():
    rng = np.random.default_rng(0)
    rows = [(f"S{i % 60}", f"R{(i * 7) % 60}", float(rng.integers(5_000, 50_000)),
             f"2026-10-{1 + i % 28:02d} {10 + i % 8:02d}:00:00") for i in range(400)]
    rows += [("WHALE", f"R{i}", 9_000_000.0, f"2026-10-{1 + i % 28:02d} 02:00:00") for i in range(40)]
    out = detect_unusual_accounts(txn(rows), Params())
    assert out and out[0]["account"] == "WHALE" and "total sent" in out[0]["details"]
