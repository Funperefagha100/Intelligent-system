# Intelligent Investigative System for Tracking Illicit Drug Trafficking

Design and development of an investigative analysis system for call and transaction records, with the National Drug Law Enforcement Agency (NDLEA) investigative operations as the case study. Undergraduate final year project (prototype).

> **Dummy data only.** All data in this repository is synthetic. No real NDLEA records, personal data, call records or bank records are, or should ever be, stored here or in a cloud environment such as Codespaces.

## What it does

An authorized user creates a case, uploads call detail records (CDRs) and financial records, and the system:

1. **Validates** each file (format, required columns, consistency) without changing it.
2. **Standardizes** phone numbers, dates, amounts and account numbers and removes duplicates. Originals are kept encrypted and untouched; every cleaned row traces back to its file and row.
3. **Proposes entity matches** in three tiers (confirmed, probable, needs review) with a score and a plain-language reason. The investigator accepts or rejects each one. A phone number is treated as a number, not a person.
4. **Analyses** contacts, timelines, shared contacts, account summaries and where money went.
5. **Flags** unusual patterns (call bursts, structuring-like deposits, pass-through chains, unusual profiles) for review.
6. **Draws a link graph** of numbers and accounts, joined by KYC or investigator-supplied links.
7. **Maps cell-site locations**: where a number was used, how it moved, who was at the same place and time.
8. **Exports a PDF report** of what the investigator examined.

Everything the system produces is a proposal for the investigator. It does not establish identity, guilt or intent.

## Quick start (GitHub Codespaces or local Python 3.12)

```bash
bash scripts/setup_demo.sh          # install, generate dummy data, build demo database, run tests
streamlit run app/main.py           # open the app (port 8501)
```
Demo users (password `Demo@12345`, demo only): `admin`, `supervisor1`, `investigator1`. A demo case `DEMO-001` is preloaded.

To try the upload screen, create a new case and upload the files in `data/synthetic/data/` (`cdr_messy.csv`, `transactions_messy.csv`, and `cdr_missing_column.csv` to see a rejection).

## Accepted files

CSV, Excel and PDF (bordered tables only, not scans) with the standard column names. Two Excel layouts are also recognised:

- **CDR export** (`ORIGINATING_NUMBER`, `CDR_TS`, ...): site coordinates and subscriber names are taken from the file. Location and IMEI are the caller's. An SMS recorded by both sides within 5 seconds is counted once; calls are not merged.
- **Bank/wallet statement** (account block, then `Trans. Date`, `Debit`, `Credit`): only transfers that name a counterparty are loaded. Without a full account number the counterparty is labelled `NAME:` or `PARTIAL:`, which is not proof of identity.

## Link charts

**Network Graph** shows the top contacts (both directions) and money counterparties of a chosen number or account, above the interactive graph. The PDF report includes the same charts, masked by default (masking covers the charts only).

## Deploy to Streamlit Community Cloud (synthetic data only)

1. Push this repository to GitHub. Never commit `data/`, `storage/` or `*.db`.
2. Create the app with main file `app/main.py` and Python 3.12.
3. Under Advanced settings, add secrets:

```toml
DEMO_PASSWORD = "choose-a-long-password"
INVESTIGATOR_KEY = "output of the command below"
```
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

The first start creates the users and demo case. The database and uploads are not guaranteed to survive a restart or redeploy.

## Project status

| Area | Status |
|---|---|
| Database schema and ERD | Done |
| Synthetic data generator with planted scenarios | Done |
| Upload validation, standardization, de-duplication, encrypted originals | Done, tested |
| Entity building and tiered matching with review queue | Done, tested |
| CDR and financial analysis, anomaly flags | Done, tested |
| Combined link graph (communities, centrality, paths, interactive export) | Done, tested |
| Streamlit app: login, roles, cases, upload, review, matching, analysis, graph, flags, audit log | Done, tested (headless) |
| PDF report | Done, tested |
| Cell-site analysis and map: locations, movement, who was in the same place | Done, tested |
| Tabular PDF ingestion (bordered tables) | Done, tested |
| Evaluation kit: plan, tasks with answer keys, SUS and consent materials, workbook, analysis script | Done; sessions with participants still to run |

## Repository layout

```
app/
  main.py, ui.py                 home/sign-in and shared UI helpers
  pages/                         the Streamlit screens (1_Cases ... 10_Audit_Log)
  core/                          config, db, security, audit, auth
  ingestion/                     validate, standardize, loader
  matching/                      entities, matcher
  analysis/                      cdr_analysis, financial_analysis, anomalies, graph_builder, geo
  reports/                       pdf_report
db/schema.sql                    SQLite schema
scripts/                         generate_data, init_db, run_matching, run_analysis,
                                 evaluate_* (score against the answer key), check_messy, setup_demo.sh
tests/                           pytest suites (unit and headless UI tests)
docs/                            ERD, requirements matrix, evaluation_plan.md, evaluation/ (tasks, answer keys, workbook, materials)
```

## Evaluation (against the generator's answer key)

```bash
python scripts/check_messy.py --root data/synthetic          # cleaning of messy files
python scripts/evaluate_matching.py --root data/synthetic    # handset links, reused numbers, account holders
python scripts/evaluate_anomalies.py --root data/synthetic   # bursts, structuring, pass-through, outliers
python scripts/evaluate_graph.py --root data/synthetic       # recovery of planted networks
python scripts/evaluate_geo.py --root data/synthetic         # location handling against true cities
```
The answer key lives in `data/synthetic/eval/` and is never loaded by the app. Results, including weak ones such as account-holder name matching, are reported as they are.

## Evaluation with people

See `docs/evaluation_plan.md`. Generate the two datasets, give participants `docs/evaluation/tasks_A.md` / `tasks_B.md`, record results in `docs/evaluation/evaluation_workbook.xlsx`, then run `python scripts/analyze_evaluation.py` for ready-to-paste tables. `python scripts/check_evaluation_tasks.py --root data/evalA` proves the tasks are answerable in the system with the same answers as the key.

## Limitations

- Validated on synthetic data only; validation on real data would need a formal data-sharing agreement with NDLEA.
- Requirements come from a small questionnaire (two practitioner respondents).
- International numbers and short codes are rejected rather than guessed; slash dates are read day-first; PDF input needs bordered tables; scanned pages are not read.
- Original files are encrypted; the database itself is not. Keys are kept in a git-ignored file (a real deployment would use a managed vault).
- A cell site shows a tower's area, not a position, and only the number that started a call or SMS has a location; speeds between sites are rough.
- Detection thresholds (including the 5,000,000 structuring figure) are illustrative and adjustable.
- Perfect scores on planted patterns reflect clean synthetic data; real records are messier.

## Ethics and data protection

Built with the Nigeria Data Protection Act in mind: role-based access, case-level restrictions, an audit log of uploads, views and decisions, preserved originals, and a human investigator reviewing every flag and match.

## Author

_Add names, institution, supervisor and year._
