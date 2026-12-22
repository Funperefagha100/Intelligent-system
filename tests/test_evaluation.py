import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import analyze_evaluation as ae  # noqa: E402
import make_evaluation_tasks as met  # noqa: E402
import make_evaluation_workbook as mw  # noqa: E402


def test_sus_scoring_known_values():
    assert ae.sus_score([5, 1] * 5) == 100
    assert ae.sus_score([1, 5] * 5) == 0
    assert ae.sus_score([3] * 10) == 50
    assert ae.sus_score([4, 2] * 5) == 75
    for bad in ([3] * 9, [0] + [3] * 9, [6] + [3] * 9):
        with pytest.raises(ValueError):
            ae.sus_score(bad)
    assert ae.band(50) == "OK" and ae.band(60) == "Good" and ae.band(90) == "Best imaginable" and ae.band(10) == "Worst imaginable"


def _times(n=8, faster=True):
    rng = np.random.default_rng(1)
    rows = []
    for p in range(n):
        for t in ae.CORE:
            base = rng.integers(200, 500)
            rows.append({"Participant": f"P{p + 1:02d}", "Task": t, "Tool": "Excel", "Seconds": base * (3 if faster else 1), "Completed (Y/N)": "Y", "Score": 1})
            rows.append({"Participant": f"P{p + 1:02d}", "Task": t, "Tool": "System", "Seconds": base, "Completed (Y/N)": "Y", "Score": 1})
    return pd.DataFrame(rows)


def test_time_summary_and_paired_test():
    ts = ae.time_summary(_times())
    assert len(ts) == 6 and (ts["ratio_of_medians"].round(2) == 3.0).all()
    pt = ae.paired_test(ae.paired_totals(_times()))
    assert pt["n"] == 8 and pt["faster_with_system"] == 8 and pt["wilcoxon_p"] < 0.05
    small = ae.paired_test(ae.paired_totals(_times(n=3)))
    assert small["n"] == 3 and small["wilcoxon_p"] is None                         # too few for a test, said so
    assert ae.paired_totals(_times().iloc[:5]).empty                                # incomplete participants are left out


def test_end_to_end_with_a_filled_workbook(tmp_path):
    path = tmp_path / "w.xlsx"
    mw.build(path)
    wb = load_workbook(path)
    sus, tt, tr = wb["SUS"], wb["Task times"], wb["Trust items"]
    answers = {5: [5, 1] * 5, 6: [3] * 10, 7: [4, 2] * 5}
    for r, a in answers.items():
        for c, v in enumerate(a, 2):
            sus.cell(r, c).value = v
    for c, v in enumerate([5, 4, 3, 4, 5], 2):
        tr.cell(5, c).value = v
    for r in range(mw.FIRST, mw.LAST_T + 1):
        if tt.cell(r, 1).value == "P01" and tt.cell(r, 2).value == "T1":
            tt.cell(r, 5).value = 600 if tt.cell(r, 3).value == "Excel" else 100
            tt.cell(r, 6).value, tt.cell(r, 7).value = "Y", 1
    wb.save(path)
    s_df, t_df, tr_df = ae.load(path)
    assert "EXAMPLE" not in set(s_df["Participant"]) and len(s_df) == mw.N_PART
    s = ae.sus_summary(s_df)
    assert s["n"] == 3 and s["mean"] == 75 and round(s["sd"], 1) == 25.0 and s["share_at_or_above_benchmark"] == pytest.approx(2 / 3)
    ts = ae.time_summary(t_df)
    assert ts.loc[ts.task == "T1", "ratio_of_medians"].iloc[0] == 6
    text = ae.report(s_df, t_df, tr_df)
    assert "System Usability Scale" in text and "Mean: 75.0" in text and "No participant has every core task timed" in text


def test_workbook_layout_is_what_the_formulas_assume():
    assert mw.LAST_T == 4 + mw.N_PART * 8 * 2 and mw.FIRST == 5


# ---- task generator: answers computed without the application
def test_window_max_and_pattern_finders():
    t = pd.to_datetime(["2026-10-01 00:00", "2026-10-01 10:00", "2026-10-01 20:00", "2026-10-03 00:00"])
    n, start = met.window_max(met._secs(pd.Series(t)), 24 * 3600)
    assert n == 3 and pd.Timestamp(start, unit="s") == pd.Timestamp("2026-10-01 00:00")
    cdr = pd.DataFrame({"a_number": ["A"] * 25 + ["C"] * 3, "b_number": ["B"] * 25 + ["D"] * 3,
                        "time": pd.date_range("2026-10-01 08:00", periods=25, freq="30min").append(pd.date_range("2026-10-01", periods=3, freq="D"))})
    assert [(a, b, n) for a, b, n, _ in met.find_bursts(cdr)] == [("A", "B", 25)]
    txn = pd.DataFrame({"sender_account": ["S"] * 3 + ["X"], "beneficiary_account": ["R"] * 3 + ["R"],
                        "amount": [4_800_000, 4_900_000, 4_700_000, 4_800_000],
                        "time": pd.to_datetime(["2026-10-01 09:00", "2026-10-01 15:00", "2026-10-02 10:00", "2026-10-01 09:00"])})
    assert [(s, b, n) for s, b, n, _ in met.find_structuring(txn)] == [("S", "R", 3)]


def test_task_answers_agree_with_the_generator_key_on_a_small_dataset(base_env):
    ans, text, key = met.build(base_env / "syn", "T")
    out = met.fmt_answers("T", ans, key)
    assert "matches" in out and "DIFFERS" not in out
    assert ans["T1"] > 1000 and len(ans["T4"]) == 4 and len(ans["T6"]) == 2
    tasks = met.fmt_tasks("T", text)
    assert "Task 6" in tasks and str(ans["T5"][0]) not in tasks                    # answers are not leaked to participants


def test_every_task_gives_the_same_answer_in_the_system_as_in_the_key(base_env, tmp_path, monkeypatch):
    from app.core import config
    for name in ("DB_PATH", "STORAGE_DIR", "KEY_PATH"):                          # register restore, check() repoints them
        monkeypatch.setattr(config, name, getattr(config, name))
    import check_evaluation_tasks as chk
    out = chk.check(base_env / "syn", tmp_path)
    failed = {k: v[1] for k, v in out.items() if not v[0]}
    assert not failed, failed
