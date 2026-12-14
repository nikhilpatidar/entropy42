#!/usr/bin/env python
"""Offline token benchmark for the readable row-template variant.

Usage:
    .venv/bin/python scripts/bench_row_template_readable.py
        [--out results/row_template_readable.json]

Reports, for json, typed CSV v2, OFFU V2, the frozen ``RowTemplate`` and the new
``ReadableRowTemplate``: payload tokens (cl100k), ratio to CSV and to JSON, encoder/decoder
milliseconds and strict round-trip. The fixtures are the eight ``bench_candidates.py``
shapes plus the 24 E25 comprehension tables, regenerated with the same builder calls
``scripts/build_comprehension_suite.py`` used (the synthetic generators of the E24-B suite).

Every number is measured on this machine against a tokenizer that was actually loaded; if
tiktoken's cl100k blob cannot be loaded the run says so and writes ``tokens: null`` rather
than substituting an estimate. No network, no API calls.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import build_e24b_suite as B
from bench_candidates import FIXTURES, load_counter

from entropy42.codecs.candidates import RowTemplate
from entropy42.codecs.row_template_readable import ReadableRowTemplate
from entropy42.codecs.tabular_v2 import OffuV2Strict, TypedCSVv2
from entropy42.datasets.synthetic import FAMILIES
from entropy42.exact import strict_equal

ENCODING = "cl100k"


# --------------------------------------------------------------------------- E25 tables
def _rebuild(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Rebuild one E25 document with the same builder calls the suite used."""
    if c["family"] == "delta":
        return B._random_walk(c["params"]["n"], c["params"]["seed"])
    if c["dataset"] == "agent_state":
        return FAMILIES["agent_state"](**c["params"]).doc
    return FAMILIES[c["dataset"]](**c["params"]).doc


def e25_tables() -> dict[str, list[dict[str, Any]]]:
    """The 24 E25 comprehension tables, regenerated deterministically.

    This replays the seed loop in ``scripts/build_comprehension_suite.py`` (families cycle
    dict/seq/delta from seed 130001, skipping any seed the E24-B builder rejects), so the
    tables are the same documents the E25 run transmitted. The typed-CSV payload of each is
    identical to the stored ``comprehension_cases.json``, which is how this was verified.
    """
    tables: dict[str, list[dict[str, Any]]] = {}
    seed = 130000
    while len(tables) < 24 and seed < 130200:
        seed += 1
        family = ("dict", "seq", "delta")[(seed - 130000) % 3]
        c = B._make(family, seed)
        if c is None:
            continue
        doc = _rebuild(c)
        try:
            # The suite accepts a case only if it encodes; mirror that gate here.
            TypedCSVv2().encode(doc)
        except ValueError:
            continue
        tables[f"e25-{len(tables):02d}-{family}"] = doc
    return tables


def json_payload(doc: Any) -> str:
    return json.dumps(doc, separators=(",", ":"), ensure_ascii=False)


def timed(fn: Any) -> tuple[Any, float]:
    started = time.perf_counter()
    result = fn()
    return result, (time.perf_counter() - started) * 1000.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/row_template_readable.json")
    args = ap.parse_args()

    counter, note = load_counter()
    print(note)

    def arms() -> dict[str, Any]:
        return {
            "json": None,
            "typed_csv_v2": TypedCSVv2(),
            "offu_v2": OffuV2Strict(counter),
            "row_template": RowTemplate(counter),
            "row_template_readable": ReadableRowTemplate(counter),
        }

    fixtures: dict[str, list[dict[str, Any]]] = {name: build() for name, build in FIXTURES.items()}
    fixtures.update(e25_tables())

    results: dict[str, Any] = {
        "encoding": ENCODING if counter else None,
        "tokens_measured": bool(counter),
        "tokenizer_note": note,
        "offline": True,
        "n_e25_tables": sum(1 for k in fixtures if k.startswith("e25-")),
        "fixtures": {},
    }

    for name, doc in fixtures.items():
        row: dict[str, Any] = {"n_rows": len(doc), "n_cols": len(doc[0]), "codecs": {}}
        json_tokens = counter.count(json_payload(doc)) if counter else None
        if json_tokens is not None:
            row["json_tokens"] = json_tokens

        for label, codec in arms().items():
            if label == "json":
                entry: dict[str, Any] = {"encoder_ms": 0.0, "decoder_ms": 0.0, "round_trip_strict": True}
                if json_tokens is not None:
                    entry["payload_tokens"] = json_tokens
                    entry["ratio_vs_json"] = 1.0
                row["codecs"][label] = entry
                continue
            try:
                res, enc_ms = timed(lambda c=codec, d=doc: c.encode(d))
                back, dec_ms = timed(lambda c=codec, p=res.payload: c.decode(p))
            except Exception as exc:
                row["codecs"][label] = {
                    "error": f"{type(exc).__name__}: {exc}",
                    "round_trip_strict": None,
                }
                continue
            entry = {
                "encoder_ms": round(enc_ms, 3),
                "decoder_ms": round(dec_ms, 3),
                "round_trip_strict": strict_equal(back, doc),
            }
            if counter is not None:
                entry["payload_tokens"] = counter.count(res.payload)
                if json_tokens:
                    entry["ratio_vs_json"] = round(entry["payload_tokens"] / json_tokens, 4)
            row["codecs"][label] = entry

        csv_tokens = row["codecs"].get("typed_csv_v2", {}).get("payload_tokens")
        for label, entry in row["codecs"].items():
            if csv_tokens and entry.get("payload_tokens"):
                entry["ratio_vs_csv"] = round(entry["payload_tokens"] / csv_tokens, 4)
        results["fixtures"][name] = row

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}")

    # Summary: payload tokens per fixture.
    labels = ["json", "typed_csv_v2", "offu_v2", "row_template", "row_template_readable"]
    print()
    print("payload tokens (cl100k)")
    print("fixture | rows | " + " | ".join(labels))
    for fname, row in results["fixtures"].items():
        cells = [fname, str(row["n_rows"])]
        for label in labels:
            entry = row["codecs"].get(label, {})
            if entry.get("error"):
                cells.append("refused")
            elif entry.get("payload_tokens") is not None:
                cells.append(str(entry["payload_tokens"]))
            else:
                cells.append("-")
        print(" | ".join(cells))

    # Round-trip and strictness.
    print()
    print("round-trip / refusals")
    bad = 0
    for fname, row in results["fixtures"].items():
        for label in labels[1:]:
            entry = row["codecs"].get(label, {})
            if entry.get("error"):
                print(f"  {fname:28} {label:24} REFUSED {entry['error']}")
                bad += 1
            elif entry.get("round_trip_strict") is not True:
                print(f"  {fname:28} {label:24} NOT STRICT")
                bad += 1
    print(f"  ({bad} non-strict or refused entries)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
