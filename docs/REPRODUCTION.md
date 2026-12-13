# Reproduction Instructions

Everything here runs offline except (a) the first use of a tiktoken encoding, which downloads
its BPE file from OpenAI's CDN unless cached, and (b) optional dataset download in E7.
No API keys are needed for any current experiment.

## Environment

Tested on Linux, Python 3.14.4. The system Python is PEP 668 managed and lacks `ensurepip`, so
the project uses a local `uv` environment. Nothing is installed system-wide.

```bash
# from the repo root
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python tiktoken hypothesis numpy scipy pytest
```

If `uv` is unavailable:

```bash
python3 -m venv .venv            # requires ensurepip
.venv/bin/pip install tiktoken hypothesis numpy scipy pytest
```

## Tests

```bash
.venv/bin/python -m pytest -q
```

Expected: all tests pass (39 at the time of writing). The property-based tests use Hypothesis
with a 300-example budget; they are deterministic in outcome but explore random inputs, so a
failure prints a minimal counterexample — keep it as a regression test.

## Tokenizer benchmark (E1)

```bash
.venv/bin/python scripts/run_tokenizer_bench.py --encodings cl100k,o200k
.venv/bin/python scripts/run_tokenizer_bench.py --encodings gpt2,p50k
```

- Reads `configs/tokenizer_bench_v1.json` (dataset parameters and seeds) unless overridden.
- Writes `results/<UTC stamp>-tokenbench-<config hash>.json` and appends
  `reports/tokenizer_bench.md`.
- Offline note: tiktoken downloads encoding files on first use. To run fully offline, pre-warm
  a cache and set `TIKTOKEN_CACHE_DIR=/path/to/cache`.

Expected sizes (sanity check): `users_defaults` minified JSON = 16,008 tokens in cl100k and
o200k; OFFU = 198/199. If numbers differ by more than a few tokens, check the dataset seeds in
the config.

## Interpreting results

- `payload_tokens` is the codec output only; `legend_tokens` is a separate amortisable cost and
  is non-zero only for OFFU (43 tokens cl100k/o200k; 48 gpt2/p50k).
- `ratio_vs_raw_json` is the ratio to **minified** JSON (the denominator field is named
  `raw_json_tokens` for historical reasons; it holds the minified-JSON count).
- `roundtrip_ok` is false only for lossy codecs (CSV) or on error; the bench test asserts it is
  true for every lossless codec.

## Comprehension experiment (E3 — not yet enabled)

The adapter is disabled by default. See `research/NEXT_STEPS.md` item 1. When enabled it
requires a `configs/eval_budget.json` with explicit caps; the adapter refuses to run without
it. No external call has been made in this repository's history.

## Determinism

- Datasets: pure functions of explicit seeds (`entropy42.datasets.synthetic`).
- Codecs: deterministic given the input and (for `DictCodec`) the tokenizer used for cost.
- Configs are hashed into artefact filenames (`config_hash`), so a rerun with changed settings
  cannot overwrite evidence.

## Hardware

The full benchmark takes seconds on a laptop (max measured encode 2.75 ms, decode 4.29 ms per
cell). No GPU is used or needed.
