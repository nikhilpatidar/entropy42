# Frozen evaluation protocol — Entropy42 comprehension study (Phase VIII)

Frozen before any live pilot call is issued. All artefacts and commands reference this file.

## Design

- Unit of analysis: an independent (dataset instance, question) **case**. Every case is
  generated from its own independently seeded table. Cases are never shared across conditions:
  each case is asked under every representation, so comparisons are paired within a case, but
  no two cases draw on the same table.
- Splits are disjoint by seed and by family configuration:
  - **development** (`--split dev`): used only for pilot, prompt/legend calibration, output
    budget, harness debugging. Answers here are never used to choose formats.
  - **held-out** (`--split test`): frozen; run once after the protocol is stable.
- Execution order: all (case x representation) tasks are shuffled with seed 2028 and
  interleaved across representations. Model parameters are identical for every representation
  of a case (same temperature 0, same max_tokens for the whole batch).

## Representations (identical information, lossless, round-trip verified at encode time)

1. `json`  — minified JSON
2. `csv`   — typed CSV (`col:type` header)
3. `toon`  — TOON 1.2.0 with a full legend
4. `jton`  — JTON 1.0.3 Zen Grid with the library's own `format_hint`
5. `onto`  — ONTO reference (commit ea168805) with a full legend
6. `offu_v2` — OFFU V2 with a full legend
7. `cic`   — CIC with a full grammar legend

Every legend is shown in every prompt (never abbreviated), and legend tokens are counted in the
prompt cost. CIC's legend explicitly documents: percent-encoding and the `~` marker, dictionary
`words#indices` with 1-based indices, `deflt` default + 1-based row positions, row ordering,
`seq start,step`, `delta` first-absolute-then-differences, `dadeltaK` k-row absolute anchors,
type annotations, and that every column reconstructs exactly `n` values independently
(columns align by row index).

CIC dictionary words will be emitted **un-percent-encoded** (plain JSON scalar text) so that a
reader sees real values; decoding gains an explicit flag to match. This is a readability fix,
never a change in information, and it is verified by round-trip on every case.

## Questions

Per table: 10 deterministic questions spanning exact retrieval, counting, multi-condition
filtering, numerical aggregation, default-exception reasoning, intersecting exception sets,
arithmetic-sequence reasoning, delta reconstruction, cross-column relationships and negative
conditions. Dataset families rotate table shapes (user defaults, event log, catalogue, numeric
grid, agent state) so no single table's structure dominates.

Ground truth is computed from rows; answers are never placed in the representation or in the
question; an audit asserts the answer string is absent after `</data>` and absent from the
question text.

## Scoring and outcomes

- Conditional accuracy: correct answers among trials that returned a non-truncated,
  non-errored response and contained parseable `ANSWER:`.
- End-to-end success: correct AND non-truncated AND non-errored, over all scheduled trials.
- Truncations and errors count against end-to-end success, never as wrong answers.
- No selective retry of wrong answers. Infrastructure retries are those already inside the
  client (HTTP 429/5xx), recorded in the ledger.

## Statistics

- Primary comparison: CIC vs the strongest external representation on payload (ONTO on
  synthetic tables), and CIC vs CSV (conventional baseline).
- Paired McNemar exact test and bootstrap accuracy-difference CIs, **clustered by case**
  (one case = one table, so correlated questions within a table are not independent samples;
  the cluster bootstrap resamples cases).
- Sample size: justified from the pilot's discordance rates for a prespecified practical
  margin of +0.10 absolute accuracy, at 80% power, two-sided alpha 0.05 (paired design). If
  the available query budget cannot reach that N, the study is reported as **exploratory**.

## Integrity

- Credentials never logged. No purchases, no account changes. Provider limits respected.
- Raw trials, ledger and checkpoint written per trial; resumable by checkpoint id.
