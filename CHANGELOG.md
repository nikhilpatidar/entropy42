# Changelog

## 0.2.1 -- maintenance release (2026-12-15)

No format changes: every 0.2.0 payload still decodes to the same table.

### Fixed

- **Decoder resource exhaustion.** `OffuV2Strict.decode` (v2 strict) expanded exception
  ranges into sets before validating their bounds, so a small hostile payload could force a
  huge allocation. Ranges are now validated before expansion, overlaps are detected without
  materialising every index, and aggregate decoded-cell and memory budgets are enforced. The
  TypeScript browser decoder had the same flaw and is fixed in step.
- **Historical (v0.1.0) decoder.** A v1 header sizes the table before any row is read
  (`n=N`, `id=a..b`, `X col: a-b=v`). Those are now bounded inside `OffuV2.decode`, on the
  same `int()` parse it expands with, so spellings the canonical pre-check skips (`+5`,
  `1_000`, non-ASCII digits) are still refused. Index 0 and descending ranges are rejected.
- **SDK.** `decompress(payload, format=...)` now decodes v0.1.0 payloads with the historical
  decoder, including when `format=` is passed explicitly.
- **CLI.** `decompress -f` now overrides the `# entropy42` header instead of losing to it.
- **Row templates.** `n_templates` reports the winning candidate's tuple count rather than
  whichever candidate happened to be evaluated last.

### Added

- `tests/test_historical_limits.py`: hostile declarations, the aggregate span budget, and a
  512 MiB address-space subprocess proving every refusal is bounded rather than an OOM kill.
- `tests/test_row_template_meta.py`.

### CI

- New `web` job: parity build, the three node parity harnesses, `tsc -b`, `oxlint`, and a
  production `vite build`.
- New `browser` job: builds the site and drives the real UI in headless Chrome, uploading
  screenshots and the console-error tally.
- The wheel smoke test installs whatever version was built instead of a pinned filename.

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