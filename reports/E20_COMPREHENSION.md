# E20 — Live comprehension study (Phase VIII, final)

**Status: complete.** 1,680/1,680 trials = 120 independent held-out cases × 7 representations ×
2 models. No trial was re-run selectively; every scheduled trial is present.

- Artifact: `results/live/e20-main-v1.trials.jsonl` (per-trial, resumable store)
- Protocol: `research/PROTOCOL_E20.md`, hash `59418e1c6c75` (frozen before any held-out call)
- Case sets: `datasets/e20_dev.json` (8, pilot only), `datasets/e20_test.json` (120, held out)
- Runner: `scripts/run_e20.py`; analysis: `scripts/analyse_e20.py`,
  `scripts/analyse_e20_corrected.py`, `scripts/classify_e20_failures.py`
- Verification gate: `scripts/verify_e20.py` — 840/840 cells round-trip exactly, no answer leaks

## Design (frozen)

- Unit of analysis: an independent (table, question) case; every case has its own seeded table;
  no table is shared between cases.
- 10 categories: exact retrieval, counting, multi-condition filtering, aggregation,
  default-exception reasoning, intersecting exception sets, arithmetic sequence, delta
  reconstruction, cross-column, negative conditions.
- Representations (identical information, lossless, decode-verified): minified JSON; typed CSV;
  TOON 1.2.0; JTON 1.0.3; ONTO 0.1.0 @ ea168805; OFFU V2; CIC (`plain_dicts=True`, full legend).
- Models: `deepseek-v4.1-flash-1017`, `qwen3.8-flash`; temperature 0; max_tokens 8192
  (calibrated on dev: 4096 truncated a 250-value sum; 8192 completes it).
- Ordering: one shuffle, seed 2028, trials interleaved across conditions.
- Scoring: conditional accuracy = correct among non-truncated, non-errored, parsed answers;
  **end-to-end success** = correct AND not truncated AND not errored, over all scheduled trials.
  Truncations/errors count as E2E failures and are never counted as wrong answers.
- Statistics: paired comparison on matched (model, case) ids; case-cluster bootstrap CI
  (2000 resamples, seed 2028).

## Resource accounting (observed, not estimated)

| | value |
|---|---|
| scheduled trials | 1,680 |
| API attempts | 1,668 |
| successful responses | 1,634 |
| failed responses | 34 |
| retries | 3 |
| weighted requests | 4,176 |
| provider input tokens | 10,945,025 |
| provider output tokens | 809,690 |
| trial-level cache hits (inferred) | 15 |

Reconciliation: attempts = validated successes (1,634) + failures (34) = 1,668, and
attempts = fresh trials + retries (3), so 1,665 fresh trials plus 15 trials served from the
response cache = 1,680. The 15 cache hits are inferred from ledger arithmetic; the store does
not record a per-trial `cached` flag. Provider token totals are identical in the ledger and in
the store's sum, so cached trials contributed no extra billed usage.

Missing usage: failed attempts were rejected by the provider before usage was reported
(`input_tokens = 0` in the record). They are **excluded from token totals, not counted as
zero consumption**; all per-representation token figures below are therefore *observed lower
bounds* on true consumption. The number of such trials per representation is reported in the
metric table.

The first batch hit a session cap (not a provider cap) and wrote 480 placeholder records. A second,
smaller set (16) was written when the ledger's circuit breaker fired after five consecutive
provider failures; `run_single` had wrongly converted that stop into a trial record. Both sets
were archived to `results/live/e20-main-v1.trials.quota-placeholders.jsonl`, removed, and re-run
(the harness now re-raises `QuotaExhausted` instead of writing a placeholder). Neither set is an
observation; neither enters any analysis.

## Results — end-to-end success (primary)

DeepSeek-v4.1-flash-1017 (n = 120 per cell):

| representation | e2e | 95% CI | conditional | errors | trunc |
|---|---|---|---|---|---|
| json | **0.775** | [0.700, 0.842] | 0.782 | 1 | 0 |
| jton | 0.767 | [0.692, 0.842] | 0.780 | 2 | 0 |
| csv | 0.742 | [0.658, 0.817] | 0.767 | 1 | 3 |
| toon | 0.742 | [0.658, 0.825] | 0.748 | 1 | 0 |
| offu_v2 | 0.725 | [0.642, 0.800] | 0.791 | 8 | 2 |
| cic | 0.642 | [0.550, 0.725] | 0.670 | 2 | 3 |
| onto | 0.317 | [0.233, 0.400] | 0.362 | 4 | 11 |

Qwen3.8-flash (n = 120 per cell):

| representation | e2e | 95% CI | conditional | errors | trunc |
|---|---|---|---|---|---|
| json | **0.775** | [0.700, 0.842] | 0.830 | 7 | 1 |
| toon | 0.775 | [0.700, 0.842] | 0.795 | 2 | 1 |
| csv | 0.767 | [0.692, 0.842] | 0.786 | 2 | 1 |
| jton | 0.750 | [0.675, 0.825] | 0.763 | 2 | 0 |
| offu_v2 | 0.725 | [0.642, 0.800] | 0.763 | 3 | 3 |
| cic | 0.633 | [0.550, 0.717] | 0.717 | 7 | 7 |
| onto | 0.350 | [0.267, 0.442] | 0.393 | 4 | 9 |

### Paired comparisons (matched by case)

| model | cic − json | cic − csv | cic − offu_v2 | cic − onto |
|---|---|---|---|---|
| deepseek | **−0.133** [−0.217, −0.058] | **−0.100** [−0.175, −0.017] | −0.083 [−0.175, +0.008] | **+0.325** [+0.217, +0.425] |
| qwen | **−0.142** [−0.242, −0.042] | **−0.133** [−0.233, −0.033] | −0.092 [−0.183, +0.000] | **+0.283** [+0.167, +0.392] |

CIC is **significantly less accurate than minified JSON and than typed CSV on both models**
(CIs exclude zero). CIC is not equivalent to OFFU V2: the CI upper bound touches 0 on both
models, so no equivalence claim is possible either way, and the point estimate is negative.
CIC is clearly and significantly more accurate than ONTO.

## Tokens per successful task — three distinct metrics

*A* = mean provider tokens among successful trials. *B* = mean tokens on cases where the
pair (CIC, representation) is jointly successful. *C* = all tokens consumed by the
representation (successes and failed attempts) ÷ successful trials. *missing* = failed
attempts with no reported usage (excluded from totals; lower bound).

| representation | successes | A mean/succ | B matched | C total/succ | missing |
|---|---|---|---|---|---|
| json | 186 | 12,098 | 2,913 | 14,302 | 2 |
| jton | 182 | 9,395 | 2,793 | 11,536 | 2 |
| toon | 182 | 8,183 | 2,874 | 10,062 | 1 |
| csv | 181 | 7,041 | 2,926 | 8,807 | 1 |
| onto | 80 | 5,924 | 2,737 | 22,921 | 8 |
| offu_v2 | 174 | 3,202 | 2,777 | 4,996 | 11 |
| cic | 153 | **3,132** | 3,132 | 5,663 | 5 |

Note the metrics disagree in meaning: A rewards small prompts but is computed only over
successes, so a representation can look cheap by succeeding only on easy cases; B holds the
case fixed and is the honest apples-to-apples cost; C charges the representation for its
failures.

**Correction (Phase IX audit).** An earlier version of this report compared CIC's *A* metric
(3,132) with OFFU V2's *B* metric (2,777), which is invalid. Recomputed on the same 134
jointly-successful cases: **CIC 2,777 vs OFFU V2 2,848, paired difference −71.7 tokens
[−264.7, +124.4]**. CIC is therefore marginally *cheaper*, not more expensive, on matched
successes, and the difference is not significant. The separate A means are CIC 3,132 and
OFFU V2 3,202.

## Compression-induced inference overhead (question 5)

Restricted to (model, case) pairs where both CIC and OFFU V2 succeed: n = 134.

| quantity | mean | 95% CI |
|---|---|---|
| input tokens saved by CIC | 347.5 | [179.5, 519.2] |
| **output tokens added by CIC** | **275.8** | [126.8, 451.7] |
| net total tokens (CIC − OFFU V2) | −71.7 | [−264.7, +124.4] |

CIC's smaller prompt is partly paid back as longer visible output: the output increase is
reliable (CI excludes 0) and offsets roughly 80% of the input saving; the net total difference
is not distinguishable from zero. This is the mechanism behind "OFFU V2 uses fewer total
tokens per success despite a larger payload" — and it is why the unmatched metric in the
previous session's partial table looked like an OFFU advantage.

We do **not** interpret provider-reported output tokens as a measurement of internal reasoning;
they are billed output, which may include reasoning the relay does not expose. All we can say
is that CIC answers were longer on the wire.

## Per-category end-to-end success (both models, 24 trials per cell)

| category | json | csv | toon | jton | onto | offu_v2 | cic |
|---|---|---|---|---|---|---|---|
| arithmetic_sequence | 22 | 24 | 24 | 24 | 24 | 24 | 24 |
| aggregation | 7 | 5 | 7 | 6 | 8 | 8 | 10 |
| counting | 17 | 16 | 15 | 16 | 4 | 16 | **9** |
| cross_column | 23 | 24 | 22 | 24 | 15 | 18 | 17 |
| default_exception | 22 | 24 | 23 | 23 | **0** | 24 | 24 |
| delta_reconstruction | 22 | 22 | 21 | 18 | 6 | 22 | **10** |
| exact_retrieval | 24 | 23 | 24 | 23 | 13 | 20 | 19 |
| exception_intersection | 24 | 23 | 23 | 24 | **0** | 23 | 22 |
| filtering_multi | 12 | 13 | 14 | 14 | 6 | 10 | 10 |
| negative_condition | 13 | 7 | 9 | 10 | 4 | 9 | 8 |

CIC's deficit is concentrated in **counting** (9/24 vs 17/24 for JSON) and
**delta reconstruction** (10/24 vs 22/24). It is at parity or best on default-exception
reasoning and intersections, where ONTO fails completely (0/24). Aggregation and negative
conditions are shared failures across representations.

## Primitive association (question 6)

Recovered by re-encoding each case with the exact live configuration
(`CIC(counter=cl100k, plain_dicts=True)`) and joining the chosen modes to CIC's outcome.
Counted at the **unique-trial** level (one row per model × case), so a case with the mode in
several columns counts once. `rate_easy` / `rate_hard` condition on how the *other* format
performed on the same table (≥ 0.75 vs < 0.5), a direct control for case difficulty.

| primitive | trials | fails | rate | easy | hard | failures by category |
|---|---|---|---|---|---|---|
| deflt | 87 | 3 | **0.03** | 0.03 | 0.00 | intersection 2, filtering 1 |
| dict | 39 | 11 | 0.28 | 0.23 | 0.67 | filtering 6, retrieval 3 |
| seq | 236 | 83 | 0.35 | 0.19 | 0.79 | negative 15, counting 14, aggregation 14 |
| raw | 109 | 58 | 0.53 | 0.26 | 0.84 | negative 15, aggregation 14, filtering 12 |
| rle | 40 | 22 | **0.55** | 0.50 | 0.50 | delta reconstruction 14, counting 8 |
| delta | 64 | 37 | **0.58** | 0.45 | 0.78 | delta reconstruction 14, counting 8 |

Co-occurrence control: delta appears almost exclusively with seq (37/64); delta+rle 22/40 vs
delta without rle 15/24 — i.e. the risk is not explained by co-occurring modes.

Delta columns fail on 45% of cases that *other* formats answer easily on the same table
(`rate_easy` 0.45), which is the strongest evidence that the delta reconstruction defect is
representation-specific rather than a hard-table artefact. RLE shows 0.50 on easy tables as
well — the count-value pairing in a long inline run list remains fragile. `deflt` is the most
robust primitive (3%), and CIC's advantage cases (default/intersection) are exactly the
`deflt` ones.

`raw` is the fallback mode and is selected for columns no other mode fits; its high failure
rate is an association with hard columns, not evidence that emitting values causes errors.

## Failure classification (CIC)

Mechanisms inferred from the raw replies (`scripts/classify_e20_failures.py`): RLE count–value
association; delta/sequence reconstruction; aggregation arithmetic; negation/filter; cross-column
reference; truncation; provider-side empty-content errors. For the delta and counting failures,
JSON/CSV/JTON succeeded on the *same* case in the majority of instances, so these are not
shared task errors.

## Sample size (planned vs achieved)

Pilot discordance: CIC vs CSV ψ = 0.188; CIC vs ONTO ψ = 0.312. For a two-sided 0.05 paired
test at 80% power:

- margin 0.10 → N ≈ 145 (vs CSV), ≈ 243 (vs ONTO)
- margin 0.15 → N ≈ 63 (vs CSV), ≈ 107 (vs ONTO)

Achieved N = 120 per model. The observed effects are larger than the margins, so the
CIC-vs-JSON/CSV comparisons are detected, but the study is only **powered for a 0.15 margin**;
treat the estimates as confirmatory for large effects and exploratory for differences below
0.10. This is a planned-power statement, not proof that unobserved differences do not exist.

## Limitations

- Two model families only; both are served by a third-party relay whose underlying model
  identities are unverified. Results are for the endpoints, not necessarily the named models.
- Failed attempts have no provider usage; all token totals are lower bounds.
- The relay reports billed output tokens but not internal reasoning, so output-token
  differences cannot be attributed to reasoning.
- ONTO and TOON were given full legends; a user who knows these formats by heart would not
  pay the legend cost.
- Cases use synthetic tables (plus the scoring of real-world bank data in E17); counting
  questions on 1,000-row tables may be intrinsically near the model's scanning limit.

## Conclusion

- **Payload compression (A): supported.** CIC is the smallest lossless encoding tested
  (E17: mean 0.322 of minified JSON vs 0.457–0.785 for competitors).
- **End-to-end efficiency (B): partially supported, with a caveat.** CIC consumes ~4× fewer
  provider tokens per successful task than JSON (C metric 5,663 vs 14,302) and ~40% fewer than
  CSV, but it succeeds less often; on mutually successful cases (metric B) it is not cheaper
  than OFFU V2, because it spends more output tokens.
- **Reasoning advantage (C): not supported.** CIC is significantly *less* accurate than JSON
  and CSV on the same information, and its failure modes concentrate in counting and delta
  reconstruction.
- **D / E: not supported by E20.** Structure did not predict better reasoning here — smaller
  encoding predicted worse comprehension for exactly the implicit-rule primitives (delta, rle).
