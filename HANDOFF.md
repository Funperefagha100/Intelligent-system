# PROJECT HANDOFF: Intelligent Investigative System (NDLEA case study)

Paste this whole document into the new assistant as the first message, then say: "Continue from the NEXT STEP section." The assistant will not have seen any code, so paste a file into the chat whenever it needs to edit it.

---

## 1. Who and what

- **Builder:** Funperefagha (Emmanuel Funperefagha Mberekpe), applied ML researcher in Nigeria. He is building the software for a student's undergraduate final year project and is learning as he goes, so explain briefly what each step does.
- **Student:** gives requirements, case studies (public or cleared material only), the report chapters, the SUS survey, and the user testing.
- **Title:** Design and development of an intelligent investigative system for tracking illicit drug trafficking: NDLEA investigative operations case study.
- **Environment:** GitHub Codespaces, Python 3.12, repo `Intelligent-system`. Everything is free: SQLite, pandas, NetworkX, scikit-learn, rapidfuzz, Streamlit (planned).
- **Hard rule:** DUMMY/SYNTHETIC DATA ONLY. Never real NDLEA records, never uploaded to a cloud service.

## 2. What the system does (agreed scope)

An upload-driven analysis tool for call detail records (CDRs) and financial records. It simplifies routine analysis and leaves interpretation to the investigator.

1. User logs in, creates or selects a case, uploads files (CSV/Excel) and states the type (CDR or FINANCIAL).
2. System validates (format, required columns, consistency), standardizes (phones, dates, amounts, accounts), removes duplicates. Originals are kept encrypted and untouched; every row traces to file_id + source_row.
3. Entity matching in three tiers (CONFIRMED / PROBABLE / NEEDS_REVIEW) with score and plain-language reason. Uncertain matches go to a review queue, never presented as fact.
4. Analysis: call frequency, contacts, timelines, fund tracing, link graph, cell-site map (later).
5. Anomaly **flags for review**. Not predictions of crime. A flag is not a finding.

Key design rule: **a phone number is not a person.** MSISDN (number), IMSI (SIM), IMEI (handset) and accounts are separate entities. Names alone never establish identity.

## 3. Requirements source

A student questionnaire answered by **2 NDLEA practitioners** (small sample; report as requirements elicitation, not statistics). Top-ranked needs: combined CDR + financial analysis; automated financial analysis; automated CDR analysis; link analysis; multiple file upload; selecting specific numbers/accounts; security (encryption, role-based access); PDF/Excel/CSV input; cell-site analysis; reports; reopen cases. Both respondents rate current methods "Effective" yet report difficulty correlating calls with transactions, so frame the gap as scale and correlation.

**Build phases:**
- Phase 1 (must finish): case management + login/roles, CSV/Excel upload, validation, standardization, CDR analysis, financial analysis, selecting numbers/accounts, combined link graph, PDF report, entity matching with review queue.
- Phase 2: cell-site map, IMEI/SIM-change analysis, re-run on added records, file encryption (encryption of originals already done).
- Phase 3 (stretch): tabular PDF ingestion (pdfplumber), chart/Excel export.

## 4. Objectives (final wording)

1. Review the current investigative process and data management practices in NDLEA's drug trafficking investigations, using literature, official reports and available practitioner input.
2. Specify functional and non-functional requirements for an investigative analysis system that handles call and transaction records.
3. Design the architecture and core modules (validation and standardization, entity matching with verification, link analysis, anomaly flagging).
4. Develop a prototype based on the requirements and design.
5. Evaluate the prototype using synthetic data: processing accuracy (duplicate detection and recovery of planted networks; precision, recall, F1), time saved versus manual analysis, usability (SUS).

Report chapters: 1 Introduction, 2 Literature review, 3 Methodology and design, 4 Implementation and results, 5 Summary, conclusion, recommendations.

## 5. Repository layout (on GitHub / Codespace)

```
app/
  main.py, ui.py, pages/1_Cases ... 10_Audit_Log   Streamlit app DONE (all pages built)
  core/        config.py, db.py, security.py, audit.py          DONE
  ingestion/   validate.py, standardize.py, loader.py           DONE
  matching/    entities.py, matcher.py                          DONE
  analysis/    cdr_analysis.py, financial_analysis.py,
               anomalies.py                                     DONE
               graph_builder.py                                 DONE
  reports/     pdf_report.py                                    DONE
db/schema.sql      SQLite schema (see section 7)
scripts/  generate_data.py, init_db.py, check_messy.py, run_matching.py, evaluate_matching.py,
          run_analysis.py, evaluate_anomalies.py                DONE;  evaluate.py placeholder
tests/    test_standardize, test_validate, test_loader, test_matcher, test_analysis   (all passing)
docs/     erd.mermaid, requirements_matrix.md (placeholder)
data/, storage/, db/*.db   git-ignored
README.md, requirements.txt, pytest.ini, .gitignore, .devcontainer/devcontainer.json
```

`requirements.txt` (pinned): pandas, numpy, streamlit, networkx, pyvis, scikit-learn, rapidfuzz, folium, streamlit-folium, bcrypt, cryptography, reportlab, pdfplumber, openpyxl, python-dateutil, pytest.

Scripts add the repo root to `sys.path` themselves, so `python scripts/x.py` works from the repo root.

## 6. Commands that work

```
pip install -r requirements.txt
python scripts/generate_data.py --out data/synthetic
python scripts/init_db.py --reset --reference data/synthetic/data --demo   # creates DEMO-001 + demo users
python scripts/check_messy.py --root data/synthetic
python scripts/run_matching.py --case DEMO-001
python scripts/evaluate_matching.py --root data/synthetic --case DEMO-001
python scripts/run_analysis.py --case DEMO-001
python scripts/evaluate_anomalies.py --root data/synthetic --case DEMO-001
pytest
```
Demo users (password `Demo@12345`, demo only): `admin`, `supervisor1`, `investigator1`.

## 7. Database (SQLite, db/schema.sql)

Tables: users, cases, case_access, audit_log, source_files, cell_sites, cdr_records, accounts, transactions, entities, subscriber_registrations, match_candidates, rejected_rows, duplicate_rows, **entity_links (new)**, flags, reports.
- `cdr_records` and `transactions` carry `file_id` + `source_row` (traceability); `source_files` stores SHA-256 and the encrypted path; same file cannot be uploaded twice to one case.
- `entities.entity_type`: MSISDN, IMSI, IMEI, ACCOUNT, PERSON (PERSON not used in v1; identity is resolved at identifier level).
- `match_candidates`: tier, score, reason, status (pending/accepted/rejected), reviewed_by.
- `flags`: flag_type, entity_id, score, details, review_status (unreviewed/relevant/not_relevant).
- `entity_links`: KYC or INVESTIGATOR links between entities (for example account to phone number). Never created by the system itself.
- Passwords bcrypt-hashed. Originals encrypted with Fernet (key from env `INVESTIGATOR_KEY` or git-ignored `storage/.secret.key`). The database itself is NOT encrypted: list as a limitation.

## 8. Module APIs (so new code stays consistent)

- `app.core.db`: `connect(path=None)`, `init_db(path=None, schema_path=None, reset=False)`.
- `app.core.security`: `encrypt_bytes`, `decrypt_bytes`, `hash_password`, `verify_password`.
- `app.core.audit`: `log_action(conn, user_id, case_id, action, target)` (does not commit), `get_log`.
- `app.ingestion.validate.validate_upload(bytes, filename, file_type)` -> `ValidationResult(ok, errors, warnings, df, sha256, stats, renamed_columns)`. Accepts .csv/.xlsx and bordered-table PDF; `adapters.py` handles the CDR export and bank statement layouts. Maps header aliases.
- `app.ingestion.standardize.standardize(df, file_type)` -> `(clean_df, StandardizationReport)` with `.rejected` and `.duplicates` tables. Phones to `234XXXXXXXXXX`, dates ISO (slash dates read day-first), amounts float naira, accounts 10 digits (lost zeros restored).
- `app.ingestion.loader`: `create_case`, `ingest_upload(conn, case_id, user_id, bytes, filename, file_type, storage_dir=None)` (one transaction; encrypted original saved), `read_original`, `verify_original` (tamper check), `load_cell_sites`, `load_accounts`, `load_subscriber_registrations`, `load_kyc_links`, `add_investigator_link`.
- `app.matching.entities`: `build_entities`, `entity_counts`, `entity_ids`.
- `app.matching.matcher`: `run_matching(conn, case_id, user_id)`, `review_match(conn, match_id, user_id, accept)`, `name_similarity`, `tier_for`. Tiers: CONFIRMED >= 0.85, PROBABLE >= 0.60, NEEDS_REVIEW >= 0.40, nothing lower is shown. Detectors: same handset on two numbers; account-holder name variants corroborated by shared counterparties (capped below CONFIRMED; names alone never shown); number reuse flagged as `NUMBER_REUSED` (never merged across the change date). Re-runs keep accepted/rejected decisions.
- `app.analysis.cdr_analysis`: `load_cdr`, `top_contacts`, `contact_timeline`, `shared_contacts`.
- `app.analysis.financial_analysis`: `load_transactions`, `account_summary`, `connected_accounts`, `follow_the_money`.
- `app.analysis.anomalies`: `Params` dataclass (all thresholds), `detect_call_bursts`, `detect_structuring`, `detect_pass_through(txn, p, groups)`, `detect_unusual_accounts/numbers` (Isolation Forest, explained), `load_holder_groups` (accepted account matches bridge pass-through chains), `run_all`, `persist_flags`. Flag types: CALL_BURST, STRUCTURING, PASS_THROUGH, UNUSUAL_ACCOUNT, UNUSUAL_NUMBER.

## 9. Synthetic data (scripts/generate_data.py, seed 42)

About 12,430 CDR rows, 2,831 transactions, 300 people, 325 accounts, 12 cities / 48 cell sites. Outputs in `data/synthetic/data/` (uploadable): cdr_clean, transactions_clean, cdr_messy, transactions_messy, cdr_missing_column, cell_sites, accounts, subscriber_registrations, **kyc_links** (account to current number for about half the people). `data/synthetic/eval/` holds `answer_key.json` and `messy_log.json`: NEVER loaded into the app, used only for scoring.

Planted: 6 syndicates of 9 (boss, 2 handlers, 5 couriers, financier); 2 SIM swaps; 2 reused numbers; 8 multi-hop fund trails; 4 call bursts before large transfers; 2 structuring cases (5,000,000 threshold is illustrative); second accounts with name variants for about half the members. Messy files have mixed phone/date/amount formats, lost leading zeros, 3% duplicates, blank values. The answer key also has `identity_changes`, burst numbers, and each network member's msisdns/accounts. Adding the KYC file used a separate random stream, so all other files are byte-identical to before (verified by md5).

## 10. Results so far (for Chapter 4)

- **Validation/standardization on messy files:** about 99.7% recovery of clean records, precision 1.0. The 0.3% not recovered are the deliberately blank rows. Missing-column file correctly rejected. CDR: 12,393 clean rows vs 12,393 expected; transactions: 2,823 vs 2,823.
- **Matching:** handset links 6/6 (precision 1.0, recall 1.0); reused numbers 2/2 flagged; account-holder name matching weak: found 6 of 25 true pairs, precision 0.21 (second accounts rarely share counterparties; only 400 name combinations for 300 people, so many same-name strangers). Reported honestly, not tuned away. Good point for the discussion on why a review queue and human verification exist.
- **Anomalies:** call bursts 4/4; structuring 2/2; pass-through trails 8/8 found, 30 of 32 hops covered without bridging, 32/32 if same-holder accounts are bridged (upper bound using the answer key); Isolation Forest flagged 9/10 accounts and 8/10 numbers that were planted-network members vs about 20% base rate (exploratory; network members are high-volume by construction). All detector thresholds are in `Params`.
- **Tests:** run `pytest`.

## 11. Graph, Streamlit app and PDF report: DONE

- `app/analysis/graph_builder.py`: `build_graph` (calls, transfers, KYC/investigator links, accepted matches), `communities`, `community_table`, `centrality`, `connection_paths`, `to_pyvis_html`. Option `transfer_weight="count"|"amount"` (count is the default; amount-weighting scored worse).
- Graph results (`scripts/evaluate_graph.py`): calls only recovers 6/6 planted networks (F1 0.82); transfers only 1/6 (F1 0.34); combined 2/6 (F1 0.68); amount-weighted combined 2/6 (F1 0.53). The combined graph's value is linking phones to accounts, not better automatic grouping. Reported honestly.
- Streamlit app (`streamlit run app/main.py`): Home/sign-in (lockout after 5 failures), Cases, Upload, Data Review, Entity Matching, Analysis, Network Graph, Flags, Reports, Audit Log; `8_Map.py` is the cell-site map. Roles enforced (investigators see only granted cases; audit log for supervisor/admin).
- `app/reports/pdf_report.py`: `build_report(conn, case_id, user, mode, numbers, accounts, ...)`. ReportLab + matplotlib; unique filenames; rows go to the `reports` table and the audit log.
- Tests include headless UI tests (`tests/test_ui.py`) and report tests; shared fixtures in `tests/conftest.py`.
- File upload through the browser could not be auto-tested; it must be checked by hand with `cdr_messy.csv`.
- One command from a fresh checkout: `bash scripts/setup_demo.sh`.

## 12. NEXT STEPS

1. Deploy (see README), then hand-test sign-in, upload and the link charts.
2. Run the participant sessions (`docs/evaluation_plan.md`).
3. Fill the README author section.
4. Write-up: check `docs/requirements_matrix.md`, produce Chapter 3 and 4 figures.

## 13. Things to remember when continuing

- Keep the principle: flags and matches are proposals; the investigator decides. Wording in the UI must say so.
- Name-only matches can never be CONFIRMED. Number reuse must never be merged across the change date.
- Do not tune data or thresholds to flatter results; report weak results (account-holder matching) honestly.
- Limitations to state in the report: synthetic data only; 2-respondent requirements sample; international numbers/short codes rejected rather than guessed; slash dates read day-first; PDF input limited to bordered tables; DB not encrypted; thresholds (including the 5,000,000 structuring figure) are illustrative; perfect detection scores reflect clean planted patterns.
- Ethics: Nigeria Data Protection Act, role-based access, audit log, original files preserved, human review of every flag and match. Real NDLEA data would need a formal data-sharing agreement and approved local systems.
- Codespaces free tier: stop the codespace when idle; commit and push often; never commit `data/`, `storage/` or `*.db` (all git-ignored).
