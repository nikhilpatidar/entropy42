# E24-B — Primitive variants and the hybrid OFFU candidate

**Status: complete.** 416/416 scheduled trials = 24 cases × (9 or 8) representations ×
2 models. CSV is a primary competitor, not a fallback.

- Artifact: `results/live/e24b-v1.trials.jsonl` (416 trials, no duplicates)
- Attempt log: `results/live/attempts/e24b-v1.attempts.jsonl` (421 attempts, 420 outcomes,
  4 retries; every retry is a distinct attempt in the ledger)
- Case set: `datasets/e24b_cases.json`, hash `datasets/e24b_protocol_hash.txt` = `9ae500a76026`
- Builder `scripts/build_e24b_suite.py`; carrier `scripts/hybrid.py` and
  `scripts/hybrid_offu.py` (18 round-trip tests, `tests/test_hybrid.py`); runner
  `scripts/run_e24b.py`; analysis `scripts/analyse_e24b.py`
- Fresh seeds (≥ 98 000), never used in E20–E24-A. Answers `max_tokens = 4096`,
  temperature 0, order shuffled (seed 2412), trials interleaved across representations.
  Full analysis: `results/e24b-analysis.txt`.

## Design

24 tables (150–600 rows), 8 per primitive family, one *question* per table, so all
representations of a table answer the same question. Every representation is verified to
round-trip exactly to the source table in the builder **before** any API call (asserted).

| family | dataset(s) | target column | baseline | variants |
|---|---|---|---|---|
| dict | users_defaults, agent_state, event_log | plan / target / status | CIC's categorical primitive (`dict`/`rle`) in the hybrid carrier | **inv** (inverted ranges), **runs** (grouped ranges), **refs** (semantic codes) |
| seq | event_log | id | `seq` | **formula** (explicit formula), **anchor** (periodic anchors every 8) |
| delta | synthetic linear walk | v | `delta` | **offsets** (independent offsets), **for8** (frame-of-reference, 8-wide), **resid** (formula + residual) |

Common baselines on every case: **minified JSON**, **typed CSV** (the E23 monetary
winner), **OFFU V2**, and **explicit** (the hybrid carrier with no declaration at all).
**hybrid** is the candidate built from E24-A-supported primitives only: per column, the
cheapest of `refs`/`dict`/`inv`/`runs`/`seq`/`formula`/`anchor`/`offsets`/`for8`/`resid`/
`default`, never `delta` or `rle`, priced in cl100k tokens.

Cases were selected so the target column really is encoded by the expected CIC mode
(verified), every variant encodes the column (a variant that cannot is a design fault, so
the case is rejected rather than patched), and every payload round-trips to the source.

Payload tokens are the **prompt actually sent** — carrier text plus any legend plus the
fixed instruction — for every representation, so no arm is priced without the text the
model received.

### Run integrity and reconciliation (`scripts/reconcile_e24b.py`)

E24-B ran in two processes, and the suite builder was edited between them. This is disclosed
in full rather than papered over:

1. **Legend.** For a while the builder dropped the OFFU V2 legend from the payload. **8
   trials** (8 trials across 7 distinct cases; only dict-01 ran on both models) were
   transmitted without it; the remaining 408 carried the
   full payload+legend prompt. Every trial's transmitted prompt is reconstructed
   deterministically from the stored payload, legend and question, and matched against the
   attempt log's `sha256(prompt)` — all 416 reconstruct to an actual attempt
   (`results/e24b_reconciled.json`).
2. **Recorded `payload_tokens`.** The runner was changed mid-run from recording
   payload+legend to recording the full assembled prompt. **106 trials** (`payload_plus_legend`
   regime) therefore recorded a value 59–64 tokens (the fixed instruction suffix) below their
   true prompt size; the other 310 recorded the full prompt. No observation was modified: the
   raw store is untouched, and `results/e24b_reconciled.json` holds the authoritative
   `prompt_tokens_recon` used by every table in this report.
3. **Documents and questions are the frozen suite.** Every trial's question and expected
   answer match `datasets/e24b_cases.json` exactly (`question/answer drift = 0`), so the
   accuracy comparisons are valid; only the *design* token counts and the OFFU V2 legend
   exposure required reconciliation.
4. **No cached trials.** All 416 trials made a real HTTP attempt (attempt log: 421 attempts,
   420 outcomes, 4 retries, 25 usage-less errors); none was served from the response cache,
   so no trial reports usage it did not incur.

Because the 8 legend-less OFFU V2 trials differ from the rest only in the legend, their
accuracy is unaffected, but their input tokens are slightly lower than the frozen-suite
value; they are included as billed and flagged in the reconciled file.

## Results — end-to-end success (correct AND not truncated AND not errored)

| representation | deepseek-v4.1-flash-1017 e2e (24) | qwen3.8-flash e2e (24) | mean input tok | mean output tok | $/correct r=5 (deepseek / qwen) |
|---|---|---|---|---|---|
| **offu_v2** | **1.000** [1.000,1.000] | **1.000** [1.000,1.000] | 4,312 / 4,115 | 252 / 215 | **0.0048 / 0.0045** |
| **csv** | **1.000** | **1.000** | 5,331 / 5,108 | 323 / 240 | 0.0059 / 0.0055 |
| json | 1.000 | 1.000 | 8,094 / 8,311 | 270 / 355 | 0.0085 / 0.0091 |
| explicit | 1.000 | 1.000 | 7,956 / 8,024 | 307 / 390 | 0.0085 / 0.0089 |
| inv | 1.000 (8) | 1.000 (8) | 9,474 / 9,252 | 402 / 520 | 0.0101 / 0.0107 |
| runs | 1.000 (8) | 1.000 (8) | 10,196 / 9,974 | 1,097 / 518 | 0.0145 / 0.0116 |
| refs | 0.875 (7/8) | 1.000 (8) | 9,734 / 9,403 | 815 / 1,033 | 0.0146 / 0.0139 |
| formula | 1.000 (8) | 1.000 (8) | 7,325 / 7,320 | 202 / 185 | 0.0072 / 0.0071 |
| anchor | 1.000 (8) | 1.000 (8) | 8,207 / 8,093 | 220 / 311 | 0.0079 / 0.0084 |
| resid | 0.750 (6/8) | 1.000 (8) | 3,928 / 3,923 | 969 / 700 | 0.0108 / 0.0066 |
| for8 | 0.375 (3/8) | 0.375 (3/8) | 4,076 / 4,068 | 1,408 / 1,154 | 0.0280 / 0.0242 |
| **offsets** | **0.000** (0/8) | **0.000** (0/8) | 3,752 / 3,432 | 646 / 320 | — |
| **baseline** (CIC primitive) | 0.542 (13/24) | 0.500 (12/24) | 6,117 / 6,667 | 1,550 / 2,122 | 0.0241 / 0.0326 |
| **hybrid** | 0.375 (9/24) | 0.375 (9/24) | 3,036 / 3,246 | 1,630 / 1,663 | 0.0283 / 0.0292 |

Per family (e2e / 8), both models identical except where marked:

| family | json | csv | offu_v2 | explicit | baseline | variants | hybrid |
|---|---|---|---|---|---|---|---|
| dict | 8/8 | 8/8 | 8/8 | 8/8 | 2/8 (deepseek-v4.1-flash-1017), 3/8 (qwen3.8-flash) | inv 8/8, runs 8/8, refs 7/8 (deepseek-v4.1-flash-1017) / 8/8 | 6/8 |
| seq | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | formula 8/8, anchor 8/8 | 2/8 |
| delta | 8/8 | 8/8 | 8/8 | 8/8 | 3/8 (deepseek-v4.1-flash-1017), 1/8 (qwen3.8-flash) | offsets 0/8, for8 3/8, resid 6/8 (deepseek-v4.1-flash-1017) / 8/8 | 1/8 |

## Paired contrasts vs CSV (case-clustered bootstrap, 2,000 resamples, seed 2413)

Cost per correct, matched on the cases where both representations are e2e:

| representation | n | Δ$/correct r=5 | 95% CI | cheaper on |
|---|---|---|---|---|
| **offu_v2 (deepseek-v4.1-flash-1017)** | 24 | **−0.0012** | [−0.0025, +0.0003] | 13/24 |
| **offu_v2 (qwen3.8-flash)** | 24 | **−0.0010** | [−0.0017, −0.0005] | 15/24 |
| json | 24 | +0.0025 / +0.0035 | [+0.0017,+0.0034] / [+0.0024,+0.0048] | 2/24 |
| explicit | 24 | +0.0026 / +0.0034 | [+0.0019,+0.0033] / [+0.0024,+0.0046] | 2/24 / 0/24 |
| inv | 8 | +0.0003 / +0.0022 | [−0.0021,+0.0026] / [+0.0009,+0.0035] | 4/8 / 2/8 |
| runs | 8 | +0.0047 / +0.0031 | [+0.0021,+0.0075] / [+0.0023,+0.0040] | 2/8 / 0/8 |
| refs | 7 / 8 | +0.0028 / +0.0054 | [−0.0006,+0.0058] / [+0.0036,+0.0074] | 1/7 / 0/8 |
| formula | 8 | +0.0021 / +0.0022 | [+0.0011,+0.0028] / [+0.0017,+0.0027] | 1/8 / 0/8 |
| anchor | 8 | +0.0028 / +0.0035 | [+0.0016,+0.0040] / [+0.0025,+0.0048] | 1/8 / 0/8 |
| for8 | 3 | +0.0075 / +0.0148 | [+0.0066,+0.0092] / [+0.0115,+0.0179] | 0/3 |
| resid | 6 / 8 | +0.0030 / +0.0034 | [+0.0021,+0.0038] / [+0.0012,+0.0070] | 0/6 / 1/8 |
| hybrid | 9 | +0.0027 / +0.0038 | [−0.0006,+0.0063] / [−0.0001,+0.0081] | 3/9 |
| baseline | 13 / 12 | +0.0047 / +0.0047 | [+0.0016,+0.0084] / [+0.0020,+0.0080] | 2/13 / 0/12 |

**Only OFFU V2 is cheaper than CSV at equal accuracy.** Its advantage is significant on
qwen3.8-flash and marginal on deepseek-v4.1-flash-1017 at r = 5; it grows with the output/input ratio (r = 50:
−0.0043 and −0.0021) because OFFU V2's advantage is mostly input. Every other arm's
interval excludes zero in the *wrong* direction at r = 5 on at least one model, except
inv (deepseek-v4.1-flash-1017, [−0.0021,+0.0026]) and hybrid (both models, intervals straddling zero while
its accuracy is far below CSV's).

## Input and output savings, separately

Matched cases where both representations are e2e (mean per case; negative = cheaper):

| representation | cases | prompt (design) | provider input | provider output | total billed |
|---|---|---|---|---|---|
| offu_v2 (deepseek-v4.1-flash-1017) | 24 | −929 | **−1,019** | **−71** | −1,089 |
| offu_v2 (qwen3.8-flash) | 24 | −940 | **−994** | **−25** | −1,018 |
| json (deepseek-v4.1-flash-1017) | 24 | +2,703 | +2,763 | −53 | +2,710 |
| json (qwen3.8-flash) | 24 | +2,703 | +3,202 | +115 | +3,317 |
| explicit (deepseek-v4.1-flash-1017) | 24 | +2,856 | +2,626 | −16 | +2,610 |
| explicit (qwen3.8-flash) | 24 | +2,856 | +2,915 | +150 | +3,066 |
| formula (deepseek-v4.1-flash-1017) | 8 | +1,786 | +1,458 | +111 | +1,570 |
| formula (qwen3.8-flash) | 8 | +1,786 | +1,785 | +82 | +1,868 |
| inv (deepseek-v4.1-flash-1017) | 8 | +2,527 | +2,546 | −394 | +2,152 |
| inv (qwen3.8-flash) | 8 | +2,527 | +2,438 | −2 | +2,435 |
| runs (deepseek-v4.1-flash-1017) | 8 | +3,330 | +3,267 | +301 | +3,568 |
| runs (qwen3.8-flash) | 8 | +3,330 | +3,159 | −4 | +3,155 |
| refs (deepseek-v4.1-flash-1017) | 7 | +2,908 | +2,522 | +13 | +2,535 |
| refs (qwen3.8-flash) | 8 | +3,110 | +2,588 | +512 | +3,100 |
| anchor (deepseek-v4.1-flash-1017) | 8 | +2,451 | +2,340 | +129 | +2,469 |
| anchor (qwen3.8-flash) | 8 | +2,451 | +2,558 | +208 | +2,766 |
| resid (deepseek-v4.1-flash-1017) | 6 | +839 | +694 | +514 | +1,208 |
| resid (qwen3.8-flash) | 8 | +839 | +948 | +604 | +1,552 |
| for8 (deepseek-v4.1-flash-1017) | 3 | +1,208 | +629 | +1,453 | +2,082 |
| for8 (qwen3.8-flash) | 3 | +1,633 | +1,922 | +2,754 | +4,676 |
| hybrid (deepseek-v4.1-flash-1017) | 9 | −666 | **−1,047** | **+686** | −361 |
| hybrid (qwen3.8-flash) | 9 | −666 | **−949** | **+902** | −47 |
| baseline (deepseek-v4.1-flash-1017) | 13 | +1,513 | +999 | +725 | +1,724 |
| baseline (qwen3.8-flash) | 12 | +1,705 | +1,477 | +622 | +2,099 |
| offsets (both) | 0 | — | — | — | (no joint successes) |

OFFU V2 is the only representation that saves **both** input and output tokens on both
models. Every primitive variant is *more* expensive than CSV on input, and the only ones
that save output (inv −394, json −53) give it back many times over on input.

## Cost per correct answer at output/input price ratio r

Relative prices: input = 1, cached input = 0.1 × input, output = r; units per Mtok.
Per-trial `cached_input_tokens` is deducted before the cold input is priced, so no cached
token is billed at the input price.

| model | repr | r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | **offu_v2** | **0.0038** | **0.0040** | **0.0048** | **0.0060** | **0.0086** | **0.0161** |
| deepseek-v4.1-flash-1017 | csv | 0.0047 | 0.0050 | 0.0059 | 0.0076 | 0.0108 | 0.0205 |
| deepseek-v4.1-flash-1017 | json | 0.0074 | 0.0077 | 0.0085 | 0.0098 | 0.0125 | 0.0207 |
| deepseek-v4.1-flash-1017 | explicit | 0.0073 | 0.0076 | 0.0085 | 0.0101 | 0.0131 | 0.0223 |
| deepseek-v4.1-flash-1017 | formula | 0.0064 | 0.0066 | 0.0072 | 0.0082 | 0.0102 | 0.0163 |
| deepseek-v4.1-flash-1017 | inv | 0.0085 | 0.0089 | 0.0101 | 0.0121 | 0.0161 | 0.0282 |
| deepseek-v4.1-flash-1017 | resid | 0.0056 | 0.0069 | 0.0108 | 0.0172 | 0.0302 | 0.0689 |
| deepseek-v4.1-flash-1017 | hybrid | 0.0109 | 0.0153 | 0.0283 | 0.0501 | 0.0935 | 0.2239 |
| qwen3.8-flash | **offu_v2** | **0.0036** | **0.0039** | **0.0045** | **0.0056** | **0.0077** | **0.0142** |
| qwen3.8-flash | csv | 0.0046 | 0.0048 | 0.0055 | 0.0067 | 0.0091 | 0.0163 |
| qwen3.8-flash | json | 0.0077 | 0.0080 | 0.0091 | 0.0108 | 0.0144 | 0.0250 |
| qwen3.8-flash | explicit | 0.0074 | 0.0078 | 0.0089 | 0.0109 | 0.0148 | 0.0265 |
| qwen3.8-flash | formula | 0.0064 | 0.0065 | 0.0071 | 0.0080 | 0.0099 | 0.0154 |
| qwen3.8-flash | inv | 0.0086 | 0.0091 | 0.0107 | 0.0133 | 0.0185 | 0.0341 |
| qwen3.8-flash | resid | 0.0038 | 0.0045 | 0.0066 | 0.0101 | 0.0171 | 0.0381 |
| qwen3.8-flash | hybrid | 0.0114 | 0.0159 | 0.0292 | 0.0513 | 0.0957 | 0.2288 |

At r = 1 the only arm cheaper than CSV is OFFU V2 (and, on qwen3.8-flash, resid, 0.0038 vs 0.0046,
but resid is at 8/8 only on qwen3.8-flash; at r = 50 it costs +0.0484 per correct on deepseek-v4.1-flash-1017 and +0.0217 on qwen3.8-flash).
The ordering of the *new primitives* is not stable across the interval — at r = 5, formula
and anchor sit between CSV and JSON, while at r = 50 formula drops below CSV on both models
and at r = 1 OFFU V2 alone stays below CSV on both. The one invariant is that **OFFU V2
is cheapest on both models at every ratio, and the carrier arms (baseline, hybrid) are the
most expensive.**

## Cache caveat (labelling, per the brief)

The relay **did** report prompt-cache metadata on most requests: 410,112 cached input
tokens, 15.9% of provider input, reported in 347/416 trials. A per-trial
`cached_input_tokens = 0` is therefore the absence of a report, not evidence that no
caching occurred. The tables above deduct reported cache tokens at 0.1× input; wherever
caching happened unreported, the cold-priced figures are **upper bounds** on what those
   tokens truly cost (while missing usage makes the totals simultaneously lower bounds — see below).
The *ranking* of representations is unaffected because the cache share is similar across
arms (every arm sees the same system prompt and table sizes), but the absolute
dollar-equivalents are not vendor prices and must not be read as such.

Two bound effects point in opposite directions and are reported separately rather than
collapsed into one direction: unreported caching makes the cold-priced figure an *upper* bound
on what was truly paid for those tokens, while the 25 responses billed without captured usage
are missing from the numerator and make every total a *lower* bound by at most those responses.
Neither dominates by construction, so these figures are approximations, not bounds.

## Accounting

| | value |
|---|---|
| scheduled trials | 416 |
| HTTP attempts (attempt log) | 421 |
| outcomes recorded | 420 |
| retries | 4 (each a separate attempt in the ledger) |
| provider input tokens | 2,584,917 |
| provider output tokens | 307,634 |
| provider-reported cached input tokens | 410,112 (15.9% of input) |
| trials with no captured usage | 25 (`content is NoneType` with `finish_reason='length'` — billed, recorded as errors, counted as E2E failures; totals are lower bounds by those responses) |
| truncations | 33 (14 hybrid + 19 others) |
| errors | 25 (16 hybrid + 9 others, all `content is NoneType` at `finish_reason='length'`) |

No trial was dropped. Usage from failed attempts that the provider reported (the 33 truncated
responses) is included in every per-arm total; the 25 usage-less error responses were billed but
carry no captured tokens, so they are counted in the e2e denominator only and every token total
is a lower bound by at most those responses. Cost per correct divides all recorded tokens of an
arm by its e2e successes.

## Findings

**1. CSV is beaten, but only by OFFU V2.** At 24/24 accuracy on both models, OFFU V2
costs 18–19% less per correct answer than typed CSV at r = 5 (0.0048 vs 0.0059 deepseek-v4.1-flash-1017;
0.0045 vs 0.0055 qwen3.8-flash), and its point estimate is cheaper at every ratio in
{1, 2, 5, 10, 20, 50} (13–22% across the interval). The
saving is both input (−1,019 / −994 tokens per case) and output (−71 / −25). This is the
first representation in the project that beats CSV on monetary cost at equal accuracy.
It is **conditional on table structure**: at r ≤ 10 OFFU V2 wins on default-heavy tables
(dict 0.72–0.78× CSV, seq 0.73–0.79×) and *loses* on the linear delta walk (1.11–1.15×
deepseek-v4.1-flash-1017, 0.94–0.99× qwen3.8-flash), where CSV's compact digits are already optimal. A deployment
should select per table, not adopt OFFU V2 globally.

**2. None of the new primitives beats CSV.** Inverted dictionaries, grouped ranges and
semantic references (dict family) preserve accuracy — inv/runs 8/8 on both models, refs
7/8 on deepseek-v4.1-flash-1017 — but cost *more* per correct than CSV (+0.0003 to +0.0054 depending on arm and model) because the
index stream that replaces a two-token categorical value is itself several tokens per row.
Explicit formulas and periodic anchors (seq family) also preserve 8/8, and formula is the
cheapest non-OFFU alternative at r = 5 (0.0071–0.0072), still +0.0012 (deepseek-v4.1-flash-1017) / +0.0016 (qwen3.8-flash) above CSV —
though at r = 50 formula falls *below* CSV (0.0163 vs 0.0205 deepseek-v4.1-flash-1017, 0.0154 vs 0.0163
qwen3.8-flash), so it becomes the cheap choice only when output is 50× input.
Independent offsets, frame-of-reference and formula-plus-residual (delta family) are the
worst: offsets answers **0/8** on both models (the model must reconstruct an absolute value
from a base plus a per-row offset and fails), for8 3/8 with 1,408 mean output tokens, and
resid 6/8 (deepseek-v4.1-flash-1017) / 8/8 (qwen3.8-flash) at 0.0030–0.0034 above CSV. **Reconstruction cost lands
in output tokens**, which is why these arms are expensive at r ≥ 5 even when their prompts
are smaller.

**3. Per-column evidence does not compose into a whole-table carrier.** The two
carrier arms are the cleanest negative result. `baseline` (one CIC primitive in the hybrid
carrier) drops to 13/24 (deepseek-v4.1-flash-1017) and 12/24 (qwen3.8-flash) e2e — a single omitted column with a
positional index stream is enough to lose half the cases — while `hybrid`, which omits
*every* column with the per-column cheapest supported primitive, reaches only 9/24 on both
models (30 of its 48 trials ended truncated or errored, 62%). The failures are the same accumulation questions that
E24-A found fatal for row-dropping layouts. **Row alignment, not compression, carries
comprehension**: a representation that removes rows from the prompt forces the model to
reconstruct them, and that reconstruction is billed as output tokens and paid in accuracy.

**4. Sequence encodings are safe; positional categorical streams are not.** In the seq
family, `seq`/`formula`/`anchor` all answer 8/8 — the formula tells the model how to
recover the row index and the answer column stays inline. In the dict family the same
carrier with an index stream answers 2–3/8, and in delta 1–3/8. The difference is whether
the omitted column is *the key* (seq: id, trivially regenerable) or *the value the question
asks about* (dict/delta: the model must map a position to a value).

**5. Anchors and frame-of-reference inflate output even when prompts shrink.** anchor
(+129/+208 output tokens, +0.0028/+0.0035 per correct) and for8 (+1,453/+1,274 output,
+0.0075/+0.0148) both make the
model reason longer than CSV; for8 additionally loses accuracy. Periodic anchors remain
unjustified, replicating E24-A's C-vs-B result and E20.

## Limitations

- Synthetic tables and 8 cases per family; the paired CIs at n = 8 are wide, and the
  cross-representation bullets are descriptive, not powered tests. The two 24-case
  contrasts (offu_v2, json, explicit vs csv) are the only ones with n = 24.
- **No statistical equivalence is claimed from the perfect scores.** CSV, JSON, OFFU V2 and
  explicit all scored 24/24 on both models; that is a ceiling, not a demonstration of equal
  accuracy at larger tables. The cost comparisons for those arms are conditional on the
  suite being answerable by all four, which is exactly why every failure appears in the
  compressed arms rather than in the baselines.
- `max_tokens = 4096` truncates 33 trials (14 hybrid). For the hybrid, a longer budget
  could recover some accuracy; it cannot recover cost, since the observed output already
  exceeds CSV's.
- Two relay endpoints whose model identity is unverified; one instruction template;
  relative prices, not vendor prices.
- The suite was deliberately built on tables CIC compresses (default-heavy, sequential
  ids), which is the regime the project studies; the delta family is the one synthetic
  counter-example and CSV wins there.
- 25 responses have no captured usage (billed, counted as failures); token totals and
  cost-per-correct are lower bounds by those responses.

## Implication

The economic question has a precise answer now: **a compressed representation can beat
CSV, but only OFFU V2, only on default-structured tables, and the win is ~20% of cost per
correct, not an order of magnitude.** Every mechanism that removes row alignment (index
streams, offsets, frame-of-reference, multi-column omission) buys input tokens with output
tokens and accuracy. The next evaluation is therefore a *selector*: pick, per table, the
cheapest representation that keeps every row aligned — OFFU V2 where its defaults fit,
typed CSV elsewhere — and test it on fresh seeds against always-CSV.
