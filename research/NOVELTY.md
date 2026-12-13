# Novelty Assessment

**Current position: the project claims no new algorithm.** Everything implemented here is a
composition of known ideas — delimited serialization, run-length and delta coding, dictionary
substitution, and defaults-and-exceptions rules — combined with measurement discipline. Per
the brief's rule 6 ("Do not claim novelty merely because existing techniques have been
combined"), recombination alone is not a contribution.

What may become a contribution is **empirical and methodological**: a tokenizer-measured,
fidelity-verified characterisation of what happens when the same structured information is
offered to an LLM in different lossless forms, including the comprehension test that the
literature we could verify does not contain.

---

## Candidate contribution N1 — A fidelity-verified, tokenizer-measured comparison of lossless structured encodings

**What it is.** A codec suite with exact round-trip verification at scale (280 cells across
seven datasets and four encodings, zero failures; property tests over adversarial strings),
legend/dictionary overhead counted separately, and a decomposition of *where* the savings come
from (repeated keys vs separators) rather than an unanalysed "punctuation" story.
**Closest prior art.** **JTON / Zen Grid** (arXiv:2604.05865) already publishes header-factored
tabular encoding with token counts and an accuracy measurement; **Notation Matters**
(arXiv:2605.29676) benchmarks token-optimized formats in agentic loops and finds 9–14pp
accuracy costs; Singh & Strouse (arXiv:2402.14903) shows tokenization mechanics change
reasoning. No verified paper reports a *tokenizer-by-tokenizer* matrix with round-trip
verification and a redundancy-controlled dataset set.
**What would establish it.** The measurement itself, on real data, with negative controls, plus
the decomposition result — published as an empirical characterisation, explicitly building on
JTON rather than claiming the format.
**What would undermine it.** JTON + Notation Matters together may already cover most of the
practical ground; if so, this contribution reduces to a replication with better fidelity checks.
That is a legitimate but small result, and it should be described as such.

## Candidate contribution N2 — Comprehension of defaults-and-exceptions representations

**What it is.** A study of whether models can answer count/lookup questions over a rule plus
exceptions, compared with row listings at equal information — with and without a legend.
**Closest prior art.** Rule induction (Ripple-Down Rules) is classical but not used as an LLM
input format; JTON studies tabular encoding but not defaults-and-exceptions; Notation Matters
shows format can cost 9–14pp in agentic tool use, which sets the risk. No verified work tests
rule comprehension directly.
**What would establish it.** A measured accuracy difference (or its absence) with deterministic
checkers, across at least two model families — the project's E3/E4. The real-data result that
OFFU is the *smallest* encoding on Bank Marketing (0.419–0.449 of minified, below Dict) makes
this test more consequential than it was on synthetic data: the representation that saves most
is also the one whose readability is least known.
**What would undermine it.** Models trivially solve both formats equally, making the finding
"format doesn't matter" — still publishable as a negative but far less interesting.

## Candidate contribution N3 — Documented negatives

**What it is.** Row-level RLE as a false baseline for logs; OFFU's failure outside redundancy;
the incompressible floor; the grammar-ambiguity lesson.
**Closest prior art.** Negative results are rarely published in this area.
**What would undermine it.** None; negatives are true or false independent of fashion. Their
value depends on being measured, which they are.

## Candidate contribution N4 — Task-equivalence as an operational compression gate

**What it is.** Turning Proposition 1 (compression licensed per query set) into an engineering
rule: refuse lossless compression claims beyond the guarantee, require decompression paths,
and test query-aware versus query-agnostic codecs.
**Closest prior art.** Rate–distortion theory and MDL provide the mathematics; the operational
framing for LLM prompts is not something we could verify in the literature.
**What would undermine it.** If the empirical margin (RQ6) is ~0, the formalisation is correct
but practically vacuous.

---

## What the project must never claim

- That OFFU is a novel representation. It is a text grammar for defaults-and-exceptions.
- That token reduction proves the representation is "understood".
- That synthetic ratios generalise to real data (they may overstate: our generators have short
  descriptions; see `THEORETICAL_LIMITS.md` §7).
- That the codecs beat LLMLingua on prose, or Gist/ICAE/500xCompressor on ratio. They do not
  compete on those problems; they compete on lossless, zero-training, portable encoding.
- That any of this is validated on models before E3 exists. It is not.

---

## Phase IX revision (2026-12-11): what is already covered by others

After verifying XRON, ctxfold and six papers (see PRIOR_ART §9), the following are **not**
contributions and must not be claimed:

| Claim | Prior art that already establishes it |
|---|---|
| Compression-induced completion-token overhead | ctxfold docs (measured, cross-model); Perplexity Paradox |
| Token savings cost accuracy on comprehension | Notation Matters (9–14 pp); our E20 replicates it |
| Adaptive/task-aware format selection | AFS-TU (title; unverified), Perplexity Paradox TAAC, Graph Serializations' "dynamic orchestration" |
| Dictionary/columnar/delta/RLE compression | XRON (nine layers), ctxfold, JTON, TOON |
| Format choice changes reasoning accuracy | Graph Serializations (15 formats) |
| Query-agnostic compression is inefficient | Fundamental Limits of Prompt Compression (rate–distortion) |

### What remains plausibly ours (to be tested, not asserted)

**N3. Per-primitive causal comprehension effects, measured by controlled intervention within a
single representation.** The verified literature compares *whole formats* (JSON vs TOON vs TRON;
15 graph serializations). It does not isolate *individual encoding transformations* holding all
other columns, the legend, the dataset and the question fixed. Our design (Phase IX §4) changes
exactly one column's mode per contrast (delta↔absolute, RLE↔explicit, deflt↔explicit, dict↔
semantic, seq↔explicit, positional↔id references) and measures paired E2E differences. If those
effects replicate, that is a mechanistic result about *why* formats differ, not just *that* they do.

**N4. A reliability predictor that needs no extra inference call.** Graph Serializations selects
per query but relies on evaluating formats; Perplexity Paradox uses a task-aware compressor.
Whether cheap, structural features of the *encoded payload* (delta chain length, RLE segment
count, exception density, positional-reference count) predict comprehension failure across
unseen datasets and models — without calling the model — is an open, testable question. It is
only interesting if it generalizes out-of-distribution; we test that explicitly.

**N5. Reconciling payload size and billed cost.** E20 shows the smallest payload is not the
cheapest at equal accuracy (OFFU V2 matches CIC's matched-case cost with a 2–4× larger prompt),
because small prompts buy longer outputs. A *resource* model (input price vs output price,
success probability) rather than a token model is the honest formulation. Yet rate–distortion
theory already warns that query-agnostic compression must retain information; we will frame N5
as an engineering consequence, not a theoretical novelty.

### Falsification conditions
- If the intervention effects are uniform across primitives (no per-mode differences), N3 dies.
- If representation features add no predictive value over dataset size + task type + model, N4 dies.
- If a fixed policy (e.g. always typed CSV) matches the selector on independent data, N5's
  practical value dies.
