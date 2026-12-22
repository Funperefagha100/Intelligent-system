"""
Build one set of evaluation tasks from a synthetic dataset: a participant sheet (no answers) and a
facilitator answer key. Answers are computed independently of the application with plain pandas, so
the system is checked against something other than its own output.

    python scripts/generate_data.py --seed 42 --out data/evalA
    python scripts/generate_data.py --seed 43 --out data/evalB
    python scripts/make_evaluation_tasks.py --root data/evalA --label A --out docs/evaluation
    python scripts/make_evaluation_tasks.py --root data/evalB --label B --out docs/evaluation

Set A and set B use different data of the same kind, so each participant can do one set with a
spreadsheet and the other with the system without learning the answers.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

THRESHOLD = 5_000_000


def _secs(s):
    return ((s - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)).to_numpy("int64")


def window_max(times, win_s):
    """Largest number of events inside any window of win_s seconds, and where it starts (two pointers)."""
    t = np.sort(times)
    best, best_i, j = 0, 0, 0
    for i in range(len(t)):
        while t[i] - t[j] > win_s:
            j += 1
        if i - j + 1 > best:
            best, best_i = i - j + 1, j
    return best, (t[best_i] if len(t) else 0)


def load(root):
    d = Path(root) / "data"
    cdr = pd.read_csv(d / "cdr_clean.csv", dtype=str)
    cdr["time"] = pd.to_datetime(cdr["start_time"])
    txn = pd.read_csv(d / "transactions_clean.csv", dtype=str)
    txn["amount"] = txn["amount_ngn"].astype(float)
    txn["time"] = pd.to_datetime(txn["txn_time"])
    return (cdr, txn, pd.read_csv(d / "kyc_links.csv", dtype=str), pd.read_csv(d / "cell_sites.csv", dtype=str),
            json.loads((Path(root) / "eval" / "answer_key.json").read_text()),
            json.loads((Path(root) / "eval" / "messy_log.json").read_text()))


def contacts(cdr, x):
    both = pd.concat([cdr.loc[cdr.a_number == x, "b_number"], cdr.loc[cdr.b_number == x, "a_number"]])
    return both.value_counts()


def find_bursts(cdr, min_calls=20):
    lo = np.where(cdr.a_number < cdr.b_number, cdr.a_number, cdr.b_number)
    hi = np.where(cdr.a_number < cdr.b_number, cdr.b_number, cdr.a_number)
    out = []
    for (a, b), g in cdr.assign(lo=lo, hi=hi).groupby(["lo", "hi"]):
        if len(g) >= min_calls:
            n, start = window_max(_secs(g["time"]), 86400)
            if n >= min_calls:
                out.append((a, b, n, pd.Timestamp(start, unit="s")))
    return out


def find_structuring(txn, min_txns=3):
    band = txn[(txn.amount >= 0.9 * THRESHOLD) & (txn.amount < THRESHOLD)]
    out = []
    for (s, b), g in band.groupby(["sender_account", "beneficiary_account"]):
        n, start = window_max(_secs(g["time"]), 72 * 3600)
        if n >= min_txns:
            out.append((s, b, n, pd.Timestamp(start, unit="s")))
    return out


def co_days(cdr, x, y, minutes=30):
    ev = cdr.dropna(subset=["cell_site_id"])
    a, b = ev[ev.a_number == x][["time", "cell_site_id"]], ev[ev.a_number == y][["time", "cell_site_id"]]
    m = a.merge(b, on="cell_site_id", suffixes=("_x", "_y"))
    m = m[(m.time_x - m.time_y).abs() <= pd.Timedelta(minutes=minutes)]
    return int(m[["time_x", "time_y"]].min(axis=1).dt.date.nunique())


def build(root, label):
    cdr, txn, kyc, sites, key, log = load(root)
    net = key["networks"][0]["members"]
    boss = next(m for m in net if m["role"] == "boss")
    handlers = [m for m in net if m["role"] == "handler"]
    X, Y = boss["msisdns"][0], handlers[0]["msisdns"][0]
    ans, text = {}, {}

    # T1 data preparation
    rows = log["cdr_messy"]["source_rows"]
    blanks = log["cdr_messy"]["rows_with_blank_b_number"]
    ans["T1"] = rows - blanks
    text["T1"] = ("Open cdr_messy.csv. Remove exact duplicate rows and any row with no B-number (called number). "
                  "How many usable records remain?")
    # T2 top contacts
    c = contacts(cdr, X)
    ans["T2"] = list(zip(c.index[:3], c.iloc[:3]))
    text["T2"] = (f"Which 3 numbers are most often in contact with {X} (calls and SMS, either direction, counted together)? "
                  "Numbers may be written in different formats in the file.")
    # T3 shared contacts
    members = [m["msisdns"][0] for m in net]
    def n_shared(a, b):
        return len((set(contacts(cdr, a).index) & set(contacts(cdr, b).index)) - {a, b})
    pairs = [(X, m) for m in members if m != X] + [(a, b) for i, a in enumerate(members) for b in members[i + 1:] if a != X]
    pair = next(((a, b) for a, b in pairs if 2 <= n_shared(a, b) <= 6), max(pairs, key=lambda ab: n_shared(*ab)))   # a real, comparable answer
    ans["T3"] = n_shared(*pair)
    text["T3"] = f"How many different numbers have been in contact with both {pair[0]} and {pair[1]}?"
    # T4 bursts
    bursts = find_bursts(cdr)
    ans["T4"] = bursts
    text["T4"] = ("List every pair of numbers with 20 or more calls/SMS between them within any single 24-hour period. "
                  "Give both numbers and the date.")
    # T5 follow the money (a trail whose accounts chain without breaks)
    trails = [s for s in key["scenarios"] if s["type"] == "MULTI_HOP_TRAIL"]
    trail = next((t for t in trails if all(a["beneficiary_account"] == b["sender_account"] for a, b in zip(t["hops"], t["hops"][1:]))), trails[0])
    h0 = trail["hops"][0]
    ans["T5"] = (trail["hops"][-1]["beneficiary_account"], len(trail["hops"]))
    text["T5"] = (f"On {h0['txn_time'][:16]}, account {h0['sender_account']} sent NGN {float(h0['amount_ngn']):,.0f} to account "
                  f"{h0['beneficiary_account']}. Follow that money forward: each next transfer leaves the receiving account within "
                  "72 hours and passes on most of the amount (smaller payments are not part of the chain). Which account does it end at, "
                  "and how many transfers does it take (including the first)?")
    # T6 structuring
    struct = find_structuring(txn)
    ans["T6"] = struct
    text["T6"] = ("Some accounts received repeated transfers just under NGN 5,000,000 (between NGN 4,500,000 and NGN 5,000,000), at least 3 "
                  "within 72 hours. Name the sending and receiving account for each such pattern.")
    # T7 (extended) phone <-> account via KYC, then counterparties
    kmap = dict(zip(kyc.account_number, kyc.msisdn))
    def counterparties(acct):
        return pd.concat([txn.loc[txn.sender_account == acct, "beneficiary_account"],
                          txn.loc[txn.beneficiary_account == acct, "sender_account"]]).value_counts()

    def clear_top2(cp):
        return len(cp) >= 2 and (len(cp) == 2 or cp.iloc[1] > cp.iloc[2]) and cp.iloc[0] >= cp.iloc[1]

    candidates = [m for m in net + [p for n in key["networks"][1:] for p in n["members"]]
                  if m["accounts"] and kmap.get(m["accounts"][0]) == m["msisdns"][-1]]
    pick = next((m for m in candidates if clear_top2(counterparties(m["accounts"][0]))), candidates[0])
    acct = pick["accounts"][0]
    cp = counterparties(acct)
    ans["T7"] = (acct, list(zip(cp.index[:2], cp.iloc[:2])))
    text["T7"] = (f"Use kyc_links.csv. Which bank account is linked to number {pick['msisdns'][-1]}? Then name the 2 accounts that "
                  "account exchanged the most transfers with (either direction, counted together).")
    # T8 (extended) location and co-location
    xs = boss["msisdns"][0]
    scored = sorted(((co_days(cdr, xs, m["msisdns"][0]), m["msisdns"][0]) for m in net if m["msisdns"][0] != xs), reverse=True)
    best = scored[0] if scored else (0, Y)
    Y8 = best[1]
    ev = cdr.dropna(subset=["cell_site_id"])
    ev = ev[ev.a_number == xs].merge(sites[["site_id", "area"]], left_on="cell_site_id", right_on="site_id")
    area_counts = ev["area"].value_counts()
    ans["T8"] = (area_counts.index[0], round(float(area_counts.iloc[0] / area_counts.sum()), 2), best[0], Y8)
    text["T8"] = (f"Use cell_sites.csv. In which area (city) was {xs} mainly used (calls it started)? On how many different days was "
                  f"{xs} at the same cell site as {Y8} within 30 minutes of each other?")
    return ans, text, key


def fmt_answers(label, ans, key):
    key_bursts = {frozenset(s["numbers"]) for s in key["scenarios"] if s["type"] == "CALL_BURST_BEFORE_TRANSFER"}
    found = {frozenset((a, b)) for a, b, _, _ in ans["T4"]}
    key_struct = {(d["sender_account"], d["beneficiary_account"]) for s in key["scenarios"] if s["type"] == "STRUCTURING" for d in s["deposits"]}
    found_s = {(s, b) for s, b, _, _ in ans["T6"]}
    L = [f"# Facilitator answer key, Set {label}", "", "Do not show this to participants. Answers were computed with plain pandas from the "
         "clean files, then cross-checked against the generator's answer key.", ""]
    L += [f"**T1** usable records: **{ans['T1']:,}**. Rubric: exact = 1; within 1% = 0.5.", ""]
    L += ["**T2** top 3 contacts: " + "; ".join(f"{n} ({c})" for n, c in ans["T2"]) + ". Rubric: 3 correct = 1; 2 correct = 0.5.", ""]
    L += [f"**T3** shared contacts: **{ans['T3']}**. Rubric: exact = 1; within 10% = 0.5.", ""]
    L += ["**T4** bursts (pair, calls in the densest 24 h, start): " + "; ".join(f"{a} / {b} ({n}, {s:%Y-%m-%d %H:%M})" for a, b, n, s in ans["T4"]) +
          f". Cross-check with generator key: {'matches' if found == key_bursts else 'DIFFERS ' + str(found ^ key_bursts)}. "
          "Rubric: score = correct pairs / true pairs, minus 0.25 per wrong pair, not below 0.", ""]
    L += [f"**T5** final account **{ans['T5'][0]}**, **{ans['T5'][1]}** transfers. Rubric: account and count right = 1; account right only = 0.5.", ""]
    L += ["**T6** structuring pairs (sender / receiver, transfers, start): " + "; ".join(f"{s} / {b} ({n}, {t:%Y-%m-%d})" for s, b, n, t in ans["T6"]) +
          f". Cross-check with generator key: {'matches' if found_s == key_struct else 'DIFFERS ' + str(found_s ^ key_struct)}. Rubric as T4.", ""]
    L += [f"**T7** (extended) account **{ans['T7'][0]}**; top counterparties: " + "; ".join(f"{a} ({n})" for a, n in ans["T7"][1]) +
          ". Rubric: account right and both counterparties right = 1; account only = 0.5.", ""]
    L += [f"**T8** (extended) mainly used in **{ans['T8'][0]}** ({ans['T8'][1]:.0%} of located events); same site within 30 min as {ans['T8'][3]} on "
          f"**{ans['T8'][2]}** day(s). Rubric: area and days right = 1; area only = 0.5.", ""]
    L += ["Scoring notes: record 0 when a participant runs out of time with no answer. Partial answers get the partial score in the rubric. "
          "Note the time in seconds when the participant says 'done' or when the cap is reached."]
    return "\n".join(L) + "\n"


def fmt_tasks(label, text):
    L = [f"# Evaluation tasks, Set {label}", "",
         "Files: `cdr_messy.csv`, `transactions_messy.csv`, `kyc_links.csv`, `cell_sites.csv`, `accounts.csv`.", "",
         "Rules: work on your own; say **done** when you have an answer; you may stop a task and move on; each task has a time limit "
         "of 10 minutes. Tasks 1 to 6 are core; tasks 7 and 8 are used if time allows. All data is dummy data.", ""]
    for t in ("T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"):
        L += [f"## Task {t[1]}{' (extended)' if t in ('T7', 'T8') else ''}", "", text[t], "", "Answer: ______________________________", ""]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", default="docs/evaluation")
    a = ap.parse_args()
    ans, text, key = build(a.root, a.label)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"tasks_{a.label}.md").write_text(fmt_tasks(a.label, text))
    (out / f"answers_{a.label}.md").write_text(fmt_answers(a.label, ans, key))
    print(f"Wrote tasks_{a.label}.md and answers_{a.label}.md in {out}")
