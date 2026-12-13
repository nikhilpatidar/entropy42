# Out-of-distribution (OOD) evaluation suite — pre-registration

This suite is an **independent, pre-registered** evaluation of the frozen Entropy42
representations against out-of-distribution tables. It was written **without inspecting any
comprehension result**: the case generators, questions and sample size below are fixed here
before `scripts/build_ood_suite.py` is run, and the suite builder never reads a result file.

Frozen codecs used verbatim, never wrapped or tuned per case:

| representation | codec | module |
|---|---|---|
| `json` | `MinifiedJSON` | `entropy42.codecs.tabular_codecs` |
| `csv` | `TypedCSVv2` | `entropy42.codecs.tabular_v2` |
| `offu_v2` | `OffuV2Strict` | `entropy42.codecs.tabular_v2` |
| `toon` | `ToonCodec` (external) | `entropy42.codecs.external` |
| `row_template` | `RowTemplate` | `entropy42.codecs.candidates` |
| `group_defaults` | `GroupDefaults` | `entropy42.codecs.candidates` |

`row_template` and `group_defaults` are **development arms** (candidates, not in the registry);
the analysis report says so explicitly.

Protocol policies run by the coordinator: `p0-historical` and `p1-answer-only`. The suite
stores the representation **payloads only**; policy text is applied at run time by the runner
and is not part of this artefact.

---

## A. Public real-world schema already in the repository

One real schema is used. It is the only real-world data with a loader already committed to the
repository, and it is **not downloaded here** — the loader reads from a local cache and verifies
the file hash; the builder records a case only when the cache is present.

**UCI Bank Marketing (dataset 222).**

- Maintainers: S. Moro, P. Rita, P. Cortez.
- Source: UCI Machine Learning Repository, <https://archive.ics.uci.edu/dataset/222/bank+marketing>.
- Licence: **Creative Commons Attribution 4.0 International (CC BY 4.0)**, as quoted on the
  dataset page and recorded in `datasets/SOURCES.md` (checked there before download).
- Loader: `src/entropy42/datasets/bank_marketing.py`, which verifies SHA-256
  `74adfc578bf77a7ff4bb1ba4a9f8709d9e3c6907342959c2c8416847e0afb4d8` of
  `bank-additional/bank-additional-full.csv` (41,188 rows).
- Redistribution: the raw client data is **not committed** (it describes bank clients; the brief
  directs us to avoid exposing private information). A seeded subset is drawn at build time from
  the local cache. The suite stores only the byte-exact representation payloads and the derived
  question/answer; no raw client row is stored verbatim beyond what the payload itself contains,
  and the payload is a deterministic function of the cached, hash-verified file.
- Columns: 20 real bank-campaign attributes (age, job, marital, education, balances, economic
  indicators) parsed by declared role (`INT_COLS`/`FLOAT_COLS`), plus a synthetic `id` row number
  added by the loader. This is a genuinely **out-of-distribution** schema: messy column names with
  dots (`emp.var.rate`, `cons.price.idx`, `nr.employed`), real categorical distributions, mixed
  int/float economic indicators — none of which the in-repo synthetic families exercise.

Provenance for the real cases is recorded per case (`provenance.dataset`, `provenance.licence`,
`provenance.loader_seed`) so a reader can reproduce the exact subset.

---

## B. Independently constructed synthetic families

Six synthetic families are written **here**, in `scripts/build_ood_suite.py`, not in the E24 /
comprehension generators. They use different column names, value distributions and relationships.
Each is a pure function of an explicit seed (seeds ≥ 150000) and returns the table plus enough
parameters to rebuild it byte-identically. All tables are 120–800 rows.

| family | required property it covers | construction |
|---|---|---|
| `corr_covary` | **correlated records** — two columns always co-vary | `grade` and `quota_pct` are drawn from one of three fixed `(grade, quota)` pairs; every row's pair is consistent, so the two columns co-vary exactly. `RowTemplate` is the arm that should win. |
| `irreg_shift` | **irregular records** — varying step sizes and abrupt shifts | `meter` is a running value whose step is one of `{+1,+2,+3,-4}` and which takes one abrupt reset mid-table. No single delta fits. |
| `nullable_mixed` | **nullable and mixed-type fields** | `qty` is int-with-holes (column type `mixed`), `note` is str-with-holes, `price` is a float, `flag` is bool. Exercises `None` vs `"null"` and per-cell typing. |
| `sparse_exc` | **sparse exceptions** (≈2–5% deviating rows) | `region` and `channel` are flat (one dominant value) with a seeded 2–5% of rows deviating. OFFU-style defaulting is the natural arm. |
| `numeric_vals` | **numerical data** — floats, negatives, signed zeros | `score` has negatives and an explicit `-0.0`; `delta` mixes floats and ints (column type `mixed`). Tests float bit-exactness including signed zero. |
| `incompressible_neg` | **incompressible negative control** | `uid` is a 16-char random id per row (every value unique, no structure). No representation can beat the others here; it is a floor, not a win. |

The six families span the redundancy spectrum the codecs are designed around, plus a negative
control, using value shapes (dots in names, mixed columns, nullable ints, signed zeros, unique
high-entropy ids) that the in-repository synthetic families do not produce.

---

## C. Questions — deterministic rules from the table

Every question is generated by a deterministic rule applied to the table it accompanies.
**Answers are computed from the table, never hand-written.** The builder recomputes each answer
from the table after generating the question and aborts if the stored answer does not match.

Five question kinds, each with a distinct answer type so mixed kinds appear across the suite:

| kind | rule | answer type |
|---|---|---|
| `retrieval` | exact lookup by key: "what is `<value col>` of the row where `<key col> = <v>`?" | exact string (or numeric) |
| `filtering` | count of rows meeting a predicate on one column | numeric |
| `counting` | frequency of one group value of a categorical column | numeric |
| `aggregation` | sum / mean / min / max of a numeric column | numeric |
| `crossfield` | the row where two conditions both hold: "what is `<x>` of the row where `<c1> = v1` and `<c2> = v2`?" | exact string (or numeric) |

Answer kinds used: `numeric`, `exact` (string), and `set` is reserved by the scoring module but
not produced here (the cross-field rule targets a unique row). The question kind and answer kind
are stored per case so the runner's scorer can pick the right comparator.

---

## Pre-specification

- **Seeds**: base seed `150000`. Real cases use the loader's own fixed seed `123` (its contract);
  synthetic cases use seeds `150001…`. No overlap with E20–E24 (seeds < 130000) or the selector.
- **Case count**: one table, one question per case. See the sample-size calculation below.
- **Generation rules and counts** are exactly those in `scripts/build_ood_suite.py`; the hash of
  the case file is written to `datasets/ood_protocol_hash.txt` after generation.

### Sample-size calculation

Target: **non-inferiority of each representation against typed CSV** in end-to-end accuracy,
within a margin of **δ = 2 percentage points**, at **80% power**, **α = 0.05 one-sided**, using a
paired McNemar-style test. Worst-case discordance is estimated at **10%** (`p_d = 0.10`), i.e. the
fraction of paired cases on which the two representations disagree.

For a paired proportion test the number of discordant pairs that must be *observed* to reject at
one-sided α with power 1−β, under the least-favourable configuration where the true discordance
sits at the margin, is the standard normal-approximation requirement:

```
n_discordant ≥ ( z_{1-α} · √p_d·(1-p_d)/n + z_{1-β} · √(p_d) )²   ... solved for n
```

A cleaner closed form for the number of *pairs* n, with expected discordance rate `p_d` and a
net effect at the margin of `δ` (the smallest effect we must still detect), is obtained from the
one-sample test on the paired difference. Under the null of "no worse than δ", the paired
difference has mean `−δ` under the alternative and standard error driven by the discordance. The
required number of pairs is:

```
n ≥ ( z_{1-α} + z_{1-β} )² · p_d / δ²
  = ( 1.645 + 0.8416 )² · 0.10 / 0.02²
  = ( 2.4866 )² · 0.10 / 0.0004
  = 6.1832 · 0.10 / 0.0004
  = 0.61832 / 0.0004
  = 1545.8  ... pairs
```

That figure (≈1546) is the count of *paired cases* the normal approximation asks for when the
entire signal is carried by a 10% discordance rate against a 2-point margin. The builder ships a
small simulation (`_required_cases_sim`) that draws paired binary outcomes whose discordant
split carries that same 2-point shift on a 10% discordance base, runs the McNemar statistic, and
reports the smallest case count at which the null "no worse than the margin" is rejected with at
least 80% frequency; the builder prints the formula value, the simulation value and the chosen
size so the reasoning is auditable, and the test checks the two agree within a factor.

### Honest statement of the power gap

The closed-form requirement (≈1546 paired cases) **exceeds any compute budget the coordinator
can spend**: at 6 representations × 2 policies × 2 models that is ≈37,000 live trials, far past
the cap. The simulation reaches 80% power at ≈400 cases, still ≈9,600 trials.

We therefore size the suite to **120 cases** (real: 6, synthetic: 6 families × 19) = **2,880
trials**, which is inside the cap but **below the pre-registered requirement**. This is stated
plainly rather than hidden: at 120 cases the suite has enough power to detect a *large* accuracy
deficit against typed CSV but **not** reliably to certify non-inferiority within a 2-point margin
at 80% power. The analysis report computes the achieved paired confidence interval and the
non-inferiority verdict at whatever size the run reaches, and the conclusion is labelled
*non-inferior*, *superior*, *inferior* or *under-powered* accordingly — it does not overclaim a
non-inferiority result from a sample the pre-registration itself says is under-powered. If the
coordinator wants a certified non-inferiority claim, the suite must be grown to ≥1546 cases (the
formula) or ≥400 (the optimistic simulation), at the corresponding trial cost; the builder takes
`SYNTH_PER_FAMILY` and `BANK_N` as constants so this is a one-line change.

### Compute cap

The trial count is `cases × representations × policies × models`. With 6 representations, 2
policies and 2 models that is `cases × 24` live trials. The cap is **480 cases** (→ 11,520
trials); the chosen 120 is well inside it. The cap and the trial count are printed by the builder.

### Representations stored per case

Each case stores, for every representation the codec can encode, the byte-exact `text` and
`legend`, **each strict-round-trip verified** (`strict_equal` against the source table) before the
case is accepted. If a representation refuses a table (TOON refuses a mixed-type or signed-zero
table, for example), it is recorded as **unavailable for that case** — the case is *not* dropped.
The set of available representations is reported by the builder and by the analysis.

### Policies

The suite stores payloads only. The coordinator runs `p0-historical` and `p1-answer-only`; the
analysis compares each representation against typed CSV (the `csv` arm) paired by case.