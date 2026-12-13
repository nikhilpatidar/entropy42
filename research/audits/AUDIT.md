# Independent research audit — Entropy42 (pre-release)

**Auditor:** independent read-only pass over the working tree
**Date:** 2026-12-13
**Scope:** every quantitative claim in `reports/*.md` that is checkable against a raw artefact in
`results/`, `datasets/`, `scripts/` and `research/`.
**Method:** every number below was recomputed from the raw trial stores with `.venv/bin/python`
using the estimators the repository's own analysis scripts use (`scripts/cost_table_e23.py`,
`scripts/analyse_e24a.py`, `scripts/analyse_e24b.py`, `scripts/analyse_e24_selector.py`,
`scripts/analyse_e20_corrected.py`). No live API call was made; nothing under `results/` was
modified; scratch work was kept outside the repository. `scripts/reconcile_e24b.py` was re-run in a
scratch mirror of the repo (same `src/`, `datasets/`, and inputs) so the committed
`results/e24b_reconciled.json` was never overwritten.

**Reproduction note.** Bootstrap intervals below were recomputed with the estimator the reports
describe (percentile bootstrap over *cases*, 2,000 resamples, the seed each report names). My RNG
stream is not identical to the one that produced the published intervals, so a one-quantile-step
difference (1/120 for E20, 1/16 for E24-A/selector) is expected and is not treated as a defect.
Point estimates, counts and token totals are exact and are treated as such.

---

## Summary

| claim area | status | detail |
|---|---|---|
| E20 per-cell accuracy (1,680 trials) | **verified** | All 14 model×condition e2e counts, conditional accuracies, error and truncation counts reproduce exactly. No duplicate `trial_id`. Qwen JSON e2e = **0.817** (98/120), as claimed. |
| E20 resource accounting | **defect** | `E20_COMPREHENSION.md` L36–L42 reports 1,668 attempts / 1,634 successes / 4,176 weighted / 10,945,025 in / 809,690 out. The run's checkpoint and the store give **1,684 / 1,650 / 4,208 / 11,055,050 / 818,056**. L49 asserts the two are "identical" — they differ by 110,025 input and 8,366 output tokens. |
| E20 cache-hit count | **defect** | `E20_COMPREHENSION.md` L43/L45–L49 infers 15 cache hits; `research/EXPERIMENTS.md` L307 says "Zero cache hits (all prompts fresh)". The two published documents contradict each other; no artefact can settle it (E20 has no attempt log). |
| E23 cost tables | **verified** | Every cell of all three tables in `E23_COST_TABLES.md` and of `results/e23-cost-table.json` reproduces bit-for-bit from `results/live/e23-v1.trials.jsonl` under the documented three-term formula; no double counting of cached input. |
| E23 header label "29 output-cap responses" | **defect** | 29 is the count of *usage-less error records* (28 length-cap + 1 HTTP 429). There are **37** `finish_reason='length'` responses in the store. |
| E24-A per-arm e2e counts and paired differences | **verified** | A/D/E/F = 16/16, B = 14/16, C = 13/16 on both models; Δ vs A = −0.125 [−0.3125, 0], −0.1875 [−0.3750, 0], 0, 0, 0 reproduce exactly. Per-family table reproduces exactly. |
| E24-A cost table | **defect** | 4 of 12 `$ per correct` cells are wrong (`E24A_ALIGNMENT.md` L94, L95, L101, L103); propagated into `research/CHECKPOINT.md` L66. |
| E24-B legend reconciliation | **verified** | `scripts/reconcile_e24b.py` is deterministic: 416 trials, question/answer drift 0, 408 full-prompt / 8 no-legend, 106 `payload_plus_legend`, 310 `full_prompt`, 0 cache hits. Committed `results/e24b_reconciled.json` matches my re-run field-for-field. |
| E24-B legend description | **defect** | `E24B_PRIMITIVES.md` L49 says the 8 legend-less trials are "4 cases × 2 models"; they are **8 trials over 7 distinct cases**, and only dict-01 has both models. |
| E24-B "upper bound" vs "lower bound" | **defect** | L189 calls the cold-priced figures "**upper bounds**"; L205 and L281–L282 call the same totals "lower bounds". Both effects are real and point in opposite directions; the report never reconciles them, so the bound direction is not established. |
| Selector cache-hit accounting | **verified** | Exactly 32 of 128 trials are byte-identical cache hits, and they are precisely the 32 `selector` trials (20 identical to that model's `offu_v2` prompt, 12 to `csv`). The report prices them at nominal cost in the algorithm comparison and presents the 96-attempt billed expenditure separately (L100–L128, L167–L169). |
| Selector paired cost differences | **verified** | selector−csv at r=5 = **−0.0007 [−0.0013, −0.0001]** (deepseek) and **−0.0006 [−0.0011, −0.0001]** (qwen) reproduce exactly from the store with a case-clustered bootstrap (seed 2415, 2,000 resamples). |
| Selector accounting table | **defect** | L139–L141 report "provider input tokens 531,619 / output 18,334 / cached 84,864" — the **nominal** 128-trial store totals. The experiment's own checkpoint records what was billed: **436,056 / 13,390 / 70,016**. Overstates input by 95,563 tokens and output by 4,944. |
| Selector "~10×" expenditure claim | **defect** | L127–L128: the experimental expenditure is **4.12×** the nominal deployment cost at r=5 (4.43× at r=1, 3.16× at r=50), not ~10×. The stated mechanism is also wrong: only **three** representations per table per model were requested; the selector arm was the cache hit. |
| Three-term price formula / no double counting | **verified** | `cost = ((in − cached)·1 + cached·0.1 + out·5)/correct` is implemented identically in all four analysis scripts, and cached input is never charged twice. |
| "Upper bound" mislabels | **defect** | Three places state a bound in the wrong direction or for the wrong reason: `E24B_PRIMITIVES.md` L189, `RESEARCH_DECISION.md` L164, `E24_SELECTOR.md` L171. Listed in §6. |
| Selector model labels | **defect** | `reports/E24_SELECTOR.md` never names the second model: `qwen3.8-flash` appears **0** times; the abbreviation `qw` appears on 24 lines. `deepseek-v4.1-flash-1017` also appears 0 times. |
| Trials vs provider calls billed | **verified** | E24-A 192 calls for 192 trials; E24-B **421** for 416 trials; selector **96** for 128 trials. See §8. |
| Missing usage / lower bounds | **verified** | E20 30/1,680; E23 29/672; E24-A 1/192; E24-B 25/416; selector 0/96 attempts (but 32 trials carry copied usage). See §9. |
| Dataset overlap and selection bias | **uncertain** | Seed ranges are disjoint (E21 20k+, E22 50k+, E23 80k+, E24-A 96k+, E24-B 98k+, selector 99k+), but the selector suite is built from the *same generators and families* as E24-B. Acknowledged qualitatively, understated in detail. See §10. |
| Accuracy-equivalence claims | **defect** | No *report* claims equivalence from perfect scores; all three reports with 16/16 or 24/24 ceilings say so explicitly. Two *research-note* documents make parity claims the reports reject (`research/EXPERIMENTS.md` L326, `research/CHECKPOINT.md` L56). See §11. |
| Bootstrap CI labelling | **verified** | Every bootstrap interval is labelled "case-cluster bootstrap" with resample count and seed; `E20_RECONCILIATION.md` L13 labels its own intervals as Wilson. |

---

## 1. E20 accuracy counts

`results/live/e20-main-v1.trials.jsonl`: 1,680 lines, **0 duplicate `trial_id`s**, 1,680 distinct
(model, case, condition) cells (120 cases × 7 representations × 2 models). e2e = `correct` AND no
`error` AND not `truncated`; conditional = correct among non-errored, non-truncated.

| model | condition | n | e2e | conditional | err | trunc |
|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | json | 120 | 93 → 0.775 | 0.782 | 1 | 0 |
| | jton | 120 | 92 → 0.767 | 0.780 | 2 | 0 |
| | csv | 120 | 89 → 0.742 | 0.767 | 1 | 3 |
| | toon | 120 | 89 → 0.742 | 0.748 | 1 | 0 |
| | offu_v2 | 120 | 87 → 0.725 | 0.791 | 8 | 2 |
| | cic | 120 | 77 → 0.642 | 0.670 | 2 | 3 |
| | onto | 120 | 38 → 0.317 | 0.362 | 4 | 11 |
| qwen3.8-flash | json | 120 | 98 → **0.817** | 0.831 | 1 | 1 |
| | csv | 120 | 94 → 0.783 | 0.790 | 0 | 1 |
| | toon | 120 | 94 → 0.783 | 0.790 | 0 | 1 |
| | jton | 120 | 92 → 0.767 | 0.767 | 0 | 0 |
| | offu_v2 | 120 | 87 → 0.725 | 0.763 | 3 | 3 |
| | cic | 120 | 78 → 0.650 | 0.709 | 3 | 7 |
| | onto | 120 | 42 → 0.350 | 0.393 | 4 | 9 |

**All 14 cells match `reports/E20_COMPREHENSION.md` L70–L88 and all 14 match
`reports/E20_RECONCILIATION.md` L22–L36 exactly.** The earlier summary's "qwen json 0.817 after
reconciliation" is confirmed from the store: 98/120 = 0.8167. The stale
`results/e20-complete-summary.json` that `E20_RECONCILIATION.md` L4–L5 warns about is used by
neither report. `reports/RESEARCH_DECISION.md` L22 carries the corrected figures (0.642/0.650 vs
0.775/0.817, paired −0.133 / −0.167).

Also verified exactly:

- **Per-category table** (`E20_COMPREHENSION.md` L152–L163): all 70 cells match, 0 mismatches.
- **Token table** (L111–L117): `successes`, `A`, `C`, `missing` match `results/e20-token-metrics.json`
  and the store (json 191 / 12,042 / 14,231 / 2, …).
- **Paired contrasts** (L92–L95): point estimates −0.133 / −0.100 / −0.083 / +0.325 (deepseek) and
  −0.167 / −0.133 / −0.075 / +0.300 (qwen) reproduce exactly; CIs within one bootstrap step.
- **Compression-overhead table** (L132–L138): n = 136 joint CIC+OFFU V2 successes, input saved
  **341.5**, output added **273.5**, net total **−68.0** — all three exact.

### 1a. Defect — the E20 resource-accounting table contradicts the store and the checkpoint

`reports/E20_COMPREHENSION.md` L33–L43:

| row | report | `results/live/checkpoints/e20-main-v1.json` | store sum | verdict |
|---|---|---|---|---|
| API attempts | 1,668 | **1,684** | — | wrong |
| successful responses | 1,634 | **1,650** | 1,650 non-errored trials | wrong |
| failed responses | 34 | 34 | 30 errored trials + 4 retried failures | consistent |
| retries | 3 | 3 | — | ✓ |
| weighted requests | 4,176 | **4,208** | — | wrong |
| provider input tokens | 10,945,025 | **11,055,050** | **11,055,050** | wrong |
| provider output tokens | 809,690 | **818,056** | **818,056** | wrong |

The store's `input_tokens`/`output_tokens` sums (11,055,050 / 818,056) equal the checkpoint exactly,
and `results/cost-e20.json` reconciles to them cell by cell. **L49 — "Provider token totals are
identical in the ledger and in the store's sum" — is false**: the report's ledger row is 110,025
input and 8,366 output tokens below the store.

The report's reconciliation story (1,665 fresh trials + 15 cache hits = 1,680; attempts = 1,665 +
3 retries = 1,668) is arithmetically coherent, but its ledger row disagrees with the checkpoint by
exactly 16 attempts, 16 successes and 32 weighted requests — the same count as the 16 circuit-breaker
placeholder records described at L57–L59. The likely reading: the ledger row is a pre-repair
snapshot excluding the re-run batch. It should be updated, or explicitly labelled as excluding
those 16 attempts.

### 1b. Defect — the two published E20 ledgers contradict each other on cache hits

- `reports/E20_COMPREHENSION.md` L43: "trial-level cache hits (inferred) | **15**"; L45–L49 build
  the reconciliation on "1,665 fresh trials plus 15 trials served from the response cache".
- `research/EXPERIMENTS.md` L307: "Ledger: 1,668 attempts, … **Zero cache hits** (all prompts fresh)."
- `research/CHECKPOINT.md` L46: "Local response cache hits in E20: 15/1,680 inferred".

No E20 attempt log exists on disk (unlike E23/E24, which have `results/live/attempts/`), and
`results/api_cache/` holds 4,082 shared entries with no per-experiment attribution, so the number
cannot be checked. The two documents must be made to agree, and the inference labelled unverifiable.

---

## 2. E23 cost tables

`results/live/e23-v1.trials.jsonl`: 672 records, 0 duplicate `trial_id`s, 7 conditions × 96 trials
(48 cases × 2 models). **No `cached_input_tokens` field exists on any E23 record** (the key is
absent from all 672 rows), so `cached_input = 0` for every cell — as `scripts/cost_table_e23.py`
assumes and as `reports/E23_COST_TABLES.md` L18 states.

I re-implemented the script's estimator in scratch space (without writing to `results/`) and compared all
21 rows × 17 fields of `results/e23-cost-table.json`: **0 differences** (my first pass transposed
the `cost()` arguments; with the script's order `cost(inp, out, inp, P_OUT, P_CACHED)` the warm
column matches to 1e-9). Every number in the pooled table (L27–L33) and both per-model tables
(L39–L52) reproduces exactly, including `$/correct` (pooled: json 0.0122, csv 0.0086, toon 0.0093,
offu_v2 0.0093, cic 0.0104, semantic 0.0091, cic_explicit 0.0568) and the warm bound (csv 0.0034 …
cic_explicit 0.0472).

Derived claims that also check out:

- L61–L65: CIC vs JSON input saving 9,472 − 3,030 = 6,442 ("~6,400" ✓); output penalty
  1,471 − 538 = 933 ("~930" ✓). CIC vs CSV: 2,705 ("~2,700" ✓) and 903 ("~900" ✓); crossover at
  output/input price ratio r: 2,705 / 903 = **2.996 ≈ 3** ✓.
- L56–L60: pooled cheapest is CSV (0.0086) ✓; deepseek cheapest is semantic (0.0082) then CSV
  (0.0086) ✓; qwen cheapest is CSV (0.0086) then TOON (0.0093) ✓.
- L73: "3.9–9.5× the cheapest arm within a model" — qwen 0.0818/0.0086 = **9.51×** ✓; deepseek
  0.0333/0.0082 = **4.06×**, not 3.9× (3.87× is the ratio to CSV, which the report's own point 1
  identifies as *not* the cheapest arm on deepseek). Minor; see non-blocking list.

### 2a. Defect — "29 output-cap responses"

`reports/E23_COST_TABLES.md` L3–L4: "672 scheduled trials, 643 surviving records with reported
usage, **29 output-cap responses**". From the store: 672 records; 643 with `input_tokens > 0` ✓;
29 with no usage ✓; but those 29 are **error** records — 28 × `RuntimeError: content is NoneType
(finish_reason='length')` and 1 × HTTP 429 daily rate limit. Separately there are **37** records
with `finish_reason='length'` (the 29 plus 8 truncated-but-usage-reported ones), and `truncated`
is set on 37 records with 0 overlap with `error`. So "29 output-cap responses" is wrong in kind
(one is a rate limit) and incomplete in count (37 hit the output cap). The report's own body
(L71, L74) uses the correct split (cic_explicit 25 truncated / 20 errored).

---

## 3. E24-A

`results/live/e24a-v1.trials.jsonl`: 192 records, 0 duplicates, 16 cases × 6 arms × 2 models.

**Per-arm e2e** — reproduces exactly (`E24A_ALIGNMENT.md` L39–L44, `E24A_PER_LAYOUT.md` L7–L18):

| arm | deepseek | qwen | trunc (d/q) | err (d/q) | conditional (d/q) |
|---|---|---|---|---|---|
| A row_explicit | 16/16 | 16/16 | 0/0 | 0/0 | 1.000 / 1.000 |
| B col_lists | 14/16 | 14/16 | 1/1 | 0/0 | 0.933 / 0.933 |
| C col_anchor8 | 13/16 | 13/16 | 2/1 | 1/0 | 1.000 / 0.867 |
| D row_blocks4 | 16/16 | 16/16 | 0/0 | 0/0 | 1.000 / 1.000 |
| E defaults_rows | 16/16 | 16/16 | 0/0 | 0/0 | 1.000 / 1.000 |
| F structural | 16/16 | 16/16 | 0/0 | 0/0 | 1.000 / 1.000 |

**Paired differences vs A** (case-clustered bootstrap over the 16 cases, 2,000 resamples, seed
2028): B − A = −0.1250 [−0.3125, +0.0000]; C − A = −0.1875 [−0.3750, +0.0000]; D, E, F =
+0.0000 [0.0000, 0.0000] on both models. **Exactly as published.**

**The ceiling caveat (L56–L59) is consistent with the data**: D, E and F really are identically
16/16 on both models, so the paired difference is exactly zero with a zero-width interval, and the
report says this "is a ceiling effect … not evidence of parity at scale".

**Per-family table (L117–L123) reproduces exactly** (both models identical): users_defaults 4/4,
3/4, 3/4, 4/4, 4/4, 4/4; event_log 4/4, 3/4, 2/4, 4/4, 4/4, 4/4; cat_lookup 4/4 across;
numeric_grid 2/2 across; agent_state 2/2 across. **Mean payload tokens (L21–L26)**: A 1,993,
B 1,337, C 1,448, D 2,047, E 1,690, F 1,742 — all exact.

**Resource accounting (L130–L138)** matches `results/live/checkpoints/e24a-v1.json` exactly: 192
attempts, 191 successes, 1 failure, 0 retries, 480 weighted, 632,181 input, 108,188 output,
0 cached. The attempt log holds 192 `attempt` + 192 `outcome` records ✓. One trial
(`e24a-00`, col_anchor8, deepseek) has no captured usage ✓ and is disclosed at L140–L144.

### 3a. Defect — four wrong `$ per correct` cells

Recomputed cost per correct = `(Σ input + 5·Σ output)/1e6 ÷ e2e successes`:

| cell | report | actual |
|---|---|---|
| `E24A_ALIGNMENT.md` L94 — deepseek B | in/succ 3,186; **0.0081** | 3,185.3; **0.0084** |
| `E24A_ALIGNMENT.md` L95 — deepseek C | in/succ 3,495; out/succ 1,554; **0.0111** | 3,495.5; 1,554.9; **0.0113** |
| `E24A_ALIGNMENT.md` L101 — qwen C | in/succ 3,738; out/succ 1,765; **0.0130** | 3,735.5; 1,763.7; **0.0126** |
| `E24A_ALIGNMENT.md` L103 — qwen E | **0.0046** | **0.0047** |

The other 8 cells are exact. These are not rounding: qwen C's input/success is off by 2.5 tokens
and its cost by 0.0004 (3.3 %). The same wrong range is repeated in `research/CHECKPOINT.md` L66
("B 0.0081–0.0088; C 0.0111–0.0130"; correct ranges 0.0084–0.0088 and 0.0113–0.0126).

### 3b. Other E24-A imprecisions (non-blocking)

- L63–L65: "Both failures under B and C are the same two cases". B fails `e24a-00` (users_defaults,
  set question) and `e24a-06` (event_log, numeric) on both models; **C fails three** — those two
  plus `e24a-07` (event_log, numeric). The report's own per-family table (L120) shows C at 2/4 on
  event_log, contradicting "the same two cases".
- L107: "E is cheapest on both models (0.0046)" — qwen E is **0.0047**.
- L108: "B and C cost 1.7–2.8× A per correct answer" — recomputed 1.79× (ds B), 2.40× (ds C),
  1.83× (qw B), 2.63× (qw C). The upper bound is overstated.
- L108–L109: "the prompt saving is roughly 40 % of the output penalty at r = 5" — on matched
  successes the input saving recovers **32 %** (B: 692 input vs 437·5 = 2,185 output-equivalents)
  and **13 %** (C: 470 vs 721·5 = 3,605). Using the report's own arm means, 21 % and 13 %.
- L69: "B's payload is 25–33 % smaller than A's" — one measured value, 1,336.7 vs 1,993.1 =
  **32.9 %**. No quantity corresponds to the 25 % end.
- L91 vs `E24A_PER_LAYOUT.md` L5: both headers say "in tok"/"input tok" for different quantities —
  the alignment table's is the **per-trial mean**, the per-layout table's is the **arm total**
  (e.g. deepseek A: 3,496 vs 55,944).

---

## 4. E24-B legend inconsistency and reconciled prompt counts

I re-ran `scripts/reconcile_e24b.py` in a scratch mirror of the repo (real `src/`, `datasets/`,
`results/live/e24b-v1.trials.jsonl`, `results/live/attempts/e24b-v1.attempts.jsonl`; the committed
`results/e24b_reconciled.json` was never touched):

```
trials=416 question/answer drift=0 (final suite is the case set)
prompt variants: {'full': 408, 'no_legend': 8}
recording regimes: {'payload_plus_legend': 106, 'full_prompt': 310}
cache-served trials (no HTTP attempt): 0
recorded payload_tokens differ from reconstructed prompt tokens: 106
```

The JSON I produced is **field-for-field identical** to the committed
`results/e24b_reconciled.json` (same `question_drift`, `prompt_variants`, `recording_regimes`,
`payload_token_mismatch`, same 416 trial records, 0 field differences). **All four claims in the
brief are confirmed from the artefacts:** 416 trials ✓; 408 full-prompt ✓ / 8 without the OFFU V2
legend ✓; 106 trials with the earlier payload-token semantics (`payload_plus_legend`, recorded
59–64 tokens below the true prompt size) ✓ and 310 with the full prompt ✓; question/answer drift
zero ✓ (asserted against `datasets/e24b_cases.json`).

### 4a. Defect — "4 cases × 2 models" is wrong

`reports/E24B_PRIMITIVES.md` L48–L49: "**8 trials** (4 cases × 2 models) were transmitted without
it". The 8 legend-less trials are:

```
qwen3.8-flash|dict-01|offu_v2             qwen3.8-flash|dict-02|offu_v2
qwen3.8-flash|dict-04|offu_v2             qwen3.8-flash|seq-04|offu_v2
deepseek-v4.1-flash-1017|dict-01|offu_v2  deepseek-v4.1-flash-1017|dict-07|offu_v2
deepseek-v4.1-flash-1017|dict-08|offu_v2  deepseek-v4.1-flash-1017|seq-05|offu_v2
```

— **8 trials spanning 7 distinct cases** (dict-01, dict-02, dict-04, dict-07, dict-08, seq-04,
seq-05), of which only **dict-01** ran on both models. `scripts/reconcile_e24b.py`'s own module
docstring repeats the error: "the reconstructed prompt string for 2 OFFU V2 trials (legend
dropped)" — it is 8.

### 4b. Disclosure is adequate on the legend

The report **does** disclose the legend issue in a dedicated section (L43–L70): the count (8
trials), the mechanism (builder edited mid-run), the fact that every trial was reconstructed and
matched against the attempt log's `sha256(prompt)`, and that no trial was cache-served. It does
**not** present E24-B as a clean frozen experiment; `reports/RESEARCH_DECISION.md` L165–L167 says
the same ("the run is not a pristine frozen protocol and is described as such"). **The brief's
concern — that E24-B be presented as a clean frozen experiment without disclosure — is not met:
the disclosure is present.** The only defect is the mis-stated case count above.

---

## 5. E24 selector and response-cache accounting

`results/live/e24sel-v1.trials.jsonl`: 128 records, 0 duplicates, 16 cases × 4 arms × 2 models.
`results/live/attempts/e24sel-v1.attempts.jsonl`: 96 `attempt` + 96 `outcome` records, all
`ok=True`, 0 retries.

### 5a. Which 32 trials are the byte-identical cache hits — identified exactly

Comparing, for each (model, case), the `selector` trial against each other arm on `payload_tokens`,
`prompt_tokens`, `input_tokens` and `output_tokens`:

- **32 of the 128 trials are byte-identical, and they are precisely the 32 `selector` trials.**
- 20 of them (10 cases × 2 models) are byte-identical to that model's **`offu_v2`** prompt — the
  10 default-heavy (`def-01`…`def-06`) and sequential (`seq-01`…`seq-04`) cases.
- 12 of them (6 cases × 2 models) are byte-identical to that model's **`csv`** prompt — the 6
  linear-walk cases (`lin-01`…`lin-06`).

This matches the report's L94–L95 exactly, and matches the attempt log: 96 attempts but only **48
distinct `prompt_sha256` values** (16 cases × 3 distinct prompts, each sent once per model). No
`json` trial is a cache hit.

### 5b. The report does separate nominal algorithm cost from billed expenditure

- The per-cell table (L32–L41) and every paired comparison price all 128 trials, i.e. the 32
  cache-hit trials at their **nominal** inference cost. The report says so at L114–L116 ("with
  byte-identical cache hits priced at their nominal inference cost (a standalone deployment would
  pay for them)") and again at L167–L169.
- The "What this run actually billed" table (L108–L112) reports the 96-attempt expenditure
  separately; `research/EXPERIMENTS.md` L350 repeats the distinction.

**This requirement of the brief is met.** The per-cell figures reproduce exactly from the store
(deepseek selector 16/16, 2,908 / 148 / 0.0032; qwen selector 16/16, 3,065 / 160 / 0.0034; csv
4,033/121/0.0039 and 4,082/122/0.0040; offu_v2 3,022/147/0.0034 and 3,125/165/0.0034; json
6,580/140/0.0064 and 6,411/142/0.0064).

### 5c. Paired cost differences — recomputed, exact

Case-clustered bootstrap over the 16 cases, 2,000 resamples, seed 2415:

| contrast | report | recomputed | cheaper on (report / recomputed) |
|---|---|---|---|
| selector − csv (ds) | **−0.0007 [−0.0013, −0.0001]** | **−0.0007 [−0.0013, −0.0001]** | 7/16 / 7/16 ✓ |
| selector − csv (qw) | **−0.0006 [−0.0011, −0.0001]** | **−0.0006 [−0.0011, −0.0001]** | 6/16 / 6/16 ✓ |
| offu_v2 − csv (ds) | −0.0005 [−0.0012, +0.0001] | −0.0005 [−0.0012, +0.0000] | 7/16 / 7/16 ✓ |
| offu_v2 − csv (qw) | −0.0006 [−0.0012, −0.0001] | −0.0006 [−0.0011, −0.0001] | 10/16 / 10/16 ✓ |
| json − csv (ds) | +0.0025 [+0.0019, +0.0032] | +0.0025 [+0.0018, +0.0032] | 0/16 / 0/16 ✓ |
| json − csv (qw) | +0.0024 [+0.0016, +0.0032] | +0.0024 [+0.0016, +0.0032] | 0/16 / 0/16 ✓ |

**The two differences named in the brief reproduce exactly**, point estimate and both CI endpoints.
The offu_v2 upper bounds differ by one bootstrap quantile step (1/16 = 0.0625). The `r`-ratio cost
table (L57–L66) and the nominal deployment table (L118–L125) also reproduce exactly — e.g. deepseek
r=5 selector 0.0032 / csv 0.0039 / offu_v2 0.0034 / json 0.0064; and 42,451 / 54,832 / −22.6 % at
r=1, 51,955 / 62,588 / −17.0 % at r=5, 158,875 / 149,843 / +6.0 % at r=50; qwen 44,693 / 56,212 /
−20.5 %, 54,965 / 64,032 / −14.2 %, 170,525 / 152,007 / +12.2 %.

### 5d. Defect — the Accounting table reports nominal totals as billed totals

`reports/E24_SELECTOR.md` L130–L141:

| row | report | `results/live/checkpoints/e24sel-v1.json` (what was billed) | overstatement |
|---|---|---|---|
| provider input tokens | 531,619 | **436,056** | +95,563 (21.9 %) |
| provider output tokens | 18,334 | **13,390** | +4,944 (36.9 %) |
| provider-reported cached input | 84,864 (16.0 % of input) | **70,016** (16.1 %) | +14,848 |

The 531,619 / 18,334 / 84,864 figures are the **nominal store totals over all 128 trials**,
including the 32 cache-hit trials whose responses were never requested and never billed. The
experiment's own checkpoint ledger records the billed figures. The label "provider input tokens" is
the label E20/E23/E24-B use for *billed* usage, so a reader comparing the accounting tables across
experiments will over-read this run's spend by 22 %.

### 5e. Defect — the "~10×" expenditure claim

`reports/E24_SELECTOR.md` L127–L128: "The experimental expenditure is ~10× the nominal per-table
cost because it pays for four representations of every table".

Recomputed: experimental expenditure (96 attempts) ÷ nominal deployment cost for the same 16
tables across both models = **4.43× at r=1, 4.12× at r=5, 3.16× at r=50**. The "~10×" figure is
not reproducible under any reading of "nominal per-table cost" I could construct, and the stated
mechanism is wrong in a second way: only **three** representations per table per model were
actually requested (csv, json, offu_v2); the selector arm made no request at all — it was the cache
hit. The ratio is ≈3–4, consistent with three requests per table plus the expensive JSON arm.

---

## 6. Price calculations and bound labels

**Formula.** The three-term model
`cost = ((in − cached)·p_in + cached·p_cached + out·p_out) / correct` with `p_in = 1`,
`p_out = 5`, `p_cached = 0.1` is implemented identically in `scripts/cost_table_e23.py` (L47–L51),
`scripts/analyse_e24a.py` (L52–L57), `scripts/analyse_e24b.py` (`cost(r, r_out)`) and
`scripts/analyse_e24_selector.py`.

**No double counting of cached input** in any of them: the cached portion is removed from the
cold-input term before pricing, and the "warm" sensitivity column passes `cached = input`, which
zeroes the cold term exactly. Verified numerically on E23 (all 21 rows × 2 cost columns identical
to `results/e23-cost-table.json`) and on E24-B / the selector by re-deriving every published cell.

**E23 has no cached-input field at all** (absent from all 672 records); the report says so at
L18–L19 and the script docstring repeats it. E24-A has the field and it is **0 on all 192
records**; the report says so at L87–L89. E24-B and the selector report genuine cached tokens
(410,112 on 347/416 trials; 70,016 billed / 84,864 nominal for the selector).

### Every "upper bound" label, and whether it is justified

| location | wording | verdict |
|---|---|---|
| `reports/E24B_PRIMITIVES.md` **L189** | "wherever caching happened unreported, the cold-priced figures are **upper bounds** on true cost." | **Mislabel / contradiction.** The caching argument alone does justify an upper bound, but the same report states at **L205** and **L281–L282** that the totals are *lower* bounds because 25 responses have no captured usage. Both errors are present in the same tables and point in opposite directions; the report never reconciles them, so the direction of the bound on the headline E24-B cost table is **not established**. Fix: state that the two errors oppose each other and that the net direction is unknown, or bound them separately (cache effect ≤ 410,112 input tokens; missing-usage effect ≤ 25 responses). |
| `reports/RESEARCH_DECISION.md` **L164** | "15.9 % cache coverage so absolute costs are upper bounds." | **Mislabel.** Same contradiction, stated for the E24 phase's absolute costs: the report's own Limitations (L110) and `E24B_PRIMITIVES.md` L205 establish a lower bound from missing usage. The reasoning is also inverted — it is the **84.1 % of input with no cache report**, not the 15.9 % that is cached, that makes the cold price an upper bound. |
| `reports/E24_SELECTOR.md` **L171** | "cache metadata covers 16 % of input, so absolute dollar-equivalents are upper bounds." | **Reasoning inverted, direction OK.** The selector has 0 missing usage, so nothing pushes the figures down; the direction survives, but it follows from the 84 % *unreported* share, not from the 16 % reported. |
| `reports/E23_COST_TABLES.md` L21, L80 | "every token figure is a **lower bound** on the true bill" | Correct — E23 has 29 usage-less responses and 119 duplicate calls absent from the store. |
| `reports/E20_COMPREHENSION.md` L107, L225 | "all token totals are lower bounds" | Correct — 30 usage-less error trials. |
| `reports/E24A_ALIGNMENT.md` L144 | "billed-token lower bound by at most one response" | Correct — 1 usage-less response. |

---

## 7. Model labels in the selector report

The configured model ids are `deepseek-v4.1-flash-1017` and `qwen3.8-flash`
(`results/live/e24sel-v1.trials.jsonl`, `results/live/attempts/e24sel-v1.attempts.jsonl`,
`results/live/checkpoints/e24sel-v1.json`).

In `reports/E24_SELECTOR.md`:

- `qwen3.8-flash` appears **0 times** — the second model is **never named**.
- `deepseek-v4.1-flash-1017` appears **0 times**; the report uses "deepseek" (L68, L69, L97, L147)
  and the abbreviation `ds`.
- The abbreviation **`qw`** carries the second model on **24 lines**: 38, 39, 40, 41, 51, 52, 53,
  63, 64, 65, 66, 68, 69, 82, 83, 84, 85, 97, 112, 123, 124, 125, 147, 153.

Every other report in `reports/` that names models uses the full ids at least once
(`E20_COMPREHENSION.md` 1/1, `E20_RECONCILIATION.md` 1/1, `E21_SCALING.md` 2/0,
`E23_COST_TABLES.md` 7/7, `E23_REPLICATION.md` 2/2, `E24A_PER_LAYOUT.md` 6/6, `RELAY_METADATA.md`
2/2, `RESEARCH_DECISION.md` 0/2). Two E24 reports break the pattern: `E24_SELECTOR.md` (0/0,
24 × "qw") and `E24B_PRIMITIVES.md` (0/0, 12 × "qw" on lines 74, 95, 97, 133, 166–173). A reader of
the selector report cannot tell which model produced which number without cross-referencing the
trial store. Documentation defect; the underlying data is unambiguous.

---

## 8. Trials vs independent provider calls

| experiment | trials in store | HTTP attempts | outcomes | retries | **provider calls actually billed** | explanation of the difference |
|---|---|---|---|---|---|---|
| E24-A | 192 | 192 | 192 | 0 | **192** | None: one billed attempt per trial, zero retries, no cache hits. The one failure is a billed response with no usage captured. |
| E24-B | 416 | 421 | 420 | 4 | **421** | 416 trials + 4 retried attempts + **1 attempt with no outcome record at all** (`e24b-v1:178547:108:06cc2278`). 29 attempts returned an error; 25 became error trials, 4 were retried successfully. The 421st attempt's usage is not on disk. |
| Selector | 128 | 96 | 96 | 0 | **96** | 32 trials (all of the `selector` arm) were served from the persistent response cache because their prompt was byte-identical to that model's `csv`/`offu_v2` prompt. They made no request and were not billed; their token usage in the store is copied from the cached response. |
| E23 | 672 | 672 (ledger) | — | 0 | **≥ 791** | 672 scheduled trials; the ledger records 672 attempts, but 119 duplicate calls were made by two concurrent runners, were billed, and are absent from the store (`results/live/e23-v1.trials.dupes.jsonl`). The report discloses this. |
| E20 | 1,680 | 1,684 (checkpoint) / 1,668 (report) | — | 3 | **≥ 1,680** | One attempt per trial plus retries; no attempt log exists, so the split between attempts, retries and local cache hits cannot be audited from disk. |

**Honest "provider calls billed":** E24-A 192, E24-B 421, selector 96, E23 ≥ 791, E20 ≥ 1,680.

---

## 9. Missing usage and bound magnitudes

| experiment | trials / attempts | records with **no captured usage** | magnitude of the gap |
|---|---|---|---|
| E20 | 1,680 trials | **30** (`RuntimeError: content is NoneType`; 29 at `finish_reason='length'`, 1 network failure) | every token total is a lower bound by at most those 30 responses (1.8 % of trials) |
| E23 | 672 records | **29** (28 length-cap errors + 1 HTTP 429) | lower bound by at most 29 responses (4.3 %); plus 119 duplicate calls absent from the store entirely |
| E24-A | 192 trials | **1** (`e24a-00`, col_anchor8, deepseek) | lower bound by at most one response (0.5 %) |
| E24-B | 416 trials | **25** (all `content is NoneType` at `finish_reason='length'`) | lower bound by at most 25 responses (6.0 %); disclosed at L205 and L281–L282 |
| Selector | 96 attempts | **0** | no missing usage; **but** 32 of the 128 trials carry usage copied from never-billed cached responses, so the store's totals overstate billed spend (§5d) |

Disclosures of this are present and correct in E20 (L51–L55, L225), E23 (L21, L80), E24-A
(L140–L144) and E24-B (L205, L281–L282). The selector's disclosure (L167–L169) is correct but does
not say that the *Accounting* table's token rows are nominal rather than billed.

---

## 10. Dataset overlap and selection bias

**Seeds are disjoint.** From the builders: E20 `seed0 + i·104729`, E21 from 20 000, E22 ≥ 50 000,
E23 ≥ 80 000, E24-A 96 001–96 016, E24-B 98 001–98 900, selector 99 001–99 800. No seed is reused
across experiments, so no table is literally shared.

**But the generators and the families are shared, and the selector was tuned on them.**

- `scripts/build_e24_selector_suite.py` L31 imports `_random_walk` **directly from
  `scripts/build_e24b_suite.py`** (L93). The selector's "linear walk" family is therefore the
  *same function* as E24-B's "delta" family, on fresh seeds.
- The selector's "default" family draws `users_defaults` / `event_log` / `agent_state` from the
  shared `entropy42.datasets.synthetic.FAMILIES` registry (L95–L107); its "sequential" family is
  `event_log` (L108–L118). These are the same generators and datasets that E24-A (users_defaults,
  event_log, agent_state), E24-B (dict: users_defaults/agent_state/event_log; seq: event_log) and
  E23 (users_defaults, event_log, cat_lookup, numeric_grid) used.
- The selector's rule was frozen from E24-A/E24-B, and E24-B established that OFFU V2 wins on
  default-heavy tables and loses on the linear walk. The selector suite was then built with
  **6 default-heavy + 4 sequential cases** (where the rule is expected to pick OFFU V2) and
  **6 linear-walk cases** (where it is expected to pick CSV) — i.e. the evaluation suite mirrors the
  structure on which the rule was derived.

**Acknowledgement.** `reports/E24_SELECTOR.md` L165–L166: "The selector was fixed on E24-B, which
was itself run on default-heavy and linear-walk tables; a production selector must be re-validated
on real schemas." `reports/RESEARCH_DECISION.md` L168–L169: "The selector's rules were fixed from
E24-B, which shares one of its table families with the evaluation."

Both acknowledgements are **directionally correct but understated**:

- "shares **one** of its table families" (RESEARCH_DECISION L168) is wrong: the selector suite
  reproduces **all three** of E24-B's structural families — default-heavy ← `dict`, sequential ←
  `seq`, linear walk ← `delta` (same code path).
- Neither report discloses that the linear-walk generator is literally E24-B's, that the case
  *composition* (6/4/6) was chosen to mirror where E24-B found OFFU V2 to win and lose, or that the
  rule's own E24-B performance therefore leaks into the evaluation. A reader would reasonably
  assume the 16 cases were sampled rather than selected to match the rule's regime.

This is a disclosure gap, not a data error: the accuracy results (16/16 everywhere) are unaffected,
and the cost result is a within-suite comparison of four representations on identical tables. It
does mean the selector's reported advantage should be read as "on a suite built to resemble the
suite the rule was derived on", not as an out-of-sample result.

---

## 11. Statistical claims

### 11a. Accuracy equivalence from perfect scores

**No report claims accuracy equivalence from perfect scores.** Each report with a ceiling says so
explicitly:

- `reports/E24B_PRIMITIVES.md` L268–L272: "**No statistical equivalence is claimed from the perfect
  scores.** CSV, JSON, OFFU V2 and explicit all scored 24/24 on both models; that is a ceiling,
  not a demonstration of equal accuracy at larger tables."
- `reports/E24_SELECTOR.md` L156–L159: "**No statistical equivalence is claimed.** All four arms are
  16/16; a perfect tie on 16 cases is a ceiling, not non-inferiority."
- `reports/E24A_ALIGNMENT.md` L56–L59: "**Correction to the apparent tie:** D, E and F are *not*
  shown non-inferior in the usual sense … That is a ceiling effect … not evidence of parity at scale."
- `reports/E23_REPLICATION.md` L52–L55, L134, L201–L202: qwen's ceiling on the default-heavy and
  event_log families is flagged as making magnitudes unidentified.
- `reports/E20_COMPREHENSION.md` L98–L99: "CIC is not equivalent to OFFU V2: the CI upper bound
  touches 0 on both models, so no equivalence claim is possible either way."
- `research/EXPERIMENTS.md` L251 explicitly warns against the McNemar equivalence error.

**Two research-note sentences do make the parity claim the reports reject:**

1. `research/EXPERIMENTS.md` **L326**: "cic−json +0.021 [−0.062,+0.104] (deepseek), −0.062
   [−0.146,+0.000] (qwen) → **at parity on default-heavy tables**". A confidence interval that
   contains zero is *not* evidence of parity; `reports/RESEARCH_DECISION.md` L30–L32 says the
   opposite for the very same numbers ("CIC is **not established as accurate-equivalent** … neither
   interval supports non-inferiority at 1–3 pp"). The two published documents contradict.
2. `research/CHECKPOINT.md` **L56**: "semantic OFFU candidate is at parity on accuracy and **more
   expensive** per matched success". Same misuse; `reports/E23_REPLICATION.md` L105–L111 says
   "accuracy non-inferiority is not established".

`reports/E23_REPLICATION.md` L131 ("empirically indistinguishable from CIC/OFFU") and L152
("indistinguishable from OFFU V2 on cost") are borderline — they describe a non-significant
difference as "indistinguishable", but both are immediately qualified by "the accuracy side does
not establish equality" (L153–L154). Flagged as wording, not as a defect.

### 11b. Bootstrap CI labelling

Every bootstrap interval in the reports is labelled with the clustering, the resample count and
the seed:

| report | line | label |
|---|---|---|
| `E20_COMPREHENSION.md` | L28–L29 | "case-cluster bootstrap CI (2000 resamples, seed 2028)" |
| `E20_RECONCILIATION.md` | L13–L14 | "Report CIs are case-cluster bootstrap; the CIs below are Wilson 95 %" — correctly distinguished |
| `E23_REPLICATION.md` | L23–L24 | "case-cluster bootstrap (2000 resamples, seed 2028)" |
| `E24A_ALIGNMENT.md` | L32–L33 | "case-clustered bootstrap over the 16 cases (2,000 resamples, seed 2028)" |
| `E24B_PRIMITIVES.md` | L99 | "case-clustered bootstrap, 2,000 resamples, seed 2413" |
| `E24_SELECTOR.md` | L43–L44 | "case-clustered bootstrap, 2,000 resamples, seed 2415" |

No unlabelled bootstrap interval was found. **Interval reproducibility:** point estimates reproduce
exactly everywhere. The per-cell E20 intervals reproduce to within ~1.5 bootstrap quantile steps on
the 1/120 grid (largest gap: qwen `onto`, mine [0.258, 0.433] vs published [0.271, 0.439]);
E24-A, E24-B, E23 and selector intervals reproduce exactly or within one step. This is RNG-stream
ordering, not a methodological difference, and is not treated as a defect.

---

## Release-blocking defects

1. **`reports/E20_COMPREHENSION.md` L36–L42, L49 — resource accounting contradicts the store and the
   run's own checkpoint.** The table reports 1,668 attempts / 1,634 successes / 4,176 weighted /
   10,945,025 input / 809,690 output; `results/live/checkpoints/e20-main-v1.json` and the store
   give 1,684 / 1,650 / 4,208 / 11,055,050 / 818,056. L49's claim that the ledger and store sums
   are "identical" is false by 110,025 input and 8,366 output tokens, while the report's own token
   table and `results/cost-e20.json` reconcile to the store values. Fix the table, or label it as
   excluding the 16 re-run attempts.
2. **`reports/E20_COMPREHENSION.md` L43/L45–L49 vs `research/EXPERIMENTS.md` L307 — the two published
   E20 ledgers contradict each other on cache hits** (15 inferred vs "Zero cache hits (all prompts
   fresh)"). The 15 cannot be verified from any artefact (no E20 attempt log).
3. **`reports/E24_SELECTOR.md` L139–L141 — the Accounting table reports nominal, never-billed token
   totals as "provider" totals.** 531,619 / 18,334 / 84,864 vs the billed 436,056 / 13,390 /
   70,016 in `results/live/checkpoints/e24sel-v1.json`; overstates input spend by 21.9 %.
4. **`reports/E24_SELECTOR.md` L127–L128 — the "~10×" expenditure claim is ~2.4× overstated**
   (actual 4.12× at r = 5), and its mechanism is wrong (three representations were requested per
   table per model, not four).
5. **`reports/E24B_PRIMITIVES.md` L189 vs L205 and L281–L282 — the same cost figures are called
   "upper bounds" and "lower bounds" in one document.** Unreported caching pushes the estimate up;
   25 usage-less responses push it down. The net direction is not established, so the headline
   E24-B cost table has no stated bound direction.
6. **`reports/E24B_PRIMITIVES.md` L48–L49 — "8 trials (4 cases × 2 models)" is wrong.** They are 8
   trials over 7 distinct cases, with only dict-01 run on both models. (Same error in
   `scripts/reconcile_e24b.py`'s module docstring: "2 OFFU V2 trials".)
7. **`reports/E24_SELECTOR.md` never names the second model.** `qwen3.8-flash` appears 0 times;
   "qw" appears on 24 lines (38–41, 51–53, 63–66, 68–69, 82–85, 97, 112, 123–125, 147, 153).
   `deepseek-v4.1-flash-1017` also appears 0 times. `reports/E24B_PRIMITIVES.md` has the same
   problem (0 full ids; "qw" on 12 lines).
8. **`reports/E24A_ALIGNMENT.md` L94, L95, L101, L103 — four wrong `$ per correct` cells**
   (deepseek B 0.0081→0.0084, deepseek C 0.0111→0.0113, qwen C 0.0130→0.0126, qwen E 0.0046→0.0047),
   propagated into `research/CHECKPOINT.md` L66 as "B 0.0081–0.0088; C 0.0111–0.0130".

---

## Non-blocking corrections

1. `reports/E20_COMPREHENSION.md` **L126**: "paired difference −67.4 tokens" — the store gives
   **−68.0** (2,763.7 vs 2,831.8), which is also what the same report states at L138. Both cannot
   be right; −68 is correct.
2. `reports/E20_COMPREHENSION.md` **L239**: "C metric 5,663 vs 14,302" contradicts its own table
   (L111: 14,231; L117: 5,675) and `results/e20-token-metrics.json`.
3. `research/EXPERIMENTS.md` **L310** and `research/CHECKPOINT.md` **L36**: "CIC saves 347 input
   tokens but adds 276 output tokens (CI [127,452]) → net −72 [−265,+124]" — the store gives
   **341.5 / 273.5 / −68.0 [−252.5, +113.6]** (identical under either matching definition). Stale.
4. `research/EXPERIMENTS.md` **L326** ("**at parity on default-heavy tables**") and
   `research/CHECKPOINT.md` **L56** ("at parity on accuracy") make parity claims from non-significant
   differences, contradicting `reports/RESEARCH_DECISION.md` L30–L32 and L43–L44 and
   `reports/E23_REPLICATION.md` L105–L111.
5. `reports/E23_REPLICATION.md` **L52–L54** and **L201–L202**: "four representations score 1.000" /
   "four representations at 1.000". Pooled over all 48 cases, **three** representations are at
   1.000 on qwen (json, csv, toon); on the default-heavy + event_log families it is **six** (json,
   csv, toon, offu_v2, cic, semantic).
6. `reports/E23_REPLICATION.md` **L118–L119**: "with 25 and 20 trials respectively ending in an
   output-cap truncation-or-error (6 trunc + 7 err on deepseek; 19 trunc + 13 err on qwen)". The
   parenthetical is right; the "25 and 20 … respectively" are the **pooled** counts and belong to
   neither model — deepseek has 13 and qwen 32.
7. `reports/E23_COST_TABLES.md` **L4**: "29 output-cap responses" — 29 is the count of usage-less
   error records (28 length-cap + 1 HTTP 429); the store has **37** `finish_reason='length'`
   responses.
8. `reports/E23_COST_TABLES.md` **L73**: "3.9–9.5× the cheapest arm within a model" — the deepseek
   ratio against the cheapest arm (semantic, 0.0082) is **4.06×**; 3.87× is the ratio to CSV, which
   the report's own point 1 identifies as *not* the cheapest on deepseek.
9. `reports/E24B_PRIMITIVES.md` **L176**: "resid … costs 0.0261 more per correct on deepseek at
   r = 50" — the store gives **+0.0484** (0.0689 vs CSV 0.0205). +0.0217 is the qwen figure.
10. `reports/E24B_PRIMITIVES.md` **L230–L232**: "still 0.0013–0.0017 above CSV" — recomputed
    **+0.0012** (deepseek) and **+0.0016** (qwen); the published table's own rounded values give
    0.0013 and 0.0016.
11. `reports/E24B_PRIMITIVES.md` **L130–L144**: the savings table has one row per representation
    except offu_v2, but 11 of its 13 rows are **deepseek-only** without saying so (only the two
    offu_v2 rows carry "(ds)"/"(qw)"). The qwen values differ materially (e.g. json input +3,202
    and output +115 vs the printed +2,763 / −53).
12. `reports/E24B_PRIMITIVES.md` **L209**: "Failed-attempt usage is included in every per-arm total"
    holds for the 33 truncated trials but not for the 25 error trials, which carry no usage.
13. `reports/E24A_ALIGNMENT.md` **L63–L65**: "Both failures under B and C are the same two cases" —
    C fails **three** (`e24a-00`, `e24a-06`, `e24a-07`); the report's own family table (L120) shows
    C at 2/4 on event_log.
14. `reports/E24A_ALIGNMENT.md` **L107**: "E is cheapest on both models (0.0046)" — qwen E is 0.0047.
15. `reports/E24A_ALIGNMENT.md` **L108**: "B and C cost 1.7–2.8× A per correct answer" — recomputed
    1.79×–2.63×.
16. `reports/E24A_ALIGNMENT.md` **L108–L109**: "the prompt saving is roughly 40 % of the output
    penalty at r = 5" — recomputed 32 % (B) and 13 % (C) on matched successes.
17. `reports/E24A_ALIGNMENT.md` **L69**: "B's payload is 25–33 % smaller than A's" — one measured
    value, 32.9 %.
18. `reports/E24A_ALIGNMENT.md` L91 vs `reports/E24A_PER_LAYOUT.md` L5: identical-sounding headers
    ("in tok" / "input tok") for the per-trial mean and the arm total respectively.
19. `reports/E24_SELECTOR.md` **L171**: the upper-bound direction is right but the stated reason is
    inverted — it is the 84 % of input with *no* cache report, not the 16 % reported, that makes the
    cold price an upper bound.
20. `scripts/reconcile_e24b.py` module docstring: "the reconstructed prompt string for 2 OFFU V2
    trials (legend dropped)" — 8 trials, 7 cases.
21. `research/EXPERIMENTS.md` **L307** and `research/CHECKPOINT.md` **L34** repeat the stale E20
    ledger (1,668 attempts / 4,176 weighted / 10.95M input / 810k output) — see blocking item 1.
22. `research/RESEARCH_DECISION.md` **L168–L169**: "shares **one** of its table families with the
    evaluation" — the selector suite reproduces **all three** of E24-B's structural families, and
    the linear-walk generator is literally imported from `scripts/build_e24b_suite.py`. See §10.
23. `reports/E23_REPLICATION.md` L183–L186: "the 119 duplicated calls and any retried requests" —
    the E23 checkpoint records `retries: 0`; the honest billed figure for E23 is ≥ 791 calls
    (672 + 119), and the report does not state that number.

---

## Checked and found correct (no finding is implied)

E20 per-cell accuracies, conditional accuracies, error/truncation counts, per-category table, token
table, paired point estimates and the compression-overhead table (341.5 / 273.5 / −68.0);
`E20_RECONCILIATION.md` (its table reproduces exactly, it correctly flags the stale
`e20-complete-summary.json`, and it labels its own intervals as Wilson); `E23_COST_TABLES.md` and
`results/e23-cost-table.json` (every cell, no double counting); `E23_REPLICATION.md` (per-
representation results, family split, paired contrasts, accounting table);
`E24A_ALIGNMENT.md` / `E24A_PER_LAYOUT.md` (per-arm accuracies, paired differences, ceiling caveat,
per-family table, payload-token means, resource accounting); `E24B_PRIMITIVES.md` (e2e table,
per-family table, paired cost contrasts vs CSV, input/output savings, whole `r`-ratio cost table)
and `scripts/reconcile_e24b.py` (deterministic; committed output reproduces exactly);
`E24_SELECTOR.md` (per-cell results, the two paired cost differences named in the brief, the
`r`-ratio table, the nominal deployment table, the 32 cache hits, and the separation of nominal
algorithm cost from billed expenditure); the three-term price model and the no-double-counting
property in every cost table; the absence of accuracy-equivalence claims from perfect scores in all
eight reports under `reports/`; and the labelling of every bootstrap interval as case-clustered
with its seed and resample count.
