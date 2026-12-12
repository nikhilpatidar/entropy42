# Research Gaps and Falsifiable Questions

Each gap below is stated as *what is not known*, with the evidence that it is unknown (so a
future reader can check whether someone has since filled it) and the experiment that would
fill it. The questions are falsifiable: each names a prediction and the observation that
would refute it.

---

## G1. No tokenizer-measured head-to-head between lossless structured encodings, with comprehension

**Status of knowledge.** The verified literature in `LITERATURE_REVIEW.md` contains no
measurement of token counts for the same records in JSON vs CSV vs rule forms, and no
comprehension comparison at equal information. We searched for such a measurement and found
none (search was limited — see the literature review's protocol note). Our own E1 now
supplies the token side; the comprehension side is unmeasured.

**Why it matters.** If CSV-like encodings already capture the token win (E1 suggests they
capture most of it), then the interesting contribution is not "compact formats save tokens"
but "compact formats preserve accuracy" — a claim that can only be tested against a model.

**Experiment.** E3 (planned): identical records in minified JSON, CSV, compact table, and
OFFU; identical questions; accuracy measured with exact-match checkers; report token cost and
accuracy jointly, with the Pareto frontier.

---

## G2. Whether an LLM can reason over a *rule* (defaults + exceptions) as well as over rows

**Status of knowledge.** No verified work tests comprehension of defaults-and-exceptions
encodings by LLMs. Rule induction is a classical expert-systems topic; using rules as an
*LLM input format* appears untested.

**Why it matters.** OFFU's 81x token win is worthless if the model cannot count exceptions or
map an exception to its user id. This is the central empirical bet of Approach A.

**Prediction.** Accuracy on exception-counting and id-lookup questions is within 5 percentage
points of the row-based formats, and improves when the 43-token legend is included.

**Refutation.** Any question class where OFFU is >5pp worse at equal information, or where
removing the legend does not change accuracy (which would suggest models ignore the rule
and guess).

---

## G3. The density–comprehension curve is unmeasured

**Status of knowledge.** No study we could verify plots accuracy against tokens-per-row or
tokens-per-fact for structured data. LLMLingua-style work varies compression ratio, but on
prose, with lossy deletion, and reported as benchmark averages.

**Why it matters.** Every compression method implies a trade-off curve; without it, "50%
fewer tokens" says nothing about whether the model is still reading.

**Experiment.** Build representations at graded density (raw → minified → CSV → packed), hold
information constant, and measure per-question accuracy. If accuracy is flat until a
breakpoint, that breakpoint is the useful deliverable ("you can pack to ~X tokens/row
without loss").

---

## G4. Encoder, dictionary and legend overhead are usually not reported

**Status of knowledge.** LLMLingua-2 reports latency but the verified abstracts do not report
encoder compute in token-equivalent terms; learned methods report parameter counts, not
amortised prompt cost. OFFU's legend is 43 tokens (cl100k) and any shared decoder must be
counted.

**Why it matters.** A codec whose legend costs 43 tokens is a net loss on small documents. The
break-even size is a computable, reportable number, and the project should report it for every
codec.

**Experiment.** E1 already records `legend_tokens` separately; extend the analysis to report
break-even row counts (legend cost ÷ per-row savings) per codec per dataset.

---

## G5. Task-equivalence ("how much compression does this question set license?") is not operationalised

**Status of knowledge.** The formal idea (drop everything not needed to answer Q) is
standard in rate-distortion and MDL framing, but we found no engineering treatment that
constructs Q-specific compressions and measures the resulting accuracy. The theory is in
`THEORETICAL_LIMITS.md`; the empirical analogue is missing.

**Why it matters.** It predicts that the *same* document compresses differently depending on
the query set — and that a compressor that ignores Q (like OFFU) must lose to a Q-aware one on
narrow Q. It also gives a principled answer to "when should the system refuse to compress".

**Experiment.** For one document, define Q_broad (all values retrievable — lossless required)
and Q_narrow (five aggregate questions). Construct (i) a lossless codec and (ii) a Q_narrow
codec that keeps only aggregates. Measure tokens and Q_narrow accuracy. The theory predicts
(ii) is much smaller and equally accurate *on Q_narrow* while failing on Q_broad.

---

## G6. Cross-tokenizer robustness is asserted, not measured

**Status of knowledge.** We found no study comparing how the *same* compact representation
performs under different tokenizers. Our E1 shows the ratio is stable across gpt2/p50k/
cl100k/o200k (spread ≈0.01–0.09), but OpenAI encodings are related; Llama/Qwen tokenizers are
untested (we have no local tokenizer files).

**Why it matters.** "Works across tokenizers" is one of the brief's target properties and is
currently supported only by a related-family test.

**Experiment.** Install tokenizer files for one Llama-family and one Qwen-family model (needs
network + licensing check) and rerun E1. Until then, every claim is scoped to OpenAI
encodings.

---

## G7. Negative results are scarce

**Status of knowledge.** Compression papers report wins; failed codecs vanish. We have
already produced three negatives worth recording (row-level RLE on logs; OFFU on
non-redundant data; the incompressible floor).

**Why it matters.** The brief explicitly values "strong evidence that a seemingly promising
approach does not work". A well-documented negative is a publishable unit here.

**Experiment.** `FAILURES.md` is maintained as a first-class artefact; every codec gets a
result even where the result is "no gain".

---

## Falsifiable research questions

**RQ1 (baseline realism).** *On structured records, does any lossless text representation
beat CSV by more than 10% in tokens while preserving answers?*
- Prediction: only rule/dictionary forms on redundant data; not on random data.
- Falsified if: no codec beats CSV by >10% on any family except the redundant one (then the
  contribution is "CSV is near-optimal lossless", which is itself useful).

**RQ2 (rule comprehension).** *Can a current LLM answer exception-counting and id-lookup
questions from a defaults-and-exceptions representation at ≥95% of its row-format accuracy?*
- Falsified by: <90% relative accuracy on either question class.

**RQ3 (density).** *Is there a tokens-per-row threshold below which structured-data accuracy
collapses, and is it tokenizer-independent?*
- Prediction: a breakpoint exists and is driven by whether each row remains parseable.
- Falsified by: accuracy approximately constant across all densities (then density does not
  matter, and the token win is free).

**RQ4 (legend).** *Does removing the decoder legend change comprehension?*
- Prediction: no change for models ≥10B or current frontier models on simple grammars;
  a change for small models.
- Falsified by: no difference at any model size (models infer the grammar) or a difference
  at frontier size (then legends are mandatory overhead and must always be counted).

**RQ5 (format tax at equal information).** *At identical token counts, does JSON vs CSV vs
OFFU change accuracy?*
- This isolates syntax effects from length effects. Prediction: little difference, which
  would mean all the earlier format wins are pure length wins.
- Falsified by: a measurable format tax, which would be a novel and practically important
  finding.

**RQ6 (task-aware bounds).** *Does a Q_narrow-specific compression achieve lower token counts
at equal Q_narrow accuracy than any Q-agnostic lossless codec, by a margin predicted by the
task-equivalence entropy?*
- Falsified by: no gain, or a gain with accuracy loss (then the theory's idealisation is
  too optimistic).

**RQ7 (encoder cost).** *Is the break-even document size for OFFU (legend + header) below the
typical prompt size used in practice?*
- Computable offline from E1; falsified by: break-even larger than the documents where the
  codec is meant to be used.

---

## Priority

1. **RQ2 + E3** — the central comprehension bet; requires model budget.
2. **RQ5** — cheap to run once E3 exists, and isolates the most citable effect.
3. **RQ7** — free from existing data; add to analysis now.
4. **RQ3/RQ4** — follow from E3's data if the harness records density per condition.
5. **RQ6** — theory-driven, needs a Q-aware codec implementation.
6. **RQ1** — mostly answered by E1 for tabular data; extend to non-tabular documents.
7. **G6** — blocked on tokenizer availability; document the blocker.
