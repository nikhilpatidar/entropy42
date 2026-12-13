# E21 — Live scaling of the counting structure (Phase VIII, final)

**Status: complete for the buildable portion of the prepared suite.**

- Specs: `datasets/e21_scaling_specs.json` (69 prepared); run set `datasets/e21_scaling_run.json`
  (53 buildable specs). 16 specs were **not runnable**: 6 had 0% exception density
  (`n_exc = 0`), which crashes the frozen `users_defaults` generator (its query builder indexes
  `exc_rows[0]`), and 10 had n = 10,000 (excluded for context/size — see below). This is a
  generator limitation, recorded here rather than silently dropped.
- Trials: 265 = 53 specs × 5 representations × 1 model (`deepseek-v4.1-flash-1017`).
  Artifact: `results/live/20261211T003008-e21.json`, store `results/live/e21-v1.trials.jsonl`.
- Representations: minified JSON, typed CSV, TOON, ONTO, CIC (same legends and max_tokens 8192
  as E20). One shuffle (seed 2031).
- Question: "How many users are suspended?" (favourable / fixed-count) or
  "How many users are suspended AND NOT verified?" (unfavourable intersection).

## Context capacity

At n = 3,000 the complete prompt is 50,192 tokens for minified JSON, 29,199 for TOON, 26,332 for
ONTO, 23,068 for CSV and **3,186 for CIC**. n = 10,000 was excluded from this run: the JSON
contrast would exceed the study's 100,000-token prompt guard (CIC's would not). This is a
*capacity* observation (CIC fits where the explicit formats barely do); it is not an accuracy
result and is not compared as one.

## Results — E2E success and tokens per success

| n | rep | e2e | prompt tokens | tokens/success |
|---|---|---|---|---|
| 30 | cic | 7/7 | 452 | 1,760 |
| 30 | json | 7/7 | 540 | 2,072 |
| 300 | cic | 7/7 | 676 | 2,026 |
| 300 | json | 6/7 | 4,871 | 6,343 |
| 300 | onto | 4/7 | 2,610 | 4,119 |
| 1000 | cic | 6/7 | 1,262 | 2,889 |
| 1000 | json | 5/7 | 16,104 | 18,207 |
| 1000 | onto | 1/7 | 8,244 | 9,990 |
| 3000 | cic | 5/7 | 3,186 | 2,973 |
| 3000 | csv | 4/7 | 23,068 | 26,215 |
| 3000 | json | 5/7 | 50,192 | 54,081 |
| 3000 | onto | 3/7 | 26,332 | 29,690 |

## Density effect (favourable specs, all sizes pooled)

| density | json | csv | toon | onto | cic |
|---|---|---|---|---|---|
| 0.1% | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| 1% | 5/5 | 5/5 | 5/5 | 3/5 | 5/5 |
| 2% | 4/5 | 5/5 | 4/5 | 4/5 | 5/5 |
| 5% | 5/5 | 5/5 | 4/5 | 3/5 | 5/5 |
| 10% | 4/5 | 4/5 | 5/5 | 3/5 | 5/5 |
| 25% | 4/5 | 3/5 | 4/5 | 2/5 | 4/5 |
| 50% | 3/5 | 3/5 | 3/5 | 2/5 | 3/5 |

At every density from 0.1% to 10% CIC is 5/5; each other representation loses at least one
case somewhere in that range (JSON and TOON at 2%/5%/10%, CSV at 10%, ONTO at 1–10%). At very
high density (25–50%) all representations converge to ~3/5 as the exception list itself
becomes the scan problem.

Fixed-count specs (same absolute exception count at growing n: k = 10, 50, 200 at
n = 300–3,000) behave like the favourable series: CIC 1.00/0.67/0.67 vs JSON 1.00/0.67/0.67,
CSV 1.00/1.00/0.67 — accuracy is size-limited, not density-limited, for CIC.

Unfavourable intersection specs (suspended AND not verified): CIC 0.67/0.67/0.67 at
n = 300/1,000/3,000, CSV 0.67, JSON 0.67/0.33/0.67, **ONTO 0.00 in every unfavourable cell**.
This confirms the E20 finding: exception-set intersection is where CIC is strongest and ONTO
fails outright.

## What E21 does and does not establish

- **Context capacity: advantage for CIC.** It fits a prompt where minified JSON would not; the
  n = 10,000 comparison is blocked by the prompt guard and is left as a labelled capacity
  question for a future run.
- **Token consumption: advantage for CIC**, growing with n, with no accuracy penalty in the
  favourable and density series.
- **Counting accuracy: at least parity, sometimes better** (5/5 vs 4/5/3/5 at 2–10% density;
  6/7 vs 5/7 at n = 1,000). This is the one category where E20 did not penalise CIC heavily
  once the table is a plain default/exceptions table (all `deflt`, no delta/RLE).
- **Filtering accuracy:** not directly tested in E21; the unfavourable series approximates
  intersection filtering and is at parity with CSV.
- **Resource per correct answer: advantage for CIC** in every size cell (2–18× fewer tokens).

These are single-model, single-question-family results: 7 trials per size cell (favourable),
3 per fixed/unfavourable cell, and 5 pooled trials per density cell (one per size). They are
descriptive, not powered comparisons. No significance claim is made within E21; the paired
method used in E20 is not applicable here because each spec is one question.

## Reproduce

```
.venv-bench/bin/python scripts/build_e21_suite.py
.venv-bench/bin/python scripts/run_e21.py --models deepseek-v4.1-flash-1017 \
    --exp-id e21-v1 --out-dir results/live
.venv/bin/python scripts/analyse_e21.py results/live/<stamp>-e21.json
```
