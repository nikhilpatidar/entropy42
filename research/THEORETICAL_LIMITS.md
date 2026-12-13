# Theoretical Limits

Status labels: **[proved]** = argument given (standard-result based); **[empirical]** =
observed in this project or cited work, not a theorem; **[conjecture]** = plausible, unproven;
**[open]** = we do not know.

Notation. `X` is a set of documents. `Q` is a set of queries, `A: Q × X → Y` an answer
function. `T` is a tokenizer (a fixed, injective map from strings to token sequences over a
vocabulary `V`). `|T(s)|` is the token count of string `s`. "Codec" means a pair
`(encode, decode)` of partial functions on documents; "lossless" means `decode(encode(x)) = x`
up to a declared canonical form.

---

## 1. What compression a query set licenses (task-equivalence) **[proved]**

Define `x ≡_Q x'` iff `∀q ∈ Q: A(q,x) = A(q,x')`. The equivalence classes partition `X`;
let `C(x)` be the class of `x` and `K` the number of classes.

**Proposition 1.** A representation `R: X → Σ*` together with a decoder `D` answers every
query in `Q` correctly for every `x` iff `R` is injective on the classes of `≡_Q`.

*Proof.* (⇒) If `R(x) = R(x')` and `x ≢_Q x'`, then some `q` has `A(q,x) ≠ A(q,x')`; `D` sees
the same input in both cases and must output one answer, wrong for at least one. (⇐) If `R` is
injective on classes, `D` can recover `C(x)` and then compute any `A(q,x)` from a class
representative. ∎

**Corollary 1.1 (information floor).** For any distribution on classes, the minimal expected
description length of a `Q`-lossless representation is at least `H(C)` bits — Shannon's
source-coding converse applied to the class variable. In the token alphabet this is at least
`H(C) / log2 |V|` tokens, because each token carries at most `log2 |V|` bits.

**Corollary 1.2.** Full losslessness (`R` invertible) is the special case where `Q` separates
every pair of documents (`K = |X|`); then no information can be dropped and the only savings
available are *syntactic* (Section 2). Conversely, the coarser `Q`, the more can be dropped:
`Q` consisting of a single aggregate answer licenses compression to the size of that answer
plus a rule to compute it.

**What this buys.** The maximum attainable compression is a property of `(P_X, Q)`, not of the
codec. It explains why OFFU achieves ~81x on a table whose rows are nearly determined (few
distinguishing facts) and ~1.0x on random tables (every cell distinguishing). It also
predicts that a *query-aware* compression can beat any query-agnostic lossless codec on a
narrow `Q` — Research Question RQ6.

**Caveat.** The bound is about *optimal* codes given a distribution. A codec can exceed the
*storage* optimum only by exploiting the model's own knowledge, which is not captured by `X`
alone (Section 2).

---

## 2. Token count is a code length, not an information measure **[proved]**

**Proposition 2.** For any finite vocabulary `V`, a string of `n` tokens encodes at most
`|V|^n` distinct messages, so any injective encoding of `S` messages needs at least
`log_|V|(|S|)` tokens. Under a distribution `p`, a token carries at most `log2 |V|` bits
because `p(t) ≥ 1/|V|`.

**Corollary 2.1 (why syntax compaction is information-neutral).** Pretty JSON and minified
JSON encode the identical document. They differ in token count because the tokenizer spends
tokens on characters (spaces, newlines, `{"`, `":`) that carry no information *given the
document* — they are predictable. Removing them is lossless and reduces length without
reducing information. The observed premium (E1: pretty JSON costs 1.33–2.75x minified
depending on encoding) is therefore a property of the *tokenizer's code inefficiency on JSON
syntax*, not evidence of semantic compression.

**Corollary 2.2 (token count and information diverge).** A shorter representation is not
"less informative" per se. Conversely, equal token counts need not mean equal information
(one token can encode many bits under a peaked distribution). Therefore tokens saved and
information preserved are independent axes, and both must be reported. This is the formal
reason the project forbids treating token reduction as evidence of success.

**Corollary 2.3.** "Fewer tokens" can never make a *query-answer* correct that the information
does not support: by Proposition 1, if the class is not preserved, some query in `Q` fails.
Compression that ignores `Q` and drops information is therefore only safe relative to the
queries actually asked — which is why lossy methods must be evaluated per-benchmark.

---

## 3. When no compression is possible **[proved]**

**Proposition 3.** Let `S` be a set of documents drawn uniformly from `S` (or with entropy
`log2 |S|`). Any lossless codec needs expected length `≥ log2|S| / log2|V|` tokens; if the
documents are i.i.d. random over a large alphabet, `S` is astronomically large and the bound
is essentially the raw length minus negligible structural savings.

**Observation.** This matches E1: the `incompressible` family (random 24-character identifiers)
achieves only 0.815–0.843 of minified JSON — the residual gain is the removal of JSON
punctuation and the header, not compression of the payload. Any codec claiming large gains on
such data must be lying about losslessness.

**Corollary 3.1 (when to refuse).** A system should refuse to "compress" when the estimated
savings below the structural floor are ≤ 0, or when the representation's comprehension is
untested and no decompression path exists. The codecs here return the raw (or minified) form
when a transform would not pay; they do not pretend.

---

## 4. Overhead break-even **[proved, arithmetic]**

Let a transform save `s` tokens per row and incur a one-off `D` for its dictionary/header and
`L` for its legend. It pays off when `n·s > D + L`, i.e. above

```
n* = (D + L) / s      rows.
```

With OFFU on `users_defaults`, `L = 43` tokens (cl100k), `D` is the header (≈30 tokens), and
`s ≈ 15.8` tokens/row, so `n* ≈ 5` rows: the transform is essentially free at realistic sizes.
For `DictCodec` on short strings, `s` can be ≤ 0, which is why the codec prices symbols with a
tokenizer (or refuses); the general lesson is that **the break-even is data-dependent and must
be computed, not assumed**.

**Corollary 4.1 (cold start vs amortised).** When the legend is reused across many prompts,
its cost is divided by the reuse count; when every prompt carries it, it must be added to the
payload. Both numbers are reported (E1 records `legend_tokens` separately), because quoting
only the amortised number overstates the win for one-shot use.

---

## 5. Exact reconstruction: when it is possible **[proved]**

**Proposition 5.** A codec is lossless iff `encode` is injective modulo the declared
canonicalisation. For text grammars with quoting and type tags, injectivity is checkable
constructively: every value has exactly one rendering, and the reader consumes a
self-delimiting line structure.

**Corollary 5.1.** Structures that cannot be represented injectively must be refused rather
than silently coerced — hence `OffuCodec` raises on mixed-typed columns and on a non-contiguous
id in full mode. Refusal is a correctness feature.

**Corollary 5.2 (what must remain).** For any future query not in `Q`, exact reconstruction
requires retaining the full distinguishing information; a `Q`-lossless codec is not
future-proof. Systems that compress for a known query set must therefore either (a) keep a
decompression path, or (b) declare the query set their guarantee covers. This is the formal
statement of the brief's requirement that "the system refuse to compress" when guarantees
cannot be met.

---

## 6. Information preservation does not imply reasoning preservation **[empirical premise, not a theorem]**

There is no theorem of the form "if `D` can recover `x` then model `M` answers as accurately
from `R(x)` as from `x`." Model behaviour on a representation is a function of training
distribution, format priors, and position. The verified finding that models use information
differently by *position* (Liu et al., 2023) is direct evidence that layout matters
independently of content.

**Consequence for this project.** Every codec needs a comprehension measurement, not an
argument. The relevant quantity is the pair `(|T(R(x))|, accuracy_M(R(x), Q))`, and the
Pareto frontier over codecs — not a single ratio. This is why the brief's rule "do not mistake
information preservation for reasoning preservation" is treated as a design constraint.

**Open question (formal).** Is there a natural class of `M` for which accuracy is monotone in
a representation-quality metric? We know of none; if one existed it would collapse the need
for empirical evaluation.

---

## 7. Measurement caveats specific to this repository

1. **Synthetic data has low Kolmogorov complexity.** Our families are generated by short,
   seeded programs. Their exact description is tiny, so a good codec can approach it; the
   ratios in E1 measure "how close a codec comes to the generator's description", not a
   universal compressibility of such tables in the wild. Real-data replication is required
   before any external claim.
2. **Token counts are tokenizer-specific.** E1 uses four OpenAI encodings; results for
   Llama/Qwen/Mistral tokenizers are unknown (no local tokenizer files). The bound of
   Proposition 2 is tokenizer-independent; the measured ratios are not.
3. **The denominator is minified JSON.** Ratios are proportions of a chosen baseline; raw
   JSON is 1.33–2.75x worse, and a byte compressor would be far better in bytes but
   unreadable. No single ratio is "the" compression of a document.
4. **Deterministic seeds** mean the documents are fixed draws; confidence intervals over
   seeds have not been computed yet (planned: repeat families with several seeds and report
   spread).

---

## 8. Open problems

- **O1.** Characterise the achievable token cost of a `Q`-lossless codec for distributions
  that are not uniform over classes (Prop. 1's corollary uses uniform). A rate–distortion
  version with the model's prior as the reference measure would formalise "how much can be
  dropped given what the model already knows".
- **O2.** Is token count a *monotone* proxy for model input cost across families? (It is by
  definition of billing, but not for reasoning quality.)
- **O3.** Can comprehension be predicted from representation statistics (per-row parseability,
  symbol opacity, header/legend ratio)? A predictive model would let a system choose a codec
  without a per-task evaluation — currently the expensive step.
- **O4.** Formalise "the model's code": the tokenizer is a code but the model's conditional
  distribution is a better code. A representation that is longer in tokens but more
  predictable might be cheaper in practice; no experiment here tests that trade-off.
