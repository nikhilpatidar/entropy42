# Entropy42

An open-source information optimisation framework that studies how lossless structured
representations affect language-model accuracy, token consumption and inference economics.

## The problem

When tabular data is sent to a language model as JSON, 40--56% of the tokens are structural
syntax (quotes, braces, commas, per-object key slots), not data. Conventional delimited
encodings recover a large share of that overhead, and rule-based encodings (defaults plus
exceptions) can compress further. But token savings are not free: if a compressed
representation forces the model to reconstruct values it can no longer read directly, the
reconstruction cost lands in output tokens and accuracy.

The question Entropy42 asks is precise: **at equal information, which lossless
representation gives the lowest cost per correct answer at realistic output/input price
ratios?**

## What Entropy42 does

- Ships a set of lossless codecs for flat scalar tables: typed CSV, OFFU V2, minified JSON,
  plus experimental codecs (CIC, OFFU V3, delta, dict, RLE, compact).
- Provides a frozen selector that chooses the cheapest row-aligned representation per table
  (typed CSV | OFFU V2 | minified JSON) with an exact round-trip check.
- Reports token counts, cost per correct answer, and accuracy from a reproducible benchmark
  built on live model trials across seven experiments (E20--E24).
- Documents every negative result alongside the positive findings.

## What Entropy42 does not do

- It does not model accuracy or reliability. The selector minimises prompt tokens only; it
  does not predict whether the model will answer correctly.
- It does not guarantee accuracy equivalence. Perfect scores on synthetic tables are ceiling
  effects, not evidence of equal accuracy at scale.
- It does not publish on PyPI yet. Install from source for now.
- It does not ship the hybrid/numerical variants from E24-B (composed hybrid OFFU, offsets,
  frame-of-reference): all lost accuracy in evaluation.

## Install

Entropy42 requires Python 3.11+. It is not published on PyPI; install from source:

```bash
git clone https://github.com/nikhilpatidar/entropy42.git
cd entropy42
python -m venv .venv
.venv/bin/pip install -e ".[tokens]"   # encoding/decoding need no extras
```

## Quickstart

```python
from entropy42 import optimize, decompress

data = [
    {"id": 1, "name": "Alice", "status": "active", "score": 92.5},
    {"id": 2, "name": "Bob", "status": "inactive", "score": 67.3},
    {"id": 3, "name": "Carol", "status": "active", "score": 88.1},
]

result = optimize(data, format="auto")

print(f"Format chosen:  {result.format}")
print(f"Input tokens:   {result.input_tokens}")
print(f"Source tokens:  {result.source_tokens}")
print(f"Ratio:          {result.ratio:.3f}")  # source_tokens / prompt_tokens; >1 = cheaper
print(f"Experimental:   {result.experimental}")

# Verify round-trip
restored = decompress(result.payload, format=result.format)
assert restored == data, "Round-trip failed"
```

`optimize` tries each supported representation, verifies exact round-trip, and returns the
one with the fewest prompt tokens. The selector does not model accuracy or reliability -- it
chooses on token cost alone.

## CLI

```bash
# Compress with the automatic selector
entropy42 optimize examples/data/users.json

# Compress with a specific format
entropy42 compress examples/data/users.json --format offu_v2

# Decompress
entropy42 decompress payload.txt --format offu_v2

# Compare all representations
entropy42 compare examples/data/users.json

# Run the benchmark summary
entropy42 benchmark

# JSON output
entropy42 optimize examples/data/users.json --json

# Use a different tokenizer
entropy42 optimize examples/data/users.json --tokenizer o200k
```

## Architecture

```
src/entropy42/
  codecs/          Codec implementations (CSV, OFFU V2, JSON, CIC, etc.)
  tokenizers/      tiktoken encoding wrappers
  datasets/        Synthetic generators and loaders
  evaluators/      Comprehension scoring and statistics
  models/          API adapters (disabled unless budget is configured)
  experiments/     Benchmark orchestration
  optimize.py      Selector: picks cheapest round-trip-verified representation
  cli.py           Command-line interface
  registry.py      Codec name-to-class mapping
  prompt.py        Shared prompt template for comprehension evaluation
scripts/           Experiment runners, benchmark exporter, offline analysis (scripts/analysis/)
tests/             Unit and property-based tests (713)
results/           Trial stores (JSONL), reconciled analyses
reports/           Experiment reports (E20--E24), economics and OOD re-analyses
site/              Static website with benchmark explorer
datasets/          Frozen case sets and protocol hashes
docs/              Documentation pages
```

## Benchmark summary

Numbers are generated from `site/data/benchmark.json` by `scripts/export_benchmark.py`.
They reflect **relative price units per million tokens**, not vendor prices. Costs are charged
per trial at that trial's own request: they estimate what a fresh run of a configuration would
cost, not what the recorded run spent. **That every-trial-priced basis is the only one used to
rank arms**; the billed basis is reported beside it as what the run cost and is never used to
rank, because the harness's response cache landed unevenly across arms. Cells with no computable
cost are `null`, display a named cause, and never render as a blank or as zero.

**E20** (1,680 trials, 120 cases x 7 representations x 2 models): At equal information,
CIC is cheaper per completion than JSON but less accurate (paired -0.133 [-0.217, -0.058] on
deepseek). OFFU V2 and typed CSV are cheaper and more accurate than CIC.

**E23** (672 trials, 48 fresh cases x 7 representations x 2 models): Reproduces E20 on fresh
seeds. `cic_explicit` (all columns raw) collapses to 0.33/0.31 while its prompts are smaller than
JSON's, which is consistent with row alignment carrying the comprehension signal; the experiment
is consistent with that mechanism but does not isolate it.

**E24-B** (416 trials; 24 cases x 8--9 representations per case x 2 models): OFFU V2 is the only
representation cheaper than typed CSV per correct answer at equal accuracy (r=5: 0.0048 vs
0.0059 deepseek, 0.0045 vs 0.0055 qwen), conditional on default-structured tables. Every new
primitive variant (inverted dict, grouped ranges, offsets, frame-of-reference) costs more.

**E24-Selection** (128 trials, 16 fresh cases x 4 representations x 2 models): The frozen
selector matches CSV on accuracy (16/16 both arms) and beats it on cost per correct answer
(r=5: -0.0007 [-0.0013, -0.0001] deepseek, -0.0006 [-0.0011, -0.0001] qwen). Saving is
input-side only; at r=50 typed CSV retakes the lead.

## Research findings

Five independently supported findings from the E24 phase:

1. **Row alignment carries comprehension** (E24-A): representations that remove rows from the
   prompt lose accumulation questions; representations that keep every row do not.
2. **Reconstruction cost is billed as output tokens** (E24-B): every primitive that requires
   the model to rebuild values from a base/stream added output tokens, and at r >= 5 that
   outweighed its input saving.
3. **Per-column compression evidence does not compose** (E24-B): the hybrid built from
   individually supported primitives answered 9/24 because it omitted every column at once.
4. **Explicit defaults-with-exceptions are readable; implicit streams are not** (E24-A/B):
   default+exception layouts kept accuracy at 13--15% fewer payload tokens; index streams,
   offsets and frame-of-reference did not.
5. **OFFU V2 beats typed CSV on default-structured tables, and only there** (E24-B,
   E24-Selection): the win is real, reproducible on fresh cases, ~18--20% at r=5, and
   reverses on tables whose digits are already incompressible.

### Negative results

The following were tested and **not supported**:

- That CIC improves comprehension or is a general efficiency upgrade (B partially supported,
  C/D/E not supported).
- That the semantic candidate (readable defaults+exceptions) improves on OFFU V2 (it is at
  parity but costs +235/+517 more tokens per matched success).
- That anchors help (E24-A: periodic anchoring is worse than bare column lists).
- That the composed hybrid OFFU carrier works (9/24, 62% truncated or errored).

## Limitations

- **Ceiling effects.** Perfect 16/16 and 24/24 scores are ceilings on synthetic tables, not
  evidence of equal accuracy at scale.
- **Synthetic tables.** All evaluation uses synthetic schemas with one instruction template.
- **Two relay endpoints** with unverified served identity (the relay could route to any
  backend; see `reports/RELAY_METADATA.md`).
- **Missing usage.** 25 of the E24-B responses (and smaller counts elsewhere) were billed
  without captured usage; where a cost depends on them it is reported as a range, with the
  upper end an assumption rather than a measurement. Across all recorded stores, 54 of 132
  (model, representation) cells have no computable cost per correct answer and 78 are fully
  priced; there is no cell with a figure that is quietly incomplete. Each null cell names its
  cause -- cached class not recorded, failed or retried usage discarded, no correct answer,
  or an attempt billed but absent from the store. The stores are not repaired: the discarded
  usage is gone, and reconstructing it would be manufacturing data. See
  `docs/RESEARCH_INTEGRITY.md`.
- **Relative prices.** Cost figures use relative units, not vendor prices. 15.9% of E24-B
  input was reported as cached and is priced at the cached rate; where the remaining 84% may
  have been cached unreported, the cold price is an *upper* bound for those tokens. The two
  effects point in opposite directions; absolute costs are approximations and only the
  rankings are supported. The rankings use the every-trial-priced basis throughout: on the
  billed basis, a qwen OFFU V2 / selector comparison in E24-Selection reverses, because the
  response cache served 10 and 8 of the selector's 16 trials but only 2 and 3 of CSV's
  (see `docs/RESEARCH_INTEGRITY.md`).

## Reproducibility

All benchmark numbers are traceable to the published trial stores under `results/public/` and are exported by:

```bash
.venv/bin/python scripts/export_benchmark.py
```

The test suite covers codec round-trips, property-based adversarial inputs, selector
correctness, benchmark integrity, and the export/analysis record they share. Run with:

```bash
.venv/bin/python -m pytest -q
```

## Links

- [Website](https://nikhilpatidar.github.io/entropy42/) -- interactive benchmark explorer
- [Installation guide](docs/installation.md)
- [Quickstart](docs/quickstart.md)
- [Python API](docs/python-api.md)
- [CLI reference](docs/cli.md)
- [Codecs](docs/codecs.md)
- [Examples](docs/examples.md)
- [Benchmarks](docs/benchmarks.md)
- [Out-of-distribution evaluation (OOD-V1)](reports/OOD_V1.md) -- 1,356 pre-registered trials; under-powered at 120 cases, so no non-inferiority claim
- [Reproducibility](docs/reproducibility.md)
- [Research integrity](docs/RESEARCH_INTEGRITY.md) -- how null cells arise and why they are not repaired
- [Economics analysis](reports/ECONOMICS_ANALYSIS.md) -- cost per correct answer under two pricing regimes
- [FAQ](docs/faq.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, testing, and style guidelines.

## License

MIT. See [LICENSE](LICENSE).