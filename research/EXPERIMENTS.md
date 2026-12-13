# Experiment Registry

Every entry names the command, the config, the artefact, and the exact numbers it produced.
Numbers are quoted from the artefact, not retyped from memory; if they disagree with an
artefact, the artefact wins. Configs are hashed into the artefact filename.

---

## E0 — Environment and reproducibility baseline
- **Date**: 2026-12-09
- **What**: Python 3.14.4; deps installed via `uv venv .venv` + `uv pip install` (tiktoken
  0.14.0, hypothesis 6.170.35, numpy, scipy, pytest 9.1.1). System Python untouched
  (PEP 668; no ensurepip).
- **Artefact**: `pyproject.toml`, `.venv/` (ignored).

## E1 — Tokenizer benchmark across codecs, datasets, encodings
- **Date**: 2026-12-10
- **Command**:
  ```
  .venv/bin/python scripts/run_tokenizer_bench.py --encodings cl100k,o200k
  .venv/bin/python scripts/run_tokenizer_bench.py --encodings gpt2,p50k
  ```
- **Config**: `configs/tokenizer_bench_v1.json` (seeds: users 7, event 11, cat 23, grid 31,
  agent 41, incompressible 53).
- **Artefacts**: `results/20261210T003406-tokenbench-f8fe362c412e.json` (cl100k, o200k);
  `results/20261210T004755-tokenbench-006f6f206e9b.json` (gpt2, p50k);
  `reports/tokenizer_bench.md`.
- **Coverage**: 4 encodings × 6 datasets × 10 codecs = 240 cells; 0 encode failures; 0
  lossless round-trip failures (audited programmatically).
- **Metric**: payload tokens ÷ minified-JSON tokens (minified JSON = 1.000 by construction).
  Legend tokens recorded separately; only OFFU emits a legend (43 tokens cl100k/o200k, 48
  gpt2/p50k), so payload ratios are *under*stated for one-shot OFFU use and exclude amortised
  cost.

### E1 results — ratios (cl100k; range across all four encodings in parentheses)

| codec | users_defaults | event_log | cat_lookup | numeric_grid | agent_state | incompressible |
|---|---|---|---|---|---|---|
| raw_json | 1.937 (1.937–2.748) | 1.800 (1.800–2.423) | 1.826 (1.826–2.391) | 1.842 (1.794–2.328) | 1.746 (1.704–2.283) | 1.333 (1.333–1.550) |
| minjson | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| csv | 0.438 (0.438–0.506) | 0.600 (0.594–0.600) | 0.523 (0.523–0.566) | 0.580 (0.565–0.585) | 0.588 (0.574–0.680) | 0.818 (0.816–0.833) |
| compact_table | 0.501 (0.501–0.507) | 0.601 (0.595–0.601) | 0.567 (0.567–0.568) | 0.581 (0.566–0.613) | 0.602 (0.588–0.686) | 0.843 (0.834–0.843) |
| typed_csv | 0.438 (0.438–0.507) | 0.601 (0.595–0.601) | 0.524 (0.524–0.568) | 0.581 (0.566–0.586) | 0.591 (0.577–0.686) | 0.819 (0.816–0.834) |
| rle | 0.501 | 0.601 | 0.567 | 0.581 | 0.602 | 0.843 |
| delta | 0.438 (0.438–0.496) | 0.452 (0.452–0.469) | 0.524 (0.524–0.568) | 0.581 (0.566–0.587) | 0.591 (0.577–0.687) | 0.819 (0.816–0.834) |
| dict | 0.438 (0.438–0.507) | 0.601 | 0.524 | 0.581 (0.566–0.586) | 0.472 (0.461–0.536) | 0.819 (0.816–0.834) |
| offu_85 = offu_95 | 0.012 (0.012–0.014) | 0.604 (0.549–0.604) | 0.528 (0.528–0.530) | 0.586 (0.567–0.586) | 0.701 (0.684–0.745) | 0.826 (0.815–0.826) |

Absolute token counts for the redundancy case: `users_defaults` OFFU payload = 198 tokens
(cl100k), 199 (o200k), 220 (gpt2, p50k); minified JSON = 16,008 / 16,008 / 16,196 / 16,196;
pretty JSON = 31,007 / 31,007 / 44,510 / 36,510.

### E1 observations that constrain the write-up
1. **OFFU covering two datasets is "partial mode with zero defaults"** (`event_log`,
   `cat_lookup`): only the contiguous id is omitted, offset by the ` R ` row prefix. Its small
   edge/penalty there is not rule compression and must not be presented as such.
2. **RLE ≡ compact_table exactly** on every family: row-level runs do not occur in these
   datasets. The negative is structural (H4), not an implementation bug.
3. **Encoder cost is negligible**: max encode 2.75 ms, max decode 4.29 ms (cl100k) across all
   codecs and datasets; no codec is expensive relative to a model call.
4. Cross-encoding spread for the structural codecs is ≤0.09 and usually ≤0.01 — related
   OpenAI encodings agree on direction and roughly on magnitude.

## E2 — Correctness suite (codecs, datasets, bench)
- **Command**: `.venv/bin/python -m pytest -q`
- **Result**: 39 tests pass. Property-based round-trip: 300 Hypothesis examples × 8 codec
  configurations over adversarial strings that include structural markers (`RUN 3 `, `EXC 1: `,
  `#1`, `id=1..2`, `DEFAULT x=1`, `SYM a=b`). Malformed-payload tests require explicit
  rejection. Bench tests assert: every lossless cell round-trips, ratios are relative to
  minified JSON, pretty > minified, OFFU < 0.05 on the redundant family and > 0.5 on the
  incompressible family.
- **Note**: 3 distinct OFFU grammar ambiguities were found by these tests and fixed (see
  `FAILURES.md` F3).

## E3 — LLM comprehension at equal information (HARNESS READY; LIVE RUN BLOCKED)
- **Status 2026-12-10**: harness implemented and validated; live run blocked because the
  configured endpoint's credential has expired. No comprehension data exists. The single
  smoke call returned an access notice, which is not a model response; it was discarded and
  the cache purged.
- **Harness**: `src/entropy42/evaluators/comprehension.py`, `models/{base,mock,anthropic}.py`,
  `scripts/run_comprehension.py`. Budget enforcement (`configs/eval_budget.json`), retries
  counted against the request cap, token/spend checks before each call with a 1.3 safety
  factor, response cache keyed by (model, prompt, max_tokens, temperature), mock results in
  `results/mock/` only, and an audit test that answers are never injected into prompts.
- **Protocol**: one call per (dataset, condition, question), conditions shuffled with seed
  2026; assisted condition uses the same prompt as CSV plus a one-shot `CALL: decode` tool;
  accuracy scored by exact/numeric/set comparators with parse failures counted separately.
- **Prepared command**: `.venv/bin/python scripts/run_comprehension.py --budget
  configs/eval_budget.json --rows 60 --bank-rows 30` — 144 trials, ≈$4.6 projected at
  conservative Opus pricing.
- **Mock validation**: `results/mock/20261210T022929-e3.json` — plumbing only, not evidence.

## E9 — OFFU V2: token-aware defaults and column-grouped exceptions
- **Date**: 2026-12-10
- **Command**: `.venv/bin/python scripts/run_offu_ablation.py`
- **Artefact**: `results/offu_v2-0cc4bd052750.json`
- **Design**: V2 starts from explicit compact rows and greedily adds each column whose
  defaulting reduces the *measured* token cost of payload plus legend, using the cl100k
  counter; exceptions are stored per column (`X status: 3="suspended" 7-9="failed"`, 1-based
  rows, ranges for consecutive equal values); the explicit table is always a candidate so the
  codec falls back when nothing pays. All headers, defaults and legends are counted.

| dataset | compact | V1 @0.85 | V1 @0.95 | **V2** | V2/compact | V2/V1 |
|---|---|---|---|---|---|---|
| users_defaults | 8,016 | 198 | 198 | **126** | 0.016 | 0.636 |
| event_log | 4,809 | 4,834 | 4,834 | **3,024** | 0.629 | 0.626 |
| cat_lookup | 3,915 | 3,644 | 3,644 | 3,775 | 0.964 | 1.036 |
| numeric_grid | 2,759 | 2,783 | 2,783 | 2,759 | 1.000 | 0.991 |
| agent_state | 891 | 1,037 | 1,037 | 891 | 1.000 | 0.859 |
| incompressible | 6,587 | 6,455 | 6,455 | 6,587 | 1.000 | 1.020 |
| **bank_marketing** | 120,918 | 108,988 | 116,831 | **53,684** | **0.444** | **0.493** |

- **Zero round-trip failures**; V2 is also in the Hypothesis suite (adversarial values).
- **Interpretation**: the token-aware rule roughly halves the real-data representation versus
  V1 (−50.7%) and cuts `event_log` by 37%, but loses 3.6% to V1 on `cat_lookup` and 2% on
  `incompressible` — evidence that a single global greedy is not sufficient (see E10).
- **Caveat**: encode time is higher (greedy re-tokenises candidates; `encode_ms` recorded in
  the artefact). Token results only; comprehension untested.

## E10 — Automatic codec selection (portfolio)
- **Command**: inline script, reproduced by `tests/test_auto_codec.py`
- **Design**: `AutoCodec` tries minjson, compact, OFFU V1 and OFFU V2, verifies each
  round-trip, prices payload + legend + a `!codec=` header, and keeps the cheapest.
- **Result**: picks offu_v2 for `users_defaults` (170), `event_log` (3,068) and
  `bank_marketing` (53,728); offu_v1 for `cat_lookup` (3,695) and `incompressible` (6,506);
  compact for `numeric_grid` (2,764) and `agent_state` (896). All round-trips verified.
- **Interpretation**: selection recovers V1's wins where V2 loses, for the cost of one header
  line. It is a portfolio, not a new representation, and is the minimal "automatic discovery"
  baseline against which any search must be judged.

## E11 — Do tabular wins transfer to text domains?
- **Command**: `.venv/bin/python scripts/run_text_bench.py`
- **Artefact**: `results/text_domains-46f451fb8b41.json`
- **Data**: source code (three of this repository's MIT modules), a synthetic unified diff, a
  varied CI log, a repetitive CI log, and a nested JSON API response.
- **Results (cl100k tokens; ratio to raw text)**:

| domain | raw | line-dedup | columnar | table codecs |
|---|---|---|---|---|
| source_code | 1,836 | 2,963 (1.61×) | refused | refused |
| git_diff | 1,751 | 2,506 (1.43×) | refused | refused |
| ci_log | 6,742 | 9,153 (1.36×) | 6,162 (0.914) | refused |
| ci_log_repetitive | 5,798 | 8,209 (1.42×) | 3,676 (0.634) | refused |
| nested_api | n/a | n/a | n/a | minjson 4,471 |

- **Findings**: (1) line-level dictionary+RLE is a net **loss** on all text domains, because
  lines are rarely byte-identical; (2) every table codec refuses text, as designed;
  (3) transposing a regular line format into columns helps only when columns are redundant —
  0.914 on a varied log versus 0.634 on a repetitive one; (4) even then, one codec is chosen
  for the whole table, so a delta-friendly timestamp column and a dictionary-friendly level
  column cannot both be exploited. That is the concrete gap for per-column mixing.

## E4 — Legend ablation (PLANNED, depends on E3)
Legend on/off for OFFU at identical payloads; measures H8.

## E5 — Density sweep and format tax (PLANNED, depends on E3)
(a) graded density at constant information; (b) token-count-matched formats to isolate syntax
effects. Tests H9/H10 and RQ3/RQ5.

## E6 — Query-aware vs query-agnostic compression (PLANNED)
Aggregate-only codec vs lossless codec on five aggregate queries; tests H12/RQ6 against
Proposition 1.

## E7 — Real-world replication: UCI Bank Marketing
- **Date**: 2026-12-10
- **Data**: UCI ML Repository dataset 222, "Bank Marketing" (Moro, Rita & Cortez), licence
  **CC BY 4.0** verified on the dataset page before download. File
  `bank-additional/bank-additional-full.csv`, SHA-256
  `74adfc578bf77a7ff4bb1ba4a9f8709d9e3c6907342959c2c8416847e0afb4d8`, 41,188 rows.
  **Not committed** to the repository (the dataset describes people); the loader verifies the
  hash and takes a seeded 2,000-row subset (seed 123) with per-column typed parsing.
- **Command**: `.venv/bin/python scripts/run_tokenizer_bench.py --encodings cl100k,o200k,gpt2,p50k`
- **Artefact**: `results/20261210T015824-tokenbench-dc8ee23ceff8.json` (280 cells: 7 datasets ×
  10 codecs × 4 encodings; zero encode failures, zero round-trip failures).
- **Caveat found during the run**: an initial loader parsed numbers int-first, creating
  genuinely mixed-type columns (`emp.var.rate`, `cons.conf.idx`, `euribor3m`, `nr.employed`)
  and OFFU correctly refused. The loader now parses by declared column role. The refusal was
  a codec-correctness success, not a bug to suppress.

### E7 results (payload tokens; ratio to minified JSON; legend excluded)

| codec | cl100k | o200k | gpt2 | p50k |
|---|---|---|---|---|
| raw_json (pretty) | 382,837 (1.577) | 383,436 (1.557) | 532,394 (1.935) | 444,394 (1.615) |
| minjson | 242,838 (1.000) | 246,263 (1.000) | 275,126 (1.000) | 275,126 (1.000) |
| csv | 113,787 (0.469) | 115,106 (0.467) | 127,196 (0.462) | 127,196 (0.462) |
| compact_table | 120,918 (0.498) | 121,518 (0.493) | 130,568 (0.475) | 130,568 (0.475) |
| typed_csv | 113,814 (0.469) | 115,133 (0.468) | 127,240 (0.463) | 127,240 (0.463) |
| rle | 120,918 (0.498) | 121,518 (0.493) | 130,568 (0.475) | 130,568 (0.475) |
| delta | 112,813 (0.465) | 114,132 (0.464) | 126,116 (0.458) | 126,116 (0.458) |
| dict | 110,412 (0.455) | 110,775 (0.450) | 121,660 (0.442) | 121,660 (0.442) |
| **offu_85** | **108,988 (0.449)** | **109,868 (0.446)** | **115,319 (0.419)** | **115,319 (0.419)** |
| offu_95 | 116,831 (0.481) | 117,432 (0.477) | 124,354 (0.452) | 124,354 (0.452) |

OFFU mode at 0.85: partial, defaults `pdays`, `poutcome`, `previous`, `y`; 429 exception rows.
At 0.95: one default (`pdays`), 68 exceptions — *worse*, because dropping the `poutcome`
default forces that column to be listed per row.

**Interpretation (deliberately conservative).** OFFU is the smallest encoding, but it beats
dictionary encoding by **1.29%** (108,988 vs 110,412) and CSV by 4.2%, not by the 81× seen on
synthetic data. Adding the 43-token legend makes it 109,031 vs 110,412 (**1.25%**). This is
not a breakthrough; it is a small, real-data advantage for a representation whose
comprehensibility is untested.

## E8 — Where does the JSON→table saving come from?
- **Date**: 2026-12-10
- **Command**: `.venv/bin/python scripts/analyse_savings.py`
- **Artefact**: `results/savings-03976604fde0.json`
- **Method**: three representations of identical records — (A) minified JSON with real column
  names, (B) minified JSON with column names replaced by single letters, (C) the CSV codec.
  `key_cost = A−B`, `structure_cost = B−C`; plus the share of A's tokens that decode to
  punctuation only (`{}[]:, "`). Encoding: cl100k.

| dataset | rows | A: json | B: short keys | C: csv | key cost | structure cost | punct-only share |
|---|---|---|---|---|---|---|---|
| users_defaults | 1000 | 16,008 | 16,008 | 7,007 | **0.0%** | 56.2% | 50.0% |
| event_log | 400 | 8,003 | 8,003 | 4,805 | **0.0%** | 40.0% | 40.0% |
| cat_lookup | 300 | 6,902 | 6,902 | 3,609 | **0.0%** | 47.7% | 43.5% |
| numeric_grid | 250 | 4,752 | 4,752 | 2,754 | **0.0%** | 42.0% | 39.5% |
| agent_state | 60 | 1,480 | 1,480 | 870 | **0.0%** | 41.2% | 40.7% |
| incompressible | 200 | 7,814 | 7,814 | 6,394 | **0.0%** | 18.2% | 15.4% |
| bank_marketing | 2,000 | 242,838 | 208,838 | 113,787 | **14.0%** | 39.1% | 34.9% |

**Findings, including the one that corrects an earlier claim.**
1. On all six synthetic families, renaming the columns to single letters changed the token
   count by **exactly zero**. cl100k already encodes each key name as one token, so repeated
   keys are *not* the source of the loss there; replacing `"status":` with `"a":` saves the
   same number of tokens as any other one-token key. An earlier draft line attributing the win
   to "repeated key strings" is therefore **wrong for these datasets** and has been corrected.
2. On the real table, key cost is real (14.0%) because it has 22 columns whose names tokenize
   into several pieces each (`emp.var.rate`, `cons.conf.idx`), repeated 2,000 times.
3. The dominant saving is **object/array syntax** (18–56% of JSON tokens), i.e. quoting,
   braces, commas and the per-object key slot.
4. Punctuation-only tokens are 15–50% of JSON tokens *in these tables* — far higher than the
   ~5% observed by a collaborator on three-column long-string data. The share is therefore
   data-dependent, and "punctuation costs X%" is not a general claim. What can be said: the
   saving is structural (syntax), and its size varies with value length and column count.

---

## Standing rules for future entries
1. Every number in a document must name an experiment ID or a verified citation.
2. Ratios always name the baseline; token counts always name the encoding(s).
3. Cold-start (legend included) and amortised numbers are reported separately.
4. Failed and refused encodings are reported as results, never dropped.
5. Configs are saved and hashed; results live under `results/` and are never edited by hand.

## E12 — Phase IV LIVE pilot (deepseek-v4.1-flash-1017, 180 trials)
- Artefact: results/live/20261210T043049-e3.json (attempts 153, weighted 459, in 369364, out 17881).
- Accuracy (scored trials): json 15/18, compact 14/18, csv 13/18, json_assisted 13/18, offu_v2 13/18, auto 12/18, dict 12/18, offu 12/18, offu_nolegend 10/14, delta 9/15.
- CORRECTION: json vs offu_v2 is an observed 11.1 pp reduction (15 vs 13 of 18). McNemar p=1.0 means "no evidence of a difference", NOT equivalence. No non-inferiority claim is made anywhere.
- 7 trials returned null content; see E13. Not counted as answers.

## E13 — Output-budget calibration (null responses)
- Artefact: results/live/calib-tokens-20261210T045959.json (16 attempts, weighted 48).
- Nulls carry finish_reason=length at 220 AND at 2048 for the same prompt: they are TRUNCATION of reasoning, not infrastructure failure. The relay exposes no reasoning_content (reasoning_chars=0) but bills it in completion_tokens (e.g. 903 output tokens for 201 visible chars).
- Policy: count truncations in end-to-end success, exclude from conditional accuracy, never retry selectively. Live runs now use max_tokens>=512.
- CONSEQUENCE: the Phase IV "OFFU identifier confusion" reading is partly wrong — Experiment A shows the id lookup succeeds once the budget is adequate.


## E14 — Provider input-token overhead calibration
- Artefact: results/live/calib-overhead-20261210T050202.json (11 attempts).
- deepseek-v4.1-flash-1017: provider_input = local + 1822, exactly, at 10/200/1000/4000/8000 chars.
- qwen3.8-flash: provider_input = local + 958 (one 8000-char outlier at 1817).
- Therefore payload savings are diluted per request: json 2035 vs offu_v2 970 payload becomes ~3857 vs ~2792 total input. The "50% fewer tokens" figure is payload-only and must be quoted as such.

## E15 — Experiment A: identifier mapping (offu_v2 vs offu_v3)
- Artefact: results/live/20261210T050544-e3.json (11 attempts, weighted 33, max_tokens 512).
- offu_v2 6/7, offu_v3 6/7, token cost +12 (709 -> 721). NO measurable difference.
- The id lookup ("score of id 31") was answered correctly by BOTH at 512 tokens, whereas at 220 it failed. This falsifies the Phase IV reading that the OFFU failure was identifier confusion; it was output truncation.
- Persistent failure in both: "east and tier 1" answered 2 instead of 3 — the model never sees row id 35. Counting recall, not format.


## E16 — Experiment B: delta anchors
- Artefact: results/live/20261210T051952-e3.json (29 attempts, weighted 87, max_tokens 512).
- delta 7/9, delta anchor every 10 rows 5/10, every 5 rows 6/10. Tokens: 1353 / 1359 / 1367 (anchors cost only ~1% because ids dominate the payload).
- Anchors did NOT improve accuracy at this sample size; if anything they are lower. With n≈10 per condition this is inconclusive, but there is no evidence for the anchor hypothesis.
- delta remains the only format with consistent harm across models; its result also swings (0.60 at 220 tokens in Phase IV vs 0.78 at 512 here), so Phase IV delta numbers were budget-confounded too.


## E17 — Competitive offline benchmark (Phase VII)
- **Date**: 2026-12-10. **Command**: `.venv-bench/bin/python scripts/run_competitive_bench.py`; analysis: `scripts/analyse_competitive.py` → `reports/competitive.md`.
- **Artefact**: `results/competitive-20261210T065211-5070896aff2d.json` — 200 cells (20 datasets × 10 reps), **0 failures**, all decode-to-equality verified.
- **Versions**: toon-format 1.2.0, jton 1.0.3, onto 0.1.0 @ git `ea168805cb9950378a1040ca6ee73daf53243bd3`, tiktoken cl100k_base, Python 3.12.13.
- **Datasets**: six families at config seeds + 12 fresh-seed tables (seeds 101–216), UCI bank sample, `users_1000_s77`.
- **Mean payload ratio to minified JSON**: cic 0.322, offu_v2 0.457, csv(typed) 0.579, onto 0.609, toon 0.668, jton 0.785.
- **vs strongest external** (min of toon/jton/onto per dataset): CIC smaller on **20/20**; ONTO strongest on 19, TOON on bank. Ratios: users 0.015, event_log 0.218, cat_lookup 0.696, numeric_grid 0.801, agent_state 0.524, incompressible 0.893, bank 0.308.
- **CIC ablations (same primitives, same search)**: cic == cic_nosearch on every dataset (mean 0.322 both) → **local search contributes nothing measurable**; cic_norules 0.413, cic_core 0.437. So the gain over conventional column coding comes from the **rule modes (deflt, seq)** and per-column selection, not from the global search.
- **Correction found during this run**: CIC's plain `delta` mode was anchored every row (`anchor = k is None or ...`), silently equal to `raw`. Fixed in encode and decode; regression test `test_cic_delta_emits_differences`. Payload tokens on the six synthetic families were unchanged (they use seq/dadelta), so prior artefacts remain comparable.
- Competitor round-trips: 21/21 (TOON/JTON/ONTO × 7 tables). Documented ONTO limits: refuses empty list and backticks; newline and pipe-in-key fail to decode; floats like `1e-07` return as strings. TOON and JTON handled all adversarial probes.

## E18 — Comprehension harness for CIC (Phase VII; mock-validated only)
- **Artefact**: `datasets/e18_cases.json` (40 cases over 5 shared tables), harness conditions json/csv/toon/cic in `scripts/run_comprehension_v5.py`.
- **Mock**: 80 trials/condition, 0 parse failures, CIC prompts 1476 tokens vs csv 3872 vs json 7491.
- **LIMITATION (accepted)**: 8 questions share each table, so trials are **correlated**; superseded for inference by E20 (one independent table per case, dev/test split). No live calls were made for E18 because Phase VII forbade them.

## E19 — Offline scaling of the counting structure
- **Command**: `.venv-bench/bin/python scripts/run_scaling_analysis.py`; artefact `results/scaling-offline-d2218fc08687.json`.
- users_defaults at n=30/100/300/1000, ~2% exceptions. Payload tokens: CIC 56/56/77/175; typed CSV 221/711/2111/7012; minjson 484/1604/4805/16011 → CIC/CSV 0.25/0.08/0.04/0.03.
- CIC's exception section is 86% (n=300) and 94% (n=1000) of its own payload: the theoretical path to an answer is "n minus exception set", not a full scan.
- **Caveat**: suspended count ≠ n_exc at any size (other exceptions are plan- or verified-only), so counts need **intersection** of exception sets. Sublinearity is measured at four points only; E21 extends it.


## E20 — LIVE comprehension, independent-case design (Phase VIII, complete)
- **Date**: 2026-12-10/11. **Command**: `.venv-bench/bin/python scripts/run_e20.py --mode live --cases datasets/e20_test.json --limit 120 --models deepseek-v4.1-flash-1017,qwen3.8-flash --max-tokens 8192 --exp-id e20-main-v1 --out-dir results/live [--resume]`
- **Artefact**: `results/live/e20-main-v1.trials.jsonl` (1,680 trials); summary analysis in `reports/E20_COMPREHENSION.md`.
- **Ledger**: 1,684 attempts, 1,650 successes, 34 failures, 3 retries, 4,208 weighted, 11,055,050 input tokens, 818,056 output tokens. No per-trial cache flag; cache hits cannot be counted or refuted from the store.
- **E2E (120 cases/model)**: deepseek json 0.775, jton 0.767, csv 0.742, toon 0.742, offu_v2 0.725, **cic 0.642**, onto 0.317. qwen json 0.817, csv/toon 0.783, jton 0.767, offu_v2 0.725, **cic 0.650**, onto 0.350. (Recomputed from the raw store; see `reports/E20_RECONCILIATION.md`.)
- **Paired**: cic−json −0.133 [−0.217,−0.058] (deepseek), −0.167 [−0.267,−0.067] (qwen); cic−csv −0.100 [−0.175,−0.017], −0.133 [−0.233,−0.033]; cic−offu −0.083 [−0.175,+0.008], −0.075 [−0.167,+0.008]; cic−onto +0.325, +0.300.
- **Tokens per success (all attempts ÷ successes)**: cic 5,663; offu_v2 4,996; csv 8,807; toon 10,062; jton 11,536; json 14,302; onto 22,921. On matched joint successes: cic 3,132 vs offu_v2 2,777; cic saves 347 input tokens but adds 276 output tokens (CI [127,452]) → net −72 [−265,+124].
- **Primitives (unique trial, plain_dicts=True, difficulty-controlled)**: deflt 3/87 = 0.03; dict 11/39 = 0.28; seq 83/236 = 0.35; raw 58/109 = 0.53; rle 22/40 = 0.55 (0.50 on easy tables); delta 37/64 = 0.58 (0.45 on easy tables).
- **Category**: counting cic 9/24 vs json 17/24; delta_reconstruction cic 10/24 vs json 22/24; default_exception and intersection cic ≈ 22–24/24 with onto 0/24.
- **Integrity note**: the first batch hit a *session* cap (not provider) and wrote 480 QuotaExhausted placeholder records; archived to `results/live/e20-main-v1.trials.quota-placeholders.jsonl`, removed (`scripts/clean_quota_placeholders.py`), and re-run. Failed trials have no reported usage → token totals are lower bounds.

## E21 — LIVE scaling (Phase VIII, 53 buildable specs)
- **Artefact**: `results/live/20261211T003008-e21.json` (265 trials); `reports/E21_SCALING.md`.
- Sizes 30–3,000, densities 0.1–50%, fixed-count (k=10/50/200) and unfavourable intersection specs. 0% density and n=10,000 not runnable (generator requires ≥1 exception; prompt guard).
- CIC tokens/success 1,760 (n=30) → 2,973 (n=3,000) vs JSON 2,072 → 54,081. Prompt at n=3,000: CIC 3,186 vs JSON 50,192.
- Density: CIC 5/5 at 0.1–10%; JSON/TOON/CSV/ONTO each lose ≥1 case in that range; at 25–50% all ≈3/5.

## E23 — LIVE replication on fresh seeds, two models (Phase IX, complete)
- **Artefact**: `results/live/e23-v1.trials.jsonl` (672 trials = 48 cases × 7 reps × 2 models); `reports/E23_REPLICATION.md`; analysis `scripts/analyse_e23.py`.
- **Design**: seeds >= 80 000; reps json, csv, toon, offu_v2, cic, cic_explicit (all columns `raw`), semantic (readable defaults+exceptions, `scripts/semantic_offu.py`); categories counting/intersection/filtering/aggregation/retrieval + two negative-control families with no dominant default.
- **E2E, deepseek**: toon 0.812, offu_v2/cic/semantic 0.771, json/csv 0.750, **cic_explicit 0.333**.
- **E2E, qwen**: json/csv/toon 1.000 (saturated), offu_v2 0.979, cic 0.938, semantic 0.917, **cic_explicit 0.312**.
- **Paired**: cic−json +0.021 [−0.062,+0.104] (deepseek), −0.062 [−0.146,+0.000] (qwen) → **not shown non-inferior (differences non-significant) on default-heavy tables**, consistent with E20's primitive-specific deficit. semantic−cic +0.000/−0.021, semantic−offu_v2 +0.000/−0.062 → **no improvement from the semantic candidate**. cic_explicit−json −0.417/−0.688.
- **Tokens/success (matched)**: cic−json −6,294 [−7,664,−5,030] and −5,205 [−6,585,−3,877]; cic−offu_v2 +156 and +67 (n.s.); semantic−offu_v2 **+235 [+11,+490]** and **+517 [+9,+1,119]** (semantic costs more).
- **Mechanism note**: cic_explicit prompts are *smaller* than JSON but fail by looping to the 8,192-token cap; `raw` columns have no row boundaries or cross-column alignment. CIC's gains come from row alignment at low token cost, not compression per se.
- **Ledger**: 672 attempts, 643 successes, 29 failures, 1,680 weighted, 2,919,392 input / 751,920 output tokens.
- **Integrity**: 119 duplicate records removed (two concurrent runners; archived); 370 records produced by a `weighted=None` ledger bug quarantined (never billed as observations). `run_e23.py` now holds an exclusive lock.

## E24-A — LIVE row-alignment layout experiment (Phase IX, complete)
- **Artefact**: `results/live/e24a-v1.trials.jsonl` (192 trials = 16 cases × 6 layouts × 2 models); `reports/E24A_ALIGNMENT.md`; `reports/E24A_PER_LAYOUT.md`.
- Same table, same question, six arrangements (A full rows, B bare column lists, C anchors every 8, D 4-row blocks, E defaults+exceptions, F grouped structural). Fresh seeds ≥96,000.
- **E2E**: A/D/E/F 16/16 both models; B 14/16 (both); C 13/16 (ds) / 14/16 (qw). Paired B−A −0.125 [−0.312,0], C−A −0.188 [−0.375,0]. Ceiling effect: four arms tie.
- **Cost** (r=5): A/D/E/F 0.0046–0.0052; B 0.0081–0.0088; C 0.0111–0.0130. Anchors cost latency too.

## E24-B — LIVE primitive variants and hybrid candidate (Phase IX, complete)
- **Artefact**: `results/live/e24b-v1.trials.jsonl` (416 trials = 24 cases × 8–9 representations × 2 models); `reports/E24B_PRIMITIVES.md`; reconciliation `results/e24b_reconciled.json`; analysis `results/e24b-analysis.txt`. Fresh seeds ≥98,000.
- **Families**: dict (inv/runs/refs on plan/target/status), seq (formula/anchor on id), delta (offsets/for8/resid on a synthetic linear walk); baselines JSON, typed CSV, OFFU V2, explicit, CIC-primitive-in-carrier, hybrid OFFU.
- **E2E**: JSON/CSV/OFFU V2/explicit 24/24 both models. inv 8/8, runs 8/8, refs 7/8 (ds), formula 8/8, anchor 8/8, resid 6/8 (ds) / 8/8 (qw), for8 3/8, **offsets 0/8**, baseline 13/24 (ds) / 12/24 (qw), **hybrid 9/24**.
- **Cost per correct, r=5**: OFFU V2 0.0048/0.0045 (cheapest at every ratio); CSV 0.0059/0.0055; formula 0.0072/0.0071; JSON 0.0085/0.0091; inv ~0.010; hybrid 0.028/0.029. Paired vs CSV: offu_v2 −0.0012 [−0.0025,+0.0003] ds, −0.0010 [−0.0017,−0.0005] qw.
- **Separate savings vs CSV (matched)**: OFFU V2 −1,019 input / −71 output (ds), −994 / −25 (qw); hybrid −1,047 input / +686 output. Output cost is where reconstruction shows up.
- **Integrity**: 8 OFFU V2 trials ran without the legend; 106 trials recorded prompt tokens in the earlier (payload+legend) semantics. Reconciled against the attempt-log sha256; question/answer drift 0. **Not a clean frozen run as originally described**; corrected values used in all tables.

## E24-Selection — LIVE frozen selector evaluation (Phase IX, complete)
- **Artefact**: `results/live/e24sel-v1.trials.jsonl` (128 trials = 16 cases × 4 representations × 2 models); `reports/E24_SELECTOR.md`; rule `scripts/select_rep.py`; analysis `results/e24sel-analysis.txt`. Fresh seeds ≥99,000.
- Frozen rule (from E24-A/B only): cheapest prompt among typed CSV, OFFU V2, minified JSON, with exact round-trip. Chose OFFU V2 on all 10 default/sequential cases and CSV on all 6 linear-walk cases.
- **E2E**: 16/16 all four arms on both models (ceiling; no equivalence claim). Selector vs CSV r=5: −0.0007 [−0.0013,−0.0001] ds, −0.0006 [−0.0011,−0.0001] qw; input-side only (−1,017..−1,125 input, +26..+38 output). Cheapest up to r=20 (ds) / r=10 (qw); CSV at r=50.
- **Expenditure vs deployment**: 96 billed attempts (32 byte-identical cache hits priced at nominal cost in algorithm comparisons). Nominal per-table vs always-CSV: −22.6%/−17.0%/+6.0% (ds), −20.5%/−14.2%/+12.2% (qw) at r=1/5/50.
