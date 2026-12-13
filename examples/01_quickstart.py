"""Quickstart example: optimise a table, inspect the result, verify round-trip."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42 import optimize, decompress

# Load the example table
data = json.loads((Path(__file__).parent / "data" / "users.json").read_text())
print(f"Loaded {len(data)} rows from examples/data/users.json")
print(f"Columns: {list(data[0].keys())}")
print()

# Optimise: the selector picks the cheapest round-trip-verified representation
result = optimize(data)

print(f"Format chosen:  {result.format}")
print(f"Input tokens:   {result.input_tokens}")
print(f"Source tokens:  {result.source_tokens}")
print(f"Ratio:          {result.ratio:.3f}")
print(f"Experimental:   {result.experimental}")
print(f"Tokenizer:      {result.tokenizer}")
print()

if result.legend:
    print("Legend:")
    print(result.legend)
    print()

print("Payload (first 200 chars):")
print(result.payload[:200])
print()

# Verify round-trip
restored = decompress(result.payload, format=result.format)
assert restored == data, "Round-trip failed!"
print("Round-trip verified: decompress(payload) == original data")