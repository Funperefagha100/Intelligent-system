# Evaluation plan

Covers Objective 5: *evaluate the prototype using synthetic data in terms of processing accuracy, time saved compared with manual analysis, and usability (SUS).* Processing accuracy is already scored by the scripts in `scripts/` (`check_messy.py`, `evaluate_matching.py`, `evaluate_anomalies.py`, `evaluate_graph.py`, `evaluate_geo.py`). This plan adds the part that needs people.

## 1. Questions

1. Do people finish routine analysis tasks faster with the system than with a spreadsheet?
2. Are their answers at least as accurate?
3. Do they find the system usable (SUS), and do they feel in control and able to tell what is uncertain?

## 2. Design

Within-subject, counterbalanced. Each participant does the same kind of tasks twice: once with **Excel**, once with the **system**, on two different datasets (A and B, same structure, different data, so nothing learned from the first set gives away the second).

| Group | First | Second |
|---|---|---|
| 1 | Excel on dataset A | System on dataset B |
| 2 | System on dataset B | Excel on dataset A |
| 3 | Excel on dataset B | System on dataset A |
| 4 | System on dataset A | Excel on dataset B |

Assign participants to groups in rotation (P01 to group 1, P02 to group 2, and so on). The workbook already does this. Rotation cancels order and dataset effects on average.

## 3. Participants

- Target 8 to 12 people (minimum 6 for a paired test). Convenience sample: final-year students, graduate assistants, ideally 2 to 4 people with investigative or analyst experience.
- Inclusion: can use Excel filters and formulas. Rate Excel skill 1 to 5 at sign-up and record it; this matters when comparing.
- **NDLEA staff:** take part only with written approval from NDLEA and your department. Ask them about their working method in general terms only; they must not share any operational or real case information. If approval is slow, do not wait: run with students and report that no practitioners took part.
- Participation is voluntary and anonymous (IDs P01 to P12). No names in the data.

## 4. Materials (all in this repo)

| Item | File |
|---|---|
| Two datasets | `python scripts/generate_data.py --seed 42 --out data/evalA`, `--seed 43 --out data/evalB` |
| Task sheets (give to participants) | `docs/evaluation/tasks_A.md`, `tasks_B.md` |
| Answer keys (facilitator only) | `docs/evaluation/answers_A.md`, `answers_B.md` |
| Consent, questionnaires | `docs/evaluation/participant_materials.md` |
| Facilitator script and checklist | `docs/evaluation/facilitator_script.md` |
| Data entry and summary | `docs/evaluation/evaluation_workbook.xlsx` |
| Analysis | `python scripts/analyze_evaluation.py` |

To regenerate task sheets for other seeds: `python scripts/make_evaluation_tasks.py --root data/evalA --label A --out docs/evaluation`.

**Fairness check.** Before any session run `python scripts/check_evaluation_tasks.py --root data/evalA` (and `evalB`). It loads the dataset into the system on a throw-away database and confirms that what the system shows gives the same answer as the independent key for all eight tasks. Both shipped sets pass 8 of 8. If a task fails, fix it before using the set, so a wrong key never counts against the tool.

## 5. Tasks

Six core tasks (T1 to T6) are used for the timed comparison; T7 and T8 are optional extras if time allows. Every answer was computed with plain pandas, independent of the application, and cross-checked against the generator's answer key.

| Task | What the participant does | Maps to requirement |
|---|---|---|
| T1 | Clean the messy CDR file: how many usable records remain after removing duplicates and rows with no B-number | Validation and standardization |
| T2 | Top 3 contacts of a number | CDR analysis |
| T3 | How many numbers contacted both of two given numbers | Shared contacts |
| T4 | Find every pair with 20+ calls/SMS in 24 hours | Anomaly flags |
| T5 | Follow a payment forward through the accounts to the end of the chain | Financial tracing |
| T6 | Find the accounts receiving repeated deposits just under NGN 5,000,000 | Anomaly flags |
| T7 (extra) | Link a number to its account (KYC file); top 2 counterparties | Combined analysis |
| T8 (extra) | Main area a number was used in; days it shared a cell site with another number | Cell-site analysis |

Time limit 10 minutes per task. A participant who runs out of time scores 0 for that task and is recorded at 600 seconds (this is censoring; say so in the write-up).

**Scoring** (rubrics in the answer keys): 1 = fully correct, 0.5 = partly correct, 0 = wrong or no answer. Score before looking at the times, to avoid bias.

**Fairness rules.** Excel condition: any Excel or LibreOffice feature (filters, pivot tables, formulas, Power Query if known), no other software, no AI tools. System condition: a 10-minute walkthrough first on the demo case; the facilitator may answer "where is this feature" questions only after the participant has searched for 1 minute, and records each help request in Notes.

## 6. Measures

| Measure | How |
|---|---|
| Time per task | Stopwatch, seconds, from "start" to "done" |
| Accuracy | Score 0 / 0.5 / 1 from the answer key |
| Completion | Answered within the limit (Y/N) |
| Usability | SUS (10 items), after the system condition |
| Control and trust | 5 extra items, 1 to 5 |
| Open feedback | 3 questions, written |

## 7. Analysis plan

- **Time:** median seconds per task and tool, ratio of medians (above 1 = system faster). Also each participant's total over T1 to T6 with each tool; if at least 6 participants have complete data, a Wilcoxon signed-rank test on those paired totals with the effect size r; otherwise descriptive only. Do not run tests task by task with this sample.
- **Accuracy:** mean score and completion rate per task and tool.
- **SUS:** mean, SD, 95% confidence interval, range, and the share at or above 68 (the commonly quoted average). State the adjective band as indicative only.
- **Extra items:** mean and share answering 4 or 5.
- **Open feedback:** read all comments, group them into a few themes, quote 3 to 5 short examples.
- Run `python scripts/analyze_evaluation.py` after data entry. It writes `evaluation_results.md` with ready-to-paste tables.

## 8. Ethics and data protection

- Consent sheet read and signed before starting (see participant materials). Participation can stop at any time with no consequence.
- All data used is synthetic. No personal data is collected beyond a participant ID, Excel skill rating, and a broad background (student / analyst).
- Store the signed consent forms separately from the workbook. Do not record audio or video unless the participant agrees and your department allows it.
- Follow your institution's ethics procedure before recruiting; cite the approval in Chapter 3.

## 9. Pilot

Run the full procedure with 1 or 2 volunteers first (do not include them in the results). Check that the task wording is clear, the time limit is fair, the Excel files open correctly, and the system does not need facilitator help for basic steps. Fix and regenerate before the real sessions.

## 10. Schedule

| Week | Activity |
|---|---|
| 1 | Ethics approval, recruit, pilot with 1 or 2 people, fix problems |
| 2 | Sessions with the first half of participants (set up the datasets and demo database the day before) |
| 3 | Sessions with the second half; enter data the same day |
| 4 | Run the analysis, write Chapter 4 evaluation sections, discuss limitations |

A session takes about 2 hours in the worst case (Excel hits the time limit on every core task). Split into two sittings on different days if participants tire; keep dataset and order the same.

## 11. Chapter 4 tables (templates)

**Table: time and accuracy by task**

| Task | Median s Excel | Median s System | Ratio | Mean score Excel | Mean score System | Completed Excel | Completed System |
|---|---|---|---|---|---|---|---|

**Table: SUS**

| n | Mean | SD | 95% CI | Range | Share at or above 68 | Band |
|---|---|---|---|---|---|---|

**Table: extra items** (item, mean, share agreeing)

Write one paragraph on each: what the numbers show, what they do not show, how they relate to the earlier accuracy results on the synthetic data.

## 12. Limitations to state

- Small convenience sample; results describe these participants, not investigators in general.
- Participants know Excel better than a new system, which works against the system; they were not trained on it for long. Both effects are worth stating.
- Tasks are built on synthetic data with planted patterns, so they test whether the tool helps find such patterns, not how real cases behave.
- Time limits censor slow Excel runs, which understates how slow Excel can be.
- SUS has no baseline for Excel; it measures the system alone against published benchmarks.
- Facilitator bias is possible (the same person times and scores); score from the answer key and write the times down immediately.

## 13. Citations (verify before use)

- Brooke, J. (1996). SUS: a quick and dirty usability scale. In *Usability Evaluation in Industry*.
- Bangor, A., Kortum, P. T., & Miller, J. T. (2008). An empirical evaluation of the System Usability Scale. *International Journal of Human-Computer Interaction, 24*(6), 574-594.
- Bangor, A., Kortum, P., & Miller, J. (2009). Determining what individual SUS scores mean: adding an adjective rating scale. *Journal of Usability Studies, 4*(3), 114-123.
