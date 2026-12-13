#!/usr/bin/env python
"""Tokenizer benchmark: measure real token counts of every codec on every dataset.

Usage:
    .venv/bin/python scripts/run_tokenizer_bench.py [--config configs/tokenizer_bench_v1.json]

Writes results/raw JSON, prints a markdown summary, and appends the table to
reports/tokenizer_bench.md. No network and no API usage.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.datasets import all_datasets  # noqa: E402
from entropy42.experiments.bench import (  # noqa: E402
    benchmark,
    save_results,
    summarise,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/tokenizer_bench_v1.json")
    ap.add_argument("--encodings", default="")
    args = ap.parse_args()

    cfg_path = Path(args.config)
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    encodings = (
        [e.strip() for e in args.encodings.split(",") if e.strip()]
        or cfg.get("encodings")
        or None
    )
    datasets = all_datasets()
    cells = benchmark(datasets, encodings=encodings)
    path = save_results({**cfg, "encodings": encodings}, cells, tag="tokenbench")
    print(f"wrote {path}")

    encs = sorted({c.encoding for c in cells})
    for enc in encs:
        print(f"\n### encoding: {enc}\n")
        print(summarise(cells, encoding=enc))

    report = Path("reports/tokenizer_bench.md")
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("a", encoding="utf-8") as fh:
        fh.write(f"\n## run {path.name}\n\n")
        for enc in encs:
            fh.write(f"\n### encoding: {enc}\n\n")
            fh.write(summarise(cells, encoding=enc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())