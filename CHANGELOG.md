# Changelog

## 0.1.0 -- research preview (2026-12-13)

Initial release. No stability guarantees beyond the documented public API.

### SDK

- `optimize(data, format="auto")` -- selector that picks the cheapest round-trip-verified
  representation among typed CSV, OFFU V2 and minified JSON.
- `compress(data, format=...)` -- encode with a named codec.
- `decompress(payload, format=...)` -- decode back to the original table.
- Supported codecs: typed CSV, OFFU V2, minified JSON.
- Experimental codecs: CIC, OFFU V3, delta, dict, RLE, compact.

### CLI

- `entropy42 optimize|compress|decompress|compare|benchmark` with `--json`, `--tokenizer`,
  `-f`, `-o` and `--version` options.

### Website

- Static benchmark explorer reading `site/data/benchmark.json`.
- Seven experiments (E20--E24) with per-model, per-condition summaries.

### Research

- E20: 1,680 live comprehension trials across 7 representations.
- E21: 265 trials on scaling with table size.
- E22: 288 trials isolating CIC primitives.
- E23: 672 trials replicating E20 on fresh seeds.
- E24-A: 192 trials on row-alignment layouts.
- E24-B: 416 trials on primitive variants and the hybrid candidate.
- E24-Selection: 128 trials evaluating the frozen selector.

### Key finding

OFFU V2 is the only representation cheaper than typed CSV per correct answer at equal
accuracy, conditional on default-structured tables (~18% at r=5). The frozen selector matches
CSV on accuracy and beats it on cost per correct answer (14--17% at r=5). Saving is
input-side only; at r=50, CSV retakes the lead.

### Limitations

- Synthetic tables, one instruction template, two relay endpoints with unverified identity.
- Perfect scores are ceiling effects, not equivalence proofs.
- Missing usage on failed requests makes token totals lower bounds.
- Relative prices, not vendor prices.