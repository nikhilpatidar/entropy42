#!/usr/bin/env bash
# CLI workflow example: compare, optimize, compress, decompress.
#
#   bash examples/03_cli_workflow.sh
#
# Uses the editable install if the `entropy42` command is on PATH; otherwise runs the module
# with the interpreter that has entropy42 installed (ENTROPY42_PYTHON, default: PATH python).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
DATA="$SCRIPT_DIR/data/users.json"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if command -v entropy42 >/dev/null 2>&1; then
  E42=(entropy42)
else
  PY="${ENTROPY42_PYTHON:-}"
  if [ -z "$PY" ]; then
    if [ -x "$ROOT_DIR/.venv/bin/python" ]; then PY="$ROOT_DIR/.venv/bin/python"
    else PY="$(command -v python3 || command -v python)"; fi
  fi
  E42=("$PY" -m entropy42)
  export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"
fi

echo "=== compare ==="
"${E42[@]}" compare "$DATA"

echo
echo "=== optimize -> data.e42 ==="
"${E42[@]}" optimize "$DATA" -o "$TMP/data.e42"
head -1 "$TMP/data.e42"

echo
echo "=== compress (offu_v2) ==="
"${E42[@]}" compress "$DATA" --format offu_v2 -o "$TMP/offu.e42"
head -1 "$TMP/offu.e42"

echo
echo "=== decompress and compare with the source ==="
"${E42[@]}" decompress "$TMP/offu.e42" -o "$TMP/back.json"
"$PY" - "$DATA" "$TMP/back.json" <<'PY'
import json, sys
a = json.load(open(sys.argv[1])); b = json.load(open(sys.argv[2]))
print("round-trip:", "identical" if a == b else "DIFFERENT")
PY

echo
echo "=== stdin/stdout, machine-readable ==="
"${E42[@]}" compare - --json < "$DATA" | head -c 400; echo
