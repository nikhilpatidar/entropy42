# Economics analysis — cost per correct answer, per representation

**Offline analysis of the records already committed to this repository.**  Nothing here
is a new experiment: every number is computed from `results/public/trial_stores/*.trials.jsonl`,
`results/public/attempt_logs/*.attempts.jsonl` and `datasets/*.json` by
`scripts/analysis/run_analysis.py`, which makes no network call and no model call.

```
.venv/bin/python scripts/analysis/run_analysis.py            # the tables below
.venv/bin/python scripts/analysis/run_analysis.py --json out.json   # the same numbers, machine readable
```

The machine-readable form follows `agent-briefs/shared-economics-schema.md`.  Its
canonical price vector is the repository's **relative** regime (`currency:
relative_units`, input 1.0, cached 0.1, output 5.0, observed **2026-12-13**), imported
from `entropy42.evaluators.economics.RELATIVE_PRICING` so that the vector is defined
once (schema rule 10) rather than re-declared here.  The dollar figures in this report
are computed from the repository's own dated price artifact (§1) and are labelled as
such.

---

## 1. The pricing regime, and its date

Two regimes are used, and they are not interchangeable.

| regime | currency | observed | source | used for |
|---|---|---|---|---|
| **relative** (canonical export) | `relative_units` | **2026-12-13** | `entropy42.evaluators.economics.RELATIVE_PRICING` — the project's published ratios: input 1.0, cached input 0.1x input, output 5x input, per million tokens | the machine-readable export and the ratio sweep in §6 |
| **USD** (this report's dollars) | USD | **2026-12-10** | `configs/eval_budget.json` — `price_per_mtok_input: 15.0`, `price_per_mtok_output: 75.0`, `confirmed_by_user: true` | every dollar figure below |

The relative regime is not a quote and claims no vendor price; it exists so that two
representations can be compared and so that the canonical export never persists a
dollar figure.  The USD regime is the one the repository itself dated:

| field | value |
|---|---|
| observed | **2026-12-10** |
| source | `configs/eval_budget.json` — `price_per_mtok_input: 15.0`, `price_per_mtok_output: 75.0`, `confirmed_by_user: true` |
| currency | USD |
| unit | per million tokens |
| `input_uncached` | **$15.00** / Mtok |
| `input_cached` | **$1.50** / Mtok — **estimated**, not a quote |
| `output` | **$75.00** / Mtok |

Two things about this regime have to be said plainly.

**The cached-input price is an estimate.**  `configs/eval_budget.json` records an
input price and an output price and nothing else.  Every analyser in this repository
prices a cache hit at 0.1x the uncached input price (`PRICE_CACHED = 0.1`); that ratio
is applied here and the field is flagged `estimated` in the pricing block of every
record.  It is a convention, not a price anyone quoted.

**The absolute dollars are a scale, not a quote.**  The budget file's own note says the
prices are *assumed* Opus-class "because the endpoint is a relay"; the relay's real
per-token prices are recorded nowhere in the repository.  The dollar figures below are
therefore the right *shape* — how the three classes rank against each other — at an
Opus-class scale.  A reader with a real quote should recompute from the token counts,
which are measured and are published here.

Cost formula, per cell:

```
cost          = (input_uncached x 15 + input_cached x 1.5 + output x 75) / 1e6
$/correct     = cost of every billed attempt in the cell / correct answers
```

`$/correct` includes the usage of **failed, timed-out and retried attempts**: an
attempt that burned tokens and scored zero still cost money.

## 2. Ranking

The only ordering this analysis publishes is **by cost per correct answer**, then by
correctness, with nulls last.  Nothing is ever ranked by a combined token count.  A
representation that is cheap to send but wrong often is expensive per correct answer;
a representation that makes the model reason at length pays in output tokens, which are
the expensive class.  `rank_by_cost` in `scripts/analysis/analysis.py` implements this
and the test `test_nothing_is_ranked_by_a_combined_token_count` pins it.

Because the ranking depends on the price vector, the sensitivity sweep in §6 shows the
ranking across the output-price ratios the repository's analysers use (r = 1 … 50).
The head of the ranking is stable on `ood-v1` — `toon` on `qwen3.8-flash` leads at
r = 1, r = 5 and r = 50 — but **not** on `rp-v1`, where `row_template` leads at r = 1
and r = 5 (0.0032 and 0.0038) and `toon` leads at r = 50 (0.0072 against 0.0099 for
`row_template`).  The cheap-input arms only win while the output price is low; the
ordering past the first four cells changes with the ratio.  TOON's first place is a
coverage artefact (§7).

## 3. What the records carry, and what they do not

Three token classes are reported separately, as the schema requires:

* `input_uncached` — billed prompt tokens that were not served from the prompt cache;
* `input_cached` — billed prompt tokens that were served from the prompt cache;
* `output` — generated tokens.

**Thirty-seven cells have no cached class at all.**  They are every cell of
`e20-main-v1`, `e21-v1`, `e22-v1` and `e23-v1`: those four runs were written by a
runner that did not persist the relay's cached-token field, so the cached/uncached
split is genuinely unknown.  For those cells the schema's rule 11 applies —
`tokens.input_cached` is `null` (never `0`), `tokens.input_uncached` carries the
**measured total input** billed at the uncached rate, `derived.total_tokens` and
`cost_usd.total` are `null`, and there is **no point estimate** of cost per correct
answer.  The class breakdown is unavailable for these records; it is not guessed.
They are listed one by one in §5.

**Two stores hold rows that were never billed in their own experiment.**  `e24sel-v1`
carries 32 `selector` rows that replay a sibling arm's response, and `rp-rrt` carries
144 rows (three of four arms) that replay `rp-v1` responses; the local response cache
copied the usage of the response it replayed.  Those cells are marked
`attempts_source: replayed` in the records and in the tables, and the note in each
record names where the original attempt was billed.  The store totals exceed the
attempt-log totals by exactly those rows (§2 of the script output).

**Failed attempts reported no usage.**  The relay bills a failed attempt as zero
tokens, so its true consumption is unknown.  Every cell with a failed attempt carries
`usage_complete: false`, an `attempts_without_usage` count, a `≥` marker in front of
its `$/correct`, and a `bounds` block.  The bound's `upper` adds, for each
usage-less attempt, the largest observed per-attempt cost for the same model and
experiment — an assumption, labelled as one.

## 4. Per-representation tables

Every table below is at the pricing regime of §1 and covers the models named in its
first column.  `in uncached` / `in cached` / `output` are token counts; the `$`
columns are dollars at that regime; `$ total` is `null` where a class is unknown;
`$/correct` is `null` where there were no correct answers; `≥` marks a figure whose
failed attempts reported no usage.

### e20-main-v1 — E20 comprehension (in-distribution, 5 synthetic families)

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | cic | 346,276 | null | 81,132 | 5.1941 | null | 6.0849 | null | null | 120 | trial_store |
| deepseek-v4.1-flash-1017 | csv | 755,894 | null | 50,060 | 11.3384 | null | 3.7545 | null | null | 120 | trial_store |
| deepseek-v4.1-flash-1017 | json | 1,333,458 | null | 30,647 | 20.0019 | null | 2.2985 | null | null | 120 | trial_store |
| deepseek-v4.1-flash-1017 | jton | 1,028,822 | null | 24,652 | 15.4323 | null | 1.8489 | null | null | 120 | trial_store |
| deepseek-v4.1-flash-1017 | offu_v2 | 369,459 | null | 44,372 | 5.5419 | null | 3.3279 | null | null | 120 | trial_store |
| deepseek-v4.1-flash-1017 | onto | 805,036 | null | 122,283 | 12.0755 | null | 9.1712 | null | null | 120 | trial_store |
| deepseek-v4.1-flash-1017 | toon | 896,748 | null | 22,149 | 13.4512 | null | 1.6612 | null | null | 120 | trial_store |
| qwen3.8-flash | cic | 326,618 | null | 125,594 | 4.8993 | null | 9.4195 | null | null | 120 | trial_store |
| qwen3.8-flash | csv | 754,459 | null | 47,431 | 11.3169 | null | 3.5573 | null | null | 120 | trial_store |
| qwen3.8-flash | json | 1,310,605 | null | 43,447 | 19.6591 | null | 3.2585 | null | null | 120 | trial_store |
| qwen3.8-flash | jton | 1,049,792 | null | 22,416 | 15.7469 | null | 1.6812 | null | null | 120 | trial_store |
| qwen3.8-flash | offu_v2 | 397,208 | null | 58,332 | 5.9581 | null | 4.3749 | null | null | 120 | trial_store |
| qwen3.8-flash | onto | 791,500 | null | 114,886 | 11.8725 | null | 8.6165 | null | null | 120 | trial_store |
| qwen3.8-flash | toon | 889,175 | null | 30,655 | 13.3376 | null | 2.2991 | null | null | 120 | trial_store |

### e21-v1 — E21 scaling (in-distribution)

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | cic | 143,655 | null | 20,133 | 2.1548 | null | 1.5100 | null | null | 53 | trial_store |
| deepseek-v4.1-flash-1017 | csv | 537,440 | null | 14,699 | 8.0616 | null | 1.1024 | null | null | 53 | trial_store |
| deepseek-v4.1-flash-1017 | json | 1,045,034 | null | 19,633 | 15.6755 | null | 1.4725 | null | null | 53 | trial_store |
| deepseek-v4.1-flash-1017 | onto | 595,394 | null | 64,660 | 8.9309 | null | 4.8495 | null | null | 53 | trial_store |
| deepseek-v4.1-flash-1017 | toon | 649,044 | null | 17,248 | 9.7357 | null | 1.2936 | null | null | 53 | trial_store |

### e22-v1 — E22 interventions (explicit vs implicit, CIC only)

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | explicit | 214,588 | null | 63,226 | 3.2188 | null | 4.7420 | null | null | 72 | trial_store |
| deepseek-v4.1-flash-1017 | implicit | 165,933 | null | 75,373 | 2.4890 | null | 5.6530 | null | null | 72 | trial_store |
| qwen3.8-flash | explicit | 210,259 | null | 86,732 | 3.1539 | null | 6.5049 | null | null | 72 | trial_store |
| qwen3.8-flash | implicit | 170,741 | null | 58,338 | 2.5611 | null | 4.3754 | null | null | 72 | trial_store |

### e23-v1 — E23 replication (in-distribution, fresh seeds)

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | cic | 125,269 | null | 49,186 | 1.8790 | null | 3.6890 | null | null | 48 | trial_store |
| deepseek-v4.1-flash-1017 | cic_explicit | 184,489 | null | 69,790 | 2.7673 | null | 5.2343 | null | null | 48 | trial_store |
| deepseek-v4.1-flash-1017 | csv | 245,271 | null | 12,703 | 3.6791 | null | 0.9527 | null | null | 48 | trial_store |
| deepseek-v4.1-flash-1017 | json | 393,433 | null | 12,961 | 5.9015 | null | 0.9721 | null | null | 48 | trial_store |
| deepseek-v4.1-flash-1017 | offu_v2 | 131,845 | null | 43,824 | 1.9777 | null | 3.2868 | null | null | 48 | trial_store |
| deepseek-v4.1-flash-1017 | semantic | 119,941 | null | 36,763 | 1.7991 | null | 2.7572 | null | null | 48 | trial_store |
| deepseek-v4.1-flash-1017 | toon | 272,260 | null | 17,641 | 4.0839 | null | 1.3231 | null | null | 48 | trial_store |
| qwen3.8-flash | cic | 123,203 | null | 71,411 | 1.8480 | null | 5.3558 | null | null | 48 | trial_store |
| qwen3.8-flash | cic_explicit | 147,645 | null | 215,996 | 2.2147 | null | 16.1997 | null | null | 48 | trial_store |
| qwen3.8-flash | csv | 236,432 | null | 35,048 | 3.5465 | null | 2.6286 | null | null | 48 | trial_store |
| qwen3.8-flash | json | 402,174 | null | 32,206 | 6.0326 | null | 2.4154 | null | null | 48 | trial_store |
| qwen3.8-flash | offu_v2 | 135,868 | null | 58,836 | 2.0380 | null | 4.4127 | null | null | 48 | trial_store |
| qwen3.8-flash | semantic | 136,738 | null | 58,826 | 2.0511 | null | 4.4120 | null | null | 48 | trial_store |
| qwen3.8-flash | toon | 264,824 | null | 36,729 | 3.9724 | null | 2.7547 | null | null | 48 | trial_store |

### e24a-v1 — E24-A row-alignment layouts

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | col_anchor8 | 45,442 | 0 | 20,214 | 0.6816 | 0.0000 | 1.5160 | 2.1977 | ≥0.1691 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | col_lists | 44,594 | 0 | 14,569 | 0.6689 | 0.0000 | 1.0927 | 1.7616 | 0.1258 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | defaults_rows | 54,348 | 0 | 3,877 | 0.8152 | 0.0000 | 0.2908 | 1.1060 | 0.0691 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | row_blocks4 | 57,872 | 0 | 4,643 | 0.8681 | 0.0000 | 0.3482 | 1.2163 | 0.0760 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | row_explicit | 55,944 | 0 | 4,005 | 0.8392 | 0.0000 | 0.3004 | 1.1395 | 0.0712 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | structural | 55,235 | 0 | 4,413 | 0.8285 | 0.0000 | 0.3310 | 1.1595 | 0.0725 | 16 | attempt_log |
| qwen3.8-flash | col_anchor8 | 48,562 | 0 | 22,928 | 0.7284 | 0.0000 | 1.7196 | 2.4480 | 0.1883 | 16 | attempt_log |
| qwen3.8-flash | col_lists | 46,250 | 0 | 15,379 | 0.6937 | 0.0000 | 1.1534 | 1.8472 | 0.1319 | 16 | attempt_log |
| qwen3.8-flash | defaults_rows | 54,255 | 0 | 4,125 | 0.8138 | 0.0000 | 0.3094 | 1.1232 | 0.0702 | 16 | attempt_log |
| qwen3.8-flash | row_blocks4 | 58,660 | 0 | 4,767 | 0.8799 | 0.0000 | 0.3575 | 1.2374 | 0.0773 | 16 | attempt_log |
| qwen3.8-flash | row_explicit | 54,996 | 0 | 4,454 | 0.8249 | 0.0000 | 0.3341 | 1.1590 | 0.0724 | 16 | attempt_log |
| qwen3.8-flash | structural | 56,023 | 0 | 4,814 | 0.8403 | 0.0000 | 0.3610 | 1.2014 | 0.0751 | 16 | attempt_log |

### e24b-v1 — E24-B primitive variants

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | anchor | 53,367 | 12,288 | 1,761 | 0.8005 | 0.0184 | 0.1321 | 0.9510 | 0.1189 | 8 | attempt_log |
| deepseek-v4.1-flash-1017 | baseline | 125,306 | 21,504 | 37,203 | 1.8796 | 0.0323 | 2.7902 | 4.7021 | ≥0.3617 | 26 | attempt_log |
| deepseek-v4.1-flash-1017 | csv | 101,320 | 26,624 | 7,750 | 1.5198 | 0.0399 | 0.5813 | 2.1410 | 0.0892 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | explicit | 165,100 | 25,856 | 7,374 | 2.4765 | 0.0388 | 0.5531 | 3.0683 | 0.1278 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | for8 | 27,100 | 5,504 | 11,260 | 0.4065 | 0.0083 | 0.8445 | 1.2593 | 0.4198 | 8 | attempt_log |
| deepseek-v4.1-flash-1017 | formula | 48,361 | 10,240 | 1,618 | 0.7254 | 0.0154 | 0.1213 | 0.8621 | 0.1078 | 8 | attempt_log |
| deepseek-v4.1-flash-1017 | hybrid | 57,765 | 15,104 | 39,118 | 0.8665 | 0.0227 | 2.9339 | 3.8230 | ≥0.4248 | 26 | attempt_log |
| deepseek-v4.1-flash-1017 | inv | 63,252 | 12,544 | 3,215 | 0.9488 | 0.0188 | 0.2411 | 1.2087 | 0.1511 | 8 | attempt_log |
| deepseek-v4.1-flash-1017 | json | 168,656 | 25,600 | 6,488 | 2.5298 | 0.0384 | 0.4866 | 3.0548 | 0.1273 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | offsets | 25,408 | 4,608 | 5,169 | 0.3811 | 0.0069 | 0.3877 | 0.7757 | null | 9 | attempt_log |
| deepseek-v4.1-flash-1017 | offu_v2 | 82,246 | 21,248 | 6,057 | 1.2337 | 0.0319 | 0.4543 | 1.7198 | 0.0717 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | refs | 68,396 | 9,472 | 6,523 | 1.0259 | 0.0142 | 0.4892 | 1.5294 | 0.2185 | 8 | attempt_log |
| deepseek-v4.1-flash-1017 | resid | 25,281 | 6,144 | 7,752 | 0.3792 | 0.0092 | 0.5814 | 0.9698 | 0.1616 | 8 | attempt_log |
| deepseek-v4.1-flash-1017 | runs | 71,325 | 10,240 | 8,777 | 1.0699 | 0.0154 | 0.6583 | 1.7435 | 0.2179 | 8 | attempt_log |
| qwen3.8-flash | anchor | 53,483 | 11,264 | 2,486 | 0.8022 | 0.0169 | 0.1865 | 1.0056 | 0.1257 | 8 | attempt_log |
| qwen3.8-flash | baseline | 133,393 | 26,624 | 50,919 | 2.0009 | 0.0399 | 3.8189 | 5.8598 | ≥0.4883 | 24 | attempt_log |
| qwen3.8-flash | csv | 101,739 | 20,864 | 5,760 | 1.5261 | 0.0313 | 0.4320 | 1.9894 | 0.0829 | 24 | attempt_log |
| qwen3.8-flash | explicit | 164,924 | 27,648 | 9,369 | 2.4739 | 0.0415 | 0.7027 | 3.2180 | 0.1341 | 24 | attempt_log |
| qwen3.8-flash | for8 | 25,759 | 6,784 | 9,232 | 0.3864 | 0.0102 | 0.6924 | 1.0890 | ≥0.3630 | 8 | attempt_log |
| qwen3.8-flash | formula | 48,321 | 10,240 | 1,480 | 0.7248 | 0.0154 | 0.1110 | 0.8512 | 0.1064 | 8 | attempt_log |
| qwen3.8-flash | hybrid | 61,148 | 16,768 | 39,922 | 0.9172 | 0.0252 | 2.9941 | 3.9365 | ≥0.4374 | 24 | attempt_log |
| qwen3.8-flash | inv | 63,780 | 10,240 | 4,156 | 0.9567 | 0.0154 | 0.3117 | 1.2838 | 0.1605 | 8 | attempt_log |
| qwen3.8-flash | json | 172,455 | 27,008 | 8,517 | 2.5868 | 0.0405 | 0.6388 | 3.2661 | 0.1361 | 24 | attempt_log |
| qwen3.8-flash | offsets | 22,340 | 5,120 | 2,560 | 0.3351 | 0.0077 | 0.1920 | 0.5348 | null | 8 | attempt_log |
| qwen3.8-flash | offu_v2 | 80,326 | 18,432 | 5,163 | 1.2049 | 0.0276 | 0.3872 | 1.6198 | 0.0675 | 24 | attempt_log |
| qwen3.8-flash | refs | 69,080 | 6,144 | 8,267 | 1.0362 | 0.0092 | 0.6200 | 1.6654 | 0.2082 | 8 | attempt_log |
| qwen3.8-flash | resid | 23,961 | 7,424 | 5,596 | 0.3594 | 0.0111 | 0.4197 | 0.7903 | 0.0988 | 8 | attempt_log |
| qwen3.8-flash | runs | 71,213 | 8,576 | 4,142 | 1.0682 | 0.0129 | 0.3106 | 1.3917 | 0.1740 | 8 | attempt_log |

### e24sel-v1 — E24-Selection frozen selector

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 51,600 | 12,928 | 1,939 | 0.7740 | 0.0194 | 0.1454 | 0.9388 | 0.0587 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | json | 89,791 | 15,488 | 2,232 | 1.3469 | 0.0232 | 0.1674 | 1.5375 | 0.0961 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | offu_v2 | 41,570 | 6,784 | 2,348 | 0.6236 | 0.0102 | 0.1761 | 0.8098 | 0.0506 | 16 | attempt_log |
| deepseek-v4.1-flash-1017 | selector | 39,358 | 7,168 | 2,376 | 0.5904 | 0.0108 | 0.1782 | 0.7793 | 0.0487 | 16 | **replayed** |
| qwen3.8-flash | csv | 53,028 | 12,288 | 1,955 | 0.7954 | 0.0184 | 0.1466 | 0.9605 | 0.0600 | 16 | attempt_log |
| qwen3.8-flash | json | 89,782 | 12,800 | 2,269 | 1.3467 | 0.0192 | 0.1702 | 1.5361 | 0.0960 | 16 | attempt_log |
| qwen3.8-flash | offu_v2 | 40,269 | 9,728 | 2,647 | 0.6040 | 0.0146 | 0.1985 | 0.8172 | 0.0511 | 16 | attempt_log |
| qwen3.8-flash | selector | 41,357 | 7,680 | 2,568 | 0.6204 | 0.0115 | 0.1926 | 0.8245 | 0.0515 | 16 | **replayed** |

### ood-v1 — OOD-V1 frozen codecs on out-of-distribution schemas

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 399,862 | 134,144 | 47,074 | 5.9979 | 0.2012 | 3.5305 | 9.7297 | 0.0839 | 120 | attempt_log |
| deepseek-v4.1-flash-1017 | group_defaults | 377,792 | 136,192 | 75,039 | 5.6669 | 0.2043 | 5.6279 | 11.4991 | ≥0.1045 | 120 | attempt_log |
| deepseek-v4.1-flash-1017 | json | 667,756 | 125,824 | 45,675 | 10.0163 | 0.1887 | 3.4256 | 13.6307 | 0.1175 | 120 | attempt_log |
| deepseek-v4.1-flash-1017 | offu_v2 | 418,832 | 131,968 | 59,859 | 6.2825 | 0.1980 | 4.4894 | 10.9699 | ≥0.0988 | 124 | attempt_log |
| deepseek-v4.1-flash-1017 | row_template | 352,645 | 107,392 | 70,112 | 5.2897 | 0.1611 | 5.2584 | 10.7092 | ≥0.0931 | 120 | attempt_log |
| deepseek-v4.1-flash-1017 | toon | 256,603 | 65,920 | 29,611 | 3.8490 | 0.0989 | 2.2208 | 6.1687 | ≥0.0791 | 81 | attempt_log |
| qwen3.8-flash | csv | 402,412 | 164,224 | 41,030 | 6.0362 | 0.2463 | 3.0772 | 9.3598 | ≥0.0828 | 124 | attempt_log |
| qwen3.8-flash | group_defaults | 380,673 | 158,848 | 71,850 | 5.7101 | 0.2383 | 5.3887 | 11.3371 | ≥0.1060 | 122 | attempt_log |
| qwen3.8-flash | json | 612,892 | 238,336 | 41,211 | 9.1934 | 0.3575 | 3.0908 | 12.6417 | 0.1099 | 120 | attempt_log |
| qwen3.8-flash | offu_v2 | 433,333 | 162,048 | 53,157 | 6.5000 | 0.2431 | 3.9868 | 10.7298 | ≥0.0958 | 121 | attempt_log |
| qwen3.8-flash | row_template | 371,435 | 139,136 | 75,605 | 5.5715 | 0.2087 | 5.6704 | 11.4506 | ≥0.1004 | 121 | attempt_log |
| qwen3.8-flash | toon | 254,487 | 104,960 | 26,485 | 3.8173 | 0.1574 | 1.9864 | 5.9611 | 0.0764 | 78 | attempt_log |

### rp-v1 — E25 response policy p1-answer-only (in-distribution)

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 86,387 | 26,496 | 1,727 | 1.2958 | 0.0397 | 0.1295 | 1.4651 | 0.0610 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | group_defaults | 86,428 | 22,400 | 2,983 | 1.2964 | 0.0336 | 0.2237 | 1.5537 | 0.0647 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | json | 138,029 | 29,184 | 1,780 | 2.0704 | 0.0438 | 0.1335 | 2.2477 | 0.0937 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | offu_v2 | 88,721 | 21,632 | 8,131 | 1.3308 | 0.0324 | 0.6098 | 1.9731 | ≥0.0822 | 25 | attempt_log |
| deepseek-v4.1-flash-1017 | row_template | 70,195 | 22,656 | 3,529 | 1.0529 | 0.0340 | 0.2647 | 1.3516 | 0.0563 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | toon | 92,870 | 27,264 | 1,859 | 1.3930 | 0.0409 | 0.1394 | 1.5734 | 0.0656 | 24 | attempt_log |
| qwen3.8-flash | csv | 84,335 | 35,840 | 1,929 | 1.2650 | 0.0538 | 0.1447 | 1.4635 | 0.0610 | 24 | attempt_log |
| qwen3.8-flash | group_defaults | 86,736 | 27,648 | 2,921 | 1.3010 | 0.0415 | 0.2191 | 1.5616 | 0.0651 | 24 | attempt_log |
| qwen3.8-flash | json | 141,693 | 30,208 | 2,207 | 2.1254 | 0.0453 | 0.1655 | 2.3362 | 0.0973 | 24 | attempt_log |
| qwen3.8-flash | offu_v2 | 89,273 | 30,976 | 9,931 | 1.3391 | 0.0465 | 0.7448 | 2.1304 | 0.0888 | 24 | attempt_log |
| qwen3.8-flash | row_template | 70,531 | 27,008 | 3,069 | 1.0580 | 0.0405 | 0.2302 | 1.3287 | 0.0578 | 24 | attempt_log |
| qwen3.8-flash | toon | 92,285 | 36,864 | 1,552 | 1.3843 | 0.0553 | 0.1164 | 1.5560 | 0.0648 | 24 | attempt_log |

### rp-v1-p0 — E25 response policy p0-historical (in-distribution)

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 80,839 | 31,104 | 3,308 | 1.2126 | 0.0467 | 0.2481 | 1.5073 | 0.0628 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | group_defaults | 83,612 | 26,880 | 4,925 | 1.2542 | 0.0403 | 0.3694 | 1.6639 | 0.0723 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | json | 132,809 | 35,200 | 3,150 | 1.9921 | 0.0528 | 0.2362 | 2.2812 | 0.0950 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | offu_v2 | 85,837 | 32,256 | 6,327 | 1.2876 | 0.0484 | 0.4745 | 1.8105 | 0.0754 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | row_template | 68,259 | 22,784 | 4,863 | 1.0239 | 0.0342 | 0.3647 | 1.4228 | 0.0593 | 24 | attempt_log |
| deepseek-v4.1-flash-1017 | toon | 94,278 | 27,520 | 2,989 | 1.4142 | 0.0413 | 0.2242 | 1.6796 | 0.0700 | 24 | attempt_log |
| qwen3.8-flash | csv | 82,415 | 39,424 | 2,986 | 1.2362 | 0.0591 | 0.2240 | 1.5193 | 0.0633 | 24 | attempt_log |
| qwen3.8-flash | group_defaults | 81,788 | 36,864 | 8,132 | 1.2268 | 0.0553 | 0.6099 | 1.8920 | 0.0788 | 24 | attempt_log |
| qwen3.8-flash | json | 133,786 | 43,264 | 2,995 | 2.0068 | 0.0649 | 0.2246 | 2.2963 | 0.0957 | 24 | attempt_log |
| qwen3.8-flash | offu_v2 | 87,269 | 37,248 | 12,255 | 1.3090 | 0.0559 | 0.9191 | 2.2840 | 0.0952 | 24 | attempt_log |
| qwen3.8-flash | row_template | 68,455 | 31,616 | 5,041 | 1.0268 | 0.0474 | 0.3781 | 1.4523 | 0.0605 | 24 | attempt_log |
| qwen3.8-flash | toon | 81,617 | 46,592 | 3,303 | 1.2243 | 0.0699 | 0.2477 | 1.5419 | 0.0642 | 24 | attempt_log |

### rp-rrt — E25 readable row-template variant

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | in uncached | in cached | output | $ uncached | $ cached | $ output | $ total | $/correct | attempts | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 86,387 | 26,496 | 1,727 | 1.2958 | 0.0397 | 0.1295 | 1.4651 | 0.0610 | 24 | **replayed** |
| deepseek-v4.1-flash-1017 | json | 138,029 | 29,184 | 1,780 | 2.0704 | 0.0438 | 0.1335 | 2.2477 | 0.0937 | 24 | **replayed** |
| deepseek-v4.1-flash-1017 | row_template | 70,195 | 22,656 | 3,529 | 1.0529 | 0.0340 | 0.2647 | 1.3516 | 0.0563 | 24 | **replayed** |
| deepseek-v4.1-flash-1017 | row_template_readable | 111,917 | 20,608 | 2,081 | 1.6788 | 0.0309 | 0.1561 | 1.8657 | 0.0811 | 24 | attempt_log |
| qwen3.8-flash | csv | 84,335 | 35,840 | 1,929 | 1.2650 | 0.0538 | 0.1447 | 1.4635 | 0.0610 | 24 | **replayed** |
| qwen3.8-flash | json | 141,693 | 30,208 | 2,207 | 2.1254 | 0.0453 | 0.1655 | 2.3362 | 0.0973 | 24 | **replayed** |
| qwen3.8-flash | row_template | 70,531 | 27,008 | 3,069 | 1.0580 | 0.0405 | 0.2302 | 1.3287 | 0.0578 | 24 | **replayed** |
| qwen3.8-flash | row_template_readable | 110,905 | 32,384 | 1,834 | 1.6636 | 0.0486 | 0.1376 | 1.8497 | 0.0771 | 24 | attempt_log |

### Experiment totals

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| experiment | cells | $ measured | $ upper bound | cached class | attempts |
|---|---|---|---|---|---|
| e20-main-v1 | 14 | 227.1800 | 248.4612 | **null (not recorded)** | 1,680 |
| e21-v1 | 5 | 54.7865 | 54.7865 | **null (not recorded)** | 265 |
| e22-v1 | 4 | 32.6980 | 39.7917 | **null (not recorded)** | 288 |
| e23-v1 | 14 | 100.1849 | 120.7567 | **null (not recorded)** | 672 |
| e24a-v1 | 12 | 17.5968 | 17.9702 | recorded | 192 |
| e24b-v1 | 28 | 56.3098 | 70.7519 | recorded | 421 |
| e24sel-v1 | 8 | 8.2037 | 8.2037 | recorded | 128 |
| ood-v1 | 12 | 124.1874 | 142.0715 | recorded | 1,371 |
| rp-v1 | 12 | 20.5409 | 20.7977 | recorded | 289 |
| rp-v1-p0 | 12 | 21.3511 | 21.3511 | recorded | 288 |
| rp-rrt | 8 | 13.9082 | 13.9082 | recorded | 192 |

Measured spend over every cell of the record set: **$676.95** at this regime.  Of that,
$262.10 sits in the seven stores that recorded the cache split and $414.85 in the four
that did not — where the measured *total* input is priced at the uncached rate, so
that part is itself a lower bound on the true spend.  Attempts with no recorded usage
are in neither figure: 39 of the 129 cells have at least one, and adding the largest
observed per-attempt cost for each of them gives a whole-set upper bound of **$758.85**.
That upper bound is an assumption, not a measurement.

## 5. Representations whose class breakdown is unavailable

Stated cell by cell, as the brief requires, rather than hidden behind a default.
For each of these, `tokens.input_cached` is `null`: the store carries no
prompt-cache breakdown, the cached/uncached split is unavailable for that record, and
there is no point estimate of cost per correct answer.

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| experiment | model | representation | attempts | attempts without usage |
|---|---|---|---|---|
| e20-main-v1 | deepseek-v4.1-flash-1017 | cic | 120 | 2 |
| e20-main-v1 | deepseek-v4.1-flash-1017 | csv | 120 | 1 |
| e20-main-v1 | deepseek-v4.1-flash-1017 | json | 120 | 1 |
| e20-main-v1 | deepseek-v4.1-flash-1017 | jton | 120 | 2 |
| e20-main-v1 | deepseek-v4.1-flash-1017 | offu_v2 | 120 | 8 |
| e20-main-v1 | deepseek-v4.1-flash-1017 | onto | 120 | 4 |
| e20-main-v1 | deepseek-v4.1-flash-1017 | toon | 120 | 1 |
| e20-main-v1 | qwen3.8-flash | cic | 120 | 3 |
| e20-main-v1 | qwen3.8-flash | csv | 120 | 0 |
| e20-main-v1 | qwen3.8-flash | json | 120 | 1 |
| e20-main-v1 | qwen3.8-flash | jton | 120 | 0 |
| e20-main-v1 | qwen3.8-flash | offu_v2 | 120 | 3 |
| e20-main-v1 | qwen3.8-flash | onto | 120 | 4 |
| e20-main-v1 | qwen3.8-flash | toon | 120 | 0 |
| e21-v1 | deepseek-v4.1-flash-1017 | cic | 53 | 0 |
| e21-v1 | deepseek-v4.1-flash-1017 | csv | 53 | 0 |
| e21-v1 | deepseek-v4.1-flash-1017 | json | 53 | 0 |
| e21-v1 | deepseek-v4.1-flash-1017 | onto | 53 | 0 |
| e21-v1 | deepseek-v4.1-flash-1017 | toon | 53 | 0 |
| e22-v1 | deepseek-v4.1-flash-1017 | explicit | 72 | 4 |
| e22-v1 | deepseek-v4.1-flash-1017 | implicit | 72 | 2 |
| e22-v1 | qwen3.8-flash | explicit | 72 | 2 |
| e22-v1 | qwen3.8-flash | implicit | 72 | 2 |
| e23-v1 | deepseek-v4.1-flash-1017 | cic | 48 | 1 |
| e23-v1 | deepseek-v4.1-flash-1017 | cic_explicit | 48 | 7 |
| e23-v1 | deepseek-v4.1-flash-1017 | csv | 48 | 0 |
| e23-v1 | deepseek-v4.1-flash-1017 | json | 48 | 1 |
| e23-v1 | deepseek-v4.1-flash-1017 | offu_v2 | 48 | 0 |
| e23-v1 | deepseek-v4.1-flash-1017 | semantic | 48 | 4 |
| e23-v1 | deepseek-v4.1-flash-1017 | toon | 48 | 0 |
| e23-v1 | qwen3.8-flash | cic | 48 | 1 |
| e23-v1 | qwen3.8-flash | cic_explicit | 48 | 13 |
| e23-v1 | qwen3.8-flash | csv | 48 | 0 |
| e23-v1 | qwen3.8-flash | json | 48 | 0 |
| e23-v1 | qwen3.8-flash | offu_v2 | 48 | 0 |
| e23-v1 | qwen3.8-flash | semantic | 48 | 2 |
| e23-v1 | qwen3.8-flash | toon | 48 | 0 |

Thirty-seven cells.  For each of them the cost per correct answer can still be
**bracketed** by the cache-split range the script prints: the lower end prices every
input token as cached, the upper end prices every input token as uncached.  For
example `e20-main-v1` / `qwen3.8-flash` / `toon` sits between $0.0142 and $0.1419 per
correct answer; `e23-v1` / `qwen3.8-flash` / `csv` between $0.0074 and $0.0739.  These
ranges are wide because they price the *whole* input at the two extremes; the true
value depends on the cache-hit fraction, which the records do not carry.

## 6. Sensitivity to the output price

The cost per correct answer in the repository's **relative** regime (input = 1, cached
= 0.1, output = r; observed **2026-12-13**, canonical source
`entropy42.evaluators.economics.RELATIVE_PRICING`), the same regime the existing
reports use, so the numbers can be
compared line for line with `reports/OOD_V1.md` and `reports/E23_COST_TABLES.md`.

### ood-v1

*Pricing: relative regime, observed 2026-12-13 (`entropy42.evaluators.economics.RELATIVE_PRICING`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 0.0040 | 0.0044 | 0.0056 | 0.0076 | 0.0117 | 0.0239 |
| deepseek-v4.1-flash-1017 | group_defaults | 0.0042 | 0.0049 | 0.0070 | 0.0104 | 0.0172 | 0.0377 |
| deepseek-v4.1-flash-1017 | json | 0.0063 | 0.0067 | 0.0078 | 0.0098 | 0.0137 | 0.0256 |
| deepseek-v4.1-flash-1017 | offu_v2 | 0.0044 | 0.0050 | 0.0066 | 0.0093 | 0.0147 | 0.0309 |
| deepseek-v4.1-flash-1017 | row_template | 0.0038 | 0.0044 | 0.0062 | 0.0093 | 0.0154 | 0.0336 |
| deepseek-v4.1-flash-1017 | toon | 0.0038 | 0.0041 | 0.0053 | 0.0072 | 0.0110 | 0.0224 |
| qwen3.8-flash | csv | 0.0041 | 0.0044 | 0.0055 | 0.0073 | 0.0110 | 0.0219 |
| qwen3.8-flash | group_defaults | 0.0044 | 0.0050 | 0.0071 | 0.0104 | 0.0171 | 0.0373 |
| qwen3.8-flash | json | 0.0059 | 0.0063 | 0.0073 | 0.0091 | 0.0127 | 0.0235 |
| qwen3.8-flash | offu_v2 | 0.0045 | 0.0050 | 0.0064 | 0.0088 | 0.0135 | 0.0277 |
| qwen3.8-flash | row_template | 0.0040 | 0.0047 | 0.0067 | 0.0100 | 0.0166 | 0.0365 |
| qwen3.8-flash | toon | 0.0037 | 0.0041 | 0.0051 | 0.0068 | 0.0102 | 0.0204 |

### rp-v1

*Pricing: relative regime, observed 2026-12-13 (`entropy42.evaluators.economics.RELATIVE_PRICING`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| model | representation | r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 0.0038 | 0.0039 | 0.0041 | 0.0044 | 0.0051 | 0.0073 |
| deepseek-v4.1-flash-1017 | group_defaults | 0.0038 | 0.0039 | 0.0043 | 0.0049 | 0.0062 | 0.0099 |
| deepseek-v4.1-flash-1017 | json | 0.0059 | 0.0060 | 0.0062 | 0.0066 | 0.0074 | 0.0096 |
| deepseek-v4.1-flash-1017 | offu_v2 | 0.0041 | 0.0045 | 0.0055 | 0.0072 | 0.0106 | 0.0207 |
| deepseek-v4.1-flash-1017 | row_template | 0.0032 | 0.0033 | 0.0038 | 0.0045 | 0.0060 | 0.0104 |
| deepseek-v4.1-flash-1017 | toon | 0.0041 | 0.0041 | 0.0044 | 0.0048 | 0.0055 | 0.0079 |
| qwen3.8-flash | csv | 0.0037 | 0.0038 | 0.0041 | 0.0045 | 0.0053 | 0.0077 |
| qwen3.8-flash | group_defaults | 0.0039 | 0.0040 | 0.0043 | 0.0049 | 0.0062 | 0.0098 |
| qwen3.8-flash | json | 0.0061 | 0.0062 | 0.0065 | 0.0069 | 0.0079 | 0.0106 |
| qwen3.8-flash | offu_v2 | 0.0043 | 0.0047 | 0.0059 | 0.0080 | 0.0121 | 0.0245 |
| qwen3.8-flash | row_template | 0.0033 | 0.0035 | 0.0039 | 0.0045 | 0.0059 | 0.0099 |
| qwen3.8-flash | toon | 0.0041 | 0.0041 | 0.0043 | 0.0046 | 0.0053 | 0.0072 |

The relative-regime figures reproduce `reports/OOD_V1.md` exactly at r = 5 (the test
`test_the_published_ood_numbers_are_reproduced` pins all twelve of them).

## 7. Ranking by cost per correct answer

Selected rows of the full ranking (the script prints all of them, per experiment).

*Pricing: USD regime, observed 2026-12-10 (`configs/eval_budget.json`). Models: deepseek-v4.1-flash-1017, qwen3.8-flash.*

| experiment | rank | model | representation | $/correct | correct | e2e |
|---|---|---|---|---|---|---|
| ood-v1 | 1 | qwen3.8-flash | toon | 0.0764 | 78/78 | 1.000 |
| ood-v1 | 2 | deepseek-v4.1-flash-1017 | toon | ≥0.0791 | 78/78 | 1.000 |
| ood-v1 | 3 | qwen3.8-flash | csv | ≥0.0828 | 113/120 | 0.942 |
| ood-v1 | 4 | deepseek-v4.1-flash-1017 | csv | 0.0839 | 116/120 | 0.967 |
| ood-v1 | 11 | qwen3.8-flash | json | 0.1099 | 115/120 | 0.958 |
| ood-v1 | 12 | deepseek-v4.1-flash-1017 | json | 0.1175 | 116/120 | 0.967 |
| e24b-v1 | 1 | qwen3.8-flash | offu_v2 | 0.0675 | 24/24 | 1.000 |
| e24b-v1 | 2 | deepseek-v4.1-flash-1017 | offu_v2 | 0.0717 | 24/24 | 1.000 |
| e24b-v1 | 3 | qwen3.8-flash | csv | 0.0829 | 24/24 | 1.000 |
| e24b-v1 | 13 | qwen3.8-flash | json | 0.1361 | 24/24 | 1.000 |
| rp-v1 | 1 | deepseek-v4.1-flash-1017 | row_template | 0.0563 | 24/24 | 1.000 |
| rp-v1 | 11 | deepseek-v4.1-flash-1017 | json | 0.0937 | 24/24 | 1.000 |
| rp-rrt | 1 | deepseek-v4.1-flash-1017 | row_template | 0.0563 | 24/24 | 1.000 |
| rp-rrt | 5 | qwen3.8-flash | row_template_readable | 0.0771 | 24/24 | 1.000 |

**TOON's first place on `ood-v1` is a coverage artefact.**  It is priced on the 78
cases it can encode; it declines `numeric_vals` (19 cases), `real_uci` (6) and 17 of
19 `nullable_mixed`.  On the 78-case subset shared by every arm it is no cheaper per
correct answer than typed CSV, and on the full 120-case subset it is not a
representation at all.  The ranking is only meaningful between arms that cover the
same cases.

**The readable row-template arm costs more and does not do better.**  Its billed input
rises from 3,869 to 5,522 tokens per trial on deepseek — **+42.7%** — which is 70,195
uncached plus 22,656 cached over 24 cases, against 111,917 plus 20,608; it answers
23/24 instead of 24/24, and its cost per correct answer is $0.0811 against $0.0563.
This is the same trade-off `reports/ROW_TEMPLATE_READABLE.md` records (at the relative
regime: 0.00541 against 0.00375).

## 8. Limitations

1. **The price vector is an assumption.**  `configs/eval_budget.json` prices the
   endpoint as Opus-class because it is a relay.  The absolute dollars here are a
   scale, not a quote; the token counts are measured and can be re-priced.
2. **The cached-input price is a ratio, not a price.**  0.1x the uncached input
   price is the repository's convention, applied to a field the budget file does not
   record.  It is flagged `estimated` in every record.
3. **Thirty-seven cells have no cached class.**  For those, cost per correct answer
   has no point estimate; the range in §5 brackets it.
4. **Failed attempts are billed as zero tokens.**  Their real consumption is unknown,
   so every figure for a cell with a failed attempt is a lower bound marked `≥`, and
   the `bounds.upper` is an assumption built on the largest observed single attempt.
5. **Two stores contain replayed rows.**  32 rows in `e24sel-v1` and 144 rows in
   `rp-rrt` carry the usage of responses billed in another experiment.  The cost per
   correct answer of those cells is the cost of producing those answers, not spend in
   that experiment; the cells are marked `replayed`.
6. **Four stores have no attempt log at all.**  For `e20`, `e21`, `e22` and `e23` the
   attempt count is the trial count, and the retries those runs made are not
   separable from the records.  Their cost per correct answer is therefore not
   comparable with the cells that have an attempt log.
7. **The in-distribution sample is 24 cases and sits at the ceiling.**  Most
   in-distribution cells answer 24/24, so their `$/correct` compares the cost of a
   perfect run and cannot separate a good representation from a better one.
8. **No figure here is a tuned result.**  Every number is read from records that were
   produced before this analysis existed; no representation was tuned on the
   evaluation set and no case was selected after the fact.

## 9. Reproducing

```
.venv/bin/python scripts/analysis/run_analysis.py
.venv/bin/python scripts/analysis/run_analysis.py --json /tmp/records.json
.venv/bin/python -m pytest tests/test_analysis_economics.py -q
```

`scripts/analysis/` reads only committed files, writes nothing into `results/`, and
prints the same bytes on every run (the determinism test runs it twice and compares).
