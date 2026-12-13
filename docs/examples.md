# Examples

Runnable example scripts live in the `examples/` directory. All scripts run offline (no API
calls) and use the local package.

## `01_quickstart.py`

Demonstrates the basic workflow: optimise a small table, inspect the result, verify the
round-trip.

```bash
PYTHONPATH=src .venv/bin/python examples/01_quickstart.py
```

## `02_compare_representations.py`

Compresses the same table with every supported codec and prints a side-by-side comparison of
token counts and ratios.

```bash
PYTHONPATH=src .venv/bin/python examples/02_compare_representations.py
```

## `03_cli_workflow.sh`

A shell script showing the CLI workflow: optimise, compress, decompress, compare.

```bash
bash examples/03_cli_workflow.sh
```

## Data

`examples/data/users.json` contains a small synthetic table (10 rows) used by the examples.
It has a dominant default in the `status` column, making it a good test case for OFFU V2.

## Running examples without installation

If you have not installed the package, set `PYTHONPATH=src` from the repository root:

```bash
PYTHONPATH=src .venv/bin/python examples/01_quickstart.py
```