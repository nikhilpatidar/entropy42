# FAQ

## General

### What is Entropy42?

An open-source research framework that studies how lossless structured representations
affect language-model accuracy, token consumption and inference economics. It ships a codec
library, a frozen selector, and a reproducible benchmark built on live model trials.

### Is this a product?

No. It is an experimental research framework. The codec library and selector are usable, but
the research findings come with specific limitations (see below).

### Is it on PyPI?

Not yet. Install from source for now (see [Installation](installation.md)).

## Usage

### Which format should I use?

Use `optimize(data)` (or `entropy42 optimize`) and let the selector choose. It picks the
representation with the fewest prompt tokens among typed CSV, OFFU V2 and minified JSON, with
an exact round-trip check.

### Does the selector model accuracy?

No. The selector minimises **prompt tokens only**. It does not predict whether the model
will answer correctly. On default-structured tables, OFFU V2 is typically chosen and has been
shown to be cheaper per correct answer. On other tables, typed CSV is chosen. The selector
does not guarantee accuracy equivalence.

### Can I force a specific format?

Yes: `compress(data, format="offu_v2")` or `entropy42 compress data.json --format csv`.

### What tables does it support?

Flat scalar tables: a list of dicts where each value is an int, float, string, bool or null.
Mixed types in a column, nested objects, and arrays are refused by most codecs (they raise
`Entropy42Error`).

### Why doesn't the selector use CIC?

CIC achieves the smallest payload tokens but loses accuracy on delta-reconstruction and RLE
counting questions (E20, E22). The selector is designed for production use, where accuracy
matters. The E24-B results showed that OFFU V2 and typed CSV are the only representations
that beat CSV on cost per correct answer at equal accuracy.

## Research

### What are the five supported findings?

1. Row alignment carries comprehension (E24-A).
2. Reconstruction cost is billed as output tokens (E24-B).
3. Per-column compression evidence does not compose (E24-B).
4. Explicit defaults-with-exceptions are readable; implicit streams are not (E24-A/B).
5. OFFU V2 beats typed CSV on default-structured tables, and only there (E24-B,
   E24-Selection).

See `reports/RESEARCH_DECISION.md` for the full write-up.

### What are the limitations?

- Ceiling effects on synthetic tables (perfect scores are not equivalence proofs).
- Two relay endpoints with unverified served identity.
- Missing usage on failed requests (token totals are lower bounds).
- Relative prices, not vendor prices.
- One instruction template; one synthetic schema family.

### Can I cite this?

Yes. See [CITATION.cff](../CITATION.cff) for the citation metadata.

## Technical

### Which tokenizers are supported?

Any encoding recognised by `tiktoken.get_encoding()`. The default is `cl100k_base`.

### How do I verify a round-trip?

```python
from entropy42 import optimize, decompress
result = optimize(data)
assert decompress(result.payload, format=result.format) == data
```

`optimize` verifies round-trip internally before returning, so a successful call guarantees
lossless recovery.

### Where are the trial stores?

Under `results/live/`. The exported benchmark is at `site/data/benchmark.json`, regenerated
by `scripts/export_benchmark.py`.