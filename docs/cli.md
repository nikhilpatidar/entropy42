# CLI reference

The `entropy42` command provides subcommands for compression, decompression, optimisation,
comparison and benchmarking.

## Global options

```
entropy42 [--version] <command> [options] [input]
```

- `--version` -- print the version and exit.
- `--json` -- output machine-readable JSON (supported by all commands that produce results).
- `--tokenizer` -- tiktoken encoding name (default `cl100k`).

## `entropy42 optimize`

Selects the cheapest round-trip-verified representation.

```bash
entropy42 optimize input.json
entropy42 optimize input.json --tokenizer o200k --json
```

Reads a JSON array of objects from `input.json` (or stdin if no file is given). Prints the
selected format, token counts, and ratio. With `--json`, prints the full `Result` as JSON.

## `entropy42 compress`

Compresses with a specific codec.

```bash
entropy42 compress input.json --format offu_v2
entropy42 compress input.json --format csv -o payload.txt
```

- `--format` -- codec name (required).
- `-o` / `--output` -- write the payload to a file instead of stdout.
- `-f` / `--force` -- overwrite the output file if it exists.

## `entropy42 decompress`

Decompresses a payload back to JSON.

```bash
entropy42 decompress payload.txt --format offu_v2
entropy42 decompress payload.txt --format csv -o restored.json
```

- `--format` -- codec name (required).
- `-o` / `--output` -- write to a file instead of stdout.
- `-f` / `--force` -- overwrite the output file.

## `entropy42 compare`

Shows token counts for all supported representations side by side.

```bash
entropy42 compare input.json
```

Prints a table with each codec, its token count, ratio to minified JSON, and round-trip
status. Useful for understanding which format is smallest for a given table.

## `entropy42 benchmark`

Prints a summary from `site/data/benchmark.json`.

```bash
entropy42 benchmark
entropy42 benchmark --json
```

Requires the benchmark data file. Regenerate with `scripts/export_benchmark.py`.

## Examples

```bash
# Optimise a small table
entropy42 optimize examples/data/users.json

# Compress with OFFU V2 and save
entropy42 compress examples/data/users.json --format offu_v2 -o payload.txt

# Decompress and verify
entropy42 decompress payload.txt --format offu_v2

# Compare all formats
entropy42 compare examples/data/users.json
```