# Codecs

Entropy42 ships several lossless codecs for flat scalar tables. They are split into
**supported** (evaluated in the benchmark suite and exposed by the selector) and
**experimental** (available but not evaluated at the same level).

## Supported codecs

These three are the selector's candidates. Each has been evaluated in E20--E24 and passes
the property-based round-trip suite.

### Typed CSV (`csv`)

A row-oriented delimited encoding with a typed header. Removes JSON's per-object key slots,
quotes, braces and commas. On random tables this achieves 0.44--0.60 of minified-JSON token
count. It is the default fallback when no other representation beats it on token cost.

**Strengths:** simple, fast, robust on all table types.
**Weaknesses:** does not compress redundant columns beyond header removal.

### OFFU V2 (`offu_v2`)

A token-aware defaults-and-exceptions encoding. For each column, if a dominant value exists,
it is stated once as a default and only deviations are listed. The codec greedily selects
which columns to default based on measured cl100k token cost, with per-column exception
ranges. A short legend explains the decoder.

On default-heavy tables (e.g. a `status` column where 95% of rows are "active"), OFFU V2 can
reduce payload tokens by 50% or more. On tables with no dominant default, it falls back to
a compact row format that is slightly heavier than plain CSV.

**Strengths:** best token savings on default-structured tables; the only representation
that beats typed CSV on cost per correct answer (E24-B).
**Weaknesses:** loses to CSV on linear-walk or incompressible tables; requires a legend
(~43 tokens) that is amortised only with reuse.

### Minified JSON (`json`)

`json.dumps(data, separators=(',', ':'))` -- the strongest zero-cost baseline. Every ratio in
the project is reported against minified JSON, not pretty JSON.

**Strengths:** universal, no legend, no schema assumptions.
**Weaknesses:** 1.8--2.7x more tokens than CSV on typical tables.

## Experimental codecs

These codecs are available but are **not** selector candidates. They have not been evaluated
at the scale of the supported set and may behave unexpectedly.

### CIC (`cic`)

A per-column compression framework that selects among modes: raw, const, dict, rle, deflt,
delta, dadelta, seq. Achieves the smallest payload on most table families (E17: mean 0.322
of minified JSON) but loses accuracy on delta-reconstruction and RLE counting questions
(E20, E22). Not exposed by the selector because its implicit primitives cost accuracy.

### OFFU V3 (`offu_v3`)

An extension of OFFU V2 with explicit row-id columns. Tested in E15: +12 tokens on the test
set, no measured comprehension gain. Available for research but not recommended.

### Delta (`delta`)

Column-wise delta encoding for monotone integer columns. Effective on logs and linear walks
(0.45 of minified JSON on event_log) but the model must reconstruct cumulative chains, which
costs accuracy (E20: delta failure rate 0.58).

### Dict (`dict`)

Tokenizer-aware symbol substitution for repeated long strings. Pays only where long strings
repeat (E1: 0.472 on agent_state, no gain on short strings).

### RLE (`rle`)

Row-level run-length encoding. Identical to compact_table on all tested datasets because
row-level runs do not occur in typical tables (id and timestamp columns change every row).
Structurally limited (F1 in FAILURES.md).

### Compact (`compact`)

A row-oriented compact table format without typing. Slightly heavier than typed CSV because
it does not exploit type information.

## Why the E24-B hybrid/numerical variants are not exposed

E24-B tested composed hybrid OFFU, inverted dictionaries, grouped ranges, semantic references,
explicit formulas, periodic anchors, independent offsets, frame-of-reference, and
formula-plus-residual. **None of these beat typed CSV on cost per correct answer**, and
several lost accuracy badly (offsets 0/8, for8 3/8, hybrid 9/24).

The reasons:

1. **Reconstruction cost lands in output tokens.** Every variant that removed column data
   from the prompt forced the model to rebuild it, adding 400--1,600 output tokens per trial.
   At realistic output/input price ratios (r >= 5), this outweighs the input saving.
2. **Per-column evidence does not compose.** The hybrid, built from individually supported
   primitives, answered 9/24 because it omitted every column at once. Row alignment, not
   compression, carries comprehension (E24-A).
3. **Implicit streams are not readable.** Delta, RLE, offsets and frame-of-reference require
   the model to track a reconstruction chain across rows. Models mis-read differences as
   values and lose the anchor.

These findings are documented in `reports/E24B_PRIMITIVES.md` and
`reports/RESEARCH_DECISION.md`. The variants remain in the codebase for research
reproducibility but are not part of the public API or the selector.