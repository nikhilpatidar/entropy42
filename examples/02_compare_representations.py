"""Compare all supported representations on the same table."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42 import compress, optimize

data = json.loads((Path(__file__).parent / "data" / "users.json").read_text())
print(f"Table: {len(data)} rows, {len(data[0])} columns")
print(f"Columns: {', '.join(data[0].keys())}")
print()

# Compare each format
formats = ["json", "csv", "offu_v2"]
print(f"{'Format':<12} {'Tokens':>8} {'Ratio':>8} {'Legend':>8}")
print("-" * 40)

results = {}
for fmt in formats:
    r = compress(data, format=fmt)
    results[fmt] = r
    legend_len = len(r.legend) if r.legend else 0
    print(f"{fmt:<12} {r.input_tokens:>8} {r.ratio:>8.3f} {legend_len:>8}")

print()

# Show the auto-selection result
auto = optimize(data)
print(f"Selector chose: {auto.format}")
print(f"  (same as cheapest: {auto.format == min(results, key=lambda f: results[f].input_tokens)})")
print()

# Show a preview of each payload
for fmt in formats:
    r = results[fmt]
    preview = r.payload[:80].replace("\n", "\\n")
    print(f"{fmt:>10}: {preview}...")