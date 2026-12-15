# Research integrity: what the numbers mean

This document states exactly what the numbers in this project mean, which of them are
measured and which are estimated, and what they do not support. It exists because several
published figures were computed on a convention that was never written down, and because
one published figure is an overstatement that this project corrects here.

Everything below is computed offline from the recorded trial stores under
`results/public/`. No model was called to produce it, and no recorded result was
modified.

---

## 1. Vocabulary

| Term | Meaning |
| --- | --- |
| **trial** | One question asked to one model in one condition. A trial produces one answer. |
| **attempt** | One request sent to the provider. A trial can consume several attempts. |
| **end-to-end correct** | The trial answered, was not truncated and did not error. Truncations and errors count against end-to-end success and are never counted as wrong answers. |
| **conditional accuracy** | Correct among the trials that completed (not truncated, not errored). |
| **end-to-end success rate** | Correct end-to-end trials over *all* scheduled trials. |
| **case** | One table. Several questions about the same table are correlated, so the case is the unit of independence for every interval. |

A trial that failed after the provider had already answered still cost money. A retried
attempt is a second bill. Money is therefore accounted per **attempt**, and every attempt a
condition made -- successful, failed, or retried -- is in the numerator of its cost.

## 2. The price vector is a ratio, not a quote

Cost is computed from three separately priced token classes:

```
cost = (input_uncached * p_in + input_cached * p_cached + output * p_out) / 1e6
```

with the project's relative vector **p_in = 1.0, p_cached = 0.1, p_out = 5.0** per million
tokens (adopted 2026-12-13). The cached-input class is a *subset* of the input class: it is
deducted before the cold input is priced, never added on top.

This vector is a **ratio chosen for comparison**. It is not a vendor price list, and no
dollar amount in this project is a quote from a provider. Every record carries
`pricing.observed` (the date the vector was fixed) and `pricing.source` (what it is).
Absolute dollar figures are only as good as that choice of ratio; the *rankings* are what
the vector supports.

The combined token count (`derived.total_tokens`) is **reporting only**. It is null
whenever any class is unknown, and no ranking, sort, headline or optimisation objective
uses it. The economic metric is `cost_per_correct_answer` on the every-trial-priced basis
(§4); the billed figure beside it reports what a run cost and never ranks.

## 3. Measured, estimated, and unknown

| Quantity | Status |
| --- | --- |
| Input, output and cached-input tokens per attempt | **Measured** (provider-reported), where the provider reported usage. |
| `prompt_tokens` | **Estimated** by a tokenizer. It is not a bill and is not used for cost. |
| The count of attempts, failures and retries | **Measured** from the attempt log. |
| The usage of a failed attempt whose response was discarded | **Unknown**. It is null, never 0. |
| The cached-input class in E20, E21, E22 and E23 | **Unknown**. Those stores predate the capture of the provider's cache breakdown. |
| The price vector | **Chosen ratio**, not a measured price. |
| The upper end of a spend bound | **An assumption** (see §6), not a bill. |

A class that is genuinely unknown is `null`. It is never reported as `0`, because "not
computable" and "nothing was spent" are different facts. Every aggregate that carries a
cost also carries `usage_complete` and `attempts_without_usage`, so a consumer can tell
*why* a number is missing.

## 4. Two bases for "cost per correct answer", and which one ranks

The harness caches responses on disk (`results/api_cache`), keyed by model and request
parameters, so a repeated request is served without a call. A trial served that way cost
nothing, but it was still a trial and it still produced an answer. Two numerators follow,
and both are on the record:

* **Every-trial-priced basis** -- the record's `nominal` block and its headline
  `cost_per_correct_answer`. Each trial is charged at its own request cost, including the
  cached repeats. In deployment every question is asked once, so this is what a deployment
  of the representation would cost. It is the convention the published tables use.
* **Billed basis** -- the record's `billed` block and its `billed_cost_per_correct_answer`.
  The spend of the requests that were actually made: what the experiment cost. It is the
  source of the record's `bounds` interval, whose lower end is that measured spend.

**The ranking-basis rule: rank and headline on the every-trial-priced basis
(`cost_per_correct_answer`); the billed basis (`billed_cost_per_correct_answer`) answers
"what did this run cost" and must never be used to rank arms.**

The reason is that the response cache is a harness artefact and it landed unevenly across
arms. In E24-Selection the cache served 10 of 16 selector trials on deepseek and 8 of 16 on
qwen, against 2 of 16 and 3 of 16 for CSV. A ranking taken from the billed basis is
therefore not a like-for-like comparison of representations: it rewards an arm whose
prompts happened to coincide with another arm's. On the qwen arm of that store the two
bases disagree about which representation is cheaper -- billed puts the selector at
0.0016258 and OFFU V2 at 0.0023149, while every-trial-priced puts OFFU V2 at 0.0034048
and the selector at 0.0034353, reversing the order. A ranking that flips when you switch
basis must not be presented under the basis that flatters it.

The billed basis has one legitimate use: reporting what a recorded run cost. Both figures
carry the same `pricing.observed` and the same model id, and every record's `basis` field
names which is which, so no consumer has to guess the precedence.

## 5. Correction to a published figure: E24-Selection

The published E24-Selection totals were computed from the trial store alone. The store
contains 128 rows, of which 32 are responses served from the harness's on-disk cache; the
attempt log shows that only **96 requests were actually made**. The store therefore
counts 32 requests twice.

| | Store rows (published) | Billed (attempt log) | Overstatement |
| --- | ---: | ---: | ---: |
| Input tokens | 531,619 | 436,056 | +95,563 (+21.9%) |
| Output tokens | 18,334 | 13,390 | +4,944 (+36.9%) |
| Cached-input tokens | 84,864 | 70,016 | +14,848 |
| Total, relative units | 0.546911 | **0.439992** | +0.106920 (+24.3%) |

The corrected total, **0.439992 relative units**, is the figure to cite for what E24-Selection
*cost* -- the billed spend, since 32 of the store's rows were never billed. Priced cold
(every input token at the uncached rate) the store total is 0.623289 against the same
billed 0.439992, i.e. 41.7% high.

The stored rows are unchanged; this is a second, corrected view of them.

What this does **not** change is any published *per-case* figure. The published
selector-vs-CSV cost per correct answer was already computed on the every-trial-priced
basis -- it prices every store row at its own request -- and that is now the record's
headline basis (§4). The selector beats CSV by **-0.0007 (deepseek)** and **-0.0006
(qwen)** at r = 5 on that basis, reproducing the published figures exactly. On the billed
basis the difference is **-0.0022 (deepseek)** and **-0.0018 (qwen)**, but part of that
larger gap is the response cache serving the selector's prompts for free, so the
every-trial-priced figures are the ones to quote for the comparison.

One ranking does move between the two bases: for qwen, OFFU V2 is cheaper per correct
answer than the selector on the every-trial-priced basis (0.003405 vs 0.003435) but not on
the billed basis (0.002315 vs 0.001626 -- reversed). The published claim is that the
selector beats **CSV**, which holds on both bases; the published claim that OFFU V2 beats
typed CSV comes from E24-B, a different store.

## 6. Cells whose cost cannot be computed

Of the **132** (model, arm) cells in the recorded stores, **54** have no computable cost per
correct answer. The remaining 78 are fully priced, so there is no middle case where a
figure exists but is quietly incomplete. Every null cell carries a named cause in its
`null_cause` / `null_causes` fields and renders with a label, never as a blank and never
as `0`.

The four causes, with the label the export and the UI must both display:

| Cause key | Label | Cells (primary) | Cells (any) |
| --- | --- | ---: | ---: |
| `cached_class_absent` | Cached class not recorded | 37 | 37 |
| `usage_discarded` | Failed or retried usage discarded | 12 | 39 |
| `no_correct_answer` | No correct answer | 5 | 5 |
| `attempt_not_in_store` | Attempt billed, not in store | 0 | 3 |

"Primary" counts each cell once, under the cause that makes its cost undefined outright,
and sums to 54. "Any" counts every cause a cell carries, so a cell whose cached class is
absent *and* whose failed attempts lost their usage is counted in both rows. The fourth
cause never makes a figure undefined on its own -- an attempt that was billed but never
reached the store leaves the figure computable and sets `usage_complete: false` instead --
which is why it has no primary cells.

The first reason is the important one: **the cold-priced figures for E20, E21, E22 and E23
are the upper end of a range, not point estimates.** With no cache breakdown, every input
token could have been cached (the lower end) or none of them (the upper end), and those
stores' published cold prices sit at the upper end. Their spend bounds, in relative units
-- these are **billed-basis** intervals, the measured spend at the lower end:

| Store | Lower | Upper | What widens the interval |
| --- | ---: | ---: | --- |
| e20-main-v1 | 5.088712 | 14.891804 | unknown cached class + discarded usage |
| e21-v1 | 0.977353 | 3.647091 | unknown cached class + discarded usage |
| e22-v1 | 1.494497 | 2.179866 | unknown cached class + discarded usage |
| e23-v1 | 3.801566 | 6.397899 | unknown cached class + discarded usage |
| e24a-v1 | 1.173121 | 1.193601 | discarded usage |
| e24b-v1 | 3.699302 | 4.313702 | discarded usage |
| e24sel-v1 | 0.439992 | 0.439992 | -- (usage complete, no cache repeats) |
| ood-v1 | 8.260485 | 9.325445 | discarded usage |
| rp-rrt | 0.924172 | 0.924172 | -- |
| rp-v1-p0 | 1.423409 | 1.423409 | -- |
| rp-v1 | 1.360295 | 1.401255 | discarded usage |

**The upper end of every interval is an assumption, not a bill.** It assumes that each
attempt whose usage was discarded ran into the length cap the harness requested
(`max_tokens`). It is an upper bound on what those attempts could have cost, and the
assumption is labelled as such in every record's `bounds.upper_end_assumption`. The
record's `bounds` block names the figure it bounds -- `bounds.figure` is
`billed_cost_per_correct_answer` -- so the interval is never mistaken for one around the
headline. The every-trial-priced basis carries its own interval in `nominal.bounds`.

The stores are **not** repaired. The discarded usage is genuinely gone; reconstructing it
would be manufacturing data.

### Coverage gaps that no bound can close

* **rp-rrt**: the published attempt log covers 48 of 192 trial rows. 143 rows are not
  covered by any log, so their spend cannot be audited from disk at all.
* **E20, E21, E22, E23**: no attempt log exists at all, so the attempt count, the retry
  count and the failed-attempt usage are unknown for the whole store.

## 7. Statistics: what is computed and how

* **Pairing.** Representations are compared on matched cases, not by pooling. Every
  comparison pairs the same (dataset, question) across arms, and the difference is
  computed on the pairs.
* **Failed trials stay in the pairing.** A trial that errored or was truncated counts as
  *not correct* for the arm that produced it, because that is what the arm delivered.
  The conditional figure (both arms completed) is reported alongside it, labelled, because
  it answers a different question. An earlier version of the reporting dropped failed
  trials from both arms, which removed the hardest cases from the comparison and raised
  the failing arm's apparent accuracy; that is fixed.
* **The bootstrap resamples cases, not questions.** Several questions about the same table
  are correlated. Resampling questions as if they were independent produces an interval
  that is too narrow, so the cluster bootstrap resamples whole cases with replacement
  (one table = one case), and the interval is for the difference on those cases.
* **Significance.** Exact McNemar (two-sided binomial on the discordant pairs). p = 1 with
  no discordant pair means *no evidence of a difference*, not equivalence.
* **Multiplicity.** A report that compares many arms against one baseline runs many tests,
  so the p-values are adjusted with Holm-Bonferroni across the arms in the report
  (`mcnemar_p_holm`, a step-down adjustment with a running maximum). A comparison that
  survives the adjustment is the one that should be quoted. The project already used Holm
  in E22: `scripts/audit_e22.py` corrects over six interventions and
  `reports/E22_INTERVENTIONS.md` reports a "survives Holm α=0.05?" column.
* **Small samples.** Fewer than 10 paired cases, or a comparison with no discordant pair,
  carries an explicit caveat in the record's `caveat` field. A zero-width interval on a
  perfect score is a ceiling effect, not evidence of equal accuracy.

## 8. Known limitations

* **Ceiling effects.** 16/16 and 24/24 scores are ceilings on synthetic tables. They are
  not evidence of equal accuracy at scale, and they are not evidence of equivalence.
* **Synthetic tables.** Every evaluation uses synthetic schemas and one instruction
  template. The OOD suite (`ood-v1`) widens the case distribution but does not leave
  synthetic data.
* **Two relay endpoints** with unverified served identity: the relay could route to any
  backend, so the served model is not established from the recorded metadata alone.
* **The selector is frozen but the tables are not deployable.** The frozen selector beats
  always-CSV on cost per correct answer at r = 5 in E24-Selection, but typed CSV retakes
  the lead at r = 50, and a post-hoc per-case cheapest arm is an oracle upper bound, not a
  deployable policy.
* **Small per-cell samples.** Most cells hold 16 to 24 trials. The intervals are wide and
  discrete, and a non-significant comparison is not evidence of equivalence.
* **The price vector is a ratio**, so absolute cost figures move with the ratio while the
  rankings are what the project supports.

## 9. Out-of-distribution caveats

The OOD suite widens the distribution the models are asked about (case families beyond the
default tables, the response-policy protocols). Three caveats apply to any OOD number:

1. **The OOD cells carry the most discarded usage** (7 of its 12 cells have no computable
   cost per correct answer), so the OOD cost figures are bounded, not point estimates.
2. **The response-policy arms interact with the protocol.** `rp-v1`, `rp-v1-p0` and
   `rp-rrt` are the same representations under different response policies, and their
   published costs are not directly comparable with the E24 arms.
3. **No OOD result is evidence of robustness.** A representation that holds up on a wider
   synthetic distribution has not been shown to hold up on real data.

## 10. What this project does not claim

* **No accuracy guarantee.** No representation is claimed to be more accurate than another
  in general. The published differences are paired, case-clustered, multiplicity-adjusted
  measurements on specific synthetic case sets, with intervals.
* **No compression guarantee.** No representation is claimed to compress by a factor
  without a loss. Compression ratios are properties of a codec on a specific table, and
  the comprehension results are the check on whether that compression cost anything.
* **No cost guarantee.** No dollar figure here is a quote, and no figure here is a
  provider bill. The upper ends of the bounds are assumptions, labelled as such.
* **No claim that a better cost per correct answer is a better representation.** It is an
  economic measurement at one price ratio, on one synthetic distribution, with two models.

## 11. Reproducing these numbers

```bash
# the corrected economics of every recorded store
.venv/bin/python -c "
import sys; sys.path.insert(0, 'src')
from entropy42.evaluators.economics import RELATIVE_PRICING
from entropy42.experiments.accounting import account_store
acc = account_store('results/public/trial_stores/e24sel-v1.trials.jsonl',
                    'results/public/attempt_logs/e24sel-v1.attempts.jsonl')
print(acc.summary())
for cell in acc.cells:
    rec = cell.to_record(RELATIVE_PRICING)
    # headline (every-trial-priced, the rankable figure) beside the billed figure
    print(cell.model, cell.arm, rec['cost_per_correct_answer'],
          rec['billed_cost_per_correct_answer'], rec['null_causes'])
"
```

* `entropy42.evaluators.economics` -- the shared economics schema: the three token
  classes, the pricing record, the cost per correct answer, and the ranking rule.
* `entropy42.experiments.accounting` -- the offline re-accounting of the recorded stores.
* `entropy42.evaluators.comprehension` -- the live scoring path. Every trial and summary
  record it emits carries the same basis marker, and every one is on the every-trial-priced
  basis.
* `entropy42.evaluators.stats` -- the cluster bootstrap, the exact McNemar test, the
  Holm-Bonferroni adjustment and the caveats.
