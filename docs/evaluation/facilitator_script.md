# Facilitator script and checklist

## Before the day

- [ ] Datasets generated: `python scripts/generate_data.py --seed 42 --out data/evalA` and `--seed 43 --out data/evalB`.
- [ ] Task sheets printed: `tasks_A.md`, `tasks_B.md` (participants). Answer keys: `answers_A.md`, `answers_B.md` (you only).
- [ ] Excel folders ready, one per dataset: `cdr_messy.csv`, `transactions_messy.csv`, `kyc_links.csv`, `cell_sites.csv`, `accounts.csv` from `data/evalA/data/` or `data/evalB/data/`. Excel or LibreOffice installed; internet and other tools closed.
- [ ] Run sessions on a local copy or Codespace, not Streamlit Community Cloud: a restart there could erase a participant's case mid-session.
- [ ] System ready: `bash scripts/setup_demo.sh` then `streamlit run app/main.py`. The demo case DEMO-001 exists for the walkthrough. Load cell sites once (done by setup). The participant creates a **new case** (for example EVAL-P01) and uploads the messy files and the KYC file themselves.
- [ ] Stopwatch, printed consent and questionnaire pages, workbook open on your laptop (`evaluation_workbook.xlsx`).
- [ ] Group assigned (see the Participants sheet): which tool first, which dataset with which tool.

## Session (about 2 hours worst case)

**1. Welcome and consent (5 min).** Read the information page aloud, answer questions, collect the signed consent. Fill "About you".

**2. Say this:** "We are testing the tools, not you. Some tasks are hard on purpose. Work on your own and say DONE when you have an answer. You may skip a task. Each task stops at 10 minutes. Please work as you normally would; do not think aloud."

**3. If the system comes first: walkthrough (10 min).** On DEMO-001 show: open a case, upload a file, Data Review, Analysis (top contacts), Flags, Network Graph (the link chart at the top, then the interactive graph). Show that the chart uses aliases (C01, A01): untick **Mask numbers** or open the alias key to see the actual numbers. Then let the participant click around for 2 minutes. Do not demonstrate the exact tasks.

**4. Condition 1, tasks T1 to T6.** For each task: give the sheet, say "start", start the stopwatch. Stop at DONE or at 10:00. Write the seconds down at once. Do not hint. Record help requests in Notes. Mark the answer later, from the answer key, before looking at the times.

**5. Short break (5 min).**

**6. If the system comes second: walkthrough (10 min)** as in step 3. If Excel is second, no walkthrough is needed.

**7. Condition 2, tasks T1 to T6** on the other dataset, same procedure.

**8. Optional T7 and T8** with the system only, if the participant has the energy. (Use them to show what the system adds; do not include them in the paired total.)

**9. Questionnaires (10 min).** After the system condition: SUS, the five extra statements, the three open questions. Ask the participant to answer quickly and not to deliberate.

**10. Thank them.** Tell them nothing about how they scored.

## Rules for help (system condition)

The participant may ask "where is the feature that does X". Wait one minute of searching first, then point to the page name only (for example "Analysis"). Record every such request in Notes. Never explain how to interpret a result.

## After each session (same day)

- [ ] Enter seconds, Completed and Score for every task in the Task times sheet (use the rubric in the answer key).
- [ ] Enter SUS and extra-item answers.
- [ ] Note anything unusual (crashes, misread tasks, interruptions). If a crash cost the participant time, record it and discuss in the write-up whether to exclude that task.
- [ ] Store the signed consent separately from the workbook.

## When something goes wrong

- *The system crashes mid-task:* note the time lost, restart, and let the participant continue; mark the task in Notes. Do not restart the clock if the crash is the system's fault; subtract the downtime and record both numbers.
- *Participant stuck on the first task:* at 10 minutes stop it and move on; that is a normal result.
- *Participant asks for the answer afterwards:* offer to share the results at the end of the study, not before.
