"""Build the comprehension suite for the 0.2 evaluation (candidates + TOON baselines).

Reuses the E24-B case families and question mix (synthetic tables, seeds >= 130000, so no
overlap with E20-E24 or the selector). For every case it stores the byte-exact payload and
legend of each representation the runner will transmit:

    json, csv (grammar v2), offu_v2 (grammar v2), toon (if importable),
    row_template, group_defaults

Every payload round-trips strictly before the case is accepted. Writes
datasets/comprehension_cases.json and datasets/comprehension_protocol_hash.txt.

Usage: .venv/bin/python scripts/build_comprehension_suite.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import build_e24b_suite as B

from entropy42.codecs.candidates import GroupDefaults, RowTemplate
from entropy42.codecs.tabular_codecs import MinifiedJSON
from entropy42.codecs.tabular_v2 import OffuV2Strict, TypedCSVv2
from entropy42.exact import first_difference, strict_equal
from entropy42.tokenizers import get_counter

COUNTER = get_counter("cl100k")
from entropy42.codecs.row_template_readable import ReadableRowTemplate  # noqa: E402

BASE = {
    "json": MinifiedJSON(),
    "csv": TypedCSVv2(),
    "offu_v2": OffuV2Strict(COUNTER),
    "row_template": RowTemplate(COUNTER),
    "group_defaults": GroupDefaults(COUNTER),
    # Variant tested for output-token overhead; added after the E25 run, tagged as trained.
    "row_template_readable": ReadableRowTemplate(COUNTER),
}


def _toon():
    try:
        import toon_format  # noqa: F401
    except ImportError:
        return None
    from entropy42.codecs.external import ToonCodec

    return ToonCodec()


def payloads(doc):
    out = {}
    for name, codec in BASE.items():
        enc = codec.encode(doc)
        back = codec.decode(enc.payload)
        if not strict_equal(back, doc):
            raise ValueError(f"{name} does not round-trip: {first_difference(back, doc)}")
        out[name] = {"text": enc.payload, "legend": enc.legend}
    toon = _toon()
    if toon is not None:
        enc = toon.encode(doc)
        if strict_equal(toon.decode(enc.payload), doc):
            out["toon"] = {"text": enc.payload, "legend": toon.legend}
    return out


def main() -> int:
    cases, seed = [], 130000
    while len(cases) < 24 and seed < 130200:
        seed += 1
        family = ("dict", "seq", "delta")[(seed - 130000) % 3]
        c = B._make(family, seed)
        if c is None:
            continue
        doc = _rebuild(c)
        try:
            pays = payloads(doc)
        except ValueError:
            continue
        cases.append(
            {
                "id": f"c{len(cases):02d}",
                "family": c["family"],
                "dataset": c["dataset"],
                "question": c["question"],
                "answer": c["answer"],
                "kind": c["kind"],
                "n_rows": c["n_rows"],
                "payloads": pays,
            }
        )
    out = ROOT / "datasets" / "comprehension_cases_v2.json"
    out.write_text(json.dumps(cases, indent=1))
    h = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]
    (ROOT / "datasets" / "comprehension_protocol_hash_v2.txt").write_text(h + "\n")
    print(f"cases={len(cases)} hash={h} reps={sorted(cases[0]['payloads'])}")
    return 0


def _rebuild(c):
    from entropy42.datasets.synthetic import FAMILIES

    if c["family"] == "delta":
        return B._random_walk(c["params"]["n"], c["params"]["seed"])
    if c["dataset"] == "agent_state":
        return FAMILIES["agent_state"](**c["params"]).doc
    return FAMILIES[c["dataset"]](**c["params"]).doc


if __name__ == "__main__":
    raise SystemExit(main())
