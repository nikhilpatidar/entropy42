# Response-policy evaluation protocol (rp-v1)

**Status: pre-registered, not yet run.** This document fixes the design before any API call.
The runner (`scripts/run_response_policy.py`) refuses to run live without a coordinator-supplied
`--exp-id` and a confirmed budget; the analysis (`scripts/analyse_response_policy.py`) is
offline. No live numbers appear here.

## Problem

The historical comprehension prompt (`src/entropy42/prompt.py::PROMPT_TEMPLATE`) asks the model
to "reply with reasoning (brief) and then a final line in exactly this form: ANSWER: <value>".
Every experiment since E3 has used that one template. Two consequences:

1. **Output tokens dominate cost at realistic price ratios.** At output/input price ratios of
   5-50 (E23/E24 use exactly this grid), a policy that asks for reasoning buys accuracy with
   billed output tokens, and the study never priced that trade against the input-side savings
   the representation work found.
2. **Visible answer length and billed reasoning tokens were never separated.** The relay
   exposes `reasoning_chars` and an optional `reasoning_content` field, but `research/EXPERIMENTS.md`
   records that on these endpoints "the relay exposes no reasoning_content (reasoning_chars=0)
   but bills it in completion_tokens (e.g. 903 output tokens for 201 visible chars)". So a trial
   can report a short visible answer and a large billed output, and the historical runs could not
   say which policy caused the gap.

This protocol compares response policies **at equal representation**, so the policy contrast is
not confounded with a representation choice, and reports visible answer length separately from
billed tokens.

## Response policies

Four policies are defined; three are run, one is marked unavailable with a documented reason.
The templates live in `src/entropy42/protocol/prompts.py` as frozen module-level constants.
`p0-historical` is byte-identical to `entropy42.prompt.PROMPT_TEMPLATE` (asserted in
`tests/test_protocol.py`).

| id | runs | asks for reasoning | instruction (after the question) |
|---|---|---|---|
| `p0-historical` | yes | yes | the historical template, verbatim: "Reply with reasoning (brief) and then a final line in exactly this form: ANSWER: <value>" |
| `p1-answer-only` | yes | no | "Reply with the final answer on a single line in exactly this form, and write nothing else: ANSWER: <value>" |
| `p2-structured` | yes | yes | "Reply with exactly one JSON object and nothing else. It must have exactly these keys, in this order: `reason` (one sentence of at most 25 words, naming the decisive row(s) or the computation), `answer` (the answer, as a string). No other keys, no commentary, no code fences." |
| `p3-reasoning-budget` | **no** | n/a | unavailable; see below |

All three runnable policies share the same data frame (the `<data>...</data>` block, the optional
legend note, and the question), so the only difference between them is the instruction text. A
policy contrast is therefore not a prompt-size contrast.

### p3-reasoning-budget: unavailable, with the documented reason

The only transport in this project is the OpenAI-compatible chat route
(`src/entropy42/models/openai_compat.py`, `POST /v1/chat/completions`). `reports/RELAY_METADATA.md`
documents what that relay exposes: usage counters, prompt-cache counters, and an optional
`reasoning_content` field on `choices[0].message`. It documents **no request-side parameter that
controls reasoning tokens** - no `reasoning_effort`, no `budget_tokens`, no reasoning split in
`usage` - and the relay's served model identity is itself unverified, so a guessed parameter
could not be attributed to a known backend. The client body is exactly
`{model, messages, temperature, max_tokens|max_completion_tokens}` and no other field is
documented as accepted.

Inventing a parameter would make p3 an unattributable arm, so p3 is **not run**. The
reasoning/output separation is measured observationally instead: the harness records
`reasoning_chars` and `finish_reason` per trial, and the analysis reports billed output tokens
minus an approximate visible answer length as the *reasoning residual*. If the provider later
documents a reasoning-token control, p3 can be added as a new policy version without changing
p0-p2.

## Protocol hash inputs

The protocol hash (`datasets/response_policy_protocol_hash.txt`) is a SHA-256 over a JSON object
with exactly these inputs, computed by `entropy42.protocol.protocol_hash`:

- `version`: the protocol version string (`rp-v1`).
- `policies`: the full template text of each runnable policy, keyed by policy id.
- `unavailable`: the documented reason for each non-run policy.
- `case_file_sha256`: the SHA-256 of the case file bytes.

Current values: protocol version `rp-v1`; policy-only hash `5172381f1e7d`; case-file-only hash
over the 40-case suite below; full hash `6ea68eded901` (written to
`datasets/response_policy_protocol_hash.txt`). Any change to a template, the version, or the
case file changes the full hash, so a run is tied to one frozen protocol.

## Primary outcomes

Per model, at each representation, per policy:

1. **End-to-end accuracy** - correct AND not truncated AND not errored (the E24-B/e2e
   convention). Conditional accuracy (correct among scored, excluding errors and truncations) is
   reported alongside.
2. **Input tokens** - provider-reported `prompt_tokens`.
3. **Output tokens including reasoning** - provider-reported `completion_tokens`, which on these
   endpoints bills reasoning that is not visible in `answer_text`.
4. **Truncation** - count and rate of `finish_reason` in {length, max_tokens}.
5. **Latency** - mean wall-clock milliseconds per trial.
6. **Cost per correct task** at output/input price ratios **1, 2, 5, 10, 20, 50** (input = 1,
   cached input = 0.1, output = r; per-trial `cached_input_tokens` is deducted before cold input
   is priced, so no cached token is billed at the input price). This is the grid E23/E24 use, so
   the numbers are comparable.

## Secondary outcomes

- Visible answer length (approximate tokens after the last `ANSWER:` or inside the p2 `answer`
  field) and the **reasoning residual** (billed output minus visible answer), reported per policy
  so "answer-only is cheaper" can be checked against "answer-only is just shorter to read".
- Parse-failure rate per policy (a policy that makes models emit unparseable text is
  distinguishable from one that makes them answer wrongly).
- `finish_reason` distribution per policy.
- `cached_input_tokens` share per policy (cache coverage; 0 per trial is an absent report, not
  evidence of no caching).

## Analysis plan

`scripts/analyse_response_policy.py` reads a trial store path and reports, per model:

- The outcome table above, per (representation, policy).
- **Paired contrasts of every policy against `p1-answer-only` at equal representation**, using a
  case-clustered bootstrap (2,000 resamples, seed 3142) on the cases where both policies have a
  trial at the same representation. The contrast is `Δ e2e` and `Δ cost/correct` at r = 5, with
  95% percentile CIs. Matching at equal representation is the point: a policy contrast is never
  confounded with a representation choice.
- The visible-answer-length vs billed-token split per policy.
- A **ceiling check**: when a policy is perfect on every case, the report states explicitly that
  this is a ceiling and **never claims accuracy equivalence** from it. A perfect tie is not
  non-inferiority at larger tables.

The representation comparison (json vs typed CSV v2 vs OFFU V2 strict) uses the **same policy
set** applied identically to every representation, so a representation contrast is never
confounded with a policy choice. Both factors are crossed: every (representation, policy) cell
is filled.

## Equal representation across policies

Every response policy is applied identically to every representation:

- **JSON** (minified JSON, the baseline).
- **Typed CSV v2** (strict grammar v2, `entropy42.registry` format `csv` -> `TypedCSVv2`).
- **OFFU V2 strict** (strict grammar v2, `entropy42.registry` format `offu_v2` ->
  `OffuV2Strict`).

The builder (`scripts/build_response_policy_suite.py`) round-trip-verifies every payload against
the source document before writing the case file, using the registry factories, so the strict
variants are used and not the historical E20-E24 codecs. The runner transmits the stored payload
byte-for-byte (it does not re-derive a document), so the transmitted prompt is identical to the
verified one.

## Dataset plan

The case file (`datasets/response_policy_cases.json`) holds 40 cases, frozen before the run, with
a hash written to `datasets/response_policy_protocol_hash.txt` before any API call. Seeds are
>= 120000, never used in E20-E24 (which topped out at 99 800), so the suite is fresh.

### Real public tabular datasets with documented redistribution rights

- **UCI Bank Marketing** (dataset 222, Moro/Rita/Cortez). Licence: **Creative Commons
  Attribution 4.0 International (CC BY 4.0)**, quoted from the dataset page
  (<https://archive.ics.uci.edu/dataset/222/bank+marketing>) and recorded in
  `datasets/SOURCES.md`. SHA-256 of `bank-additional-full.csv`:
  `74adfc578bf77a7ff4bb1ba4a9f8709d9e3c6907342959c2c8416847e0afb4d8`. The loader
  (`src/entropy42/datasets/bank_marketing.py`) verifies the hash and reads from a local cache;
  the data is **not committed** (it describes bank clients and the brief avoids exposing private
  information), so reproduction requires the reader to download it themselves. Four bank cases
  are added when the cache is present (seed 125000-125003, n = 400 each); they are additive,
  never a substitute for the synthetic cases.

No other real dataset is used: the project has no other committed real tabular data, and adding
one would require a new licence check and SOURCES.md entry before the run, which is outside this
protocol's scope.

### Synthetic controls

The 36 synthetic cases come from `entropy42.datasets.synthetic` families (`users_defaults`,
`event_log`, `cat_lookup`, `numeric_grid`, `agent_state`, `incompressible`), with documented
seeds >= 120000. Three regimes, chosen to avoid the ceiling effects of E24-B/selector (which were
16-24/16 on every strong arm):

- `count` (14 cases) - large tables (400-800 rows), count rows matching a predicate or a
  conjunction of two predicates. Accumulation over many rows, not a lookup.
- `diff` (12 cases) - difference between two rows' values, or a value minus the column mean.
  Requires locating two rows and computing.
- `retrieve` (10 cases) - exact value at a named key in a wide table, plus set-answer questions
  (every 4th retrieve case is a set question) so all three answer kinds appear.

Answer kinds: 31 numeric, 7 exact, 2 set. Tables are 150-800 rows. Payload tokens range from
~2,200 (OFFU V2 on a 150-row agent trajectory) to ~48,000 (JSON on a 400-row bank table), so
the suite spans the size range where policy effects on output are measurable.

### Fixed seeds and hash before the run

- Synthetic case seeds: 120001-120036 (the builder increments from `SEED_START = 120000`).
- Bank case seeds: 125000-125003.
- The case file is written and hashed **before** the run; the runner records
  `protocol_hash` and `case_hash` in its config, and the analysis refuses to compare trials
  whose stored protocol hash differs from the frozen one.

## Trial count

The full matrix is `cases x representations x policies x models`:

- 40 cases (36 synthetic + 4 bank when cached; 36 when not).
- 3 representations (json, csv, offu_v2).
- 3 policies (p0-historical, p1-answer-only, p2-structured).
- 2 models (the two relay endpoints configured as `deepseek-v4.1-flash-1017` and `Anthropic`;
  their served identity is unverified, so they are never pooled).

Full matrix with bank cached: `40 x 3 x 3 x 2 = 720` trials. Without bank (36 cases):
`36 x 3 x 3 x 2 = 648` trials. Each trial is one billed request on an identical question; the
only difference between a policy's trials and another's at the same representation is the
instruction text.

## What this protocol does not claim

- **No accuracy equivalence from ceiling scores.** If a policy is perfect on every case, that is
  a ceiling, not a demonstration of equal accuracy at larger tables. The analysis says so
  explicitly.
- **No p3 results.** p3 is unavailable; the reasoning/output separation is observational.
- **No vendor prices.** Costs are relative (input = 1, output = r), not vendor prices. The cache
  share is reported per policy; unreported caching makes the cold-priced figure an upper bound on
  what those tokens truly cost, and missing usage makes totals lower bounds. Both directions are
  reported, not collapsed.
- **No representation claim.** This protocol varies the policy at equal representation; the
  representation comparison uses the same policy set and is a separate factor.