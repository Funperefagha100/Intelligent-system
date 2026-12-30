"""
Tiered matching with a score and a plain-language reason for every proposal.

Tiers (score is rounded to 3 d.p. before comparing):
    CONFIRMED     >= 0.85   exact identifier plus corroboration. Still reversible by the investigator.
    PROBABLE      >= 0.60   strong evidence, not conclusive
    NEEDS_REVIEW  >= 0.40   weak or conflicting evidence; shown only so a human can decide
Nothing below 0.40 is surfaced. Similar names or repeated contacts never confirm anything on their own.

Three detectors
  1. match_handsets    MSISDN <-> MSISDN  same IMEI (handset) on two numbers, e.g. SIM swap
  2. match_accounts    ACCOUNT <-> ACCOUNT  similar holder names, corroborated by shared counterparties
                       (name evidence alone scores < 0.40 and is never shown; capped below CONFIRMED)
  3. detect_number_reuse  FLAG on an MSISDN registered to different subscribers over time, with a
                       behaviour change. The number must NOT be merged across that date.

run_matching() keeps every pair an investigator already accepted or rejected.
"""
from __future__ import annotations

import re
from collections import defaultdict

import pandas as pd
from rapidfuzz import fuzz

from app.core.audit import log_action
from app.matching.entities import build_entities, entity_ids

TIERS = (("CONFIRMED", 0.85), ("PROBABLE", 0.60), ("NEEDS_REVIEW", 0.40))
MAX_NUMBERS_PER_IMEI = 4          # a handset seen on more numbers than this looks shared; skipped
NAME_MIN = 0.85                   # minimum name similarity to consider two holders
ACCOUNT_SCORE_CAP = 0.84          # name-based matches can never reach CONFIRMED
REUSE_FLAG_MIN = 0.60


def tier_for(score: float):
    score = round(score, 3)
    for name, cut in TIERS:
        if score >= cut:
            return name
    return None


# ------------------------------------------------------------------ names
def _tokens(name: str):
    return re.findall(r"[a-z]+", str(name).lower())


def name_similarity(a: str, b: str) -> float:
    """0..1. Ignores case, punctuation and word order; an initial ('M. Bello') matches a full
    first name but the result is capped at 0.90 because an initial proves little."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    used_initial = False

    def expand(x, y):
        nonlocal used_initial
        out = []
        for t in x:
            if len(t) == 1:
                m = [u for u in y if len(u) > 1 and u.startswith(t)]
                if m:
                    used_initial = True
                    out.append(m[0])
                    continue
            out.append(t)
        return out

    ta2, tb2 = expand(ta, tb), expand(tb, ta)
    sim = fuzz.token_sort_ratio(" ".join(ta2), " ".join(tb2)) / 100
    return min(sim, 0.90) if used_initial else sim


def _jaccard(a: set, b: set) -> float:
    u = a | b
    return len(a & b) / len(u) if u else 0.0


# ------------------------------------------------------------------ data loading
def _load(conn, case_id):
    cdr = pd.read_sql_query("SELECT a_number, b_number, start_time, imei FROM cdr_records WHERE case_id=?",
                            conn, params=(case_id,))
    regs = pd.read_sql_query("SELECT msisdn, subscriber_name, valid_from, valid_to FROM subscriber_registrations "
                             "WHERE case_id=?", conn, params=(case_id,))
    return cdr, regs


def _contacts(cdr: pd.DataFrame) -> dict:
    pairs = cdr[["a_number", "b_number"]].drop_duplicates()
    out = defaultdict(set)
    for a, b in pairs.itertuples(index=False, name=None):
        out[a].add(b)
        out[b].add(a)
    return out


# ------------------------------------------------------------------ 1. same handset, different numbers
def match_handsets(cdr, regs, ent_ids) -> list:
    contacts = _contacts(cdr)
    names = regs.groupby("msisdn")["subscriber_name"].apply(list).to_dict() if len(regs) else {}
    use = (cdr.dropna(subset=["imei"]).groupby(["imei", "a_number"])
           .agg(first=("start_time", "min"), last=("start_time", "max"), n=("start_time", "size")).reset_index())
    out = []
    for imei, g in use.groupby("imei"):
        if len(g) < 2 or len(g) > MAX_NUMBERS_PER_IMEI:
            continue
        rows = g.sort_values("first").to_dict("records")
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                A, B = rows[i], rows[j]
                na, nb = A["a_number"], B["a_number"]
                if na not in ent_ids or nb not in ent_ids:
                    continue
                score, parts = 0.55, [f"same handset (IMEI ...{imei[-4:]}) seen on both numbers"]
                if A["last"] <= B["first"]:
                    score += 0.20
                    gap = (pd.Timestamp(B["first"]) - pd.Timestamp(A["last"])).days
                    parts.append(f"used one after the other (no overlap; {gap} day gap, "
                                 f"{A['last'][:10]} to {B['first'][:10]})")
                else:
                    parts.append("the two numbers were used on this handset at overlapping times (dual SIM or shared phone)")
                ca, cb = contacts.get(na, set()) - {na, nb}, contacts.get(nb, set()) - {na, nb}
                jac = _jaccard(ca, cb)
                score += 0.15 * min(1.0, jac / 0.25)
                if jac > 0:
                    parts.append(f"{len(ca & cb)} shared contact(s) ({jac:.0%} overlap)")
                else:
                    parts.append("no contacts in common")
                sims = [name_similarity(x, y) for x in names.get(na, []) for y in names.get(nb, [])]
                if sims and max(sims) >= 0.80:
                    score += 0.10 * max(sims)
                    parts.append(f"registered names similar ({max(sims):.0%})")
                score = round(score, 3)
                tier = tier_for(score)
                if tier:
                    out.append({"entity_a": ent_ids[na], "entity_b": ent_ids[nb], "tier": tier, "score": score,
                                "reason": "; ".join(parts), "kind": "HANDSET"})
    return out


# ------------------------------------------------------------------ 2. account holders
def match_accounts(conn, case_id, ent_ids) -> list:
    acc = pd.read_sql_query("SELECT account_number, bank, holder_name FROM accounts WHERE case_id=?",
                            conn, params=(case_id,))
    tx = pd.read_sql_query("SELECT DISTINCT sender_account, beneficiary_account FROM transactions WHERE case_id=?",
                           conn, params=(case_id,))
    cp, direct = defaultdict(set), set()
    for s, b in tx.itertuples(index=False, name=None):
        cp[s].add(b)
        cp[b].add(s)
        direct.add((s, b))
    acc = acc[acc["holder_name"].fillna("").str.strip() != ""].reset_index(drop=True)

    buckets = defaultdict(set)                      # block on 3-letter name prefixes to avoid all-pairs
    for i, name in enumerate(acc["holder_name"]):
        for t in _tokens(name):
            buckets[t[:3]].add(i)
    seen, out = set(), []
    for members in buckets.values():
        members = sorted(members)
        for x in range(len(members)):
            for y in range(x + 1, len(members)):
                i, j = members[x], members[y]
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                A, B = acc.iloc[i], acc.iloc[j]
                xa, xb = A["account_number"], B["account_number"]
                if xa == xb or xa not in ent_ids or xb not in ent_ids:
                    continue
                sim = name_similarity(A["holder_name"], B["holder_name"])
                if sim < NAME_MIN:
                    continue
                sa, sb = cp.get(xa, set()) - {xa, xb}, cp.get(xb, set()) - {xa, xb}
                jac = _jaccard(sa, sb)
                is_direct = (xa, xb) in direct or (xb, xa) in direct
                if jac == 0 and not is_direct:
                    continue                                   # a name alone is never enough
                score = min(ACCOUNT_SCORE_CAP, 0.30 * sim + 0.45 * min(1.0, jac / 0.30) + (0.10 if is_direct else 0))
                score = round(score, 3)
                tier = tier_for(score)
                if not tier:
                    continue
                parts = [f"holder names similar ('{A['holder_name']}' / '{B['holder_name']}', {sim:.0%})",
                         f"{len(sa & sb)} shared counterparty(ies) ({jac:.0%} overlap)"]
                if is_direct:
                    parts.append("money moved directly between the two accounts")
                parts.append(f"banks: {A['bank']} / {B['bank']}")
                lo, hi = sorted((ent_ids[xa], ent_ids[xb]))
                out.append({"entity_a": lo, "entity_b": hi, "tier": tier, "score": score,
                            "reason": "; ".join(parts), "kind": "ACCOUNT_HOLDER"})
    return out


# ------------------------------------------------------------------ 3. number reused by another subscriber
def detect_number_reuse(cdr, regs, ent_ids) -> list:
    out = []
    a_side = cdr[["a_number", "b_number", "start_time", "imei"]]
    for msisdn, g in regs.groupby("msisdn"):
        g = g.sort_values("valid_from").reset_index(drop=True)
        for k in range(len(g) - 1):
            r1, r2 = g.iloc[k], g.iloc[k + 1]
            if name_similarity(r1["subscriber_name"], r2["subscriber_name"]) >= 0.60 or msisdn not in ent_ids:
                continue
            change = str(r2["valid_from"])
            out_calls = a_side[a_side.a_number == msisdn][["b_number", "start_time", "imei"]]
            in_calls = (a_side[a_side.b_number == msisdn][["a_number", "start_time"]]
                        .rename(columns={"a_number": "b_number"}).assign(imei=None))
            mine = pd.concat([out_calls, in_calls], ignore_index=True)   # counterpart + time, both directions
            before, after = mine[mine.start_time < change], mine[mine.start_time >= change]
            score, parts = 0.50, [f"registered to '{r1['subscriber_name']}' until {change} and then to "
                                  f"'{r2['subscriber_name']}'"]
            cb, ca = set(before["b_number"]), set(after["b_number"])
            if len(cb) >= 3 and len(ca) >= 3:
                jac = _jaccard(cb, ca)
                score += 0.30 * (1 - jac)
                parts.append(f"contacts before and after the change overlap by only {jac:.0%}")
            ib, ia = set(before["imei"].dropna()), set(after["imei"].dropna())
            if ib and ia and not (ib & ia):
                score += 0.20
                parts.append("the handset (IMEI) changed at the same time")
            score = round(score, 3)
            if score >= REUSE_FLAG_MIN:
                out.append({"entity_id": ent_ids[msisdn], "score": score, "kind": "NUMBER_REUSED",
                            "details": "; ".join(parts) + ". Do not merge activity on this number across the change date."})
    return out


# ------------------------------------------------------------------ orchestration
def run_matching(conn, case_id: int, user_id: int | None = None) -> dict:
    build_entities(conn, case_id)
    msisdn, account = entity_ids(conn, case_id, "MSISDN"), entity_ids(conn, case_id, "ACCOUNT")
    cdr, regs = _load(conn, case_id)

    cands = match_handsets(cdr, regs, msisdn) + match_accounts(conn, case_id, account)
    flags = detect_number_reuse(cdr, regs, msisdn)

    reviewed = {tuple(sorted((r[0], r[1]))) for r in conn.execute(
        "SELECT entity_a, entity_b FROM match_candidates WHERE case_id=? AND status!='pending'", (case_id,))}
    kept = [c for c in cands if tuple(sorted((c["entity_a"], c["entity_b"]))) not in reviewed]
    with conn:
        conn.execute("DELETE FROM match_candidates WHERE case_id=? AND status='pending'", (case_id,))
        conn.executemany(
            "INSERT INTO match_candidates (case_id, entity_a, entity_b, tier, score, reason) VALUES (?,?,?,?,?,?)",
            [(case_id, c["entity_a"], c["entity_b"], c["tier"], c["score"], c["reason"]) for c in kept])
        conn.execute("DELETE FROM flags WHERE case_id=? AND flag_type='NUMBER_REUSED' AND review_status='unreviewed'",
                     (case_id,))
        conn.executemany(
            "INSERT INTO flags (case_id, flag_type, entity_id, score, details) VALUES (?,?,?,?,?)",
            [(case_id, "NUMBER_REUSED", f["entity_id"], f["score"], f["details"]) for f in flags])
        by_tier = {t: sum(1 for c in kept if c["tier"] == t) for t, _ in TIERS}
        log_action(conn, user_id, case_id, "run_matching",
                   f"{len(kept)} candidates {by_tier}; {len(flags)} number-reuse flags")
    return {"candidates": len(kept), "by_tier": by_tier, "number_reuse_flags": len(flags),
            "kept_reviewed_pairs": len(reviewed)}


def review_match(conn, match_id: int, user_id: int, accept: bool) -> None:
    """Investigator decision on one proposed match (kept across re-runs)."""
    with conn:
        row = conn.execute("SELECT case_id FROM match_candidates WHERE match_id=?", (match_id,)).fetchone()
        conn.execute("UPDATE match_candidates SET status=?, reviewed_by=?, reviewed_at=datetime('now') "
                     "WHERE match_id=?", ("accepted" if accept else "rejected", user_id, match_id))
        log_action(conn, user_id, row["case_id"], "verify_match", f"match {match_id}: {'accepted' if accept else 'rejected'}")


def reset_match(conn, match_id: int, user_id: int) -> None:
    """Undo an accept/reject: the pair goes back to the review queue."""
    with conn:
        row = conn.execute("SELECT case_id FROM match_candidates WHERE match_id=?", (match_id,)).fetchone()
        conn.execute("UPDATE match_candidates SET status='pending', reviewed_by=NULL, reviewed_at=NULL WHERE match_id=?",
                     (match_id,))
        log_action(conn, user_id, row["case_id"], "verify_match", f"match {match_id}: returned to review")
