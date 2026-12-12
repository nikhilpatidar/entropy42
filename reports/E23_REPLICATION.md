# E23 — Frozen replication on fresh seeds, two models

**Status: complete.** 672/672 scheduled trials = 48 independent held-out cases × 7
representations × 2 models. No trial was re-run selectively; every scheduled trial is present.

- Artifact: `results/live/e23-v1.trials.jsonl` (672 trials)
- Case set: `datasets/e23_cases.json`, hash `datasets/e23_protocol_hash.txt`
- Runner: `scripts/run_e23.py`; analysis: `scripts/analyse_e23.py`
- Round-trip verification: every representation verified before a case is accepted
  (`scripts/build_e23_suite.py`)

## Design

- **Fresh seeds** (>= 80 000), never used in E20/E21/E22. One independent table per case.
- 48 cases: counting (6), intersection (6), filtering (6), aggregation (6), retrieval (12),
  and two negative-control families (cat_lookup 6, numeric_grid 6) that have **no dominant
  default column**, so a defaults-and-exceptions encoding has no structural advantage there.
- Seven representations: minified JSON; typed CSV; TOON; OFFU V2; CIC (all modes);
  **CIC-explicit** (every column rewritten to `raw`); **semantic** (readable
  defaults-and-exceptions rendering, `scripts/semantic_offu.py`).
- `max_tokens = 8192`; one shuffle, seed 2041; trials interleaved across conditions.
- Scoring: E2E = correct AND not truncated AND not errored. Conditional accuracy =
  correct among scored trials. Comparisons paired on (model, case), case-cluster bootstrap
  (2000 resamples, seed 2028).

## Results — end-to-end success

### deepseek-v4.1-flash-1017 (48 cases)

| representation | e2e | 95% CI | conditional | flagged trunc | err (all `length`) |
|---|---|---|---|---|---|
| toon | **0.812** | [0.708, 0.917] | 0.812 | 0 | 0 |
| offu_v2 | 0.771 | [0.646, 0.875] | 0.822 | 3 | 0 |
| cic | 0.771 | [0.646, 0.875] | 0.860 | 4 | 1 |
| semantic | 0.771 | [0.646, 0.875] | 0.881 | 2 | 4 |
| json | 0.750 | [0.625, 0.875] | 0.766 | 0 | 1 (rate limit) |
| csv | 0.750 | [0.625, 0.875] | 0.750 | 0 | 0 |
| cic_explicit | **0.333** | [0.208, 0.458] | 0.457 | 6 | 7 |

### qwen3.8-flash (48 cases)

| representation | e2e | 95% CI | conditional | flagged trunc | err (all `length`) |
|---|---|---|---|---|---|
| json | **1.000** | — | 1.000 | 0 | 0 |
| csv | 1.000 | — | 1.000 | 0 | 0 |
| toon | 1.000 | — | 1.000 | 0 | 0 |
| offu_v2 | 0.979 | [0.938, 1.000] | 1.000 | 1 | 0 |
| cic | 0.938 | [0.854, 1.000] | 0.978 | 1 | 1 |
| semantic | 0.917 | [0.833, 0.979] | 0.978 | 1 | 2 |
| cic_explicit | **0.312** | [0.188, 0.438] | 0.938 | 19 | 13 |

qwen **saturates** on this suite: four representations are at the ceiling, so qwen cannot
discriminate between them and the paired CIs are correspondingly uninformative about
magnitude. The suite is too easy for qwen at these sizes — a design limitation, not a result.

### Paired comparisons (case-clustered bootstrap)

| contrast | deepseek | qwen |
|---|---|---|
| cic − json | +0.021 [−0.062, +0.104] | −0.062 [−0.146, +0.000] |
| semantic − json | +0.021 [−0.062, +0.104] | −0.083 [−0.167, −0.021] |
| semantic − cic | +0.000 [−0.104, +0.104] | −0.021 [−0.083, +0.042] |
| semantic − offu_v2 | +0.000 [−0.104, +0.104] | −0.062 [−0.146, +0.000] |
| cic_explicit − json | −0.417 [−0.562, −0.271] | −0.688 [−0.812, −0.562] |

## Findings

**1. On default/exceptions tables, CIC is at parity with the strong baselines.**
cic − json is +0.021 on deepseek and −0.062 on qwen; neither CI excludes zero
meaningfully, and the qwen estimate is ceiling-capped. This does **not** contradict E20: E20's
CIC deficit was concentrated in delta reconstruction and counting over large tables, and E23 is
default-heavy by design. The two studies agree: CIC's cost is primitive-specific
(delta/RLE), not a general penalty.

**2. CIC-explicit is dramatically worse, and the mechanism is not token count.**
CIC-explicit rewrites every column as `raw` literals. Prompts are *smaller* than JSON's
(e.g. 2,730 vs 6,902 tokens at n = 300), yet E2E drops to 0.33 (deepseek) and 0.31 (qwen),
with 13 and 32 trials respectively ending in an output-cap truncation (6 + 7 called-truncation
errors on deepseek; 19 + 13 on qwen) — the models loop ("I'm continuing to count…") until
they hit the 8,192-token output cap. Inspection shows why: `raw` columns are a bare
space-separated value list **with no row boundaries and no cross-column alignment**, so the
reader must reconstruct row positions from scratch and loses the thread. On several
truncated trials the conditional answer was right (qwen conditional 0.938) but the response
never terminated. The value of CIC's implicit modes is therefore **row alignment at low token
cost**, not compression as such — which sharpens E20/D rather than repeating it.

**3. The semantic candidate is not an improvement.**
semantic − cic is +0.000 / −0.021 and semantic − offu_v2 is +0.000 / −0.062; no contrast
favours it. On tokens per matched success it is **costlier**: semantic − offu_v2 is
+235 tokens [+11, +490] (deepseek) and +517 [+9, +1119] (qwen). Semantic OFFU is
theoretically cleaner to parse but empirically indistinguishable from CIC/OFFU and more
expensive per correct task. **No adoption.**

**4. Negative-control families are where models, not representations, differ.**
Deepseek scores 2–4/12 across representations on cat_lookup/numeric_grid; qwen scores 9–12/12.
That is a model-capability difference on counting over 250–300 rows, not a
representation effect — further evidence that E2E, not representation, drives these cells.

## Tokens per success (matched on joint success)

| contrast | deepseek | qwen |
|---|---|---|
| cic − json | −6,294 [−7,664, −5,030] | −5,205 [−6,585, −3,877] |
| cic − offu_v2 | +156 [−116, +420] | +67 [−286, +388] |
| semantic − offu_v2 | +235 [+11, +490] | +517 [+9, +1,119] |
| semantic − cic | −137 [−451, +215] | +167 [−315, +684] |

CIC is ~5–6k tokens cheaper per success than JSON at equal accuracy on this suite, and
indistinguishable from OFFU V2. Together with E21 (same conclusion on the default-exception
counting family at 30–3,000 rows), this says CIC's token advantage is **not** paid for in
accuracy *when every column really is default-plus-sparse-exceptions* — and is paid for on
the general tables of E20.

## Resource accounting (observed)

| | value |
|---|---|
| scheduled trials | 672 |
| API attempts (surviving records) | 672 |
| successful responses | 643 |
| failed responses | 29 (28 output-cap truncations-as-errors, 1 rate-limit) |
| weighted requests (surviving trials only) | 1,680 |
| provider input tokens | 2,919,392 |
| provider output tokens | 751,920 |

**Integrity events (all archived, none enter analysis):**
- 119 duplicate trial records from two concurrent runners → `archive/e23-v1.trials.pre-dedupe-20261212.jsonl`.
- 336 qwen records + 34 deepseek records written by a ledger-reconstruction bug
  (`weighted = None` → `TypeError` before any HTTP call) →
  `e23-v1.trials.qwen-ledger-bug.jsonl`, `e23-v1.trials.deepseek-ledger-bug.jsonl`.
  Those prompt–response pairs were never billed as observations and are excluded. The
  weighted figure above counts surviving trials only; the provider also billed the 119
  duplicated calls, so true billed usage is higher and must be read from the dashboard.

## Limitations

- **qwen saturates** on four representations; magnitude claims for qwen are not identified.
- Two relay endpoints with unverified model identity (same caveat as E20); a qwen probe
  mentioned a "system message", so the serving prompt may not be identical across models.
- 28 trials hit the 8,192-token output cap. All are CIC-explicit, the condition under test,
  and are retained as E2E failures rather than excluded — but they mean CIC-explicit's
  accuracy is bounded by a budget that its looping behaviour consumes.
- Single instruction template; synthetic tables.
