"""
Star-shaped link charts: the selected number and/or account in the centre, its most frequent contacts
(blue, C01...) and money counterparties (green, A01...) around it. Numbers can be masked as aliases.
"""
from __future__ import annotations

import io
import math

import pandas as pd
from matplotlib.figure import Figure

CALL, MONEY = ("#d9e8f5", "#1f4e79"), ("#dcefdc", "#2e6b34")


def _rank(counts: pd.DataFrame, prefix: str, n: int) -> pd.DataFrame:
    counts = counts.sort_values(["records", "number"], ascending=[False, True]).head(n).reset_index(drop=True)
    counts.insert(0, "alias", [f"{prefix}{i:02d}" for i in range(1, len(counts) + 1)])
    return counts


def top_callers(cdr: pd.DataFrame, msisdn: str, n: int = 10) -> pd.DataFrame:
    """Numbers in contact with `msisdn` in either direction (voice and SMS), ranked by total records.
    Columns: alias, number, records, incoming, outgoing."""
    inn = cdr[(cdr["b_number"] == msisdn) & (cdr["a_number"] != msisdn)]["a_number"].value_counts()
    out = cdr[(cdr["a_number"] == msisdn) & (cdr["b_number"] != msisdn)]["b_number"].value_counts()
    counts = pd.concat([inn.rename("incoming"), out.rename("outgoing")], axis=1).fillna(0).astype(int)
    counts["records"] = counts["incoming"] + counts["outgoing"]
    counts = counts.rename_axis("number").reset_index()[["number", "records", "incoming", "outgoing"]]
    return _rank(counts, "C", n)


def top_partners(txn: pd.DataFrame, account: str, n: int = 10) -> pd.DataFrame:
    """Accounts that sent money to or received it from `account`. Columns: alias, number, records, amount."""
    out = txn[(txn["sender_account"] == account) & (txn["beneficiary_account"] != account)]
    inn = txn[(txn["beneficiary_account"] == account) & (txn["sender_account"] != account)]
    both = pd.concat([out.rename(columns={"beneficiary_account": "number"})[["number", "amount_ngn"]],
                      inn.rename(columns={"sender_account": "number"})[["number", "amount_ngn"]]])
    counts = both.groupby("number")["amount_ngn"].agg(records="size", amount="sum").reset_index()
    return _rank(counts, "A", n)


def link_chart_png(callers: pd.DataFrame | None = None, msisdn: str = "", masked: bool = True,
                   partners: pd.DataFrame | None = None, account: str = "") -> bytes:
    nodes, top_c, top_m = [], 1, 1
    if callers is not None and len(callers):
        top_c = callers["records"].max()
        nodes += [(r.alias if masked else r.number, f"{r.records} records\n{r.incoming} in, {r.outgoing} out", r.records / top_c, CALL)
                  for r in callers.itertuples()]
    if partners is not None and len(partners):
        top_m = partners["records"].max()
        nodes += [(r.alias if masked else r.number[-22:], f"{r.records} txns\nNGN {r.amount:,.0f}", r.records / top_m,
                   MONEY) for r in partners.itertuples()]
    both = bool(msisdn and account)
    title = ("Calls and Money" if both else "CDR Link Analysis" if msisdn else "Transaction Link Analysis")
    centre = "SUBSCRIBER" if msisdn else "ACCOUNT"
    detail = "(masked)" if masked else "\n".join(x for x in (msisdn, account) if x)

    fig = Figure(figsize=(10.8, 7.8), dpi=120)
    ax = fig.add_axes([0, 0.1, 1, 0.83])
    ax.set_xlim(-1.35, 1.35)
    ax.set_ylim(-1.15, 1.15)
    ax.axis("off")
    fig.suptitle(f"{title}: {centre.title()} and Top Contacts", fontsize=15, fontweight="bold")
    for i, (name, text, weight, (fill, edge)) in enumerate(nodes):
        angle = math.pi / 2 + 2 * math.pi * i / len(nodes)  # first at the top, then anticlockwise
        x, y = 1.18 * math.cos(angle), 0.98 * math.sin(angle)
        r = 0.55 if len(nodes) <= 10 else (0.5, 0.72)[i % 2]  # stagger labels on crowded charts
        ax.plot([0, x], [0, y], color="#a7b1b9", lw=1 + 4 * weight, zorder=1)
        ax.text(r * x, r * y, text, ha="center", va="center", fontsize=7.5, zorder=2,
                bbox=dict(boxstyle="round", fc="white", ec="#a7b1b9"))
        ax.scatter(x, y, s=1200 if masked else 700, c=fill, edgecolors=edge, zorder=3)
        ax.text(x, y, name, ha="center", va="center", zorder=4, fontsize=9.5 if masked else 6.8, fontweight="bold")
    ax.scatter(0, 0, s=4200, c="#1f4e79", zorder=3)
    ax.text(0, 0, f"{centre}\n{detail}", color="white", ha="center", va="center", fontsize=8,
            fontweight="bold", zorder=4)
    notes = []
    if msisdn:
        notes.append("Blue: numbers in contact with the subscriber, both directions (in = to subscriber, out = from subscriber).")
    if account:
        notes.append("Green: accounts that sent or received money (transfer count and total).")
    if both:
        notes.append("Number and account are shown together by selection; this does not show they share an owner.")
    notes.append("Line weight = number of records, compared within its colour. Not proof of relationship.")
    for i, note in enumerate(notes):
        fig.text(0.5, 0.085 - 0.022 * i, note, ha="center", fontsize=8)
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    return buf.getvalue()
