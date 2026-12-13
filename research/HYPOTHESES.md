# Hypotheses and Status

Statuses: **SUPPORTED** (evidence in E-numbered experiment, scope stated), **REFUTED**,
**PARTIAL**, **UNTESTED** (needs model budget or unavailable resource), **OPEN**.

Every status links to the experiment registry (`EXPERIMENTS.md`) and the result artefacts.
Evidence is currently from synthetic data and OpenAI tokenizers only unless stated.

---

## H1 — For structured records, JSON punctuation and formatting dominate the token count
**Prediction.** Minifying JSON is a large win; replacing JSON syntax with a delimited table
form cuts tokens much further on random (non-redundant) tables.
**Test.** E1: ratio of payload tokens to minified-JSON tokens, four encodings, six families.
**Result.** SUPPORTED. Pretty JSON costs 1.33–2.75x minified; CSV 0.44–0.60, compact table
0.50–0.60, typed CSV ≈ CSV on random tables. Direction identical across gpt2, p50k, cl100k,
o200k.
**Scope.** Tables of scalars; prose not tested. This is a *format* gain, not a new algorithm.

## H2 — A defaults-plus-exceptions representation collapses redundant tables
**Prediction.** When one value per column covers ≥85% of rows, describing the rule and listing
exceptions uses far fewer tokens than listing rows, even after paying for a legend.
**Test.** E1, `users_defaults` (1000 rows, 12 exceptions); E7, real Bank Marketing (2,000 rows,
429 exceptions at 85% coverage / 68 at 95%).
**Result.** SUPPORTED. Synthetic: 198 tokens (cl100k) / 199 (o200k) / 220 (gpt2, p50k) versus
16,008 / 16,008 / 16,196 / 16,196 minified → 0.012–0.014. Real: 108,988 (cl100k, 0.449),
109,868 (o200k, 0.446), 115,319 (gpt2/p50k, 0.419) versus 242,838–275,126 minified — the
smallest encoding tested, ahead of Dict (110,412, 0.455) and CSV (113,787, 0.469). Coverage
95% is worse on real data (116,831, 0.481) because it drops the `poutcome` default and
re-lists it per row.
**Scope.** Comprehension of the representation is UNTESTED (H7). The real-data win is modest
(≈5% below CSV) rather than 81x; the synthetic figure is an upper bound set by generator
redundancy (see `THEORETICAL_LIMITS.md` §7).

## H3 — On incompressible data, no lossless codec can do much better than removing syntax
**Prediction.** Ratio floors near 0.8 for random identifiers.
**Test.** E1, `incompressible` (200 rows, random 24-char identifiers).
**Result.** SUPPORTED. 0.815–0.843 across encodings and codecs; the residual gain is header and
punctuation removal. Consistent with Prop. 3 in `THEORETICAL_LIMITS.md`.

## H4 — Row-level RLE is nearly useless when any column varies within a run
**Prediction.** A log with status runs but varying id/timestamps will not compress under
row-level RLE.
**Test.** E1, `event_log` (400 rows, runs of 3–9 identical statuses).
**Result.** SUPPORTED (negative result). RLE = 0.601, identical to `compact_table`, because no
two consecutive rows are equal. Column-wise Delta (id, t) reaches 0.452.
**Implication.** RLE must be applied per column and only where values repeat; the naive
row-run baseline is a trap. Recorded in `FAILURES.md`.

## H5 — Monotone integer columns with a small difference alphabet compress well by delta
**Prediction.** Timestamp/id columns cut substantially.
**Test.** E1, `event_log` and `users_defaults` id columns.
**Result.** SUPPORTED. `event_log` 0.452 (cl100k/o200k) / 0.469 (gpt2/p50k); `users_defaults`
0.438 / 0.496.

## H6 — Symbol substitution pays only when long strings repeat
**Prediction.** Gain on repeated long tool names/targets; no gain on short categories.
**Test.** E1, `agent_state` vs `cat_lookup`.
**Result.** SUPPORTED. `agent_state` 0.472–0.536 (vs CSV 0.574–0.680, i.e. ~18–21% fewer
tokens); `cat_lookup` identical to CSV (0.524–0.568). The cost-aware selector correctly
declined to substitute short values.

## H7 — LLMs answer exception-count and id-lookup questions from OFFU as accurately as from rows
**Prediction.** Within 5 percentage points of CSV/minified JSON at equal information.
**Test.** E3 (planned) with deterministic checkers over `users_defaults` queries.
**Status.** UNTESTED — requires model budget; no budget has been authorised for external API
use. The harness and prompts are the next deliverable; results will be reported even if the
hypothesis is refuted.

## H8 — The decoder legend is needed
**Prediction.** Removing the 43-token legend lowers accuracy for small models, not for frontier
models.
**Test.** E4 (planned) — legend on/off ablation on E3 prompts.
**Status.** UNTESTED.

## H9 — There is a "format tax": at equal token counts, format changes accuracy
**Prediction.** Small or none for simple tabular formats; possibly larger for rule formats.
**Prior evidence (verified).** Notation Matters (arXiv:2605.29676) measures TRON at up to −27%
tokens with accuracy "within 14pp" of JSON and TOON at up to −18% with "a similar 9pp" cost in
agentic tool-use benchmarks, while JTON (arXiv:2604.05865) reports +0.3pp on comprehension
tests — i.e. the tax is real in some settings and absent in others. This raises the prior that
our formats will cost accuracy in *multi-turn, tool-output* conditions and may be neutral in
*single-shot comprehension* conditions.
**Test.** E5 (planned): same records padded/truncated to matched token counts across formats;
E3 measures the accuracy axis directly.
**Status.** PARTIALLY SUPPORTED (prior literature) / UNTESTED for our codecs. If any tax exists
for our formats, it must be reported with the class of questions it affects.

## H10 — There is a token-density threshold below which structured-data accuracy collapses
**Prediction.** A breakpoint governed by per-row parseability.
**Test.** E5 (planned density sweep).
**Status.** UNTESTED.

## H11 — Token wins are robust across tokenizer families
**Prediction.** Ratio changes by ≤10% across tokenizers.
**Test.** E1 with four OpenAI encodings.
**Result.** PARTIAL. Within OpenAI encodings, spread is ≤0.09 (worst: `agent_state` CSV 0.574
cl100k vs 0.680 gpt2/p50k). Non-OpenAI tokenizers untested (no local tokenizer files; blocker
documented).

## H12 — Query-aware compression beats query-agnostic lossless codecs on narrow query sets
**Prediction.** By an amount predicted by task-equivalence entropy (Prop. 1).
**Test.** E6 (planned): aggregate-only codec vs lossless codec on five aggregate queries.
**Status.** UNTESTED; the theory is [proved], the empirical margin is not.

## H13 — The OFFU representation survives a round-trip exactly
**Prediction.** Yes, for homogeneous columns and contiguous ids; refusal otherwise.
**Test.** Property-based tests (300 Hypothesis examples × 8 codec configs, adversarial strings)
and E1 round-trip audit (240 cells, 0 failures).
**Result.** SUPPORTED within scope; mixed-typed columns are refused by design (documented).

---

## Summary board

| Hypothesis | Status | Evidence |
|---|---|---|
| H1 JSON syntax dominates tokens | SUPPORTED | E1 |
| H2 OFFU collapses redundant tables | SUPPORTED (tokens) | E1 |
| H3 incompressible floor | SUPPORTED | E1 |
| H4 row RLE fails on logs | SUPPORTED (negative) | E1 |
| H5 delta on monotone ints | SUPPORTED | E1 |
| H6 dict needs long repeats | SUPPORTED | E1 |
| H7 OFFU comprehension | UNTESTED | E3 planned |
| H8 legend needed | UNTESTED | E4 planned |
| H9 format tax | UNTESTED | E5 planned |
| H10 density breakpoint | UNTESTED | E5 planned |
| H11 cross-tokenizer robustness | PARTIAL (OpenAI only) | E1 |
| H12 query-aware beats agnostic | UNTESTED (theory proved) | E6 planned |
| H13 OFFU round-trip | SUPPORTED (scoped) | E2, E1 |

No hypothesis is retired; untested ones stay listed until run or explicitly abandoned with a
reason.
