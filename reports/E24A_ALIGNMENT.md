# E24-A — Row-alignment layout experiment

**Status: complete.** 192/192 scheduled trials = 16 independent cases × 6 alignment arms ×
2 models.

- Artifact: `results/live/e24a-v1.trials.jsonl` (192 trials, no duplicates)
- Immutable attempt log: `results/live/attempts/e24a-v1.attempts.jsonl` (192 attempt +
  192 outcome records; exactly one billed attempt per trial, zero retries)
- Case set: `datasets/e24a_cases.json`, hash `datasets/e24a_protocol_hash.txt` = `f1cf363e8bf1`
- Builder `scripts/build_e24a_suite.py`, runner `scripts/run_e24a.py`, analysis
  `scripts/analyse_e24a.py`
- New seeds (≥ 96 000), never used in E20–E23.

## Design

Six layouts of the **same table** (identical values, identical question, identical legend
template), so any difference is attributable to spatial arrangement:

| arm | layout | mean payload tokens |
|---|---|---|
| A row_explicit | one full row per line, `[i] v1 \| v2 …` | 1,993 |
| B col_lists | one bare value list per column | 1,336 |
| C col_anchor8 | column lists, every 8th value tagged `#row:` | 1,448 |
| D row_blocks4 | 4-row blocks, `r: v1 \| v2 …` | 2,047 |
| E defaults_rows | per-column default + exception rows, then explicit rows | 1,690 |
| F structural | grouped defaults (columns sharing exceptions) + 4-row blocks | 1,741 |

16 cases over five synthetic families (users_defaults, event_log, cat_lookup, numeric_grid,
agent_state), mixed question kinds (10 numeric, 4 exact, 2 set). `max_tokens = 4096`,
temperature 0, order shuffled (seed 2411), trials interleaved across arms. Every arm
round-trips exactly (asserted in the builder before any API call). E2E = correct AND not
truncated AND not errored; paired comparisons are case-clustered bootstrap over the 16 cases
(2,000 resamples, seed 2028).

## Results — end-to-end success (16 trials per cell)

| arm | deepseek e2e [95% CI] | qwen e2e [95% CI] | deepseek cond | qwen cond | trunc (d/q) | err (d/q) |
|---|---|---|---|---|---|---|
| A row_explicit | **1.000** [1.000,1.000] | **1.000** [1.000,1.000] | 1.000 | 1.000 | 0/0 | 0/0 |
| B col_lists | 0.875 [0.688,1.000] | 0.875 [0.688,1.000] | 0.933 | 0.933 | 1/1 | 0/0 |
| C col_anchor8 | 0.812 [0.625,1.000] | 0.812 [0.625,1.000] | 1.000 | 0.867 | 2/1 | 1/0 |
| D row_blocks4 | **1.000** | **1.000** | 1.000 | 1.000 | 0/0 | 0/0 |
| E defaults_rows | **1.000** | **1.000** | 1.000 | 1.000 | 0/0 | 0/0 |
| F structural | **1.000** | **1.000** | 1.000 | 1.000 | 0/0 | 0/0 |

Paired e2e vs A (identical on both models — every case fails under B or C for both models):

| contrast | Δ e2e | 95% CI | cases |
|---|---|---|---|
| B − A | −0.125 | [−0.312, +0.000] | 16 |
| C − A | −0.188 | [−0.375, +0.000] | 16 |
| D − A | +0.000 | [0.000, 0.000] | 16 |
| E − A | +0.000 | [0.000, 0.000] | 16 |
| F − A | +0.000 | [0.000, 0.000] | 16 |

**Correction to the apparent tie:** D, E and F are *not* shown non-inferior in the usual
sense — they are **identically 16/16 on both models**, so the paired difference is exactly
zero with a zero-width interval. That is a ceiling effect (the suite is too easy at n ≤ 160
for these layouts), not evidence of parity at scale.

## Findings

**1. Row-preserving layouts answer every case; row-dropping layouts do not.** C fails three cases where B fails two (event_log run counting, users_defaults
premium-set listing), i.e. queries that require accumulating across many rows. Bare column lists (B) and sparse anchors (C) lose the row correspondence; every
layout that keeps one complete row per line (A, D) or reconstructs rows from a stated
default (E, F) answers 16/16. This is the first controlled confirmation of the mechanism
E23 inferred from `cic_explicit`'s collapse: **row boundaries, not token count, carry the
comprehension signal.** B's payload is 25–33% smaller than A's and still loses a case.

**2. Periodic anchoring (C) is worse than bare column lists (B), not better.**
C costs +112 payload tokens over B and adds one truncation and one error while B also
fails one case for each model. Anchoring buys row positions but introduces a second
scanning burden (`#8:val` markers inside a value stream); on tables this small the
markers are a net loss. That is consistent with E20's anchors-do-not-help result and
inconsistent with the assumption that cheap anchors are free.

**3. defaults_rows (E) and structural (F) are the only compressive layouts that keep 16/16.**
They state each column's modal value once and list exceptions; E is 15% smaller than A and
F 13% smaller in payload tokens at identical accuracy and zero truncations on 32 trials.
Unlike CIC's RLE/delta primitives in E20, the *default-plus-exception* primitive is
readable: the model does not have to reconstruct a cumulative chain, only look up the
listed exceptions. This is the E22 `deflt` result reproduced in a pure layout intervention.

## Tokens and cost per correct answer

Prices relative (input = 1, output = 5, cached input = 0.1 per Mtok); the relay reported no
prompt-cache tokens in this suite (`cached_input_tokens = 0` throughout), so the cold column
is the measured cost. Cost per correct = (all billed tokens for the arm) ÷ (e2e successes).

| model | arm | in tok | out tok | in/succ | out/succ | $/correct | Δ vs A (matched, n) | mean latency ms |
|---|---|---|---|---|---|---|---|---|
| deepseek | A | 3,496 | 250 | 3,496 | 250 | 0.0047 | — | 5,302 |
| deepseek | B | 2,787 | 911 | 3,186 | 1,041 | 0.0084 | in −692, out +437 (14) | 9,299 |
| deepseek | C | 2,840 | 1,263 | 3,495 | 1,554 | 0.0113 | in −470, out +721 (13) | 14,534 |
| deepseek | D | 3,617 | 290 | 3,617 | 290 | 0.0051 | in +120, out +40 (16) | 5,631 |
| deepseek | E | 3,397 | 242 | 3,397 | 242 | 0.0046 | in −100, out −8 (16) | 16,181 |
| deepseek | F | 3,452 | 276 | 3,452 | 276 | 0.0048 | in −44, out +26 (16) | 5,225 |
| qwen | A | 3,437 | 278 | 3,437 | 278 | 0.0048 | — | 5,279 |
| qwen | B | 2,891 | 961 | 3,304 | 1,098 | 0.0088 | in −506, out +467 (14) | 10,457 |
| qwen | C | 3,035 | 1,433 | 3,738 | 1,765 | 0.0126 | in −404, out +929 (13) | 15,779 |
| qwen | D | 3,666 | 298 | 3,666 | 298 | 0.0052 | in +229, out +20 (16) | 5,711 |
| qwen | E | 3,391 | 258 | 3,391 | 258 | 0.0047 | in −46, out −21 (16) | 4,976 |
| qwen | F | 3,501 | 301 | 3,501 | 301 | 0.0050 | in +64, out +22 (16) | 6,216 |

- **A, D, E, F are within 10% of each other on cost per correct answer.** No layout beats
  full rows by more than 0.0001 units; E is cheapest on deepseek (0.0046) and within 0.0002 of the cheapest on qwen (0.0047 vs A's 0.0048).
- **B and C cost 1.79×–2.63× A per correct answer** despite smaller prompts: the prompt saving
  is 32% (B) / 13% (C) of the output penalty at r = 5, and both lose a case.
- **Latency shows one clear cost of anchoring**: C takes 2.7–3.0× A's wall time
  (14.5 s vs 5.3 s on deepseek), consistent with a longer output stream. E's deepseek
  latency (16.2 s) is one case (e24a-00) and not reproduced on qwen (5.0 s); with n = 16
  it is not interpretable.

## Per family (e2e successes / cases, identical for both models)

| family | A | B | C | D | E | F |
|---|---|---|---|---|---|---|
| users_defaults | 4/4 | 3/4 | 3/4 | 4/4 | 4/4 | 4/4 |
| event_log | 4/4 | 3/4 | 2/4 | 4/4 | 4/4 | 4/4 |
| cat_lookup | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 |
| numeric_grid | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| agent_state | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |

Every failure is on a table large enough to require scanning (users_defaults n = 120,
event_log n = 160); the small families are a ceiling and carry no information.

## Resource accounting

| | value |
|---|---|
| scheduled trials | 192 |
| HTTP attempts (attempt log) | 192 |
| outcomes recorded | 192 (191 ok, 1 schema error) |
| weighted requests | 480 |
| provider input tokens | 632,181 |
| provider output tokens | 108,188 |
| provider-reported cached input tokens | 0 (relay exposes none; cost is fully cold) |

The single non-ok outcome is `e24a-00 col_anchor8 deepseek`: `content is NoneType
(finish_reason='length')`. It is billed (the attempt log holds its attempt and outcome) and
counted as an E2E failure, not excluded. No retries, no duplicates, no missing usage except
that response, whose billed tokens are reported by the provider but not captured on disk
(billed-token lower bound by at most one response).

## Limitations

- **Ceiling effect.** Four of six arms tie at 16/16; the study cannot separate them. It can
  only show that B and C are worse, and that all four row-preserving layouts clear the suite.
  It is not powered to detect a 1–3 pp difference (16 cases per arm).
- **Latency is confounded** by output length and, for E, by one outlier; do not read it as
  a format cost without more trials.
- Synthetic tables, one instruction template, two relay models whose identity is unverified.
- Cost prices are relative; no vendor price is claimed.

## Implication for the codec

CIC's implicit primitives should be replaced, where compression is wanted, by the
default-plus-exception layout (E), not by RLE/delta. E matches full-row accuracy here at
15% fewer payload tokens; E20 showed RLE/delta cost 13–17 pp. That is a layout change, not a
new codec, and it is the next thing to test at scale (E24-B, not run).
