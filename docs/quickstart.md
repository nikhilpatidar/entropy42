# Quickstart

This guide walks through the basic workflow: optimise a table, inspect the result, and
verify the round-trip.

## Optimise a table

```python
from entropy42 import optimize, decompress

# A small table
data = [
    {"id": 1, "name": "Alice", "status": "active", "score": 92.5},
    {"id": 2, "name": "Bob", "status": "inactive", "score": 67.3},
    {"id": 3, "name": "Carol", "status": "active", "score": 88.1},
]

result = optimize(data)
```

`optimize` tries each supported representation (typed CSV, OFFU V2, minified JSON), verifies
that each round-trips exactly back to the original data, and returns the one with the fewest
prompt tokens.

## Inspect the result

```python
print(result.format)         # e.g. "offu_v2" or "csv" or "json"
print(result.input_tokens)   # tokens in the compressed payload
print(result.source_tokens)  # tokens in the original minified JSON
print(result.ratio)          # source_tokens / input_tokens (>1 = cheaper than JSON)
print(result.experimental)   # False for supported formats
print(result.tokenizer)      # e.g. "cl100k"
```

The `result.payload` field contains the encoded text ready to send to a model. The
`result.legend` field contains any decoder legend (empty for CSV and JSON; populated for
OFFU V2).

## Verify round-trip

```python
restored = decompress(result.payload, format=result.format)
assert restored == data
```

Every codec in the supported set is property-tested for exact round-trip on adversarial
inputs. The `optimize` function asserts round-trip internally before returning, so a
successful call guarantees lossless recovery.

## Use a specific format

```python
from entropy42 import compress

result = compress(data, format="offu_v2")
```

Pass `format="auto"` (the default for `optimize`) to let the selector choose, or name a
specific format to bypass selection.

## CLI equivalent

```bash
entropy42 optimize examples/data/users.json
entropy42 compress examples/data/users.json --format offu_v2
entropy42 decompress payload.txt --format offu_v2
```

## What the selector does and does not do

The selector minimises **prompt tokens** over the supported representations. It does **not**:

- Model whether the model will answer questions correctly with a given representation.
- Account for output token cost, latency, or reliability.
- Guarantee accuracy equivalence.

On default-structured tables (where one value dominates each column), OFFU V2 typically wins.
On tables with no dominant default, typed CSV is chosen. See [Benchmarks](benchmarks.md) for
measured results.

## Next steps

- [Python API](python-api.md) -- full reference for `optimize`, `compress`, `decompress`
- [Codecs](codecs.md) -- what each codec does and when to use it
- [Examples](examples.md) -- runnable scripts in `examples/`