# Entropy42 — AI-Native Information Compression

Research project investigating whether information can be transformed into compact
representations that LLMs can reason over directly, with fewer input tokens, without
loss of factual content or reasoning accuracy.

**Status: research in progress.** All numbers in this repository are produced by the code
in it and are traceable to `results/`. The authoritative documents are:

- `research/LITERATURE_REVIEW.md`, `research/PRIOR_ART.md`, `research/RESEARCH_GAPS.md`,
  `research/THEORETICAL_LIMITS.md` — prior art and theory
- `research/HYPOTHESES.md` — hypotheses and their status
- `research/EXPERIMENTS.md` — experiment registry (id → config → result)
- `research/FAILURES.md` — negative findings
- `research/DISCOVERIES.md` — evidence-supported findings
- `research/RESEARCH_LOG.md` — chronological decisions

## Scope and non-goals

This is *not* a product. It is an experimental framework with a reference codec set,
a reproducible benchmark on synthetic and (where licensed) public data, and an
evaluation harness that measures **actual tokenizer counts** and, where an API budget
is explicitly configured, **actual model comprehension**.

The central methodological commitments:

1. Token count, not character count, is the metric. Character counting is treated as
   an approximation only when explicitly labelled.
2. Information preservation (lossless round-trip) is measured separately from reasoning
   preservation (task accuracy). They are not assumed to be related.
3. Every codec pays for its dictionary and decoder description in the token budget.
4. Strong baselines are implemented fairly: minified JSON and CSV are computed exactly,
   not beaten against straw versions.
5. Negative results are written down.

## Layout

```
src/entropy42/
  codecs/        # compressor/decompressor interfaces + implementations
  tokenizers/    # tiktoken families + estimation fallback
  datasets/      # synthetic generators + loaders, frozen snapshot manifests
  evaluators/    # deterministic task + round-trip evaluation
  models/        # API adapters (disabled unless budget explicitly configured)
  experiments/   # orchestration, caching, checkpointing
scripts/         # CLI entry points for experiments
tests/           # unit + property-based tests
results/         # raw outputs (git-ignored if large); summaries are tracked
reports/         # generated tables and Pareto plots
```

## Quickstart

```bash
uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m pytest -q
.venv/bin/python scripts/run_tokenizer_bench.py --config configs/tokenizer_bench_v1.json
```

## Reproducing

See `docs/REPRODUCTION.md` for exact commands, versions, and expected artefacts.

## Licence

MIT (see `LICENSE`). Datasets are synthetic or explicitly licensed; see
`datasets/SOURCES.md`.
