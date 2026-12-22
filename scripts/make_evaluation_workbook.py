"""
Create the evaluation workbook (data entry sheets + summary with live formulas).

    python scripts/make_evaluation_workbook.py --out docs/evaluation/evaluation_workbook.xlsx
Rows 5 onward are for real data. Row 4 on each sheet is an EXAMPLE row that the summary ignores.
"""
import argparse

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

N_PART, TASKS, TOOLS = 12, [f"T{i}" for i in range(1, 9)], ["Excel", "System"]
FIRST, LAST_P = 5, 5 + N_PART - 1
LAST_T = FIRST + N_PART * len(TASKS) * len(TOOLS) - 1
SUS_ITEMS = ["I think that I would like to use this system frequently.",
             "I found the system unnecessarily complex.",
             "I thought the system was easy to use.",
             "I think that I would need the support of a technical person to be able to use this system.",
             "I found the various functions in this system were well integrated.",
             "I thought there was too much inconsistency in this system.",
             "I would imagine that most people would learn to use this system very quickly.",
             "I found the system very cumbersome to use.",
             "I felt very confident using the system.",
             "I needed to learn a lot of things before I could get going with this system."]
TRUST_ITEMS = ["The explanations given for matches and flags helped me understand why they were shown.",
               "I felt in control of the decisions; the system only proposed things for me to check.",
               "I would trust the system's results enough to decide where to look next.",
               "The system made it clear what was uncertain.",
               "Compared with my usual method, I would save time using this system."]
F = "Arial"
HEAD = PatternFill("solid", fgColor="DCE6F1")
INPUT = PatternFill("solid", fgColor="FFFF99")
EXAMPLE = PatternFill("solid", fgColor="EDEDED")
BLUE, BLACK = Font(name=F, color="0000FF"), Font(name=F)


def _head(ws, row, labels):
    for i, t in enumerate(labels, 1):
        c = ws.cell(row, i, t)
        c.font, c.fill, c.alignment = Font(name=F, bold=True), HEAD, Alignment(wrap_text=True, vertical="center")


def _title(ws, text, sub):
    ws["A1"] = text
    ws["A1"].font = Font(name=F, bold=True, size=13)
    ws["A2"] = sub
    ws["A2"].font = Font(name=F, italic=True, size=9)


def _widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def build(path):
    wb = Workbook()
    # ---------------------------------------------------------------- Read me
    ws = wb.active
    ws.title = "Read me"
    lines = [
        ("Evaluation workbook", True),
        ("Compares a spreadsheet method (Excel) with the system on the same kind of tasks, and records System Usability Scale (SUS) answers.", False),
        ("", False),
        ("How to use", True),
        ("1. Fill the yellow cells only. Blue text = typed values. Black = formulas (do not overwrite).", False),
        ("2. Participants sheet: one row per participant (12 rows ready). Group decides order and dataset (see below).", False),
        ("3. Task times sheet: one row per participant, task and tool. Enter seconds, Completed (Y/N) and Score (0, 0.5 or 1, from the facilitator answer key).", False),
        ("4. SUS and Trust items sheets: enter each participant's answers (1 to 5) after they have used the system.", False),
        ("5. Summary sheet fills itself. Row 4 of each sheet is an EXAMPLE row; the summary ignores it. Leave it or delete its values.", False),
        ("6. For medians, paired tests and ready-to-paste tables run: python scripts/analyze_evaluation.py", False),
        ("", False),
        ("Groups (counterbalanced)", True),
        ("Group 1: Excel on dataset A, then System on dataset B.   Group 2: System on B, then Excel on A.", False),
        ("Group 3: Excel on dataset B, then System on dataset A.   Group 4: System on A, then Excel on B.", False),
        ("", False),
        ("Assumptions and sources", True),
        ("SUS score per participant = sum of (odd items minus 1) and (5 minus even items) times 2.5, range 0 to 100 (Brooke, 1996).", False),
        ("Benchmark of 68 as an average SUS score and the adjective bands are from the SUS literature (Bangor, Kortum and Miller, 2008 and 2009; Sauro). Bands are approximate; check the citations before using them.", False),
        ("Time ratio = mean seconds with Excel divided by mean seconds with the system; above 1 means the system was faster.", False),
        ("Seconds are capped at the task time limit (600 s); a participant who gives up gets the cap, Completed = N and Score = 0.", False),
    ]
    for i, (t, bold) in enumerate(lines, 1):
        c = ws.cell(i, 1, t)
        c.font = Font(name=F, bold=bold, size=12 if bold else 10)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 130

    # ---------------------------------------------------------------- Participants
    ws = wb.create_sheet("Participants")
    _title(ws, "Participants", "Row 4 is an example. Group (1 to 4) is pre-assigned in rotation; the other columns follow from it.")
    _head(ws, 3, ["Participant", "Group (1-4)", "First tool", "Dataset with Excel", "Dataset with System", "Excel skill (1-5)", "Background", "Date", "Notes"])
    ex = ["EXAMPLE", 1, None, None, None, 4, "student", "2026-02-01", "example row, ignored"]
    for r, vals in [(4, ex)] + [(FIRST + i, [f"P{i + 1:02d}", i % 4 + 1] + [None] * 7) for i in range(N_PART)]:
        for c, v in enumerate(vals, 1):
            cell = ws.cell(r, c, v)
            cell.font = BLUE if c in (1, 2, 6, 7, 8, 9) else BLACK
            if r == 4:
                cell.fill = EXAMPLE
            elif c in (6, 7, 8, 9):
                cell.fill = INPUT
        ws.cell(r, 3, f'=IF(B{r}="","",CHOOSE(B{r},"Excel","System","Excel","System"))').font = BLACK
        ws.cell(r, 4, f'=IF(B{r}="","",CHOOSE(B{r},"A","A","B","B"))').font = BLACK
        ws.cell(r, 5, f'=IF(B{r}="","",CHOOSE(B{r},"B","B","A","A"))').font = BLACK
    dv = DataValidation(type="whole", operator="between", formula1="1", formula2="4", showErrorMessage=True, error="Group must be 1 to 4")
    ws.add_data_validation(dv)
    dv.add(f"B4:B{LAST_P}")
    _widths(ws, [13, 11, 11, 14, 14, 13, 16, 12, 40])

    # ---------------------------------------------------------------- Task times
    ws = wb.create_sheet("Task times")
    _title(ws, "Task times", "Fill Seconds, Completed and Score (yellow). Row 4 is an example. Tasks 7 and 8 are optional.")
    _head(ws, 3, ["Participant", "Task", "Tool", "Dataset", "Seconds", "Completed (Y/N)", "Score (0 / 0.5 / 1)", "Notes"])
    for c, v in enumerate(["EXAMPLE", "T1", "Excel", "A", 412, "Y", 1, "example row, ignored"], 1):
        cell = ws.cell(4, c, v)
        cell.fill, cell.font = EXAMPLE, BLUE
    r = FIRST
    for p in range(N_PART):
        for t in TASKS:
            for tool in TOOLS:
                ws.cell(r, 1, f"P{p + 1:02d}").font = BLUE
                ws.cell(r, 2, t).font = BLUE
                ws.cell(r, 3, tool).font = BLUE
                ws.cell(r, 4, f'=IFERROR(IF(C{r}="Excel",INDEX(Participants!$D${FIRST}:$D${LAST_P},MATCH(A{r},Participants!$A${FIRST}:$A${LAST_P},0)),'
                              f'INDEX(Participants!$E${FIRST}:$E${LAST_P},MATCH(A{r},Participants!$A${FIRST}:$A${LAST_P},0))),"")').font = BLACK
                for c in (5, 6, 7, 8):
                    ws.cell(r, c).fill, ws.cell(r, c).font = INPUT, BLUE
                ws.cell(r, 5).number_format = "0"
                r += 1
    dv1 = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
    dv2 = DataValidation(type="list", formula1='"0,0.5,1"', allow_blank=True)
    dv3 = DataValidation(type="whole", operator="between", formula1="0", formula2="600", allow_blank=True, showErrorMessage=True, error="0 to 600 seconds")
    for d, col in ((dv1, "F"), (dv2, "G"), (dv3, "E")):
        ws.add_data_validation(d)
        d.add(f"{col}{FIRST}:{col}{LAST_T}")
    ws.freeze_panes = "A4"
    _widths(ws, [13, 7, 9, 9, 10, 14, 16, 40])

    # ---------------------------------------------------------------- SUS and Trust items
    for name, items, ncols, title in (("SUS", SUS_ITEMS, 10, "System Usability Scale (1 = strongly disagree, 5 = strongly agree)"),
                                     ("Trust items", TRUST_ITEMS, 5, "Extra items about explanations, control and trust (1 to 5)")):
        ws = wb.create_sheet(name)
        _title(ws, title, "Row 4 is an example. Enter 1 to 5 in the yellow cells. Statements are listed below the table.")
        qs = [f"Q{i}" if name == "SUS" else f"T{i}" for i in range(1, ncols + 1)]
        _head(ws, 3, ["Participant"] + qs + (["SUS score (0-100)", "Comments"] if name == "SUS" else ["Mean (1-5)", "Comments"]))
        example = [4, 2, 4, 2, 4, 2, 4, 2, 4, 2] if name == "SUS" else [4, 5, 4, 3, 5]
        for r, pid, vals in [(4, "EXAMPLE", example)] + [(FIRST + i, f"P{i + 1:02d}", [None] * ncols) for i in range(N_PART)]:
            ws.cell(r, 1, pid).font = BLUE
            for c, v in enumerate(vals, 2):
                cell = ws.cell(r, c, v)
                cell.font = BLUE
                cell.fill = EXAMPLE if r == 4 else INPUT
            sc = ncols + 2
            first, last = get_column_letter(2), get_column_letter(ncols + 1)
            if name == "SUS":
                terms = "+".join(f"({get_column_letter(c)}{r}-1)" if c % 2 == 0 else f"(5-{get_column_letter(c)}{r})" for c in range(2, 12))
                ws.cell(r, sc, f'=IF(COUNT({first}{r}:{last}{r})=10,({terms})*2.5,"")').number_format = "0.0"
            else:
                ws.cell(r, sc, f'=IF(COUNT({first}{r}:{last}{r})=5,AVERAGE({first}{r}:{last}{r}),"")').number_format = "0.0"
            ws.cell(r, sc).font = BLACK
            ws.cell(r, sc + 1).fill = EXAMPLE if r == 4 else INPUT
        dv = DataValidation(type="whole", operator="between", formula1="1", formula2="5", allow_blank=True, showErrorMessage=True, error="Enter 1 to 5")
        ws.add_data_validation(dv)
        dv.add(f"B4:{get_column_letter(ncols + 1)}{LAST_P}")
        row = LAST_P + 3
        ws.cell(row - 1, 1, "Statements").font = Font(name=F, bold=True)
        for i, t in enumerate(items, 1):
            ws.cell(row + i - 1, 1, f"{qs[i - 1]}: {t}").font = Font(name=F, size=9)
        _widths(ws, [13] + [6] * ncols + [16, 40])

    # ---------------------------------------------------------------- Summary
    ws = wb.create_sheet("Summary")
    _title(ws, "Summary (formulas, do not type here)", "Rows with blank Seconds are ignored. The example rows are outside the ranges used.")
    _head(ws, 3, ["Task", "Mean seconds, Excel", "Mean seconds, System", "Time ratio (Excel / System)", "Mean score, Excel", "Mean score, System",
                  "Completed, Excel", "Completed, System", "n Excel", "n System"])
    T = f"'Task times'!"
    rng = lambda col: f"{T}${col}${FIRST}:${col}${LAST_T}"  # noqa: E731
    for i, t in enumerate(TASKS):
        r = 4 + i
        ws.cell(r, 1, t).font = BLACK
        for j, tool in enumerate(TOOLS):
            crit = f'{rng("B")},$A{r},{rng("C")},"{tool}"'
            ws.cell(r, 2 + j, f'=IFERROR(AVERAGEIFS({rng("E")},{crit}),"")').number_format = "0"
            ws.cell(r, 5 + j, f'=IFERROR(AVERAGEIFS({rng("G")},{crit}),"")').number_format = "0.00"
            ws.cell(r, 7 + j, f'=IFERROR(COUNTIFS({crit},{rng("F")},"Y")/COUNTIFS({crit},{rng("F")},"<>"),"")').number_format = "0%"
            ws.cell(r, 9 + j, f'=COUNTIFS({crit},{rng("E")},"<>")')
        ws.cell(r, 4, f'=IFERROR(B{r}/C{r},"")').number_format = '0.00"x"'
        for c in range(2, 11):
            ws.cell(r, c).font = BLACK
    ws.cell(13, 1, "Time ratio above 1 means the system was faster. Tasks 7 and 8 are optional.").font = Font(name=F, italic=True, size=9)

    S = "SUS!"
    sr = f"{S}$L${FIRST}:$L${LAST_P}"
    labels = [("Participants with a SUS score", f"=COUNT({sr})", "0"), ("Mean SUS score", f'=IFERROR(AVERAGE({sr}),"")', "0.0"),
              ("Standard deviation", f'=IFERROR(STDEV({sr}),"")', "0.0"), ("Lowest", f'=IF(COUNT({sr})=0,"",MIN({sr}))', "0.0"),
              ("Highest", f'=IF(COUNT({sr})=0,"",MAX({sr}))', "0.0"), ("Share scoring at or above the benchmark", f'=IFERROR(COUNTIF({sr},">="&B25)/B16,"")', "0%"),
              ("Adjective rating of the mean", '=IFERROR(INDEX($E$17:$E$22,MATCH(B17,$D$17:$D$22,1)),"")', "@")]
    ws.cell(15, 1, "System Usability Scale").font = Font(name=F, bold=True)
    for i, (lab, f, fmt) in enumerate(labels):
        ws.cell(16 + i, 1, lab).font = BLACK
        ws.cell(16 + i, 2, f).number_format = fmt
        ws.cell(16 + i, 2).font = BLACK
    ws.cell(15, 4, "Band from").font = Font(name=F, bold=True)
    ws.cell(15, 5, "Rating").font = Font(name=F, bold=True)
    for i, (lo, lab) in enumerate([(0, "Worst imaginable"), (25, "Poor"), (39, "OK"), (52, "Good"), (73, "Excellent"), (85, "Best imaginable")]):
        ws.cell(17 + i - 0, 4, lo).font = BLUE
        ws.cell(17 + i - 0, 5, lab).font = BLUE
    ws.cell(25, 1, "Benchmark SUS score (average, literature)").font = BLACK
    ws.cell(25, 2, 68).font = BLUE
    ws.cell(25, 2).fill = INPUT
    ws.cell(26, 1, "Bands are approximate (Bangor et al., 2009); the benchmark of 68 is from the SUS literature. Edit B25 to use another.").font = Font(name=F, italic=True, size=9)

    ws.cell(28, 1, "Trust items (mean, 1 to 5)").font = Font(name=F, bold=True)
    for i, t in enumerate(TRUST_ITEMS):
        col = get_column_letter(2 + i)
        ws.cell(29 + i, 1, f"T{i + 1}: {t}").font = Font(name=F, size=9)
        ws.cell(29 + i, 2, f"=IFERROR(AVERAGE('Trust items'!${col}${FIRST}:${col}${LAST_P}),\"\")").number_format = "0.0"
        ws.cell(29 + i, 2).font = BLACK
    _widths(ws, [52, 16, 16, 18, 16, 16, 16, 16, 10, 10])
    for sh in wb.worksheets:
        sh.sheet_view.showGridLines = True
    wb.save(path)
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/evaluation/evaluation_workbook.xlsx")
    print("Wrote", build(ap.parse_args().out))
