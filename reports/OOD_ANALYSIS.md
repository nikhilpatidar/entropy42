# OOD analysis — what the codecs were tuned on, what they were evaluated on, and where they lose

**Offline analysis of the records already committed to this repository.**  Every number
below is read from `results/public/trial_stores/*.trials.jsonl`,
`results/public/attempt_logs/*.attempts.jsonl` and `datasets/*.json` by
`scripts/analysis/run_analysis.py`.  No new experiment was run, no model was called,
no case was selected after the fact.

```
.venv/bin/python scripts/analysis/run_analysis.py        # sections 6a to 6d below
.venv/bin/python -m pytest tests/test_analysis_ood.py -q
```

---

## 1. What is being compared

The out-of-distribution evidence in this repository is one run: **OOD-V1**, 120 cases,
six representations, two models, one policy (`p1-answer-only`), 1,356 trials.  Its
records are `results/public/trial_stores/ood-v1.trials.jsonl` and
`results/public/attempt_logs/ood-v1.attempts.jsonl`; the case file is
`datasets/ood_cases.json`.

End-to-end success (`e2e`) is the repository's definition: `correct and not error and
not truncated`.  Conditional accuracy (`cond`) is accuracy over answered, untruncated
trials.  Paired differences are against **typed CSV**, clustered by case, 2,000-resample
bootstrap, seed 20260815.

For the in-distribution side of the comparison, **E25 `rp-v1`** is used: the same
policy (`p1-answer-only`), the same two models, the same six representations, 24 cases.
`rp-v1` is the only published run that matches OOD-V1 on policy and model.

**Nothing here is ranked by size.**  Every table in this report is ordered by model and
representation name; no representation is ordered by a token count, and no cost figure
appears in it.  Cost per correct answer — with uncached input, cached input and output
priced separately — is in `reports/ECONOMICS_ANALYSIS.md`.

## 2. Two axes, not one

The records support two different questions about "distribution", and the answer to
each is different.  The provenance table below is built from the repository's own
record of what each family was used for.

* **Payload tuning** — the codec was developed against this family, or its size was
  measured on it (the E1/E7/E9/E17 token benchmarks).  A codec that has seen a
  family's shape has an easier time with it.
* **Live comprehension** — a model was asked to answer questions about this family
  before the OOD run (the E20/E21/E23/E24/E25 comprehension runs).  A family that has
  been live-evaluated has a measured baseline to be compared against.

A family that is neither was never seen by the codec at all.  That is what makes the
OOD suite an OOD suite.

### Family provenance

| family | kind | payload tuning | live comprehension before OOD | source in the repository's record |
|---|---|---|---|---|
| `users_defaults` | table | yes | yes | E1/E9/E17 token benchmarks; E20/E23/E24-A/E21 comprehension |
| `event_log` | table | yes | yes | E1/E9/E17 token benchmarks; E20/E23 comprehension |
| `cat_lookup` | table | yes | yes | E1/E17 token benchmarks; E20/E23/E24-A comprehension |
| `numeric_grid` | table | yes | yes | E1/E17 token benchmarks; E20/E23/E24-A comprehension |
| `agent_state` | table | yes | yes | E1/E17 token benchmarks; E20/E23/E24-A comprehension |
| `incompressible` | table | yes | yes | E1/E17 token benchmarks; E25 (`rp-v1`) comprehension |
| `users` | table | yes | yes | the `users_defaults` family under its E21 scaling label |
| `bank_marketing` | table | yes | no | E7/E9/E17 token benchmarks (UCI Bank Marketing); no live comprehension run |
| `uci_bank_marketing` | table | yes | no | UCI Bank Marketing under its OOD label: payload-tuning, never live-comprehension |
| `real_uci` | table | yes | no | UCI Bank Marketing under its OOD family label: payload-tuning, never live-comprehension |
| `synthetic_linear_walk` | table | no | yes | E24-B/E24-Selection/E25 comprehension; never a payload-tuning family |
| `corr_covary` | table | no | **no** | OOD suite, written in `scripts/build_ood_suite.py` |
| `irreg_shift` | table | no | **no** | OOD suite, written in `scripts/build_ood_suite.py` |
| `nullable_mixed` | table | no | **no** | OOD suite, written in `scripts/build_ood_suite.py` |
| `sparse_exc` | table | no | **no** | OOD suite, written in `scripts/build_ood_suite.py` |
| `numeric_vals` | table | no | **no** | OOD suite, written in `scripts/build_ood_suite.py` |
| `incompressible_neg` | table | no | **no** | OOD suite, written in `scripts/build_ood_suite.py` |
| `dict` | structural | no | yes | E24-B/E25: the table's structure, not its data |
| `seq` | structural | no | yes | E24-B/E25: the table's structure, not its data |
| `delta` | structural | no | yes | E24-B/E25: the table's structure, not its data |
| `default` | structural | no | yes | E24-Selection: the table's structure, not its data |
| `linear` | structural | no | yes | E24-Selection: the table's structure, not its data |
| `sequential` | structural | no | yes | E24-Selection: the table's structure, not its data |
| `synthetic_ood` | suite label | no | no | the six synthetic OOD families as one group |

So the OOD suite contains **two kinds of out-of-distribution**:

* the **six synthetic families** (`corr_covary`, `irreg_shift`, `nullable_mixed`,
  `sparse_exc`, `numeric_vals`, `incompressible_neg`) — unseen on both axes; the codec
  never saw the shape and no model was ever asked about it;
* **`real_uci`** — the UCI Bank Marketing table.  Out of distribution on the
  *live comprehension* axis (no model was ever asked a question about it before the OOD
  run), but **not** on the payload axis: its shape was measured in the E7/E9/E17 token
  benchmarks.  Its degradation therefore says something about live reading, not about
  an unseen shape.

**What was tuned on, and what was evaluated on.**  The codecs were developed and
size-measured on the five synthetic families (`users_defaults`, `event_log`,
`cat_lookup`, `numeric_grid`, `agent_state`), the `incompressible` family, and the UCI
Bank Marketing table.  Live comprehension was measured on those same five synthetic
families (E20, E23, E24-A), on `incompressible` (E25 `rp-v1`), on the structural
families of E24-B/E24-Selection/E25, and on `synthetic_linear_walk` — which was never a
payload-tuning family.  The six synthetic OOD families and `real_uci` are the only
families in the record set that were never live-evaluated, and the six synthetic ones
are the only ones the codec never saw at all.

**One caveat on what "payload tuning" can mean here.**  The four frozen arms — minified
JSON, typed CSV, OFFU V2 and TOON — are fixed deterministic encoders.  Measuring their
payload size on a family is a read-only measurement: it changes nothing about how they
encode.  The behavioural history that matters is therefore confined to the two
**development arms**, `row_template` and `group_defaults`, whose design used the
synthetic families and the E24-A/E24-B/E24-Selection suites.  Every degradation reported
in §5 on `row_template` or `group_defaults` is a statement about a development arm; the
degradations on the frozen arms are statements about their encodings, not about their
history.

## 3. Coverage: a missing arm is a refusal, not a failure

| representation | cases present / 120 | note |
|---|---|---|
| json, csv, offu_v2, row_template, group_defaults | 120/120 | always encodable |
| **toon** | **78/120** | refuses `numeric_vals` (19), `real_uci` (6) and 17 of 19 `nullable_mixed` |

Every case it drops is a mixed-type, signed-zero or real-bank schema.  Its 100%
accuracy is **not** comparable with the other arms on 120 cases: it is a perfect score
on the 78 easier cases it kept.  On the common 78-case subset it is no better than
typed CSV.  TOON is excluded from the "at parity" statements below wherever it is
compared across the full 120, and is reported on its own subset.

## 4. The cells, family by family

`e2e` correct out of trials.  A `-` is a refusal: the case is kept, the arm is absent.

### deepseek-v4.1-flash-1017

| representation | corr_covary | incompressible_neg | irreg_shift | nullable_mixed | numeric_vals | real_uci | sparse_exc |
|---|---|---|---|---|---|---|---|
| csv | 19/19 | 19/19 | 19/19 | 15/19 | 19/19 | 6/6 | 19/19 |
| group_defaults | 19/19 | 18/19 | 19/19 | 13/19 | 19/19 | 4/6 | 18/19 |
| json | 19/19 | 19/19 | 19/19 | 15/19 | 19/19 | 6/6 | 19/19 |
| offu_v2 | 18/19 | 19/19 | 19/19 | 13/19 | 19/19 | 6/6 | 17/19 |
| row_template | 19/19 | 19/19 | 19/19 | 14/19 | 19/19 | 6/6 | 19/19 |
| toon | 19/19 | 19/19 | 19/19 | 2/2 | - | - | 19/19 |

### qwen3.8-flash

| representation | corr_covary | incompressible_neg | irreg_shift | nullable_mixed | numeric_vals | real_uci | sparse_exc |
|---|---|---|---|---|---|---|---|
| csv | 19/19 | 19/19 | 18/19 | 15/19 | 18/19 | 6/6 | 18/19 |
| group_defaults | 19/19 | 19/19 | 18/19 | 9/19 | 19/19 | 5/6 | 18/19 |
| json | 19/19 | 19/19 | 19/19 | 15/19 | 18/19 | 6/6 | 19/19 |
| offu_v2 | 18/19 | 19/19 | 19/19 | 13/19 | 19/19 | 6/6 | 18/19 |
| row_template | 19/19 | 19/19 | 19/19 | 13/19 | 19/19 | 6/6 | 19/19 |
| toon | 19/19 | 19/19 | 19/19 | 2/2 | - | - | 19/19 |

## 5. Where performance degrades, and by how much

Paired end-to-end difference against typed CSV, inside each family, case-clustered
bootstrap (2,000 resamples, seed 20260815).  One case out of nineteen is 0.053; one out
of six is 0.167.  The full table is in the script output; the cells that are not zero
are reproduced here.

### deepseek-v4.1-flash-1017

| family | representation | n pairs | Δ e2e | 95% CI |
|---|---|---|---|---|
| corr_covary | offu_v2 | 19 | −0.053 | [−0.158, +0.000] |
| incompressible_neg | group_defaults | 19 | −0.053 | [−0.158, +0.000] |
| **nullable_mixed** | **offu_v2** | 19 | **−0.105** | [−0.263, +0.000] |
| **nullable_mixed** | **group_defaults** | 19 | **−0.105** | [−0.263, +0.000] |
| nullable_mixed | row_template | 19 | −0.053 | [−0.158, +0.000] |
| **real_uci** | **group_defaults** | 6 | **−0.333** | [−0.667, +0.000] |
| sparse_exc | group_defaults | 19 | −0.053 | [−0.158, +0.000] |
| **sparse_exc** | **offu_v2** | 19 | **−0.105** | [−0.263, +0.000] |

### qwen3.8-flash

| family | representation | n pairs | Δ e2e | 95% CI |
|---|---|---|---|---|
| corr_covary | offu_v2 | 19 | −0.053 | [−0.158, +0.000] |
| **nullable_mixed** | **group_defaults** | 19 | **−0.316** | [−0.526, −0.105] |
| **nullable_mixed** | **offu_v2** | 19 | **−0.105** | [−0.263, +0.000] |
| **nullable_mixed** | **row_template** | 19 | **−0.105** | [−0.263, +0.000] |
| **real_uci** | **group_defaults** | 6 | **−0.167** | [−0.500, +0.000] |

Positive differences (an arm **beating** typed CSV) also occur and are not
degradation: qwen `json` +0.053 on `irreg_shift` and on `sparse_exc`; qwen `offu_v2`
+0.053 on `irreg_shift` and on `numeric_vals`; qwen `group_defaults` +0.053 on
`numeric_vals`; qwen `row_template` +0.053 on `irreg_shift` and on `numeric_vals`; qwen `toon` +0.053 on
`irreg_shift` and `sparse_exc`.  Every one of those is a single case out of nineteen,
and every interval includes zero.

### What this says, stated carefully

1. **The degradation is concentrated on two families, not spread across the suite.**
   `nullable_mixed` (a table whose columns carry mixed types and nulls) and `real_uci`
   (the real bank schema).  On the other five families — correlated covariance,
   irregular shift, sparse exceptions, plain numeric values, incompressible
   negatives — the codecs are at parity with typed CSV, or one case better.
2. **The unseen *shape* is not what hurts.**  `corr_covary`, `irreg_shift`,
   `sparse_exc`, `numeric_vals` and `incompressible_neg` are the families the codec
   never saw in any form, and they are exactly the families where nothing breaks.
   What breaks is *mixed types* and *the real bank schema* — which is a statement
   about type handling, not about generalisation to new shapes.
3. **`group_defaults` is the weakest arm out of distribution.**  It is the only
   representation that loses on both `nullable_mixed` and `real_uci`: −0.105 (deepseek)
   and −0.316 (qwen) on `nullable_mixed`, −0.333 (deepseek) and −0.167 (qwen) on
   `real_uci`.  It is also a **development arm**, not a released codec.
4. **`offu_v2` loses on `nullable_mixed` and `sparse_exc`**, never on `real_uci`.
   The loss is −0.105 on both models for `nullable_mixed`: two cases out of nineteen.
5. **`row_template` loses one case on `nullable_mixed`** on deepseek and two on qwen.
   `json` loses none.
6. **`real_uci` has six cases.**  A difference of 0.333 there is two cases.  The
   `group_defaults` loss on that family is the largest number in this report and the
   least supported by the data at the same time.

## 6. In-distribution against out-of-distribution

`rp-v1` (24 cases, `p1-answer-only`, same models) against `ood-v1` (120 cases, same
policy, same models).  The last column is the paired difference against typed CSV on
the OOD cases.

| model | representation | in n | in e2e | ood n | ood e2e | delta | ood vs csv |
|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | csv | 24 | 1.000 | 120 | 0.967 | −3.3 pp | +0.000 |
| deepseek-v4.1-flash-1017 | group_defaults | 24 | 1.000 | 120 | 0.917 | −8.3 pp | −0.050 |
| deepseek-v4.1-flash-1017 | json | 24 | 1.000 | 120 | 0.967 | −3.3 pp | +0.000 |
| deepseek-v4.1-flash-1017 | offu_v2 | 24 | 1.000 | 120 | 0.925 | −7.5 pp | −0.042 |
| deepseek-v4.1-flash-1017 | row_template | 24 | 1.000 | 120 | 0.958 | −4.2 pp | −0.008 |
| deepseek-v4.1-flash-1017 | toon | 24 | 1.000 | 78 | 1.000 | +0.0 pp | +0.000 |
| qwen3.8-flash | csv | 24 | 1.000 | 120 | 0.942 | −5.8 pp | +0.000 |
| qwen3.8-flash | group_defaults | 24 | 1.000 | 120 | 0.892 | **−10.8 pp** | −0.050 |
| qwen3.8-flash | json | 24 | 1.000 | 120 | 0.958 | −4.2 pp | +0.017 |
| qwen3.8-flash | offu_v2 | 24 | 1.000 | 120 | 0.933 | −6.7 pp | −0.008 |
| qwen3.8-flash | row_template | 24 | 0.958 | 120 | 0.950 | −0.8 pp | +0.008 |
| qwen3.8-flash | toon | 24 | 1.000 | 78 | 1.000 | +0.0 pp | +0.026 |

**These are bounds, not measurements.**  Every in-distribution cell is at 1.000 except
qwen `row_template` at 0.958, so the in-distribution column has no room to fall: the
true degradation is at least as large as the number in the `delta` column and could be
larger.  The 24-case in-distribution sample cannot resolve a 2-point difference from a
5-point one.

TOON's +0.0 pp is not a claim of parity on 120 cases; it is 78 cases it kept.

## 7. Limitations

These are the reasons the numbers above should not be read as more than they are.

1. **The suite is under-powered, by design and by its own pre-registration.**
   `reports/OOD_V1.md` records the target as non-inferiority against typed CSV at a
   2-point margin with 80% power, which needs n ≥ 1,546 paired cases.  The run has 120
   (78 for TOON).  Every representation is therefore reported as **under-powered**: the
   confidence intervals are shown, but **no non-inferiority claim is certified**, and
   no representation in this report can be certified equivalent to typed CSV on an
   unseen family.
2. **One case is 0.053 on a 19-case family.**  Most of the differences in §5 are one
   or two cases.  The bootstrap intervals are wide on purpose; they are the honest
   width for this sample size.
3. **`real_uci` rests on six cases.**  A 0.333 difference there is two cases, and its
   interval [−0.667, +0.000] is compatible with anything from "two cases worse" to
   "nothing".
4. **The in-distribution baseline is ceiling-saturated.**  24 cases, all answered
   correctly: the degradation column is a floor, not an estimate.
5. **The families are not equally distant.**  The six synthetic families are unseen on
   both axes; `real_uci` is unseen only on the live-comprehension axis.  A degradation
   on `real_uci` and a degradation on `corr_covary` are not the same kind of finding
   and are not pooled anywhere in this report.
6. **TOON is not in the comparison.**  Its refusals (42 cases) are exactly the
   hard cases, so its 100% score is on a different, easier subset.  Where TOON appears
   above it is on its own 78 cases, marked `-` elsewhere.
7. **The models are relay ids.**  `deepseek-v4.1-flash-1017` and `qwen3.8-flash` are
   the ids the relay used; the served identity is unverified.  Nothing here transfers
   to a named frontier model.
8. **Two models are not a population.**  Two relay models on 120 cases cannot support
   a claim about "models" in general; the consistency of a difference across both
   models is weak evidence, not replication.
9. **No figure here was produced by tuning.**  The codecs were frozen before the OOD
   run (`reports/OOD_V1.md`), the case set was pre-registered with a protocol hash, and
   this analysis re-read the committed records without changing a case or a codec.

## 8. Reproducing

```
.venv/bin/python scripts/analysis/run_analysis.py          # sections 6a to 6d
.venv/bin/python -m pytest tests/test_analysis_ood.py -q
```

The script reads only committed files, makes no network or model call, writes nothing
into `results/`, and prints the same bytes on every run.
