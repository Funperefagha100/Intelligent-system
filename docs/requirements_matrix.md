# Requirements matrix

Source: questionnaire answered by two NDLEA practitioners (small sample: requirements elicitation, not statistics).
Priorities below follow the questionnaire summary; **check each against the original sheet before submitting.**

| Requirement | Priority | Status | Where |
|---|---|---|---|
| Combined CDR + financial analysis | Must | Done | Analysis, Network Graph, Reports (KYC / investigator links join phones to accounts) |
| Automated CDR analysis | Must | Done | `cdr_analysis.py`, Analysis page |
| Automated financial analysis, trace funds | Must | Done | `financial_analysis.py`, `anomalies.py` |
| Link analysis | Must | Done | `graph_builder.py`, Network Graph page |
| Upload multiple files | Must | Done | Upload page |
| Select specific numbers / accounts | Must | Done | Analysis, Graph, Reports pages |
| Accept CSV, Excel | Must | Done | `validate.py` |
| Accept PDF | Must | Done (bordered tables) | `validate.py`; scanned pages not read |
| Detailed analytical reports | Must | Done | `pdf_report.py`, Reports page |
| Retrieve and continue existing cases | Must | Done | Cases page |
| Encryption of stored data | Must | Partly: originals encrypted; database is not | `security.py` |
| Cell-site and geographic analysis | Must | Done: locations, movement, co-location, map, report section | `geo.py`, `8_Map.py` |
| Secure login, roles, case access, audit log | Should | Done | `auth.py`, Audit Log page |
| Re-run analysis when new records are added | Should | Partly: analysis can be re-run; no incremental update | Flags, Entity Matching pages |
| IMEI / SIM-change handling | Proposed | Done (matching of handsets and reused numbers) | `matcher.py` |
