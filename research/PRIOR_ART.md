# Prior Art and Competing Approaches

This document classifies the space of methods that reduce the information an LLM consumes
or change its encoding, and states for each what it wins at, what it costs, and how it
relates to Entropy42's experiments. Verification status follows
`LITERATURE_REVIEW.md`: papers marked *(verified)* were confirmed by fetching the arXiv page
in this session; everything else is marked *(not verified here)* and is not used to
support claims. Standard tools and textbook results are labelled as such.

---

## 1. The design space

Three independent axes matter, and most confusion in this area comes from conflating them:

| Axis | Options | Consequence |
|---|---|---|
| **What is discarded** | nothing (lossless) / syntax only / semantics (lossy) | determines whether answers can change |
| **Who does the work** | pure transform / trained encoder / the target LLM itself | determines cost, portability, retraining |
| **Where the information ends up** | text tokens / soft vectors / KV cache / pointer to a store | determines comparability with token counts |

Entropy42 deliberately occupies the corner *(lossless, pure transform, text tokens)* because
that is the only corner where (a) token counts are a fair measure, (b) no retraining is
needed, and (c) reconstruction can be exact. Every method below is located on these axes.

---

## 2. Byte-level general-purpose compression
**Tools**: DEFLATE/gzip, Zstandard, Brotli, LZMA/xz (standard tools; not literature-verified
here).

- **Wins**: 2–10x on redundant text with mature, fast implementations.
- **Costs**: output is binary; an LLM cannot read it without a decompressor, so it buys
  *storage and transfer* savings, not prompt savings. Cost must be amortised where the same
  prefix is reused (e.g. a system prompt) via a decompression tool call.
- **Relation**: included only as a storage baseline; excluded from prompt-token comparisons.
  Any claim that binary saves prompt tokens must show the model reading binary, which the
  brief forbids us from assuming.

## 3. Trained soft-token compression
**Methods**: Gist Tokens *(verified)*, AutoCompressors *(verified)*, ICAE *(verified)*,
500xCompressor *(verified)*.

- **Wins**: the highest ratios known — 26x (Gist), 4x (ICAE), 6x–480x (500xCompressor).
- **Costs**: requires fine-tuning or adapter training per model; the compressed form is not a
  string, so it cannot be inspected, transferred across architectures, or counted in a
  tokenizer-shared way. 500xCompressor retains only 62.26–72.89% of capability at extreme
  ratios (verified from abstract).
- **Relation**: this is the **ceiling** for "how few tokens can carry this information when
  retraining is allowed". Our no-retraining methods must be compared on *cost-adjusted*
  value, not raw ratio: a 4x lossless ratio with zero training cost may be worth more than a
  20x ratio that requires a new adapter per model.

## 4. Lossy text compression
**Methods**: LLMLingua *(verified)*, LLMLingua-2 *(verified)*, LongLLMLingua *(verified)*,
Selective Context *(verified)*.

- **Wins**: 2–20x on natural-language prompts with modest benchmark degradation; LLMLingua-2
  is 3x–6x faster than prior methods and gives 1.6x–2.9x end-to-end latency reduction.
- **Costs**: lossy by construction; requires a scoring model at encode time (LLMLingua uses
  a causal LM; LLMLingua-2 trains an encoder); results are query- and benchmark-dependent;
  Selective Context reports explicit degradation (.023 BERTscore, .038 faithfulness),
  which is the honest way to present such methods.
- **Relation**: the **strongest prompt-compression baseline for prose**. Our comparison must
  include the encoder's cost and must not claim superiority on a benchmark where the
  compression deletes information our lossless codecs preserve.

## 5. Retrieval instead of compression
**Methods**: RAG pipelines generally; "Lost in the Middle" *(verified)* is the key behavioural
result.

- **Wins**: no information destroyed; scales to corpora larger than any context.
- **Costs**: requires a query before you know what to fetch; multiple rounds for multi-hop
  questions; retrieval errors are unrecoverable; chunking decisions leak into results.
- **Relation**: the fair alternative for *large* corpora. For a fixed document that must be
  in context, retrieval is not an alternative — that is the regime this project targets.
  Lost in the Middle also warns that *position* affects use of information, which is why we
  measure accuracy rather than infer it from content.

## 6. Structured serialization (lossless, zero training)
**Methods**: JSON (pretty and minified), CSV/TSV, "compact" header-tagged tables, YAML, TOML,
and schema-based binary formats (protobuf/MessagePack/CBOR — binary variants not LLM-readable).
**Published instances**: JTON's "Zen Grid" *(verified)* is a JSON-superset tabular encoding
that factors column headers into one row and semicolon-separates values — it reports 15–60%
token reduction vs compact JSON (28.5% average) and a +0.3pp accuracy delta over JSON on
comprehension tests with 10 LLMs. This is **the closest published work to this project's
`CompactTable`**, and it predates it.

- **Wins**: lossless for values (types aside), no model in the loop, works on any tokenizer,
  trivially decodable by the host, and — per Experiment E1 — **39–56% fewer tokens than minified
  JSON on random tables** across four tokenizer encodings (CSV 0.438–0.818; compact 0.501–0.843).
  On the real Bank Marketing table: CSV 0.462–0.469, compact 0.475–0.498.
- **Costs**: only applies to tabular/repeated-key data; the header and type tags are overhead
  that does not amortise for very small tables; CSV loses types unless declared. And per
  Notation Matters *(verified)*, compact formats in agentic loops can cost **9–14 percentage
  points** of accuracy (TRON up to −27% tokens at −14pp; TOON up to −18% at −9pp, plus
  multi-turn parsing failures, with JTON reporting the opposite sign) — so the accuracy axis is
  genuinely uncertain and must be measured per task.
- **Relation**: this is our **own honest baseline**, not a competitor to beat by rhetoric.
  E1 shows the win is real and tokenizer-robust, but it is a *format* win, and JTON shows it is
  not novel. The novelty question must be asked about what comes after it.

## 7. Rule-based / defaults-and-exceptions representations
**Methods**: rule induction in the expert-systems tradition (Ripple-Down Rules; decision
lists) *(not verified here)*; Entropy42's OFFU codec.

- **Wins**: on data where a rule covers many rows, the representation's size is governed by
  the number of *exceptions*, not the number of rows. E1 measures 198 tokens for a 1,000-row
  table that costs 16,008 as minified JSON (≈81x), including a counted 43-token legend.
- **Costs**: no benefit when no column has a dominant value (measured: ≈CSV cost on random
  tables, +19% on `agent_state` where no column reached 85% coverage); requires an
  unambiguous grammar; the model must understand the rule semantics, which is **not yet
  tested**.
- **Relation**: this is Approach A. The open scientific question is not whether it shrinks
  tokens (it demonstrably does on redundant data) but whether an LLM can *reason over the
  rule* as accurately as over the rows.

## 8. Symbolic/dictionary substitution
**Methods**: dictionary coding in classic compression; Entropy42's `DictCodec`.

- **Wins**: 21% reduction on `agent_state` (0.472 vs 0.588 for CSV) where long strings
  repeat; cost-aware symbol selection is implementable with a real tokenizer.
- **Costs**: symbol→meaning mapping is learned from the payload; opaque symbols may cost
  comprehension (untested); dictionary overhead must be paid.
- **Relation**: Approach B. Also the cleanest testbed for the "does an LLM understand a
  dictionary reference" question.

## 9. Executable/programmatic representations
**Methods**: program synthesis as compression (DreamCoder and the Hutter Prize tradition)
*(not verified here)*; code-as-specification.

- **Wins**: potentially unbounded ratios for generated data (an arithmetic progression of a
  million rows is a two-line rule).
- **Costs**: synthesising correct programs is hard; executing generated code requires a
  sandbox; a model reasoning about a *program* is a different capability from reading data.
- **Relation**: Approach D. We restrict ourselves to declarative encodings (ranges, deltas)
  that are safe to interpret by construction. Program synthesis proper is out of scope until
  the declarative case is characterized.

## 10. Latent / cache communication
**Methods**: DroidSpeak *(verified)*; activation-passing work *(not verified in this session —
see the unverified table in the literature review)*.

- **Wins**: near-zero token cost; DroidSpeak reports up to 4x throughput and ~3.1x faster
  prefill with negligible quality loss.
- **Costs**: requires shared architecture; not a portable representation; not inspectable;
  outside the "byte-identical text in, text out" contract most pipelines need.
- **Relation**: the strongest "different channel" alternative. It does not compete with our
  methods for the same problem (a portable, token-counted document representation), but it
  bounds how expensive text can be before a latent channel wins on cost.

---

## 11. Which baselines are actually strong, and what they force us to do

| Baseline | Why it is strong | What it forces |
|---|---|---|
| **Minified JSON** | universal, lossless, zero cost, exact | our ratios are computed against it; anything less than ~0.6 on tabular data is not interesting |
| **CSV / typed CSV** | already captures most of the structural win (0.44–0.60 of minified) | OFFU must beat CSV *substantially* on redundant data and must not lose on non-redundant data (or must be gated) |
| **JTON / Zen Grid** | published header-factored tabular encoding, +0.3pp accuracy | the compact-table idea is published; we cannot claim it |
| **TOON / TRON** | published agentic-format benchmarks showing 9–14pp accuracy costs | accuracy must be measured, not assumed from token savings |
| **Delta** | 45% of minified on monotone-int logs | rule codecs must beat it where appropriate, not just beat JSON |
| **Dict** | 47% on repetitive strings | symbolic encodings must justify their opacity |
| **LLMLingua-class** | 2–20x on prose, published | on prose, we cannot claim novelty; our scope is structured data |
| **Gist / ICAE / 500x** | 4–480x with training | sets the bar for "worth training a model" |
| **Summary (LLM)** | humans accept it; handles prose | must be counted with its own token cost and its own loss |

**Decision**: the project does not claim to beat LLMLingua on prose or Gist on ratio. Its
scope is *lossless, zero-training, cross-tokenizer representations of structured
information*, where the open question is whether the token wins survive contact with model
comprehension. That is a narrow claim, and the experiments are designed to test it rather
than to advertise ratios.

---

## 12. Relationship summary

| Method | Lossless | Training | Portable | Model-readable directly | Token win measured here |
|---|---|---|---|---|---|
| gzip/zstd | yes | no | yes | **no** (assumed) | n/a |
| Gist / ICAE / AutoCompressors | no | **yes** | no | via adapter | n/a |
| 500xCompressor | no | **yes** | partially | via special token | n/a |
| LLMLingua-family | no | encode-side model | yes | yes | n/a (prose) |
| Selective Context | no | encode-side model | yes | yes | n/a (prose) |
| Retrieval | yes | no | n/a | yes | not a compression |
| Minified JSON | yes | no | yes | yes | 1.000 (reference) |
| CSV / compact | values yes | no | yes | yes | **0.44–0.60** random tables |
| Delta | yes | no | yes | yes | **0.45** logs |
| Dict | yes | no | yes | yes | **0.47** repeated strings |
| OFFU | yes | no | yes | **untested** | **0.012** redundant tables |
| DroidSpeak | yes | no | no (shared arch) | n/a | n/a |

All "token win measured here" figures are from Experiment E1, synthetic data, OpenAI
tokenizer encodings only; exact numbers and result files are in `EXPERIMENTS.md`.

---

## 9. Close competitors identified in Phase IX (verified directly, 2026-12-11)

Verification method: repository READMEs and library APIs probed by installing and running the
code; paper abstracts fetched from arXiv. Springer DOI 10.1007/s44443-026-01081-y could not be
read (paywall/authorisation redirect) and is marked **unverified**.

### XRON (`xron-format`, MIT, JavaScript/Node ≥18) — installed and run
Nine layers: schema extraction, positional streaming, dictionary (`@D`), type encoding, column
templates (`@T`), substring dictionary (`@P`), delta (`+1`) and repeat (`~`), separator
reduction, tokenizer alignment. API `XRON.stringify(data,{level})` / `XRON.parse`.
**Measured on our datasets (cl100k payload tokens, round-trip checked):**
users_defaults 8,073 (CIC 120); event_log 3,687 (CIC 1,048); cat_lookup 4,380 (CIC 2,730);
numeric_grid 3,160 (CIC 2,217); agent_state 807 (CIC 489); incompressible 6,602 (CIC 5,888);
bank_marketing 106,702 at level 3 and **round-trip FAILED** there (levels 1–2 round-trip but
cost 134,079/140,985 vs CIC 35,892). XRON does not exploit defaults/rarity the way OFFU/CIC do;
on a default-heavy table it is ~67× larger than CIC. Its dictionary/delta layers overlap
structurally with CIC's `dict`, `delta`, column templates; no novelty claim is possible there.

### ctxfold (npm `ctxfold`, MIT, JS, zero deps) — installed and run
Lossless folding of flat JSON arrays, templated logs and CSV pipelines, with a printed legend,
`compress`/`decompress`/`profile`, round-trip verified before returning.
**Measured (cl100k):** users_defaults 6,130; event_log 4,268; cat_lookup 3,714; numeric_grid
2,989; agent_state 802; incompressible 6,472; bank 114,328 — all round-trip byte-exactly, all
larger than CIC. Its docs already report **completion-token overhead** (models spending
thousands of reasoning tokens to undo a 15–25% prompt saving) and **format-dependent
comprehension failures** (CSV folding 0/24 on gpt-4o-mini, 6–9/24 on gpt-4o). Therefore
compression-induced output overhead is **not our discovery**.

### Papers verified by abstract
- *Notation Matters* (arXiv:2605.29676, Kutschka & Geiger): TOON/TRON vs JSON in agentic loops,
  four benchmarks, five open models. TRON −27% tokens at ≤14 pp accuracy cost; TOON −18% at
  ~9 pp cost, with multi-turn cascade failures. **Establishes that token savings buy accuracy.**
- *Graph Serializations for Reasoning LLMs* (arXiv:2610.22734, Yu et al.): 15 graph formats,
  nine model configs; knowledge extraction format-insensitive, structural reasoning
  format-sensitive; optimal format varies by model/query/task → "dynamic orchestration
  decision". **Establishes format-choice-matters-for-reasoning**, but reports no token data.
- *Fundamental Limits of Prompt Compression* (arXiv:2407.15504, Nagle et al., NeurIPS'24):
  rate–distortion for black-box LLMs; query-aware compression is critical, large gap to
  optimal; query-agnostic compression must retain much more information to stay safe.
  **Bounds any query-independent selector: query-agnostic compression cannot in general be
  efficient.**
- *The Perplexity Paradox* (arXiv:2602.15843, Johnson): perplexity-guided compression prunes
  task-critical low-perplexity tokens; proposes Task-Aware Adaptive Compression (TAAC), 22%
  cost reduction at 96% quality. **Task-aware adaptive compression is pre-existing.**
- *Lossless Prompt Compression via Dictionary-Encoding and ICL* (arXiv:2604.13066, de Campos
  et al.): meta-token dictionary in-context, up to 80% ratio, exact match >0.99 on LogHub.
  **Dictionary encoding + in-context key learning is pre-existing and already measured.**
- *Adaptive Multi-Format Synergistic Table Understanding* (DOI 10.1007/s44443-026-01081-y):
  **unverified** — publisher page redirects to authentication. Its title indicates adaptive,
  multi-format, synergistic table understanding; that is close to a per-table format selector
  with possibly an ensemble component. Until readable, we assume it covers "select among
  table formats adaptively" and do not claim that idea.
