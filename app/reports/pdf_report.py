"""
PDF case report for an investigator (ReportLab + matplotlib).

    path, report_id = build_report(conn, case_id, user, mode="COMBINED", numbers=[...], accounts=[...])

Contents: header and disclaimer, data sources (with file hashes), analysis of the selected numbers/accounts,
flags with explanations and review status, matches the investigator ACCEPTED (pending proposals are only
counted, never shown as links), the link graph, methods and limitations, a sign-off block.
Everything in it is a proposal for the investigator to examine. The report never states identity or guilt.
Helvetica cannot print the naira sign, so amounts appear as "NGN".
"""
from __future__ import annotations

import hashlib
import io
import uuid
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,  # noqa: E402
                                Table, TableStyle)

from app.analysis.anomalies import Params  # noqa: E402
from app.analysis.cdr_analysis import load_cdr, top_contacts  # noqa: E402
from app.analysis.financial_analysis import account_summary, follow_the_money, load_transactions  # noqa: E402
from app.analysis import geo  # noqa: E402
from app.analysis.link_chart import link_chart_png, top_callers, top_partners  # noqa: E402
from app.analysis.graph_builder import KIND_COLOR, PALETTE, build_graph, communities  # noqa: E402
from app.core import config  # noqa: E402
from app.core.audit import log_action  # noqa: E402

NOTICE = ("Prototype output for investigator review. Matches, graphs and flags are proposals. They do not "
          "establish identity, guilt or intent, and no decision should rest on this report alone.")
MAX_FLAGS, MAX_NODES_DRAWN = 40, 120

_ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=_ss["Heading1"], fontSize=17, spaceAfter=4)
H2 = ParagraphStyle("H2", parent=_ss["Heading2"], fontSize=12.5, spaceBefore=10, spaceAfter=4,
                    textColor=colors.HexColor("#1f3a5f"))
BODY = ParagraphStyle("B", parent=_ss["BodyText"], fontSize=9, leading=12)
SMALL = ParagraphStyle("S", parent=BODY, fontSize=7.8, leading=9.6)
CAP = ParagraphStyle("C", parent=BODY, fontSize=8, textColor=colors.HexColor("#555555"))
BOX = ParagraphStyle("Box", parent=BODY, backColor=colors.HexColor("#fff4e5"), borderColor=colors.HexColor("#f0b35a"),
                     borderWidth=0.6, borderPadding=5, spaceBefore=4, spaceAfter=6)
CENTER = ParagraphStyle("Ctr", parent=BODY, alignment=TA_CENTER)


def _t(text) -> str:
    """Escape for ReportLab and replace characters Helvetica cannot print."""
    return escape("" if text is None else str(text)).replace("\u20a6", "NGN ")


def P(text, style=BODY):
    return Paragraph(_t(text), style)


def _table(rows, widths, header=True):
    data = [[Paragraph(_t(c), SMALL) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#c8ccd2")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
             ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf3"))]
    t.setStyle(TableStyle(style))
    return t


# ------------------------------------------------------------------ sections
def _sources(conn, case_id, w):
    rows = [["File", "Type", "Rows", "Loaded", "Rejected", "Duplicates", "SHA-256 (first 16)", "Uploaded"]]
    import json
    for f in conn.execute("SELECT * FROM source_files WHERE case_id=? ORDER BY file_id", (case_id,)):
        s = json.loads(f["validation_notes"] or "{}").get("summary", {})
        rows.append([f["original_name"], f["file_type"], f"{f['row_count']:,}", f"{s.get('rows_clean', 0):,}",
                     f"{s.get('rows_rejected', 0):,}", f"{s.get('duplicates_removed', 0):,}", f["sha256"][:16],
                     f["uploaded_at"][:16]])
    if len(rows) == 1:
        return [P("No files have been uploaded to this case.")]
    return [_table(rows, [w * x for x in (.22, .12, .08, .08, .09, .1, .19, .12)]),
            P("Original files are stored encrypted and unchanged; the hash lets anyone verify a file against this report.", CAP)]


def _calls(conn, case_id, numbers, w):
    out = []
    cdr = load_cdr(conn, case_id, numbers)
    for num in numbers[:10]:
        tc = top_contacts(cdr, num, 8)
        out.append(KeepTogether([P(f"Number {num}", ParagraphStyle("h3", parent=BODY, fontName="Helvetica-Bold", spaceBefore=4)),
                                 _table([["Contact", "Events", "Calls", "SMS", "Minutes", "First", "Last"]] +
                                        [[r.contact, int(r.events), int(r.voice_calls), int(r.sms), r.minutes,
                                          str(r.first)[:16], str(r.last)[:16]] for r in tc.itertuples()],
                                        [w * x for x in (.24, .08, .08, .08, .1, .21, .21)])
                                 if len(tc) else P("No call records for this number in the case.", CAP)]))
    if len(numbers) > 10:
        out.append(P(f"{len(numbers) - 10} more selected number(s) are not shown.", CAP))
    return out


def _locations(conn, case_id, numbers, w):
    sites = geo.load_sites(conn)
    if sites.empty:
        return [P("No cell-site reference data is loaded, so locations are not available.")]
    cdr = load_cdr(conn, case_id, numbers)
    out, rows = [], [["Number", "Located events", "Most frequent area", "Share", "Top sites (events)"]]
    for num in numbers[:10]:
        s = geo.location_summary(cdr, sites, num)
        area, share = geo.home_area(cdr, sites, num)
        top = ", ".join(f"{r.site_id} ({r.events})" for r in s.head(4).itertuples())
        rows.append([num, int(s["events"].sum()) if len(s) else 0, area or "-", f"{share:.0%}" if area else "-", top or "-"])
    out.append(_table(rows, [w * x for x in (.2, .12, .2, .09, .39)]))
    out.append(P("A cell site shows the area a tower serves, not an exact position. Only the number that started a call or "
                 "SMS has a location.", CAP))
    return out


def _money(conn, case_id, accounts, w):
    txn = load_transactions(conn, case_id)
    rows = [["Account", "Sent (n)", "Sent (NGN)", "Received (n)", "Received (NGN)", "Counterparties", "First", "Last"]]
    for a in accounts[:15]:
        s = account_summary(txn, a)
        rows.append([a, s["n_out"], f"{s['total_out']:,.0f}", s["n_in"], f"{s['total_in']:,.0f}", s["counterparties"],
                     str(s["first"])[:10] if s["first"] is not None else "", str(s["last"])[:10] if s["last"] is not None else ""])
    out = [_table(rows, [w * x for x in (.17, .09, .15, .1, .15, .12, .11, .11)])]
    for a in accounts[:3]:
        ft = follow_the_money(txn, a, max_hops=4, max_gap_hours=72).head(12)
        if len(ft):
            out.append(KeepTogether([P(f"Where money leaving {a} went (up to 4 hops, 72 h between hops)",
                                       ParagraphStyle("h3b", parent=BODY, fontName="Helvetica-Bold", spaceBefore=6)),
                                     _table([["Hop", "From", "To", "Amount (NGN)", "Time"]] +
                                            [[int(r.hop), r.sender, r.beneficiary, f"{r.amount_ngn:,.0f}", str(r.time)[:16]]
                                             for r in ft.itertuples()], [w * x for x in (.07, .24, .24, .2, .25)])]))
    return out


def _flags(conn, case_id, statuses, selection, w):
    rows = conn.execute("SELECT f.flag_type, f.score, f.details, f.review_status, e.value FROM flags f "
                        "LEFT JOIN entities e ON e.entity_id=f.entity_id WHERE f.case_id=? "
                        "ORDER BY CASE f.review_status WHEN 'relevant' THEN 0 WHEN 'unreviewed' THEN 1 ELSE 2 END, f.score DESC",
                        (case_id,)).fetchall()
    rows = [r for r in rows if r["review_status"] in statuses]
    if selection:
        rows = [r for r in rows if r["value"] in selection or any(s in (r["details"] or "") for s in selection)]
    if not rows:
        return [P("No flags match the chosen options.")]
    shown = rows[:MAX_FLAGS]
    out = [_table([["Type", "Score", "Status", "Explanation"]] +
                  [[r["flag_type"], f"{r['score'] or 0:.2f}", r["review_status"].replace("_", " "), r["details"]] for r in shown],
                  [w * x for x in (.16, .07, .12, .65)])]
    if len(rows) > MAX_FLAGS:
        out.append(P(f"{len(rows) - MAX_FLAGS} lower-scoring flag(s) are not shown.", CAP))
    out.append(P("A flag marks a pattern worth examining. 'unreviewed' means no investigator has assessed it yet.", CAP))
    return out


def _matches(conn, case_id, w):
    acc = conn.execute("SELECT m.tier, m.score, m.reason, ea.value a, eb.value b FROM match_candidates m "
                       "JOIN entities ea ON ea.entity_id=m.entity_a JOIN entities eb ON eb.entity_id=m.entity_b "
                       "WHERE m.case_id=? AND m.status='accepted' ORDER BY m.score DESC", (case_id,)).fetchall()
    pend = conn.execute("SELECT tier, COUNT(*) c FROM match_candidates WHERE case_id=? AND status='pending' GROUP BY tier",
                        (case_id,)).fetchall()
    out = []
    if acc:
        out.append(_table([["Linked", "Tier / score", "Evidence the system gave"]] +
                          [[f"{r['a']}  <->  {r['b']}", f"{r['tier']} {r['score']:.2f}", r["reason"]] for r in acc],
                          [w * x for x in (.34, .14, .52)]))
        out.append(P("Accepted by an investigator. Acceptance is a human decision recorded in the audit log.", CAP))
    else:
        out.append(P("No matches have been accepted by an investigator."))
    if pend:
        out.append(P("Proposals still awaiting review (not treated as links): "
                     + ", ".join(f"{r['tier']} {r['c']}" for r in pend) + ".", CAP))
    return out


def _link_charts(conn, case_id, numbers, accounts, masked, w):
    """One chart per selected number and account (first 3 of each), plus one combining the first of both."""
    cdr = load_cdr(conn, case_id, numbers) if numbers else None
    txn = load_transactions(conn, case_id) if accounts else None
    wanted = [(num, "") for num in numbers[:3]] + [("", acc) for acc in accounts[:3]]
    if numbers and accounts:
        wanted.insert(0, (numbers[0], accounts[0]))
    out = []
    for num, acc in wanted:
        n = 8 if num and acc else 10
        callers = top_callers(cdr, num, n) if num else None
        partners = top_partners(txn, acc, n) if acc else None
        tables = [t for t in (callers, partners) if t is not None and len(t)]
        if not tables:
            continue
        image = io.BytesIO(link_chart_png(callers, num, masked, partners, acc))
        out.append(KeepTogether([P("Selection: " + ", ".join(x for x in (num, acc) if x), CAP),
                                 Image(image, width=w, height=w * 7.8 / 10.8)]))
        if masked:
            out.append(_table([["Alias", "Number or account"]] +
                              [[r.alias, r.number] for t in tables for r in t.itertuples()], [w * .15, w * .85]))
    return out or [P("No calls or transfers to chart for this selection.", CAP)]


def _graph_image(conn, case_id, numbers, accounts, depth):
    G = build_graph(conn, case_id, numbers=numbers or None, accounts=accounts or None, depth=depth,
                    include_matches="accepted")
    if G.number_of_nodes() == 0:
        return None, "No links to draw for this selection."
    note = f"{G.number_of_nodes()} nodes, {G.number_of_edges()} links."
    if G.number_of_nodes() > MAX_NODES_DRAWN:
        keep = sorted(G.nodes, key=lambda n: -G.degree(n, weight="weight"))[:MAX_NODES_DRAWN]
        G = G.subgraph(keep).copy()
        note += f" Only the {MAX_NODES_DRAWN} best-connected nodes are drawn."
    comms = communities(G)
    cid = {n: i for i, c in enumerate(comms) for n in c}
    pos = nx.spring_layout(G, seed=42, weight="weight")
    fig, ax = plt.subplots(figsize=(7.4, 5.2), dpi=150)
    for typ, shape in (("number", "o"), ("account", "s")):
        nodes = [n for n in G if G.nodes[n]["type"] == typ]
        if nodes:
            nx.draw_networkx_nodes(G, pos, nodelist=nodes, node_shape=shape, ax=ax,
                                   node_color=[PALETTE[cid[n] % len(PALETTE)] for n in nodes],
                                   node_size=[40 + 12 * G.degree(n) for n in nodes],
                                   edgecolors=["#d32f2f" if G.nodes[n]["flags"] else "#555555" for n in nodes],
                                   linewidths=[2.2 if G.nodes[n]["flags"] else 0.5 for n in nodes])
    for u, v, e in G.edges(data=True):
        nx.draw_networkx_edges(G, pos, edgelist=[(u, v)], ax=ax, edge_color=KIND_COLOR[e["kinds"][0]], alpha=0.55,
                               width=0.4 + min(2.5, e["weight"] * 0.5),
                               style="dashed" if e["kinds"][0] in ("owns", "same_handset", "same_holder") else "solid")
    if G.number_of_nodes() <= 40:
        nx.draw_networkx_labels(G, pos, labels={n: n[-4:] for n in G}, font_size=5, ax=ax)
    ax.set_axis_off()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf, note + " Circle = phone number, square = account, colour = group, red outline = flagged, dashed = link or accepted match."


def _methods(w):
    p = Params()
    items = [
        "Uploads were validated, then phone numbers, dates, amounts and account numbers were standardized and exact duplicates removed. "
        "Rejected rows and merged duplicates are listed per file in the system with the reason.",
        "A phone number is treated as a number, not a person: numbers, SIMs, handsets and accounts are separate entities. "
        "Matches are tiered CONFIRMED (0.85 and above), PROBABLE (0.60 and above) and NEEDS REVIEW (0.40 and above); "
        "names alone never confirm a match, and nothing is treated as a link until an investigator accepts it.",
        f"Flag defaults: call burst = {p.burst_min_calls} or more calls/SMS between two numbers within {p.burst_window_h:g} hours; "
        f"structuring = {p.structuring_min_txns} or more transfers between {p.structuring_band:.0%} and 100% of a threshold "
        f"(illustrative default NGN {p.structuring_threshold:,.0f}) within {p.structuring_window_h:g} hours; pass-through = "
        f"amounts of at least NGN {p.passthrough_min_amount:,.0f} passed on ({p.passthrough_retention[0]:.0%}-{p.passthrough_retention[1]:.0%}) "
        f"within {p.passthrough_max_gap_h:g} hours across {p.passthrough_min_txns + 1}+ accounts; unusual profiles use an Isolation Forest. "
        "Thresholds can be changed by the investigator.",
    ]
    lim = ["Prototype validated on synthetic data only; real-world records are messier.",
           "International numbers and short codes are not recognised and are rejected rather than guessed.",
           "Dates written with slashes are read day-first. PDF inputs are not supported.",
           "Money moved between a person's own accounts can break a pass-through chain unless the accounts are linked.",
           "Community groups in the graph are statistical groupings, not confirmed organisations."]
    return ([P("Methods", H2)] + [P("- " + i) for i in items] + [P("Limitations", H2)] + [P("- " + i) for i in lim])


# ------------------------------------------------------------------ main entry
def build_report(conn, case_id: int, user: dict, *, mode: str = "COMBINED", numbers=None, accounts=None,
                 include_graph: bool = True, mask_charts: bool = True, flag_statuses=("relevant", "unreviewed"), graph_depth: int = 2,
                 out_dir=None):
    if mode not in ("CDR", "FINANCIAL", "COMBINED"):
        raise ValueError("mode must be CDR, FINANCIAL or COMBINED")
    numbers, accounts = list(numbers or []), list(accounts or [])
    if mode == "CDR":
        accounts = []
    if mode == "FINANCIAL":
        numbers = []
    case = conn.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
    now = datetime.now(timezone.utc)
    out_dir = Path(out_dir or config.REPORTS_DIR) / str(case_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{case['case_ref']}_{mode.lower()}_{now:%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.pdf"  # never overwrite

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=f"Report {case['case_ref']}", author=user["username"])
    w = A4[0] - 36 * mm
    sel = ", ".join(numbers + accounts) if (numbers or accounts) else "whole case"
    story = [P("Investigative Analysis Report", H1),
             _table([["Case", f"{case['case_ref']}: {case['title']}"], ["Status", case["status"]],
                     ["Analysis mode", {"CDR": "Call records", "FINANCIAL": "Financial records", "COMBINED": "Combined"}[mode]],
                     ["Selection", sel if len(sel) < 300 else sel[:297] + "..."],
                     ["Generated", f"{now:%Y-%m-%d %H:%M} UTC by {user['username']} ({user['role']})"]],
                    [w * .2, w * .8], header=False),
             Spacer(1, 4), P(NOTICE, BOX), P("1. Data sources", H2)]
    story += _sources(conn, case_id, w)
    n = 2
    if numbers:
        story += [P(f"{n}. Call records: selected numbers", H2)] + _calls(conn, case_id, numbers, w)
        n += 1
    if numbers:
        story += [P(f"{n}. Locations of the selected numbers (cell sites)", H2)] + _locations(conn, case_id, numbers, w)
        n += 1
    if accounts:
        story += [P(f"{n}. Financial records: selected accounts", H2)] + _money(conn, case_id, accounts, w)
        n += 1
    if numbers or accounts:
        story += [P(f"{n}. Link charts", H2)] + _link_charts(conn, case_id, numbers, accounts, mask_charts, w)
        n += 1
    story += [P(f"{n}. Flags for review", H2)] + _flags(conn, case_id, set(flag_statuses), set(numbers + accounts), w)
    n += 1
    story += [P(f"{n}. Matches accepted by an investigator", H2)] + _matches(conn, case_id, w)
    n += 1
    if include_graph:
        img, note = _graph_image(conn, case_id, numbers, accounts, graph_depth)
        story += [P(f"{n}. Link graph", H2)]
        if img:
            story += [Image(img, width=w, height=w * 0.70)]
        story += [P(note, CAP)]
        n += 1
    story += _methods(w)
    story += [Spacer(1, 10), KeepTogether([P("Review", H2), _table(
        [["Reviewed by", ""], ["Role", ""], ["Date", ""], ["Comments", ""]], [w * .2, w * .8], header=False)])]

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(18 * mm, 9 * mm, f"{case['case_ref']}  |  prototype, synthetic data  |  proposals for investigator review")
        canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"Page {_doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with conn:
        rid = conn.execute("INSERT INTO reports (case_id, analysis_mode, selection, file_path, generated_by) VALUES (?,?,?,?,?)",
                           (case_id, mode, sel, str(path), user["user_id"])).lastrowid
        log_action(conn, user["user_id"], case_id, "export_report", f"{path.name} sha256={digest[:16]}")
    return path, rid


def list_reports(conn, case_id: int):
    return conn.execute("SELECT r.report_id, r.analysis_mode, r.selection, r.file_path, r.created_at, u.username "
                        "FROM reports r LEFT JOIN users u ON u.user_id=r.generated_by WHERE r.case_id=? "
                        "ORDER BY r.report_id DESC", (case_id,)).fetchall()
