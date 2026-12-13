#!/usr/bin/env bash
# CLI workflow example: optimise, compress, decompress, compare.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
DATA="$SCRIPT_DIR/data/users.json"

# Ensure the package is importable
export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

echo "=== entropy42 optimize ==="
entropy42 optimize "$DATA" || python -m entropy42 optimize "$DATA"
echo

echo "=== entropy42 compare ==="
entropy42 compare "$DATA" || python -m entropy42 compare "$DATA"
echo

echo "=== entropy42 compress (offu_v2) ==="
PAYLOAD=$(entropy42 compress "$DATA" --format offu_v2 2>/dev/null || true)
if [ -n "$PAYLOAD" ]; then
    echo "$PAYLOAD" | head -5
    echo "..."
else
    echo "(entropy42 command not found; install with: pip install -e .)"
fi
echo

echo "=== entropy42 decompress ==="
if [ -n "$PAYLOAD" ]; then
    echo "$PAYLOAD" | entropy42 decompress --format offu_v2 2>/dev/null | head -3 || true
fi
echo

echo "Done."