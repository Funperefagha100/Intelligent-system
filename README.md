# Intelligent Investigative System for Tracking Illicit Drug Trafficking

Design and development of an investigative analysis system for call and transaction records, with the National Drug Law Enforcement Agency (NDLEA) investigative operations as the case study. Undergraduate final year project (prototype).

> **Dummy data only.** All data in this repository is synthetic. No real NDLEA records, personal data, call records or bank records are, or should ever be, stored here or in a cloud environment such as Codespaces.

## What it does

The system simplifies routine analysis and leaves interpretation to the investigator. An authorized user creates or selects a case, uploads call detail records (CDRs) and/or financial records, and the system:

1. **Validates** each file (format, required columns, basic consistency) without changing it.
2. **Standardizes** phone numbers, dates, amounts and account numbers, and removes duplicates. Original files are preserved so every processed row traces back to its source file and row.
3. **Matches entities** (phone numbers, SIMs, handsets, accounts, persons) in three tiers: *confirmed*, *probable* and *needs review*. Uncertain matches go to a verification queue and are never presented as established fact.
4. **Analyses** call frequency, recurring contacts, payment patterns and timing; builds a link graph; shows cell-site locations where data allow.
5. **Flags anomalies** (call bursts, SIM changes, structuring-like deposits, rapid pass-through) as *flags for review*. Output highlights patterns; it does not predict criminal conduct.

A phone number is not treated as a person: MSISDN (number), IMSI (SIM) and IMEI (handset) are separate entities with date ranges.

## Project status

| Area | Status |
|---|---|
| Database schema and ERD (`db/schema.sql`, `docs/erd.mermaid`) | Done |
| Synthetic data generator with planted scenarios (`scripts/generate_data.py`) | Done |
| Upload validation (`app/ingestion/validate.py`) | Done, tested |
| Standardization and de-duplication (`app/ingestion/standardize.py`) | Done, tested |
| Loader, config, DB helpers, encryption, `init_db.py` | Next |
| Login, roles, case access, audit log | Planned (Phase 1) |
| CDR and financial analysis, combined link graph, PDF report | Planned (Phase 1) |
| Entity matching with review queue | Planned (Phase 1) |
| Cell-site map, IMEI/SIM-change analysis, file encryption, re-run on new records | Planned (Phase 2) |
| Tabular PDF ingestion, chart and Excel export | Stretch (Phase 3) |

## Quick start (GitHub Codespaces or local Python 3.12)

```bash
pip install -r requirements.txt
python scripts/generate_data.py --out data/synthetic     # dummy CDR + financial files
pytest                                                   # unit tests
python scripts/check_messy.py --root data/synthetic      # score cleaning against the answer key
sqlite3 db/investigations.db < db/schema.sql             # create the database
```

The app itself (`streamlit run app/main.py`) is added in a later step.

## Repository layout

```
app/
  main.py, pages/        Streamlit screens (cases, upload, review, matching, analysis, graph, flags, map, reports, audit)
  core/                  config, database, auth, audit log, encryption
  ingestion/             validate, standardize, loader
  matching/              entity building and tiered matching
  analysis/              CDR, financial, graph, anomalies, geo
  reports/               PDF report generation
db/schema.sql            SQLite schema (14 tables)
scripts/                 generate_data.py, check_messy.py, evaluate.py, init_db.py
tests/                   pytest suites
docs/                    ERD, requirements matrix
data/ storage/           git-ignored: generated data, encrypted originals
```

## Synthetic data

`generate_data.py` produces files you upload (`data/`) and an answer key you never load into the app (`eval/`).

- **Planted:** 6 syndicates of 9 people, 2 SIM swaps, 2 reused numbers, 8 multi-hop fund trails, 4 call bursts before large transfers, 2 structuring cases (the threshold used is illustrative), and second accounts under spelling variants.
- **Messy on purpose:** mixed phone, date and amount formats, lost leading zeros, duplicate rows, blank required values, and a file with a missing required column.
- Names and numbers are randomly generated; any resemblance to real people is coincidental.

## Evaluation plan

- **Data processing:** duplicate and invalid-row detection against `messy_log.json` (current result: 99.7% recovery with 100% precision on the messy files).
- **Analysis:** recovery of planted networks and scenarios (precision, recall, F1) against `answer_key.json`.
- **Efficiency:** time to complete defined tasks versus a manual spreadsheet approach.
- **Usability:** System Usability Scale (SUS) questionnaire with test users.

## Limitations

- Prototype validated on synthetic data only; validation on real data would require a formal data-sharing agreement with NDLEA.
- Requirements come from a small questionnaire (two practitioner respondents) and are not statistically representative.
- International numbers and short codes are rejected rather than guessed; slash dates are read day-first.
- PDF ingestion is not supported yet.

## Ethics and data protection

Built with the Nigeria Data Protection Act in mind: role-based access, case-level restrictions, an audit log of uploads, views and verifications, original files preserved, and a human investigator reviewing every flag and match. False positives are an acknowledged risk; the system supports investigator judgment and does not replace it.

## Author

_Add names, institution, supervisor and year._
