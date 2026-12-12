#!/usr/bin/env python
"""E8: decompose the JSON -> delimited-table token saving.

Three representations of the same records:

  A. minified JSON with the real column names
  B. minified JSON with column names replaced by single letters (same structure,
     no repeated long key strings)
  C. the CSV codec's output (structure removed as well as repeated keys)

Then:
  key_cost        = tokens(A) - tokens(B)     # what repeating the names costs
  structure_cost  = tokens(B) - tokens(C)     # what object/array syntax costs
  punctuation-only tokens in A, as a share, to show why "punctuation" is a poor
  explanation of the saving.

Writes results/savings-<hash>.json. Offline; no API.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs import CSVCodec, MinifiedJSON  # noqa: E402
from entropy42.datasets import all_datasets  # noqa: E402
from entropy42.experiments.bench import config_hash, RESULTS  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

PUNCT = set('{}[]:, "')


def rename_keys(rows: list[dict], mapping: dict[str, str]) -> list[dict]:
    return [{mapping[k]: v for k, v in r.items()} for r in rows]


def punctuation_tokens(enc, text: str) -> int:
    n = 0
    for tid in enc.encode(text, disallowed_special=()):
        s = enc.decode([tid])
        if s and all(ch in PUNCT for ch in s):
            n += 1
    return n


def main() -> int:
    counter = get_counter("cl100k")
    enc = counter._enc  # noqa: SLF001 - we need per-token strings, not just counts
    out = {}
    for name, ds in all_datasets().items():
        rows = ds.doc
        cols = list(rows[0].keys())
        mapping = {c: chr(ord("a") + i) for i, c in enumerate(cols[:26])}
        a = MinifiedJSON().encode(rows).payload
        b = MinifiedJSON().encode(rename_keys(rows, mapping)).payload
        c = CSVCodec().encode(rows).payload
        ta, tb, tc = (counter.count(x) for x in (a, b, c))
        out[name] = {
            "rows": len(rows),
            "cols": len(cols),
            "json_named": ta,
            "json_short_keys": tb,
            "csv": tc,
            "key_cost": ta - tb,
            "structure_cost": tb - tc,
            "key_share": round((ta - tb) / ta, 4),
            "structure_share": round((tb - tc) / ta, 4),
            "punctuation_only_tokens": punctuation_tokens(enc, a),
            "punctuation_share": round(punctuation_tokens(enc, a) / ta, 4),
        }
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"savings-{config_hash({'exp': 'E8', 'enc': 'cl100k'})}.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{'dataset':<16}{'rows':>6}{'json':>9}{'short':>9}{'csv':>9}"
          f"{'key%':>7}{'struct%':>9}{'punct%':>8}")
    for k, v in out.items():
        print(f"{k:<16}{v['rows']:>6}{v['json_named']:>9}{v['json_short_keys']:>9}"
              f"{v['csv']:>9}{v['key_share']*100:>7.1f}{v['structure_share']*100:>9.1f}"
              f"{v['punctuation_share']*100:>8.1f}")
    print(f"\nwrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())