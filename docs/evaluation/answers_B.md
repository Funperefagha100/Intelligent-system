# Facilitator answer key, Set B

Do not show this to participants. Answers were computed with plain pandas from the clean files, then cross-checked against the generator's answer key.

**T1** usable records: **12,514**. Rubric: exact = 1; within 1% = 0.5.

**T2** top 3 contacts: 2348058491430 (157); 2349020468541 (135); 2348127531525 (25). Rubric: 3 correct = 1; 2 correct = 0.5.

**T3** shared contacts: **3**. Rubric: exact = 1; within 10% = 0.5.

**T4** bursts (pair, calls in the densest 24 h, start): 2347061014688 / 2348117985690 (46, 2026-10-17 17:12); 2347082584022 / 2348105153863 (27, 2026-09-28 17:47); 2348037453211 / 2349014054818 (34, 2026-11-01 16:00); 2348058491430 / 2348073275601 (27, 2026-10-07 16:17). Cross-check with generator key: matches. Rubric: score = correct pairs / true pairs, minus 0.25 per wrong pair, not below 0.

**T5** final account **6113830741**, **4** transfers. Rubric: account and count right = 1; account right only = 0.5.

**T6** structuring pairs (sender / receiver, transfers, start): 5371228855 / 6531339465 (7, 2026-09-13); 8297574120 / 0621991883 (6, 2026-09-20). Cross-check with generator key: matches. Rubric as T4.

**T7** (extended) account **0285129390**; top counterparties: 7277052842 (4); 2345048095 (4). Rubric: account right and both counterparties right = 1; account only = 0.5.

**T8** (extended) mainly used in **Lagos** (54% of located events); same site within 30 min as 2348058491430 on **5** day(s). Rubric: area and days right = 1; area only = 0.5.

Scoring notes: record 0 when a participant runs out of time with no answer. Partial answers get the partial score in the rubric. Note the time in seconds when the participant says 'done' or when the cap is reached.
