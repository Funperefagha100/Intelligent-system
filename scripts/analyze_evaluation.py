"""
Turn the filled evaluation workbook into the numbers and tables for Chapter 4.

    python scripts/analyze_evaluation.py --file docs/evaluation/evaluation_workbook.xlsx --out evaluation_results.md

Reads only the raw input columns (never the cached formula results), skips the EXAMPLE rows, and
reports honestly when there is too little data for a test. With a small sample, treat everything as
descriptive.
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BENCHMARK = 68.0
BANDS = [(0, "Worst imaginable"), (25, "Poor"), (39, "OK"), (52, "Good"), (73, "Excellent"), (85, "Best imaginable")]
CORE = [f"T{i}" for i in range(1, 7)]


def sus_score(answers) -> float:
    """Standard SUS: odd items (answer - 1), even items (5 - answer), sum x 2.5."""
    a = list(answers)
    if len(a) != 10 or any(not (1 <= x <= 5) for x in a):
        raise ValueError("SUS needs ten answers, each 1 to 5")
    return 2.5 * sum((x - 1) if i % 2 == 0 else (5 - x) for i, x in enumerate(a))


def band(score: float) -> str:
    label = BANDS[0][1]
    for lo, name in BANDS:
        if score >= lo:
            label = name
    return label


def load(path):
    def sheet(name):
        df = pd.read_excel(path, sheet_name=name, header=2)
        df = df.rename(columns=lambda c: "Score" if str(c).startswith("Score") else c)      # "Score (0 / 0.5 / 1)" -> "Score"
        df = df[df["Participant"].astype(str).str.fullmatch(r"P\d{2,}")]        # real participants only: skips EXAMPLE and the statement text
        return df.reset_index(drop=True)
    return sheet("SUS"), sheet("Task times"), sheet("Trust items")


def sus_summary(sus: pd.DataFrame) -> dict:
    q = [f"Q{i}" for i in range(1, 11)]
    rows = sus.dropna(subset=q)
    scores = [sus_score(r) for r in rows[q].astype(float).itertuples(index=False)]
    n = len(scores)
    if n == 0:
        return {"n": 0}
    mean = float(np.mean(scores))
    sd = float(np.std(scores, ddof=1)) if n > 1 else float("nan")
    ci = None
    if n > 1:
        from scipy import stats
        h = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
        ci = (mean - h, mean + h)
    return {"n": n, "mean": mean, "sd": sd, "ci": ci, "min": min(scores), "max": max(scores), "band": band(mean),
            "share_at_or_above_benchmark": sum(s >= BENCHMARK for s in scores) / n, "scores": scores}


def time_summary(times: pd.DataFrame) -> pd.DataFrame:
    t = times.dropna(subset=["Seconds"]).copy()
    t["Seconds"] = t["Seconds"].astype(float)
    t["Score"] = pd.to_numeric(t["Score"], errors="coerce")
    t["Done"] = t["Completed (Y/N)"].astype(str).str.upper().eq("Y")
    rows = []
    for task in sorted(t["Task"].unique()):
        r = {"task": task}
        for tool in ("Excel", "System"):
            g = t[(t["Task"] == task) & (t["Tool"] == tool)]
            r[f"n_{tool}"] = len(g)
            r[f"median_s_{tool}"] = float(g["Seconds"].median()) if len(g) else np.nan
            r[f"mean_s_{tool}"] = float(g["Seconds"].mean()) if len(g) else np.nan
            r[f"score_{tool}"] = float(g["Score"].mean()) if g["Score"].notna().any() else np.nan
            r[f"completed_{tool}"] = float(g["Done"].mean()) if len(g) else np.nan
        r["ratio_of_medians"] = r["median_s_Excel"] / r["median_s_System"] if r["median_s_System"] else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def paired_totals(times: pd.DataFrame, tasks=CORE):
    """Each participant's total seconds over the core tasks with each tool (only participants with every core task timed in both)."""
    t = times.dropna(subset=["Seconds"]).copy()
    t = t[t["Task"].isin(tasks)]
    tot = t.pivot_table(index="Participant", columns="Tool", values="Seconds", aggfunc="sum")
    cnt = t.pivot_table(index="Participant", columns="Tool", values="Seconds", aggfunc="count")
    ok = cnt.index[(cnt.get("Excel", 0) == len(tasks)) & (cnt.get("System", 0) == len(tasks))] if {"Excel", "System"} <= set(cnt.columns) else []
    return tot.loc[ok] if len(ok) else pd.DataFrame(columns=["Excel", "System"])


def paired_test(tot: pd.DataFrame, min_n: int = 6) -> dict:
    n = len(tot)
    out = {"n": n}
    if n == 0:
        return out
    diff = tot["Excel"] - tot["System"]
    out.update(median_excel=float(tot["Excel"].median()), median_system=float(tot["System"].median()),
               median_saving_s=float(diff.median()), faster_with_system=int((diff > 0).sum()))
    if n >= min_n and (diff != 0).any():
        from scipy import stats
        stat = stats.wilcoxon(tot["Excel"], tot["System"])
        out["wilcoxon_p"] = float(stat.pvalue)
        out["effect_r"] = float(abs(stats.norm.isf(stat.pvalue / 2)) / math.sqrt(n)) if 0 < stat.pvalue < 1 else None
    else:
        out["wilcoxon_p"] = None
    return out


def trust_summary(trust: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in trust.columns if str(c).startswith("T") and str(c)[1:].isdigit()]
    rows = []
    for c in cols:
        v = pd.to_numeric(trust[c], errors="coerce").dropna()
        if len(v):
            rows.append({"item": c, "n": len(v), "mean": float(v.mean()), "agree_pct": float((v >= 4).mean())})
    return pd.DataFrame(rows)


def fmt(df, cols, names):
    head = "| " + " | ".join(names) + " |\n|" + "---|" * len(names) + "\n"
    body = ""
    for _, r in df.iterrows():
        body += "| " + " | ".join("" if (isinstance(r[c], float) and np.isnan(r[c])) else (f"{r[c]:.2f}" if isinstance(r[c], float) else str(r[c])) for c in cols) + " |\n"
    return head + body


def report(sus, times, trust) -> str:
    s, ts, pt = sus_summary(sus), time_summary(times), paired_test(paired_totals(times))
    L = ["# Evaluation results", "", "Generated by scripts/analyze_evaluation.py. Small samples: read as descriptive.", ""]
    L += ["## Time and accuracy by task", "",
          fmt(ts, ["task", "n_Excel", "median_s_Excel", "n_System", "median_s_System", "ratio_of_medians", "score_Excel", "score_System", "completed_Excel", "completed_System"],
              ["Task", "n Excel", "Median s Excel", "n System", "Median s System", "Ratio (Excel / System)", "Mean score Excel", "Mean score System", "Completed Excel", "Completed System"]),
          "Ratio above 1 means the system took less time. Scores come from the facilitator answer key.", ""]
    L += ["## Total time over the core tasks (paired by participant)", ""]
    if pt["n"] == 0:
        L += ["No participant has every core task timed with both tools yet.", ""]
    else:
        L += [f"- Participants with complete data: {pt['n']}",
              f"- Median total, Excel: {pt['median_excel']:.0f} s; System: {pt['median_system']:.0f} s",
              f"- Median saving per participant: {pt['median_saving_s']:.0f} s; faster with the system: {pt['faster_with_system']} of {pt['n']}"]
        if pt.get("wilcoxon_p") is not None:
            L += [f"- Wilcoxon signed-rank test: p = {pt['wilcoxon_p']:.4f}" + (f", effect size r = {pt['effect_r']:.2f}" if pt.get("effect_r") else "")]
        else:
            L += ["- Too few participants for a significance test (needs at least 6); report the descriptive figures only."]
        L += [""]
    L += ["## System Usability Scale", ""]
    if s["n"] == 0:
        L += ["No complete SUS responses yet.", ""]
    else:
        L += [f"- Participants: {s['n']}", f"- Mean: {s['mean']:.1f}" + (f" (SD {s['sd']:.1f})" if s['n'] > 1 else ""),
              (f"- 95% confidence interval: {s['ci'][0]:.1f} to {s['ci'][1]:.1f}" if s["ci"] else "- Confidence interval: needs at least 2 participants"),
              f"- Range: {s['min']:.1f} to {s['max']:.1f}", f"- Adjective band of the mean: {s['band']}",
              f"- At or above the benchmark of {BENCHMARK:.0f}: {s['share_at_or_above_benchmark']:.0%}", ""]
    tr = trust_summary(trust)
    if len(tr):
        L += ["## Extra items (1 to 5)", "", fmt(tr, ["item", "n", "mean", "agree_pct"], ["Item", "n", "Mean", "Agree or strongly agree (share)"]), ""]
    return "\n".join(L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="docs/evaluation/evaluation_workbook.xlsx")
    ap.add_argument("--out", default="evaluation_results.md")
    a = ap.parse_args()
    text = report(*load(a.file))
    Path(a.out).write_text(text)
    sys.stdout.write(text)
