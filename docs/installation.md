# Installation

## Requirements

- Python 3.11 or later
- No system-level dependencies beyond a C compiler for `tiktoken`

## From source

Entropy42 is not published on PyPI yet. Install from the repository:

```bash
git clone https://github.com/nikhilpatidar/entropy42.git
cd entropy42
python -m venv .venv
.venv/bin/pip install -e .
```

For development (includes test dependencies):

```bash
.venv/bin/pip install -e ".[dev]"
```

## Dependencies

Runtime:

- `tiktoken>=0.7.0` -- token counting (OpenAI encodings)
- `numpy>=1.26` -- numerical operations
- `scipy>=1.11` -- statistical tests

Development:

- `pytest>=8.0` -- test runner
- `hypothesis>=6.100` -- property-based testing

## Verify installation

```bash
.venv/bin/python -c "from entropy42 import optimize, compress, decompress; print('ok')"
```

## Environment notes

Entropy42 uses a project-local virtual environment. The system Python is not modified. If
your system Python is externally managed (PEP 668), the venv approach above is required.

## Next steps

- [Quickstart](quickstart.md) -- run your first optimisation
- [Python API](python-api.md) -- full API reference
- [CLI](cli.md) -- command-line usage