# Selector design — a cost-aware representation selector

**Status:** research code, importable, **not wired in**. Nothing in this document changes
`entropy42.cli`, `entropy42.optimize`, or the default compress path. The package is
`entropy42.selector`; the entry point for the numbers below is
`python -m entropy42.selector.report`.

**One-line summary.** Given a document and a price vector, the selector picks the codec
whose *predicted monetary cost per correct answer* is lowest, using separately priced
uncached-input, cached-input and output tokens. The rule is deterministic, makes no model
call, and returns every number it used. On held-out document families it tracks the best
single codec closely and beats the frozen "fewest prompt tokens" rule by 4–36 % once
output tokens are priced properly — but it does **not** beat always-CSV, and the reason is
measurable: the output side of the cost is not predictable from the document.

---

## 1. What is implemented and what is only designed

| Piece | Status | Where |
|---|---|---|
| Three-class pricing and token accounting | **implemented** | `src/entropy42/selector/pricing.py` |
| Candidate codecs + exact round-trip verification | **implemented** | `src/entropy42/selector/candidates.py` |
| Reading the existing trial records into a flat table | **implemented** | `src/entropy42/selector/records.py` |
| Cost model: input calibration, output quantile, accuracy | **implemented** | `src/entropy42/selector/costmodel.py` |
| Decision rule (deterministic, inspectable) | **implemented** | `src/entropy42/selector/decision.py` |
| Held-out evaluation, baselines, oracle, LOFO | **implemented** | `src/entropy42/selector/evaluation.py` |
| Block-local container, per-block plan, cost accounting | **implemented (input side only)** | `src/entropy42/selector/blocks.py` |
| Output tokens and accuracy of a *mixed* prompt | **designed, not measured** | §7 |
| Any wiring into the CLI / compress path | **not done, deliberately** | — |

The block-local representation is a *design with a measured input side*: the container
format, the per-block rule and the cost accounting exist and are tested, but no record in
this repository was produced with a mixed-representation prompt, so its output and accuracy
sides are assumptions (flagged `estimated` in the schema). §7 states exactly what is
assumed and what would have to be measured.

---

## 2. The decision rule

Given a document `D`, a price vector `P` and a fitted cost model `M`:

1. **Encode and verify.** Every candidate codec encodes `D`, decodes it again and compares
   the result to `D` with `entropy42.exact.strict_equal`. A codec that refuses `D`, or that
   decodes to something else, is marked *ineligible with a reason* — it is never silently
   dropped and never chosen.
2. **Count the payload.** The local (`cl100k`) token count of `payload + "\n" + legend`,
   the same convention the frozen E24 selector used. This is the exact, offline-measurable
   part of the input side; no model is called.
3. **Predict the billed tokens.** From `M`: the provider's uncached input tokens, the
   cached input tokens and the output tokens (§3).
4. **Price the three classes separately.**

   ```
   cost = (input_uncached * p_in + input_cached * p_cached + output * p_out) / 1e6
   ```

5. **Divide by the estimated accuracy** to get the predicted **cost per correct answer**,
   and take the eligible candidate with the lowest value. Ties are broken by the candidate
   set's fixed order, so the same inputs always give the same answer.

The rule never consults the question, the answer, the family of the document or any outcome
of the evaluation suite. It sees the document, the fitted coefficients and the prices — and
nothing else. Every number it used is returned in the `Decision`, so the choice can be
re-derived by hand:

```python
decision = select_representation(document, relative_regime(5.0), model)
print(decision.rationale())
```

Real output for the first `real_uci` document (160 rows) under a model fitted on all
seven families:

```
pricing: relative:r=5,cache=0.1
* offu_v2          payload=   5282 in=   7040 cached=  1749 out~   163 cost/correct=0.00678562
  csv              payload=   9733 in=  11532 cached=  3676 out~   109 cost/correct=0.00922609
  json             payload=  19349 in=  22698 cached=  5339 out~   112 cost/correct=0.01924828
```

(`in` is the total provider input tokens, `cached` the part of it served from the cache,
`out~` the estimated output tokens, and `cost/correct` the predicted cost per correct
answer.)

A combined token count never enters the objective. `TokenCounts.total_tokens` exists for
reporting only, and is documented as such.

### Candidates

* `public` — `csv` (typed CSV v2), `offu_v2` (OFFU V2), `json` (minified JSON): the three
  stable formats in `entropy42.registry`.
* `extended` — the public three plus the two development arms `row_template` and
  `group_defaults`.
* `toon` is deliberately in neither set: it is an optional external dependency and it is
  unavailable for 42 of the 120 cases, so a selector that could pick it could not be scored
  on the full held-out set.

---

## 3. The cost model

### Input side — measured, then calibrated

The provider's prompt-token count is not the local `cl100k` count: the served model has its
own tokenizer and the chat frame adds a constant. The model therefore fits, per
(representation, served model), an affine calibration

```
provider_input_tokens  ~  slope * payload_tokens + intercept
provider_cached_tokens ~  slope * payload_tokens + intercept
```

by ordinary least squares on the fitting records. The intercept absorbs the instruction
frame and the question, which are identical for every candidate. The cached side is
noisier by construction: the relay reports cache hits in 128-token blocks.

### Output side — estimated, and this is the weak point

The output side is *not* predictable from the document. Measured on the existing OOD
records, within a (family, representation) group:

* the mean absolute correlation between output tokens and the two offline document
  features available to the selector (payload size, row count) is **0.10 – 0.21**;
* the question kind (`exact` / `numeric`) explains a mean **R² of 0.06 – 0.14** across
  representations (0.00 – 0.19 inside individual families);
* the *case* explains **R² 0.81 – 0.94** — i.e. almost all of the output variance is a
  property of the individual document that no offline feature of the document exposes.

The output inflation over CSV is large and unstable: median **1.00×–1.35×** by
representation (`json` 1.00×, `group_defaults` 1.12×, `offu_v2` 1.14×, `row_template`
1.35×; the excluded `toon` sits at 0.98×), but up to **79×** (`offu_v2`) and **115×**
(`group_defaults`) in the worst cell.

The model therefore estimates output tokens per representation from the *distribution* of
output tokens seen for that representation while fitting, at a stated quantile `q`:

```
output_estimate(rep, model) = quantile_q({output_tokens of the fitting records})
```

`q` is the model's only free knob. It is chosen by an **inner leave-one-family-out
cross-validation inside the fitting families only**, over
`q ∈ {0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 0.95, 1.0}`, scoring total cost per correct answer.
A higher `q` prices the output side more conservatively, which is what stops the selector
from betting on a compressed representation whose output inflation it cannot see. On this
corpus the inner CV picks **q = 0.7** for both candidate sets.

### Accuracy — smoothed, and used

Accuracy per (representation, served model) is Laplace-smoothed:

```
accuracy = (correct + 1) / (records + 2)
```

so a representation with one perfect record cannot look perfect. The predicted cost per
correct answer divides the predicted cost by this accuracy, so a cheaper but less reliable
representation is not automatically preferred. On this corpus the accuracy differences are
small (0.90 – 0.96) but they are real and they do move the decision.

### The economics shape

The pricing block follows `agent-briefs/shared-economics-schema.md`:

```jsonc
"pricing": {
  "observed": "",                       // no vendor price was observed
  "source": "relative vector (no vendor price claimed)",
  "currency": "relative_units",
  "unit": "per_million_tokens",
  "input_uncached": 1.0,
  "input_cached": 0.1,
  "output": 5.0,                        // the swept ratio r
  "basis": "ratios only; input_uncached = 1.0 by definition"
}
```

The regimes are **relative**: uncached input costs 1, cached input 0.1, output `r`. No
vendor price is claimed anywhere. `r` is the economically meaningful knob — output tokens
are usually far more expensive per token than input ones — and the tables below sweep
`r ∈ {1, 2, 5, 10, 20, 50}`.

---

## 4. The corpus and the split

**Corpus** (the only store in this repository with per-case multi-representation records
*and* cached-input token counts):

* `datasets/ood_cases.json` — 120 documents in 7 families
  (`corr_covary`, `incompressible_neg`, `irreg_shift`, `nullable_mixed`, `numeric_vals`,
  `real_uci`, `sparse_exc`); `real_uci` is a real UCI Bank Marketing schema (6 documents),
  the other six are synthetic families (19 documents each).
* `results/live/ood-v1.trials.jsonl` — 1356 records: 120 cases × 5 representations × 2
  served models (`deepseek-v4.1-flash-1017`, `qwen3.8-flash`), plus `toon` on the 78 cases
  where it is available. Response policy `p1-answer-only`.

**The split is family-disjoint.** A document is always evaluated by a model that has never
seen its family, so no family leaks into the fit — neither into the coefficients nor into
the hyper-parameter `q`.

| Split | Fit families | Evaluated families |
|---|---|---|
| **Fixed (named, headline)** | `corr_covary`, `irreg_shift`, `numeric_vals`, `sparse_exc` | `incompressible_neg`, `nullable_mixed`, `real_uci` |
| **Leave-one-family-out** | all but one | one, rotated over all 7 |

The fixed split is positional, not result-driven: sort the family names, take the even
indices as the fitting families and the odd indices as the evaluation families. The LOFO
split evaluates **every one of the 240 cells** exactly once, each under a model fitted on
the other six families, and is the stronger of the two.

Inside the fitting families, `q` is chosen by an inner LOFO cross-validation that never
sees the evaluated families. `tests/test_selector_v3_evaluation.py` asserts this directly:
perturbing the held-out family's records changes neither the fitted coefficients nor the
chosen quantile.

**Duplication note.** The coordinator asked for Agent 6's `reports/ECONOMICS_ANALYSIS.md`
and `scripts/analysis/` to be reused if they existed. At the time of writing they do not
exist in the repository, so this evaluation reads the trial store directly. When Agent 6's
analysis lands, the numbers below should be re-checked against it; the selector's own
measurement code is in `src/entropy42/selector/` and is independent of Agent 6's.

---

## 5. Results

Cost per correct answer (relative price units per correct answer under a relative regime;
no vendor price is claimed), 240 cells (120 cases × 2 served models) in the LOFO
evaluation, and 88 cells in the fixed split (44 held-out cases × 2 models). **The lower
the better.** Every arm is priced on the same cells.

### 5.1 Leave-one-family-out, public candidate set (`csv`, `offu_v2`, `json`)

| arm | r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|
| `oracle` (hindsight upper bound) | 0.00366 | 0.00395 | 0.00476 | 0.00601 | 0.00848 | 0.01571 |
| `selector:oracle-output` (unachievable) | 0.00368 | 0.00395 | 0.00476 | 0.00603 | 0.00850 | 0.01577 |
| **`selector`** | **0.00397** | **0.00448** | **0.00579** | **0.00770** | **0.01171** | **0.02329** |
| `selector:min-prompt` (frozen E24 rule) | 0.00397 | 0.00448 | 0.00601 | 0.00857 | 0.01369 | 0.02905 |
| `always:csv` | 0.00402 | 0.00440 | 0.00556 | 0.00748 | 0.01133 | 0.02287 |
| `always:offu_v2` | 0.00446 | 0.00497 | 0.00649 | 0.00902 | 0.01409 | 0.02929 |
| `always:json` | 0.00608 | 0.00645 | 0.00758 | 0.00946 | 0.01322 | 0.02451 |

Accuracy over the same cells: `always:json` 0.963, `always:csv` 0.954, `selector` 0.946,
`always:offu_v2` 0.929, `oracle` 0.950.

### 5.2 Leave-one-family-out, extended candidate set (+ `row_template`, `group_defaults`)

| arm | r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|
| `oracle` | 0.00331 | 0.00360 | 0.00441 | 0.00564 | 0.00801 | 0.01493 |
| `selector:oracle-output` | 0.00338 | 0.00363 | 0.00445 | 0.00570 | 0.00810 | 0.01511 |
| `selector:min-prompt` | 0.00383 | 0.00447 | 0.00638 | 0.00955 | 0.01591 | 0.03498 |
| `always:row_template` | 0.00391 | 0.00454 | 0.00645 | 0.00963 | 0.01600 | 0.03509 |
| **`selector`** | **0.00399** | **0.00438** | **0.00576** | **0.00818** | **0.01139** | **0.02256** |
| `always:csv` | 0.00402 | 0.00440 | 0.00556 | 0.00748 | 0.01133 | 0.02287 |
| `always:group_defaults` | 0.00431 | 0.00499 | 0.00702 | 0.01040 | 0.01717 | 0.03748 |
| `always:offu_v2` | 0.00446 | 0.00497 | 0.00649 | 0.00902 | 0.01409 | 0.02929 |
| `always:json` | 0.00608 | 0.00645 | 0.00758 | 0.00946 | 0.01322 | 0.02451 |

### 5.3 Fixed split, public candidate set (fit on 4 families, evaluated on 3)

| arm | r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|
| `oracle` | 0.00437 | 0.00472 | 0.00575 | 0.00731 | 0.01031 | 0.01903 |
| `selector:oracle-output` | 0.00438 | 0.00472 | 0.00576 | 0.00731 | 0.01031 | 0.01904 |
| **`selector`** | **0.00462** | **0.00511** | **0.00660** | **0.00907** | **0.01401** | **0.02783** |
| `selector:min-prompt` | 0.00462 | 0.00511 | 0.00660 | 0.00907 | 0.01401 | 0.02884 |
| `always:csv` | 0.00498 | 0.00545 | 0.00686 | 0.00922 | 0.01393 | 0.02806 |
| `always:offu_v2` | 0.00527 | 0.00578 | 0.00732 | 0.00989 | 0.01502 | 0.03041 |
| `always:json` | 0.00740 | 0.00783 | 0.00912 | 0.01126 | 0.01554 | 0.02838 |

### 5.4 Per held-out family (LOFO, public set): `selector` vs `always:csv`

| family | selector (r=1 / 5 / 50) | always:csv (r=1 / 5 / 50) |
|---|---|---|
| `corr_covary` | 0.00402 / 0.00672 / 0.03637 | 0.00402 / 0.00672 / 0.03715 |
| `incompressible_neg` | 0.00353 / 0.00510 / 0.02142 | 0.00353 / 0.00510 / 0.02280 |
| `irreg_shift` | 0.00275 / 0.00329 / 0.01024 | 0.00275 / 0.00329 / 0.00942 |
| `nullable_mixed` | 0.00541 / 0.00784 / 0.03518 | 0.00541 / 0.00784 / 0.03518 |
| `numeric_vals` | 0.00341 / 0.00489 / 0.02605 | 0.00341 / 0.00489 / 0.02147 |
| `real_uci` | 0.00609 / 0.00821 / 0.02623 | 0.00849 / 0.00999 / 0.02690 |
| `sparse_exc` | 0.00429 / 0.00651 / 0.01184 | 0.00382 / 0.00448 / 0.01184 |

### 5.5 Block-local representation (input side only)

The block-local plan splits a document into contiguous row ranges, gives each block its own
representation, and assembles a self-describing container:

```
<block index="0" rows="0-149" format="csv">
Format explanation: ...
...payload...
</block>
```

Measured against the **best single representation** for the same document, on the input
side (which is exact — the prompt is built offline, so its token count is known):

| blocks | mean payload-token delta | median delta | cases that actually mix representations |
|---|---|---|---|
| 2 | **+96.3** | +30 | 5 / 120 |
| 4 | **+179.8** | +90 | 7 / 120 |

**Block-local representation does not pay on this corpus.** Splitting a document adds the
per-block headers and legends, and the blocks are too similar for the per-block choices to
differ: only 5 of 120 cases mix representations at K=2, and 7 of 120 at K=4. This is
consistent with the repository's earlier `row_blocks4` layout (E24A) and `hybrid` primitive
(E24B) results, which also failed to beat a single representation.

---

## 6. Where the selector wins and where it loses

**Wins.**

* Against the frozen E24 "fewest prompt tokens" rule — the rule this work replaces — the
  cost-aware selector is **9.7 % cheaper at r=5**, **14.3 % at r=10**, **28.4 % at r=20**
  and **35.5 % at r=50** on the extended set; on the public set it is 3.7 %, 10.2 %, 14.5 %
  and 19.8 %. The whole difference is the output price, which the frozen rule ignores.
* On `real_uci` — the only family built on a real UCI schema — the selector is **28 %
  cheaper than always-CSV at r=1** and 18 % cheaper at r=5, because it moves to a
  different representation per document instead of paying always-CSV's price everywhere.
  It also wins on `corr_covary` and `incompressible_neg` at r=50 (by 2 % and 6 %).

**Loses.**

* Against **always-CSV** the selector is *not* a win. On the LOFO public set it is
  **1.2 % cheaper at r=1** and then **1.8 % / 4.1 % / 2.9 % / 3.4 % / 1.8 % more expensive**
  at r=2 / 5 / 10 / 20 / 50. The extended set is the same story: −0.7 % at r=1, then
  −0.5 % / +3.6 % / +9.4 % / +0.5 % / −1.4 %.
  Always-CSV is a very strong baseline on this corpus: its median output (56 tokens) is
  the lowest of the three public codecs (`json` 59, `offu_v2` 66) and its accuracy (0.954)
  is close to the best (`json` 0.963).
* On the extended set the selector is **4.2 % worse than the frozen min-prompt rule at
  r=1** — when output tokens are cheap, the frozen rule's blind "fewest tokens" is hard to
  beat, and the accuracy term in the selector's objective costs it a little.
* Per family, the selector **loses to always-CSV on `numeric_vals` at r=10 and r=50**
  (+14 % and +21 %) and **on `sparse_exc` at r=1…r=5** (+12 % and +45 %), because in those
  families it switches to a compressed representation whose output inflation it could not
  predict. It loses on `irreg_shift` at r=50 (+8.7 %).
* The **fixed split** is kinder to the selector: it is better than always-CSV at five of
  the six ratios (−7.2 % at r=1, −6.2 % at r=2, −3.8 % at r=5, −1.6 % at r=10, −0.8 % at
  r=50) and **0.6 % worse at r=20**. The gap between the two splits is the size of the
  fixed split's evaluation set (88 cells, 44 documents, 6 of them from the real schema) —
  the LOFO numbers are the ones to trust.

**Why it cannot do better.** The `selector:oracle-output` arm is the selector's own rule
with the *measured* output tokens substituted for the predicted ones. On the LOFO public
set at r=50 it costs **0.01577** against the selector's 0.02329 and the oracle's 0.01571.
So almost the entire remaining gap is the output predictor: a perfect per-case output
oracle would cut the cost per correct answer by **32 %**. On this corpus no offline
document feature gets anywhere near that (§3), which is the central negative result of this
work.

---

## 7. What remains unproven

1. **Block-local representation's output and accuracy sides are assumed, not measured.**
   The plan takes the output of a mixed prompt as the **maximum** over its blocks and the
   accuracy as the **minimum** over its blocks. Both are conservative, so they can only
   make a block-local plan look worse than it is — but they are assumptions, they are
   flagged `"estimated": true` in the schema, and no measurement in this repository
   supports them. A mixed-representation run is needed before any block-local claim.
   The *input* side is measured, and it already says block-local does not pay here.
2. **The output side is not predictable from the document.** §3 quantifies it: mean R²
   0.06–0.14 for the question kind, mean |correlation| 0.10–0.21 for the offline document
   features, while the case identity explains R² 0.81–0.94. This is a measurement on one
   corpus of 120 documents and two served models; it is not a proof that no predictor
   exists, but it is enough to say the current cost model cannot exploit one.
3. **The evaluation is one corpus, one prompt protocol, two models.** Everything here is
   `p1-answer-only` on the OOD suite. A different response policy, a different model, or a
   corpus with other families could move the numbers — in particular the accuracy term,
   which is fitted from the records of the six fitting families only and is a ratio of a
   few dozen successes to a few dozen failures.
4. **Prices are relative.** No vendor price is claimed; the tables sweep the output/input
   ratio instead. The *ranking* of the arms is what transfers, not the dollar figures.
5. **The relative comparison to `always:csv` is within noise in several cells.** The
   selector's advantage at r=1 (1.2 %) and its disadvantage at r=2 (1.8 %) are smaller
   than the spread between the two served models: evaluated per model, `always:csv` costs
   0.00397 and 0.00407 at r=1 and 0.02385 and 0.02186 at r=50 (a 2.5 % and an 8.4 %
   spread), and the selector itself costs 0.02465 and 0.02993 at r=50 (a 19 % spread). The
   honest summary is "the selector tracks the best single codec", not "the selector beats
   it". The differences that *are* large — against the frozen min-prompt rule, and the
   32 % headroom a perfect output predictor would unlock — are well outside this spread.
6. **`toon` is excluded** because it is unavailable for 42 of the 120 cases. On the 78
   cases where it exists it was 100 % correct with a median output of 55 tokens, which
   makes it look attractive — but it cannot be scored on the full held-out set, so it is
   reported as a reference arm, not a candidate.
7. **No accuracy claim is made for the selector itself.** The accuracy figures in the
   tables are the *measured* accuracy of the records the arms selected, on the held-out
   families, with the same two served models as everything else in the repository.
8. **Eleven of the 1356 attempts have unknown usage and are charged nothing here.**
   Eight failed with an invalid provider response and three with a transport error; all
   eleven are incorrect and report zero tokens, so the tables charge them 0. Some of them
   were almost certainly billed, so every cost per correct answer in this document is a
   **lower bound**. Following the shared economics schema's `bounds` rule, adding the
   largest observed single attempt for each of them raises the corpus-wide cost per
   correct answer from **0.00446 to 0.00466 at r=1** and from **0.02874 to 0.03230 at
   r=50**. The unknown-usage attempts are also unevenly spread over the representations
   (`offu_v2` 5, `group_defaults` 3, `csv` 2, `row_template` 1, `json` and `toon` 0), so
   they give the arms that happened to fail more a small, free discount — which flatters
   `offu_v2` slightly and does not flatter `always:csv`.

---

## 8. Reproducing the numbers

```bash
# the whole report: fixed split, LOFO, per-family, shipped model, block-local
python -m entropy42.selector.report --corpus-root /path/to/checkout

# the extended candidate set, as JSON
python -m entropy42.selector.report --candidate-set extended --json --out selector.json
```

The trial store `results/live/ood-v1.trials.jsonl` is a research artifact and is not
committed, so a checkout without it must point `--corpus-root` at one that has it. The
module makes no model call and no network access; it reads two files and computes.

Tests:

```bash
python -m pytest -q
ruff check src tests
```

The selector's own tests are `tests/test_selector_v3_pricing.py`,
`tests/test_selector_v3_costmodel.py`, `tests/test_selector_v3_decision.py`,
`tests/test_selector_v3_blocks.py`, `tests/test_selector_v3_evaluation.py` and the shared
fixtures in `tests/test_selector_v3_fixtures.py`. They check the economics contract (three
classes, never a blended count), the calibration against a synthetic corpus with a known
generating process, the determinism and losslessness of the rule, the leak-freeness of the
split, the block container format, and that the oracle really is an upper bound.
