# Research decision — Phase IX

Evidence base: E17 (offline competitive benchmark, 200 cells), E19 (offline scaling),
E20 (1,680 live comprehension trials, 120 independent held-out cases × 7 representations ×
2 models), E21 (live scaling, see `E21_SCALING.md`), E23 (672 live trials, 48 fresh-seed
cases × 7 representations × 2 models, see `E23_REPLICATION.md`). All numbers below are from
the artefacts named in those reports.

## Findings, by the five hypotheses

**A. Competitive payload compression — SUPPORTED.**
CIC's lossless payload is the smallest tested on every dataset family: mean 0.322 of minified
JSON vs typed CSV 0.579, ONTO 0.609, TOON 0.668, JTON 0.785, OFFU V2 0.457 (E17; 200 cells,
zero round-trip failures). This is a *conventional* columnar result achieved by composing
known primitives (per-column dictionary, RLE, defaults, delta, arithmetic series) plus
token-priced per-column selection. No algorithmic novelty is claimed for any component.

**B. Practical end-to-end efficiency — PARTIALLY SUPPORTED.**
Measured on billed tokens, not payload size:
- Tokens per successful task (all attempts ÷ successes): CIC 5,675 vs JSON 14,231,
  CSV 8,786, TOON 10,048, JTON 11,553, ONTO 22,921, OFFU V2 4,996.
- But CIC succeeds less often (E2E 0.642/0.650 vs JSON 0.775/0.817; paired −0.133 and
  −0.167, CIs exclude zero).
- On cases where both succeed, CIC is marginally cheaper than OFFU V2 (2,764 vs 2,832, difference
  −68 [−253,+114]) and
  its prompt saving (342 tokens) is offset by longer outputs (+274 tokens, CI [125, 449]).
So the efficiency case for CIC is "cheaper per completion, but at a real accuracy cost and not
cheaper than OFFU V2 at equal accuracy". It is not a drop-in improvement.
- **Update from E23 (default-heavy tables).** On a fresh suite of tables with a dominant
  default per column, CIC is **not established as accurate-equivalent**: cic−json is
  +0.021 [−0.062,+0.104] (deepseek) and −0.062 [−0.146,+0.000] (qwen), and neither interval
  supports non-inferiority at 1–3 pp. The token saving is large and unambiguous
  (−6,294 [−7,664,−5,030]; −5,205 [−6,585,−3,877] per matched success). On the
  negative-control families (no default column) qwen's CIC arm falls to 9/12 against JSON's
  12/12. The B verdict is unchanged and sharpened: *on default-exceptions tables CIC is much
  cheaper with a small, uncleared accuracy risk; on general tables it is cheaper at a
  13–17 pp accuracy loss (E20).* The E20 figures here are recomputed from the raw trial
  store `results/live/e20-main-v1.trials.jsonl` (1,680 trials, no duplicates; see
  `reports/E20_RECONCILIATION.md`); the stale `e20-complete-summary.json` is not used.

**C. Reproducible reasoning-task improvements — NOT SUPPORTED.**
CIC is worse than JSON and CSV overall and significantly so; its deficits are concentrated in
counting and delta reconstruction. On default-exception reasoning it is no worse than the
strong baselines but also no better (non-inferiority not established at 1–3 pp; E23), so any
advantage there is ONTO's failure, not CIC's gain relative to JSON/CSV.

**D. Representation structure predicts reasoning performance — NOT SUPPORTED in the positive
direction.**
Structure *does* predict performance, but inversely to the working hypothesis: the more
implicit the encoding (delta, RLE), the more failures, even on cases that other formats answer
easily. `deflt` (explicit default plus named exceptions) was the most robust primitive (3%
failure). This is a genuine structure→performance relationship but it contradicts
"compression helps reasoning"; it instead says *explicit-but-compact beats implicit*.

**E. Generalizable reasoning-aware compression principle — NOT ESTABLISHED.**
What is established is narrower: per-primitive comprehension costs. That motivates a
**reasoning-aware codec selector** as a next-phase hypothesis (see below), not a principle.

## Why CIC loses, mechanistically

- **Delta / anchored delta** require reconstructing a cumulative chain while also tracking row
  position. Failure rate 0.58; 0.45 on tables other formats answer easily. Models mis-read
  differences as values and lose the anchor.
- **RLE** requires pairing a count with the value that follows `@` across a long inline list;
  at 40 trials, 22 failures, including 0.50 on easy tables. This is a format-specific parsing
  burden (a one-run-per-line layout would likely fix it — to be tested on new data, not now).
- **Counting over 1,000 rows** is near the models' scanning limit even for JSON (17/24), and
  CIC's compressed count representations did not help: the answer is derivable as
  n − exceptions only in the `deflt` cases, which CIC already wins.
- **Alignment, not compression, is what CIC's structure buys.** E23's `cic_explicit` arm
  rewrites every column to `raw`: prompts are *smaller* than JSON's yet E2E collapses to
  0.33/0.31 with 13/32 output-cap truncations, because the raw value lists carry no row
  boundaries and no cross-column alignment. CIC's implicit modes give the reader row positions
  at low token cost; strip that and the model loses the thread and loops to the cap.
- CIC's *cheapness* comes from the prompt; its *cost* comes from more output tokens, plausibly
  because the model must do the reconstruction work in the answer.

## The semantic candidate (E23 item 3)

A readable defaults-and-exceptions rendering (`scripts/semantic_offu.py`) was tested against
CIC and OFFU V2. It is **not adopted**: semantic−cic +0.000/−0.021 and semantic−offu_v2
+0.000/−0.062 on accuracy, while costing **+235 [+11,+490]** (deepseek) and **+517 [+9,+1,119]**
(qwen) more tokens per matched success. Being easier for a human to read does not make it easier
for a model to answer.

## Proposed next phase (not implemented)

**Reasoning-aware codec selector.** E20 gives the ingredients: per-primitive failure
probabilities conditioned on question category (`deflt` ≈ 0.03; `seq` ≈ 0.35; `rle`/`delta`
≈ 0.55–0.58), and a payload-token model. A selector would choose, per column and per question
category, between CIC's implicit modes and explicit ones (e.g. use `deflt`/`dict`/`seq`, avoid
`delta`/`rle` for counting/delta questions; fall back to typed CSV segments where implicit
modes are risky). The hypothesis to test is whether such a hybrid beats both CIC and CSV on
accuracy *and* tokens per success. It must be evaluated on new independent data; this
requires, per the brief, a new frozen protocol. We do not implement it here.

## Honest summary

- Publishable/usable today: the compression library, the benchmark (A), and a
  *conditional* efficiency claim: on default-exceptions tables CIC is 5–6k tokens cheaper per
  matched success with a small accuracy difference that is **not shown to be within a 1–3 pp
  margin** (E23).
- Not supported: that CIC improves comprehension or is a general efficiency upgrade (B is
  conditional; C/D/E are not supported as stated).
- The scientifically interesting result is negative and specific: **implicit reconstruction
  primitives (delta, RLE) cost accuracy on the same information, while explicit
  defaults-with-exceptions do not.** That is worth a follow-up, not a discovery claim.
- Limitations: two relay endpoints with unverified model identities (a qwen probe mentioned a
  "system message", so serving prompts may differ across models); failed-request usage missing
  (token totals are lower bounds); synthetic tables; one instruction template; qwen saturates
  on four of seven E23 representations, so its magnitudes are not identified.
