# Contributing

## Development setup

```bash
git clone https://github.com/nikhilpatidar/entropy42.git
cd entropy42
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Running tests

```bash
.venv/bin/python -m pytest -q
```

The test suite includes:

- Unit tests for each codec
- Property-based round-trip tests (Hypothesis, 300+ adversarial examples)
- Selector correctness tests
- Benchmark integrity tests
- Accounting integrity tests (attempt log vs trial store)

All tests run offline. No API calls are made during testing.

## Code style

- Line length: 100 characters (configured in `pyproject.toml` via ruff).
- Type hints are encouraged but not required.
- Docstrings on all public functions.
- No AI-assistant attribution in code, comments, commit messages or documentation.

## Regenerating benchmark data

The benchmark data at `site/data/benchmark.json` is generated from trial stores:

```bash
.venv/bin/python scripts/export_benchmark.py
```

Do not hand-edit `site/data/benchmark.json`. It is a generated file.

## Live API calls

**Do not run live experiments without explicit authorization.** Live experiments require API
credentials, consume budget, and are governed by a separate protocol. The experiment scripts
are in `scripts/` and each requires explicit budget configuration before they will run.

## Submitting changes

1. Fork the repository and create a feature branch.
2. Make your changes, including tests.
3. Ensure all tests pass: `.venv/bin/python -m pytest -q`.
4. Submit a pull request with a clear description of what and why.

## How to cite

If you use Entropy42 in research, see [CITATION.cff](CITATION.cff) for the recommended
citation.

## License

By contributing, you agree that your contributions will be licensed under the MIT License.