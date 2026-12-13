# E24 — Frozen selector evaluation

**Status: complete.** 128/128 trials = 16 fresh-schema cases × 4 representations × 2 models,
zero errors, zero truncations.

- Artifact: `results/live/e24sel-v1.trials.jsonl` (128 trials, no duplicates)
- Attempt log: `results/live/attempts/e24sel-v1.attempts.jsonl` (96 HTTP attempts, 96
  outcomes); full analysis `results/e24sel-analysis.txt`
- Case set: `datasets/e24_selector_cases.json`, hash `datasets/e24_selector_protocol_hash.txt`
  = `ca8ad1dfad78`
- Frozen rule: `scripts/select_rep.py`; builder `scripts/build_e24_selector_suite.py`;
  runner `scripts/run_e24_selector.py`; analysis `scripts/analyse_e24_selector.py`
- Fresh seeds (≥ 99 000); answers `max_tokens = 4096`, temperature 0, order shuffled
  (seed 2414).

## Design

The selector was **fixed from E24-A/E24-B before this suite existed**. Its candidates are
exactly the row-aligned, round-trip-verified representations, and it chooses the one with the
fewest prompt tokens (payload + legend, the text `run_single` sends):

    typed CSV   |   OFFU V2   |   minified JSON

It does not consult the question, the answer, or any outcome from this suite. Sixteen new
cases span the three regimes E24-B separated — 6 default-heavy (users_defaults, event_log,
agent_state), 4 sequential (event_log id), 6 synthetic linear walk — with mixed counting,
retrieval and difference questions. Every arm answers the same question on the same table;
every representation round-trips exactly (asserted in the builder before any API call).

Models are `deepseek-v4.1-flash-1017` (`deepseek-v4.1-flash-1017`) and `qwen3.8-flash` (`qwen3.8-flash`), the configured ids of
the two relay endpoints; their served identity is unverified (`reports/RELAY_METADATA.md`).

## Results — end-to-end success (16 cases per cell)

| model | representation | e2e | mean input tok | mean output tok | $/correct r=5 |
|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | **selector** | 16/16 | 2,908 | 148 | **0.0032** |
| deepseek-v4.1-flash-1017 | csv | 16/16 | 4,033 | 121 | 0.0039 |
| deepseek-v4.1-flash-1017 | offu_v2 | 16/16 | 3,022 | 147 | 0.0034 |
| deepseek-v4.1-flash-1017 | json | 16/16 | 6,580 | 140 | 0.0064 |
| qwen3.8-flash | **selector** | 16/16 | 3,065 | 160 | **0.0034** |
| qwen3.8-flash | csv | 16/16 | 4,082 | 122 | 0.0040 |
| qwen3.8-flash | offu_v2 | 16/16 | 3,125 | 165 | 0.0034 |
| qwen3.8-flash | json | 16/16 | 6,411 | 142 | 0.0064 |

Paired vs typed CSV (case-clustered bootstrap, 2,000 resamples, seed 2415; cost matched on
the 16 cases where both are e2e):

| contrast | Δ e2e | 95% CI | Δ$/correct r=5 | 95% CI | cheaper on |
|---|---|---|---|---|---|
| selector − csv (deepseek-v4.1-flash-1017) | +0.000 | [0.000, 0.000] | **−0.0007** | [−0.0013, −0.0001] | 7/16 |
| offu_v2 − csv (deepseek-v4.1-flash-1017) | +0.000 | [0.000, 0.000] | −0.0005 | [−0.0012, +0.0001] | 7/16 |
| json − csv (deepseek-v4.1-flash-1017) | +0.000 | [0.000, 0.000] | +0.0025 | [+0.0019, +0.0032] | 0/16 |
| selector − csv (qwen3.8-flash) | +0.000 | [0.000, 0.000] | **−0.0006** | [−0.0011, −0.0001] | 6/16 |
| offu_v2 − csv (qwen3.8-flash) | +0.000 | [0.000, 0.000] | −0.0006 | [−0.0012, −0.0001] | 10/16 |
| json − csv (qwen3.8-flash) | +0.000 | [0.000, 0.000] | +0.0024 | [+0.0016, +0.0032] | 0/16 |

## Cost per correct at output/input price ratio r (units per Mtok, input = 1)

| model | repr | r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | **selector** | **0.0027** | **0.0028** | **0.0032** | **0.0040** | **0.0055** | 0.0099 |
| deepseek-v4.1-flash-1017 | csv | 0.0034 | 0.0035 | 0.0039 | 0.0045 | 0.0057 | **0.0094** |
| deepseek-v4.1-flash-1017 | offu_v2 | 0.0028 | 0.0029 | 0.0034 | 0.0041 | 0.0056 | 0.0100 |
| deepseek-v4.1-flash-1017 | json | 0.0058 | 0.0060 | 0.0064 | 0.0071 | 0.0085 | 0.0127 |
| qwen3.8-flash | **selector** | **0.0028** | **0.0030** | **0.0034** | **0.0042** | 0.0058 | 0.0107 |
| qwen3.8-flash | csv | 0.0035 | 0.0036 | 0.0040 | 0.0046 | **0.0058** | **0.0095** |
| qwen3.8-flash | offu_v2 | 0.0027 | 0.0029 | 0.0034 | 0.0042 | 0.0059 | 0.0108 |
| qwen3.8-flash | json | 0.0058 | 0.0060 | 0.0064 | 0.0071 | 0.0085 | 0.0128 |

The selector is cheapest up to r = 20 on deepseek-v4.1-flash-1017 and r = 10 on qwen3.8-flash; at r = 50 typed CSV
overtakes it slightly (0.0094 vs 0.0099 deepseek-v4.1-flash-1017; 0.0095 vs 0.0107 qwen3.8-flash), because the
selector's OFFU V2 choices trade a little input for a little output.

## Separate input and output consumption vs JSON and typed CSV

Mean per case, matched on cases where both are e2e (negative = uses fewer):

| model | contrast | Δ input | Δ output |
|---|---|---|---|
| deepseek-v4.1-flash-1017 | selector vs json | **−3,672** | +9 |
| deepseek-v4.1-flash-1017 | selector vs csv | **−1,125** | +27 |
| deepseek-v4.1-flash-1017 | offu_v2 vs json | −3,558 | +7 |
| deepseek-v4.1-flash-1017 | offu_v2 vs csv | −1,011 | +26 |
| qwen3.8-flash | selector vs json | **−3,347** | +19 |
| qwen3.8-flash | selector vs csv | **−1,017** | +38 |
| qwen3.8-flash | offu_v2 vs json | −3,287 | +24 |
| qwen3.8-flash | offu_v2 vs csv | −957 | +43 |

The saving is **input-side only**: the selector's prompts are 1,017–1,125 tokens smaller
than typed CSV and 3,347–3,672 smaller than minified JSON, while its output is 26–38 tokens
*larger* than CSV's (the default-plus-exception carrier asks the model to reconstruct one
inline value). At output/input ratios above ~30 the output premium overtakes the input saving.

## Which representation the selector chose

All 6 default-heavy and all 4 sequential cases → OFFU V2; all 6 linear-walk cases → typed
CSV. That is the E24-B structure reproduced on fresh cases: OFFU V2 where defaults compress,
CSV where digits are already optimal. The selector is cheaper-or-equal than CSV on 7/16
cases (deepseek-v4.1-flash-1017) and 6/16 (qwen3.8-flash) — the wins are large on the 10 OFFU V2 cases, and the losses
are small on the 6 CSV cases, which is why the mean is negative.

## Experimental expenditure vs nominal deployment cost

Two different quantities, kept separate:

**What this run actually billed** (attempt log, 96 HTTP attempts — every trial with a
unique prompt; the other 32 trials were served from byte-identical responses in the
persistent response cache, so they made no request):

| | r=1 | r=5 | r=50 |
|---|---|---|---|
| all 96 billed attempts | 0.3864 | 0.4400 | 1.0425 |
| deepseek-v4.1-flash-1017 (48 attempts) | 0.1930 | 0.2191 | 0.5124 |
| qwen3.8-flash (48 attempts) | 0.1934 | 0.2209 | 0.5301 |

**Nominal deployment cost** — one request per table at the selected representation, with
byte-identical cache hits priced at their nominal inference cost (a standalone deployment
would pay for them), summed over the 16 fresh tables:

| model | r | selector (nominal) | always-CSV | selector vs CSV |
|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | 1 | 42,451 | 54,832 | **−22.6%** |
| deepseek-v4.1-flash-1017 | 5 | 51,955 | 62,588 | **−17.0%** |
| deepseek-v4.1-flash-1017 | 50 | 158,875 | 149,843 | +6.0% |
| qwen3.8-flash | 1 | 44,693 | 56,212 | **−20.5%** |
| qwen3.8-flash | 5 | 54,965 | 64,032 | **−14.2%** |
| qwen3.8-flash | 50 | 170,525 | 152,007 | +12.2% |

The experiment billed 96 HTTP attempts for 128 trials: the four arms share one prompt, so
whichever arm ran first paid and the other three were byte-identical cache hits within the run.
The billed attempt total is **4.12×** the nominal per-table cost at r = 5 (4.43× at r = 1,
3.16× at r = 50) because the experiment still issued three distinct prompts for most tables
(csv, offu_v2 and json) where a deployment issues one. The comparison between algorithms uses
the nominal column; the expenditure column is what the study cost, not what a user would pay.

## Accounting

| | value |
|---|---|
| scheduled trials | 128 |
| HTTP attempts (billed) | 96 (32 byte-identical cache hits, no request) |
| outcomes recorded | 96 |
| retries | 0 |
| errors / truncations | 0 / 0 |
| **billed** input tokens | 436,056 |
| **billed** output tokens | 13,390 |
| **billed** provider-reported cached input | 70,016 (16.1% of billed input) |
| trial-embedded usage (128 records, incl. 32 cached copies) | input 531,619 / output 18,334 / cached 84,864 |

The two token rows are different quantities. The experiment billed 96 responses; the 128 trial
records carry usage for all 128, because 32 of them copy the byte-identical cached response of
their twin arm. Algorithm comparisons use the 128-trial records (a cached hit would have cost
the same nominal tokens); expenditure and billing statements use the 96 attempts.

## Findings

1. **The frozen selector matches CSV on accuracy and beats it on cost per correct answer.**
   On fresh cases it is 14–17% cheaper per correct answer at r = 5 (deepseek-v4.1-flash-1017 −0.0007
   [−0.0013,−0.0001]; qwen3.8-flash −0.0006 [−0.0011,−0.0001]) with 16/16 on both models, and it is
   cheaper at every ratio up to r = 20. It is cheaper-or-equal than CSV on only 7/16 and
   6/16 cases; the mean win comes from large savings on the 10 default-structured tables.
2. **The saving is input-only.** The selector's prompts are 1,017–1,125 tokens smaller than
   CSV's and 3,347–3,672 smaller than JSON's, but it emits 26–38 more output tokens. At
   r = 50 CSV retakes the lead. Any claim of "reduces tokens" must name the side.
3. **OFFU V2 alone is nearly as good as the selector** (Δ$/correct −0.0005 deepseek-v4.1-flash-1017 / −0.0006 qwen3.8-flash
   vs CSV, 16/16), so the selector's value over always-OFFU V2 is small on this suite; the
   selector's advantage is that it avoids the linear-walk tables where OFFU V2 loses to CSV.
4. **No statistical equivalence is claimed.** All four arms are 16/16; a perfect tie on 16
   cases is a ceiling, not non-inferiority. The paired accuracy interval is exactly zero
   because every case succeeds in both arms — that is not evidence of equal accuracy at
   larger tables.

## Limitations

- 16 cases, synthetic tables, one instruction template, two relay models with unverified
  identities; the paired CIs are wide in absolute dollar terms.
- The selector was fixed on E24-B, which was itself run on default-heavy and linear-walk
  tables; a production selector must be re-validated on real schemas.
- 32/128 trials were byte-identical cache hits (the selector chose the same representation as
  `csv` or `offu_v2`); their usage is nominal, and the expenditure table shows only the 96
  billed attempts.
- Relative prices, not vendor prices; cache metadata covers 16% of input (upper-bound effect
  where caching was unreported) and no trial lacks usage (selector run: 0 missing), so the only
  bound that applies here is the caching one.
