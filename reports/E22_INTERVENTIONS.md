# E22 — Controlled primitive interventions (final)

Artifact: `results/live/e22-v1.trials.jsonl` (288 trials), case set
`datasets/e22_interventions.json` (hash `769a08921687`), runner `scripts/run_e22.py`,
analysis `scripts/analyse_e22.py`, audit `scripts/audit_e22.py`.

## Design

Each case has two payloads that are **byte-identical except for one column's line**: the
implicit encoding CIC chose for that column, versus the explicit `raw` value list. Header,
legend, every other column and the question are unchanged. 12 independent cases per
intervention × 2 models = 24 paired observations per intervention; 6 interventions; 288 trials.
New seeds (≥50 000), never used before or since. Order randomized (seed 2033), same
max_tokens (8192), temperature 0.

## Audit against the artifact

- **Exact reconstruction: verified.** All 144 stored payloads decode to their original tables
  (`scripts/audit_e22.py`). The live decoder is the frozen CIC with `plain_dicts=True`.
- **+83.3 pp is a mean of per-model paired differences, not 24/24 vs 4/24 raw counts.** Raw
  counts: implicit 24/24, explicit 4/24; paired difference 20/24 = +0.833 per model; pooled
  over two models the diff is still +0.833 because both models scored 12/12 vs 2/12.
- **Usage scope.** 10 records have zero reported usage (all 9 truncations and 1 error).
  Token means are reported under three scopes below; the headline means are *all attempts
  with reported usage*, and the mutually-successful scope is much smaller (n=1–16), so it is
  not a substitute.
- **Confidence intervals are clustered by case** (both model observations of a case are one
  cluster; 5 000 resamples).

## Primary result — paired accuracy (implicit − explicit), clustered CIs

| intervention | cases | diff | 95% CI | survives Holm α=0.05? |
|---|---|---|---|---|
| default-exception (deflt) | 12 | **+0.833** | [+0.708, +0.958] | yes |
| delta | 12 | **−0.417** | [−0.667, −0.167] | yes |
| RLE | 12 | **+0.375** | [+0.167, +0.625] | yes |
| positional id | 12 | +0.208 | [−0.042, +0.417] | no |
| dictionary | 12 | −0.167 | [−0.375, +0.042] | no |
| sequence | 12 | −0.125 | [−0.333, +0.083] | no |

Per protocol we do **not** describe dictionary or sequence encoding as harmful: their CIs
include zero. Only deflt (+), RLE (+), and delta (−) survive a family-wise correction.

## Token and cost effects (all attempts with reported usage)

| kind | impl input | impl output | expl input | expl output | cost ratio (impl/expl) r=1 | r=5 | r=20 |
|---|---|---|---|---|---|---|---|
| deflt | 1,946 | 210 | 2,785 | 1,932 | 0.09 | 0.05 | 0.03 |
| rle | 2,326 | 177 | 2,514 | 880 | 0.13 | 0.08 | 0.05 |
| positional | 2,263 | 2,256 | 2,968 | 2,019 | 0.63 | 0.72 | 0.76 |
| dict | 3,160 | 328 | 3,905 | 247 | 1.04 | 1.15 | 1.36 |
| seq | 2,373 | 1,016 | 2,957 | 682 | 1.09 | 1.37 | 1.59 |
| delta | 2,349 | 1,877 | 3,291 | 926 | 1.94 | 2.87 | 3.54 |

Cost ratio = (cost per correct answer, implicit) ÷ (same, explicit). Ratios < 1 favour the
implicit encoding. Deflt and RLE are cheaper per correct answer at every price ratio; delta is
2–3.8× more expensive because it is both less accurate and more output-heavy.

Scope sensitivity (why it matters): for RLE, success-only means are implicit in/out
2,119/254 (n=11) vs explicit 2,324/3,301 (n=2) — the explicit arm's mean is computed on two
surviving cases, so this paper reports the all-reported scope as primary and shows the others
for transparency.

## Are the explicit representations fair?

They are informationally complete and mechanically decodable, but they are not equal in
*effort*, and that is the causal variable under test. The deflt failures are diagnostic:
explicit `plan` is a 1,000-value line; the question asks for an intersection with the
`verified` exception list. The models attempt a 1,000-item scan and produce counts 10–421
against a true 16. The implicit form asks them to intersect two short exception lists.
This is exactly the "default-and-exception" hypothesis, not an artifact.

Two caveats we must not hide:
1. **Positional vs sequence do not isolate different mechanisms.** Both replace the `id`
   column's `seq` encoding with raw ids; they differ in the *question* (timestamp lookup vs
   status lookup). They are reported as one mechanism (alignment cue) with two question
   types, and neither CI excludes zero.
2. **The explicit arm is not a strong baseline.** It is the same CIC format with one column
   expanded. E23 replicates against JSON, CSV and OFFU V2, which is the evidence that matters.

## Reconciling the RLE result with E20

E20's observational analysis found that CIC cases whose payloads contained an RLE column
failed more often (0.55 failure rate, 0.50 even on tables other formats answered). E22's
controlled contrast finds the opposite sign: implicit RLE beats explicit raw (+0.375).

Both can be true. They answer different questions:
- E22 compares *RLE vs one long explicit line* on questions that need a count. The explicit
  line forces a scan; RLE does not. RLE is the better of two imperfect options.
- E20's RLE failures were concentrated in questions needing **count–value association**
  (e.g. "how many failed"): models mis-pair `count@value` runs. That failure is about
  *interpreting the RLE grammar*, not about RLE being worse than a raw list.
So the correct statement is: **RLE encoding is better than explicit raw for counting on
these tables, but RLE payloads still induce association errors relative to formats that list
rows or group values semantically.** The second half is a hypothesis for E23, not established
here.

## Monetary caveat

All costs are relative (input=1, output=r) and are **not** claims about the prepaid
request-based subscription, which is not billed per token.

## Conclusion

Controlled evidence supports exactly one large, replicated-across-both-models effect:
**default-exception encoding versus explicit values** (+83 pp accuracy, −30% input, −89%
output, 11–50× cheaper per correct answer depending on price ratio). Delta is reliably harmful;
RLE is reliably better than raw on these questions; dictionary, sequence and positional
alignment are unresolved (CIs include zero). The deflt effect is the one worth replicating
against JSON/CSV/OFFU V2 before any broader claim.
