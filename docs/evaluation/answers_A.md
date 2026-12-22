# Facilitator answer key, Set A

Do not show this to participants. Answers were computed with plain pandas from the clean files, then cross-checked against the generator's answer key.

**T1** usable records: **12,393**. Rubric: exact = 1; within 1% = 0.5.

**T2** top 3 contacts: 2347032892866 (141); 2348138909728 (82); 2347062782827 (15). Rubric: 3 correct = 1; 2 correct = 0.5.

**T3** shared contacts: **2**. Rubric: exact = 1; within 10% = 0.5.

**T4** bursts (pair, calls in the densest 24 h, start): 2347032892866 / 2348033397401 (39, 2026-11-11 15:01); 2347080790320 / 2348100047113 (38, 2026-11-06 16:01); 2348060651801 / 2348127500170 (45, 2026-09-24 20:20); 2349010067626 / 2349018053100 (36, 2026-11-16 18:13). Cross-check with generator key: matches. Rubric: score = correct pairs / true pairs, minus 0.25 per wrong pair, not below 0.

**T5** final account **0284276246**, **4** transfers. Rubric: account and count right = 1; account right only = 0.5.

**T6** structuring pairs (sender / receiver, transfers, start): 5344300910 / 9465190986 (7, 2026-09-19); 8914117393 / 0293333468 (7, 2026-10-10). Cross-check with generator key: matches. Rubric as T4.

**T7** (extended) account **0163159996**; top counterparties: 8567243807 (3); 0293333468 (2). Rubric: account right and both counterparties right = 1; account only = 0.5.

**T8** (extended) mainly used in **Lagos** (57% of located events); same site within 30 min as 2347032892866 on **5** day(s). Rubric: area and days right = 1; area only = 0.5.

Scoring notes: record 0 when a participant runs out of time with no answer. Partial answers get the partial score in the rubric. Note the time in seconds when the participant says 'done' or when the cap is reached.
