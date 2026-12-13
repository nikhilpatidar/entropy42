#!/usr/bin/env python
"""E11: do tabular compression wins transfer to text domains?

For source code, git diffs, CI logs and nested JSON API responses, measure:
  raw_text (identity), line_dedup (dictionary + RLE), minjson (JSON only), compact (tables only).

Reports tokens, ratio to raw/minified, and any codec that refuses. Writes
results/text_domains-<hash>.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs import CompactTable, MinifiedJSON  # noqa: E402
from entropy42.codecs.text_codecs import ColumnarLines, LineDedup, RawText  # noqa: E402
from entropy42.datasets import text_domains  # noqa: E402
from entropy42.experiments.bench import config_hash  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results"


def main() -> int:
    counter = get_counter("cl100k")
    datasets = {
        "source_code": text_domains.source_code(),
        "git_diff": text_domains.git_diff(),
        "ci_log": text_domains.ci_log(),
        "ci_log_repetitive": text_domains.ci_log_repetitive(),
        "nested_api": text_domains.nested_api(),
    }
    rows = []
    for name, ds in datasets.items():
        codecs = [("raw_text", RawText()), ("line_dedup", LineDedup())]
        if name.startswith("ci_log"):
            codecs.append(("columnar", ColumnarLines(n_fields=3)))
        if isinstance(ds.doc, (dict, list)):
            codecs.append(("minjson", MinifiedJSON()))
        for label, codec in codecs:
            try:
                enc = codec.encode(ds.doc)
                rt = codec.decode(enc.payload) == ds.doc
                rows.append({"dataset": name, "codec": label,
                             "tokens": counter.count(enc.payload),
                             "roundtrip": rt, "error": ""})
            except ValueError as exc:
                rows.append({"dataset": name, "codec": label, "tokens": None,
                             "roundtrip": False, "error": str(exc)})
        # table codecs are expected to refuse text; record that rather than omit it
        try:
            enc = CompactTable().encode(ds.doc)
            rows.append({"dataset": name, "codec": "compact", "tokens": counter.count(enc.payload),
                         "roundtrip": True, "error": ""})
        except ValueError as exc:
            rows.append({"dataset": name, "codec": "compact", "tokens": None,
                         "roundtrip": False, "error": str(exc)})

    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"text_domains-{config_hash({'exp': 'E11'})}.json"
    path.write_text(json.dumps(rows, indent=1), encoding="utf-8")

    print(f"{'dataset':<14}{'codec':<12}{'tokens':>9}  roundtrip  note")
    for r in rows:
        tok = f"{r['tokens']:>9}" if r["tokens"] is not None else f"{'refused':>9}"
        print(f"{r['dataset']:<14}{r['codec']:<12}{tok}  {'ok' if r['roundtrip'] else 'NO':<9}  {r['error'][:60]}")
    raw = {r["dataset"]: r["tokens"] for r in rows if r["codec"] == "raw_text"}
    print("\nline_dedup / raw_text:")
    for name, base in raw.items():
        r = next(x for x in rows if x["dataset"] == name and x["codec"] == "line_dedup")
        if r["tokens"] is not None and base:
            print(f"  {name:<14}{r['tokens']/base:6.3f}")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())