# E20 reconciliation — raw trial store vs report figures

**Authoritative source:** `results/live/e20-main-v1.trials.jsonl` (1,680 records, mtime 2026-12-11 00:53).
`results/e20-complete-summary.json` (mtime 2026-12-10 23:44) is **stale** and must not be used; the
Qwen cells in `reports/E20_COMPREHENSION.md` were derived from that stale summary.

## Store counts

- Trials: **1,680** (all lines parse). Distinct (model, case, condition) cells: **1,680** — every
  cell appears exactly once. **No duplicates.** 120 cases x 7 conditions x 2 models.
- Conditions present: json, csv, toon, jton, offu_v2, cic, onto.
- E2E success = `correct` AND no `error` AND not `truncated`. Errors: 30; truncations (non-error): 41.
- Report CIs are case-cluster bootstrap; the CIs below are Wilson 95%. Point estimates and counts
  are what is compared.

## Raw-store accuracy (authoritative)

E2E = successes/120; cond = correct among non-errored, non-truncated trials.

| model | condition | E2E (Wilson 95%) | conditional | err | trunc |
|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | json | 93/120 = 0.775 [0.692, 0.841] | 93/119 = 0.782 | 1 | 0 |
| | jton | 92/120 = 0.767 [0.683, 0.833] | 92/118 = 0.780 | 2 | 0 |
| | csv | 89/120 = 0.742 [0.657, 0.812] | 89/116 = 0.767 | 1 | 3 |
| | toon | 89/120 = 0.742 [0.657, 0.812] | 89/119 = 0.748 | 1 | 0 |
| | offu_v2 | 87/120 = 0.725 [0.639, 0.797] | 87/110 = 0.791 | 8 | 2 |
| | cic | 77/120 = 0.642 [0.553, 0.722] | 77/115 = 0.670 | 2 | 3 |
| | onto | 38/120 = 0.317 [0.240, 0.404] | 38/105 = 0.362 | 4 | 11 |
| | **pooled** | **565/840 = 0.673 [0.640, 0.704]** | 565/802 = 0.704 | | |
| qwen3.8-flash | json | 98/120 = **0.817** [0.738, 0.876] | 98/118 = 0.831 | 1 | 1 |
| | csv | 94/120 = **0.783** [0.701, 0.848] | 94/119 = 0.790 | 0 | 1 |
| | toon | 94/120 = **0.783** [0.701, 0.848] | 94/119 = 0.790 | 0 | 1 |
| | jton | 92/120 = **0.767** [0.683, 0.833] | 92/120 = 0.767 | 0 | 0 |
| | offu_v2 | 87/120 = 0.725 [0.639, 0.797] | 87/114 = 0.763 | 3 | 3 |
| | cic | 78/120 = **0.650** [0.561, 0.729] | 78/110 = 0.709 | 3 | 7 |
| | onto | 42/120 = 0.350 [0.271, 0.439] | 42/107 = 0.393 | 4 | 9 |
| | **pooled** | **585/840 = 0.696 [0.664, 0.727]** | 585/807 = 0.725 | | |

Pooled (both models, per condition): json 191/240 = 0.796; csv 183/240 = 0.762; toon 183/240 = 0.762;
jton 184/240 = 0.767; offu_v2 174/240 = 0.725; cic 155/240 = 0.646; onto 80/240 = 0.333. Overall 1,150/1,680 = 0.685.

## Discrepancies vs report text

### `results/e20-complete-summary.json` (stale; 5 Qwen cells wrong)

DeepSeek cells match the store exactly. Qwen cells are short by 12 E2E successes total:

| cell | summary e2e | raw e2e | diff | summary fail_trials | raw err+trunc |
|---|---|---|---|---|---|
| qwen\|json | 93 | 98 | −5 | 8 | 2 |
| qwen\|csv | 92 | 94 | −2 | 3 | 1 |
| qwen\|toon | 93 | 94 | −1 | 3 | 1 |
| qwen\|jton | 90 | 92 | −2 | 2 | 0 |
| qwen\|cic | 76 | 78 | −2 | 14 | 10 |

(qwen|onto 42 and qwen|offu_v2 87 match.)

### `reports/E20_COMPREHENSION.md`

The **DeepSeek results table matches the store exactly**. The Qwen table matches the stale summary;
current wording vs raw store:

| report wording (Qwen table) | raw store | difference |
|---|---|---|
| `json \| **0.775** \| [0.700, 0.842] \| 0.830 \| 7 \| 1` | 0.817 (98/120), cond 0.831, err 1, trunc 1 | E2E −0.042 (5 trials); errors overcounted by 6 |
| `toon \| 0.775 \| ... \| 0.795 \| 2 \| 1` | 0.783 (94/120), cond 0.790, err 0, trunc 1 | E2E −0.008; errors overcounted by 2 |
| `csv \| 0.767 \| ... \| 0.786 \| 2 \| 1` | 0.783 (94/120), cond 0.790, err 0, trunc 1 | E2E −0.017; errors overcounted by 2 |
| `jton \| 0.750 \| ... \| 0.763 \| 2 \| 0` | 0.767 (92/120), cond 0.767, err 0, trunc 0 | E2E −0.017; errors overcounted by 2 |
| `cic \| 0.633 \| ... \| 0.717 \| 7 \| 7` | 0.650 (78/120), cond 0.709, err 3, trunc 7 | E2E −0.017; cond +0.008; errors overcounted by 4 |

(qwen onto 0.350 / offu_v2 0.725 rows match.)

Paired comparisons (report: `| qwen | **−0.142** ... | **−0.133** ... | −0.092 ... | **+0.283** ... |`):
raw point estimates are cic−json **−0.167**, cic−csv −0.133 (matches), cic−offu_v2 **−0.075**,
cic−onto **+0.300**. All four DeepSeek paired estimates match the store. The "CIs exclude zero"
claim for qwen cic−json rests on bootstrap CIs of the stale −0.142; the raw deficit is larger.

Token table `successes` column (both models): report json 186, jton 182, toon 182, csv 181,
cic 153 vs raw **191, 184, 183, 183, 155** (onto 80 and offu_v2 174 match). Derived A/B/C token
metrics inherit these stale denominators and need recomputation.

Per-category table (both models, /24) — 11 cells disagree, report vs raw: aggregation/csv 5 vs 6;
arithmetic_sequence/json 22 vs 24; counting/json 17 vs 18; cross_column/json 23 vs 24 and
cross_column/toon 22 vs 23; default_exception/jton 23 vs 24; delta_reconstruction/json 22 vs 23;
exact_retrieval/cic 19 vs 20; exception_intersection/csv 23 vs 24; negative_condition/jton 10 vs 11
and negative_condition/cic 8 vs 9.

Header claims "1,680/1,680 trials" and "840/840 cells" are consistent with the store.

### `reports/RESEARCH_DECISION.md`

| report wording | raw store | difference |
|---|---|---|
| "CIC succeeds less often (E2E 0.642/0.633 vs JSON 0.775/0.775; paired −0.133 and −0.142, CIs exclude zero)" | cic 0.642/0.650 vs json 0.775/0.817; paired −0.133 and −0.167 | qwen E2Es stale (−0.017, −0.042); paired −0.142 should be −0.167 |
| "on general tables it is cheaper at a 13–14 pp accuracy loss (E20)" | deepseek 13.3 pp, qwen 16.7 pp | range should be 13–17 pp |
| "The E20 figures here are the Phase IX accounting (E2E 0.642/0.633 vs JSON 0.775/0.775 from `results/e20-complete-summary.json`); no earlier superseded numbers are used." | that file is stale for all five Qwen cells above | the cited source is itself the stale artifact |

"1,680 live comprehension trials" in the evidence-base header is correct.

## Duplicates

None. All 1,680 (model, case, condition) keys are unique; no cell occurs twice.

## Authoritative numbers

Use the raw store table above. In short: **all DeepSeek figures in E20_COMPREHENSION.md are correct**;
every Qwen figure sourced from `e20-complete-summary.json` is low by 1–5 trials, the largest being
qwen json (0.775 reported vs 0.817 actual) and the qwen cic−json paired deficit (−0.142 reported vs
−0.167 actual). RESEARCH_DECISION.md's E20 citations must be updated, and the token-table metrics
recomputed against the corrected success counts.