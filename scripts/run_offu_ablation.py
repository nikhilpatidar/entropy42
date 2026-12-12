#!/usr/bin/env python
"""E9: OFFU V2 ablation.

Compares, on every dataset (synthetic + real if cached):
  compact_table (explicit rows)
  offu_v1 @0.85 and @0.95 (fixed coverage)
  offu_v2 (token-aware, column-grouped exceptions)

Reports payload tokens, payload + legend tokens, round-trip equality, and the V2 choices.
Writes results/offu_v2-<hash>.json and appends a markdown table to reports/offu_v2.md.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs import CompactTable, OffuCodec  # noqa: E402
from entropy42.codecs.offu_v2 import OffuV2  # noqa: E402
from entropy42.datasets import all_datasets  # noqa: E402
from entropy42.experiments.bench import config_hash  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results"


def main() -> int:
    counter = get_counter("cl100k")
    rows = []
    for name, ds in all_datasets().items():
        for label, codec in [
            ("compact", CompactTable()),
            ("offu_v1_85", OffuCodec(0.85)),
            ("offu_v1_95", OffuCodec(0.95)),
            ("offu_v2", OffuV2(counter=counter)),
        ]:
            t0 = time.perf_counter()
            enc = codec.encode(ds.doc)
            enc_ms = (time.perf_counter() - t0) * 1000
            try:
                rt = codec.decode(enc.payload) == ds.doc
            except Exception as exc:  # noqa: BLE001 - reported, not hidden
                rt = False
                enc = enc.__class__(payload=enc.payload, legend=enc.legend,
                                    meta={**enc.meta, "decode_error": f"{type(exc).__name__}: {exc}"})
            rows.append({
                "dataset": name, "codec": label,
                "payload_tokens": counter.count(enc.payload),
                "legend_tokens": counter.count(enc.legend) if enc.legend else 0,
                "encode_ms": round(enc_ms, 1),
                "roundtrip": rt,
                "meta": enc.meta,
            })
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"offu_v2-{config_hash({'exp': 'E9'})}.json"
    path.write_text(json.dumps(rows, indent=1), encoding="utf-8")

    print(f"{'dataset':<16}{'compact':>9}{'v1_85':>9}{'v1_95':>9}{'v2':>9}"
          f"{'v2/compact':>12}{'v2/v1_85':>10}  v2 defaults")
    for name in sorted({r["dataset"] for r in rows}):
        by = {r["codec"]: r for r in rows if r["dataset"] == name}
        c = by["compact"]["payload_tokens"]; a = by["offu_v1_85"]["payload_tokens"]
        b = by["offu_v1_95"]["payload_tokens"]; v = by["offu_v2"]["payload_tokens"]
        defs = ",".join(by["offu_v2"]["meta"].get("defaulted", [])) or "-"
        ratios = f"{v/c:8.3f}" f"{v/a:10.3f}"
        print(f"{name:<16}{c:>9}{a:>9}{b:>9}{v:>9}{ratios}  {defs[:52]}")
    bad = [r for r in rows if not r["roundtrip"]]
    print(f"\nround-trip failures: {len(bad)}")
    for r in bad:
        print("  FAIL", r["dataset"], r["codec"], r["meta"].get("decode_error", ""))
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())