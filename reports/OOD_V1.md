# OOD-V1 — frozen codecs on independent out-of-distribution schemas

**Status: complete.** 1,356/1,356 scheduled trials = 120 cases x (up to 6 representations)
x 1 policy x 2 models. This is the pre-registered independent evaluation
(`datasets/ood/GENERATING.md`); it modifies no historical experiment and no codec.

- Artifact: `results/live/ood-v1.trials.jsonl` (1,356 trials, 0 duplicates),
  attempt log `results/live/attempts/ood-v1.attempts.jsonl` (the billing record),
  sanitized copy under `results/public/`.
- Case set: `datasets/ood_cases.json`, protocol hash `datasets/ood_protocol_hash.txt`
  = `be29856f871a` (matches the run manifest `case_hash`).
- Representations: minified JSON, typed CSV (grammar v2), OFFU V2 (grammar v2), TOON
  (`toon-format` 1.2.0), and the development arms `row_template` / `group_defaults` from
  `entropy42.codecs.candidates`. Every stored payload was strict-round-trip verified by the
  builder before any call.
- Models: `deepseek-v4.1-flash-1017`, `qwen3.8-flash` (relay ids; served identity unverified).
- Policy: `p1-answer-only`. `max_tokens = 8192`, temperature 0, shuffle seed 3151.
- Analyser: `scripts/analyse_ood.py results/live/ood-v1.trials.jsonl`. End-to-end success is
  `correct and not error and not truncated`; paired differences are versus **typed CSV**,
  clustered by case, 2,000-resample bootstrap (seed 3142).

## Sample and statistical power (read this first)

The suite targets non-inferiority of each representation against typed CSV at a **2-point
margin, 80% power** (paired McNemar). The pre-registration estimates the required paired case
count at **n >= 1,546** (the conservative formula) — the run has **120 cases** (78 for TOON,
which cannot encode 42 of them). Every representation is therefore reported **under-powered**:
the confidence interval is shown, but **no non-inferiority claim is certified**. At this size
the suite can detect only a large accuracy deficit; a 2-point difference is inside its noise.

## Supported-input coverage

A codec that refuses a table is absent for that case (the case is kept). Coverage is the share
of the 120 cases where the representation exists:

| representation | supported / 120 | note |
|---|---|---|
| json | 120/120 | always encodable |
| csv | 120/120 | always encodable |
| offu_v2 | 120/120 | always encodable |
| row_template | 120/120 | always encodable (falls back to plain rows) |
| group_defaults | 120/120 | always encodable |
| **toon** | **78/120** | refuses `numeric_vals` (19/19), `real_uci` (6/6), and 17/19 `nullable_mixed` |

**Consequence:** TOON's numbers are on a *different, easier subset* — every case it drops is a
mixed-type, signed-zero or real-bank schema. Its 100% accuracy is not comparable to the others
on all 120 cases; on the shared 78-case subset (below) it is no better than typed CSV.

## Results

Cost per correct uses the three-term model (`((in - cached) * 1 + cached * 0.1 + out * r) /
correct`) at output/input ratio r. Billed tokens are a **lower bound** on the true bill: a
trial that errored is counted as a failure with zero recorded tokens.

### deepseek-v4.1-flash-1017

| repr | dev | n | e2e | cond. acc | mean in | mean out | mean lat (ms) | trunc | err | $/corr r=1 | r=5 | r=10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| csv | | 120 | 0.967 | 0.967 | 4,450 | 392 | 7,311 | 0 | 0 | 0.0040 | 0.0056 | 0.0076 |
| json | | 120 | 0.967 | 0.967 | 6,613 | 381 | 10,726 | 0 | 0 | 0.0063 | 0.0078 | 0.0098 |
| offu_v2 | | 120 | 0.925 | 0.957 | 4,708 | 512 | 13,531 | 1 | 3 | 0.0044 | 0.0066 | 0.0093 |
| toon | | 78 | 1.000 | 1.000 | 4,135 | 380 | 10,163 | 0 | 0 | 0.0038 | 0.0053 | 0.0072 |
| row_template | yes | 120 | 0.958 | 0.966 | 3,866 | 589 | 9,035 | 0 | 1 | 0.0038 | 0.0062 | 0.0093 |
| group_defaults | yes | 120 | 0.917 | 0.932 | 4,319 | 631 | 11,493 | 1 | 1 | 0.0042 | 0.0070 | 0.0104 |

### qwen3.8-flash

| repr | dev | n | e2e | cond. acc | mean in | mean out | mean lat (ms) | trunc | err | $/corr r=1 | r=5 | r=10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| csv | | 120 | 0.942 | 0.958 | 4,802 | 348 | 7,984 | 0 | 2 | 0.0041 | 0.0055 | 0.0073 |
| json | | 120 | 0.958 | 0.958 | 7,094 | 343 | 7,945 | 0 | 0 | 0.0059 | 0.0073 | 0.0091 |
| offu_v2 | | 120 | 0.933 | 0.949 | 5,046 | 451 | 10,960 | 0 | 2 | 0.0045 | 0.0064 | 0.0088 |
| toon | | 78 | 1.000 | 1.000 | 4,608 | 340 | 8,160 | 0 | 0 | 0.0037 | 0.0051 | 0.0068 |
| row_template | yes | 120 | 0.950 | 0.950 | 4,255 | 630 | 11,649 | 0 | 0 | 0.0040 | 0.0067 | 0.0100 |
| group_defaults | yes | 120 | 0.892 | 0.915 | 4,572 | 609 | 10,205 | 1 | 2 | 0.0044 | 0.0071 | 0.0104 |

`cond. acc` is accuracy on answered, untruncated trials (errors and truncations removed from
the denominator); `e2e` counts them as failures. Cost per correct at r=2, r=20, r=50 is in the
analyser output; r=5 is the headline.

### Common 78-case subset (all six representations, TOON-supported cases only)

To compare TOON fairly, restrict every arm to the 78 cases TOON can encode:

| repr | deepseek e2e | qwen e2e |
|---|---|---|
| csv | 1.000 | 0.974 |
| json | 1.000 | 1.000 |
| offu_v2 | 0.962 | 0.962 |
| toon | 1.000 | 1.000 |
| row_template | 1.000 | 1.000 |
| group_defaults | 0.974 | 0.974 |

On the cases TOON can carry, it ties CSV/JSON/row_template; its apparent perfect score at 120
cases comes from the cases it declines.

## Paired accuracy vs typed CSV (case-clustered 95% CI)

| model | repr | n pairs | Δ e2e | 95% CI | verdict |
|---|---|---|---|---|---|
| deepseek | json | 120 | +0.000 | [+0.000, +0.000] | under-powered |
| deepseek | offu_v2 | 120 | −0.042 | [−0.083, −0.008] | under-powered |
| deepseek | toon | 78 | +0.000 | [+0.000, +0.000] | under-powered |
| deepseek | row_template | 120 | −0.008 | [−0.025, +0.000] | under-powered |
| deepseek | group_defaults | 120 | −0.050 | [−0.092, −0.017] | under-powered |
| qwen | json | 120 | +0.017 | [+0.000, +0.042] | under-powered |
| qwen | offu_v2 | 120 | −0.008 | [−0.050, +0.033] | under-powered |
| qwen | toon | 78 | +0.026 | [+0.000, +0.064] | under-powered |
| qwen | row_template | 120 | +0.008 | [−0.025, +0.042] | under-powered |
| qwen | group_defaults | 120 | −0.050 | [−0.108, +0.000] | under-powered |

JSON vs CSV is exactly zero on deepseek (identical case-level outcome set) and +2/120 on qwen;
that is a small, sample-limited difference.

## Cost per correct at r=5, and against TOON

| model | repr | $/corr r=5 | ratio vs TOON |
|---|---|---|---|
| deepseek | toon | 0.0053 | 1.00x |
| deepseek | csv | 0.0056 | 1.06x |
| deepseek | row_template (dev) | 0.0062 | 1.18x |
| deepseek | offu_v2 | 0.0066 | 1.25x |
| deepseek | group_defaults (dev) | 0.0070 | 1.32x |
| deepseek | json | 0.0078 | 1.49x |
| qwen | toon | 0.0051 | 1.00x |
| qwen | csv | 0.0055 | 1.08x |
| qwen | offu_v2 | 0.0064 | 1.25x |
| qwen | row_template (dev) | 0.0067 | 1.31x |
| qwen | group_defaults (dev) | 0.0071 | 1.39x |
| qwen | json | 0.0073 | 1.44x |

TOON's cost advantage is partly a coverage artefact: it is priced only on the 78 cases it can
encode. On the shared subset CSV is within ~7% of it.

## Error and truncation audit

11 trials recorded a provider error and 3 hit the 8,192-token cap (all counted as failures):

- **8 of 11 errors** are `content is NoneType (finish_reason='length')` — the model spent the
  whole budget on reasoning and emitted no answer; the same class as truncation.
- **2 errors** are HTTP 429 (rate/daily-limit) and **1** is HTTP 503, surfaced after the
  client's 3 retries. These are provider-side, not representation effects; they are spread
  across arms (csv, offu_v2, group_defaults) and are the reason for 3 of the missing-usage
  cells above.
- **3 truncations** at 8,192 output tokens: `group_defaults` on `bank-02` and
  `nullable_mixed-150052`, `offu_v2` on `sparse_exc-150062`.
- Every failure, errored or truncated, is on a **`numeric` question** (aggregation/filtering/
  counting); no retrieval or exact-answer case fails for any arm. The losses concentrate on the
  harder-arithmetic cases, which is where the 5-point gap of the development arms shows up.

## What this says (honestly)

1. **Typed CSV is not beaten on accuracy here.** JSON ties CSV on deepseek and is +2/120 on
   qwen; OFFU V2, row_template and group_defaults are at or below CSV, with OFFU V2 and
   group_defaults' point estimates clearly negative on deepseek. None of this is certified —
   the sample is under-powered for the 2-point margin.
2. **TOON's perfect accuracy is a coverage result.** It refuses the mixed-type, signed-zero and
   real-bank cases and is only measured on the 78 easy-support cases, where CSV/JSON also reach
   ~100%.
3. **Cost ordering is stable across both models:** TOON <= CSV < row_template ~ OFFU V2 <
   group_defaults <= JSON at r=5. JSON's larger input payload (≈+50% over CSV) is what makes it
   the most expensive carrier per correct answer.
4. **The development arms do not win.** `row_template` keeps accuracy close to CSV with lower
   input tokens but pays ~65% more output tokens (indirection), leaving it within ~20% of
   TOON on cost; `group_defaults` loses the most accuracy (−5 points, both models).

## Limitations

- **Power.** 120 cases (78 for TOON) vs the pre-registered 1,546; the suite cannot certify
  non-inferiority at a 2-point margin at 80% power. Treat every difference as descriptive.
- **TOON coverage.** TOON is absent on 42/120 cases, so arm comparisons that include it are on
  a subset; the common-subset table is the fair comparison.
- **Relay identity unverified.** Models are labelled by configured id; the served model is not
  independently confirmed.
- **Cost is a lower bound.** Provider-billed tokens for the 11 errored trials were not captured
  and are priced as zero. Absolute units are relative (input = 1), not vendor dollars.
- **Development arms.** `row_template` and `group_defaults` are candidate codecs, not in the
  public registry; they are marked `dev` wherever they appear.
- **One policy.** Only `p1-answer-only` was run on this suite.

## Reproduce

```
.venv/bin/python scripts/build_ood_suite.py        # regenerate cases (hash must stay be29856f871a)
.venv/bin/python scripts/run_response_policy.py --mode live --exp-id ood-v1 --resume \
    --cases datasets/ood_cases.json --policies p1-answer-only \
    --reps json,csv,offu_v2,toon,row_template,group_defaults \
    --models deepseek-v4.1-flash-1017,qwen3.8-flash --seed 3151
.venv/bin/python scripts/analyse_ood.py results/live/ood-v1.trials.jsonl
```
