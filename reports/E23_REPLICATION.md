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

qwen is at the ceiling on the **default-heavy** and **event_log** families, where three
representations (json, csv, toon) score 1.000; magnitude claims there are unidentified. It is **not** at the
ceiling on the negative controls, and the family split below shows why pooling hid a real
difference.

### By dataset family — end-to-end successes / cases

The suite mixes three families with different structure. Pooling them was a mistake: they
answer different questions, so they are reported separately.

**deepseek-v4.1-flash-1017**

| family (cases) | json | csv | toon | offu_v2 | cic | semantic | cic_explicit |
|---|---|---|---|---|---|---|---|
| default-heavy, `users_defaults` (30) | 28 | 28 | 29 | 28 | **30** | **30** | 11 |
| structured retrieval, `event_log` (6) | 6 | 6 | 6 | 6 | 4 | 6 | 2 |
| negative control, `cat_lookup`+`numeric_grid` (12) | 2 | 2 | 4 | 3 | 3 | 1 | 3 |

**qwen3.8-flash**

| family (cases) | json | csv | toon | offu_v2 | cic | semantic | cic_explicit |
|---|---|---|---|---|---|---|---|
| default-heavy, `users_defaults` (30) | 30 | 30 | 30 | 30 | 30 | 30 | 2 |
| structured retrieval, `event_log` (6) | 6 | 6 | 6 | 6 | 6 | 6 | 4 |
| negative control, `cat_lookup`+`numeric_grid` (12) | 12 | 12 | 12 | 11 | 9 | 8 | 9 |

Family-matched paired contrasts (case-clustered bootstrap):

| family | contrast | deepseek | qwen |
|---|---|---|---|
| default-heavy | cic − json | +0.067 [+0.000,+0.167] | +0.000 [+0.000,+0.000] |
| default-heavy | semantic − json | +0.067 [+0.000,+0.167] | +0.000 [+0.000,+0.000] |
| default-heavy | cic_explicit − json | −0.567 [−0.733,−0.400] | −0.933 [−1.000,−0.833] |
| event_log | cic − json | −0.333 [−0.667,+0.000] | +0.000 [+0.000,+0.000] |
| negative control | cic − json | +0.083 [+0.000,+0.250] | **−0.250 [−0.500,+0.000]** |
| negative control | semantic − json | −0.083 [−0.333,+0.167] | **−0.333 [−0.583,−0.083]** |

The deepseek default-heavy +2/30 for CIC includes one JSON **rate-limit error**, which the
E2E convention counts as a failure; representation-for-representation the arm is 30/30 vs
29/30.

### Paired comparisons (case-clustered bootstrap, all 48 cases pooled)

| contrast | deepseek | qwen |
|---|---|---|
| cic − json | +0.021 [−0.062, +0.104] | −0.062 [−0.146, +0.000] |
| semantic − json | +0.021 [−0.062, +0.104] | −0.083 [−0.167, −0.021] |
| semantic − cic | +0.000 [−0.104, +0.104] | −0.021 [−0.083, +0.042] |
| semantic − offu_v2 | +0.000 [−0.104, +0.104] | −0.062 [−0.146, +0.000] |
| cic_explicit − json | −0.417 [−0.562, −0.271] | −0.688 [−0.812, −0.562] |

## Findings

**1. CIC's token savings are substantial; its accuracy non-inferiority is not established.**
CIC − JSON on accuracy is **+2.1 pp [−6.2, +10.4]** (deepseek) and **−6.2 pp [−14.6, 0.0]**
(qwen). Neither interval supports non-inferiority at the 1–3 pp margin that a deployment
decision would require: the deepseek interval contains −6.2 pp, and the qwen point estimate is
itself worse than −3 pp. What is supported is the cost side — CIC uses **6,294 fewer tokens
per matched success than JSON (deepseek) and 5,205 fewer (qwen)**, with CIs excluding zero.
So the defensible claim is "much cheaper, accuracy not shown to be comparable", not parity.
This remains consistent with E20's direction (CIC behind JSON by 13–17 pp on general tables);
E23 makes the penalty *far smaller* on default-heavy tables, not zero.

**2. CIC-explicit is dramatically worse, and the mechanism is not token count.**
CIC-explicit rewrites every column as `raw` literals. Prompts are *smaller* than JSON's
(e.g. 2,730 vs 6,902 tokens at n = 300), yet E2E drops to 0.33 (deepseek) and 0.31 (qwen),
with 13 (deepseek: 6 truncations + 7 errors) and 32 (qwen: 19 + 13) trials respectively ending in an output-cap truncation-or-error (6 trunc + 7
err on deepseek; 19 trunc + 13 err on qwen) — the models loop ("I'm continuing to count…")
until they hit the 8,192-token output cap. Inspection shows why: `raw` columns are a bare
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

**4. The negative-control families are not a ceiling, and they separate the representations.**
On `cat_lookup`/`numeric_grid`, qwen scores 12/12 under JSON, CSV and TOON but 9/12 under
CIC (−0.25, CI [−0.50, 0.00]) and 8/12 under semantic (−0.33, CI [−0.58, −0.08]). These are
the families with **no dominant default column**, exactly where CIC's implicit primitives have
to do the work and cannot amortise a default. The effect is small in absolute terms and the
family has only 12 cases, but it is the only place qwen discriminates, and it points the same
way as E20. Deepseek is near floor on this family under every representation (1–4/12), so its
contrasts are uninformative; that is a model-capability limit, not a representation effect.

## Tokens per success (matched on joint success)

| contrast | deepseek | qwen |
|---|---|---|
| cic − json | −6,294 [−7,664, −5,030] | −5,205 [−6,585, −3,877] |
| cic − offu_v2 | +156 [−116, +420] | +67 [−286, +388] |
| semantic − offu_v2 | +235 [+11, +490] | +517 [+9, +1,119] |
| semantic − cic | −137 [−451, +215] | +167 [−315, +684] |

CIC is ~5–6k tokens cheaper per success than JSON on this suite, and indistinguishable from
OFFU V2 on cost. The accuracy side does not establish equality (finding 1), so the honest
summary is: **on default-heavy tables CIC buys a large token saving for a small, not-cleared
accuracy risk; on general tables (E20) the same trade-off is a 13–17 pp accuracy loss.** The
family split (above) locates the risk: default-heavy and event_log are where CIC pays; the
negative controls are where it costs.

## Resource accounting (observed)

| | value |
|---|---|
| scheduled trials | 672 |
| API attempts (surviving records) | 672 |
| successful responses | 643 |
| failed responses | 29 (28 responses rejected with `content=None` at `finish_reason='length'`, 1 rate-limit); separately, 37 responses in the store carry `truncated=True` |
| weighted requests (surviving trials only) | 1,680 |
| provider input tokens | 2,919,392 |
| provider output tokens | 751,920 |

**Integrity events (all archived, none enter analysis):**
- 119 duplicate trial records from two concurrent runners → `archive/e23-v1.trials.pre-dedupe-20261212.jsonl`.
  The deduplication rule applied was **per `trial_id`, first write in file order wins**, with
  every later copy preserved in `e23-v1.trials.dupes.jsonl`. The rule never inspects
  `correct`; a rule that preferred correct copies would make accuracy a function of which
  runner finished first. 65 duplicate pairs differed in `answer_text`/usage — independent
  re-samplings of the same prompt, not corruption — and are quarantined, not merged.
- 336 qwen records + 34 deepseek records written by a ledger-reconstruction bug
  (`weighted = None` → `TypeError` before any HTTP call) →
  `e23-v1.trials.qwen-ledger-bug.jsonl`, `e23-v1.trials.deepseek-ledger-bug.jsonl`.
  Those prompt–response pairs were never billed as observations and are excluded. The
  weighted figure above counts surviving trials only.
- **The provider also billed the 119 duplicated calls and any retried requests.** E23 ran
  before the immutable attempt log existed, so those attempts are not itemised on disk; the
  weighted figure (1,680) is a **floor**, and the true billed total must be read from the
  provider dashboard. That gap is exactly why Phase IX added `results/live/attempts/`.

**Ledger repair.** The E23 checkpoint's 2026-12-11 history entry held `weighted: null`. It
cannot be reconstructed (the duplicate calls predate the attempt log), so
`scripts/reconstruct_ledger.py` replaced it with a flagged **lower bound** of 604
(attempts × 2, the lightest relay weight) and recorded the change in `ledger_repairs`. The
cumulative counters (672 attempts, 1,680 weighted) were already integers and are unchanged.
The pre-repair file is preserved as `results/live/checkpoints/e23-v1.json.pre-repair`.

## Limitations

- **No non-inferiority margin was pre-registered for E23.** The 1–3 pp margin used in
  finding 1 is adopted retrospectively from the Phase IX brief; with 48 cases this study could
  only detect a large difference, and its intervals are consistent with anywhere from a
  6 pp gain to a 15 pp loss for CIC. E24 is powered for a specified margin.
- **qwen is at the ceiling** on the default-heavy and event_log families (json, csv, toon at 1.000; six
  representations on the combined default-heavy and event_log families), so magnitude claims there are unidentified.
- Two relay endpoints with unverified model identity (same caveat as E20). A qwen probe
  mentioned a "system message"; Phase IX §1 checks whether the relay injects one, but E23's
  results were obtained without that check.
- 45 CIC-explicit trials (25 truncated + 20 errored on `finish_reason='length'` with no
  content) hit the 8,192-token output cap. All are the condition under test,
  and are retained as E2E failures rather than excluded — but they mean CIC-explicit's
  accuracy is bounded by a budget that its looping behaviour consumes.
- Single instruction template; synthetic tables.
