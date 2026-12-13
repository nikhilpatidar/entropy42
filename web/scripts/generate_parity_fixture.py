#!/usr/bin/env python3
"""Generate the TypeScript engine parity fixture from the Python codec engine.

Runs the real Python codecs (TypedCSVv2, OffuV2Strict, MinifiedJSON) and the real
``optimize`` selector over a fixed set of sample tables — including edge cases the
port is most likely to get wrong (escapes, quotes, nulls, floats, modal ties,
defaulting, unicode) — and writes every payload, round-trip verdict and selection
verdict to ``web/scripts/fixtures/engine_parity.json``.

The Node harness (``parity_check.cjs``) then re-runs the TypeScript engine over the
same samples and requires byte-identical payloads and identical round-trip verdicts.

Known JavaScript limitations deliberately excluded from the samples (documented in
the fixture metadata): whole-valued floats and -0.0 are indistinguishable from ints
after JSON.parse in JavaScript, and integers beyond Number.MAX_SAFE_INTEGER lose
precision.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from entropy42.codecs.tabular_codecs import MinifiedJSON  # noqa: E402
from entropy42.codecs.tabular_v2 import OffuV2Strict, TypedCSVv2  # noqa: E402
from entropy42 import optimize as _optimize  # noqa: E402,F401  (loads the package)

# ``entropy42.optimize`` the attribute is the re-exported function; grab the module.
opt_mod = sys.modules["entropy42.optimize"]

FORMATS = {
    "csv": lambda: TypedCSVv2(),
    "offu_v2": lambda: OffuV2Strict(None),  # character-count cost, no tokenizer
    "json": lambda: MinifiedJSON(),
}


class CharCounter:
    """Character-count counter so the recorded selection needs no tokenizer."""

    family = "chars"
    measured = True
    surrogate = False

    def count(self, text: str) -> int:
        return len(text)

    def count_many(self, texts):
        return [len(t) for t in texts]


def build_samples():
    samples = []

    def add(name, data):
        samples.append((name, data))

    # Adversarial tables are the point of the fixture: a port that gets the easy tables right
    # and the edge tables wrong would pass a parity check on the easy ones.
    add("null_vs_string_null", [{"a": None}, {"a": "null"}, {"a": "x"}, {"a": "~"}, {"a": ""}])
    add("mixed_column", [{"a": 1}, {"a": "x"}, {"a": None}, {"a": 2.5}, {"a": True}, {"a": "0~"}])
    add("delimiter_names", [{"a|b": 1, "c,d": "x", "e:f": True}, {"a|b": 2, "c,d": "y", "e:f": False}])
    add("declaration_values",
        [{"id": i, "status": ("a|b" if i % 40 < 5 else "ok")} for i in range(60)])
    add("spaced_declaration",
        [{"id": i, "status": ("a b" if i % 40 < 5 else "ok")} for i in range(60)])
    add("basic", [
        {"id": 1, "name": "alice", "active": True},
        {"id": 2, "name": "bob", "active": False},
        {"id": 3, "name": "carol", "active": True},
    ])

    add("special_strings", [
        {
            "col|pipe": "a|b",
            'q"uote': 'say "hi"',
            "back\\slash": "a\\b",
            "new\nline": "line1\nline2",
            "tab\tchar": "a\tb",
            "spaced": " leading",
            "empty": "",
            "nullstr": "null",
            "tilde": "~",
            "quotedtilde": '"~"',
            "comma": "x,y",
        },
        {
            "col|pipe": "c|d",
            'q"uote': "plain",
            "back\\slash": "z",
            "new\nline": "one",
            "tab\tchar": "b",
            "spaced": "trailing ",
            "empty": "not empty",
            "nullstr": "",
            "tilde": "not tilde",
            "quotedtilde": "plain",
            "comma": "p,q",
        },
    ])

    add("nulls", [
        {"note": None, "allnull": None, "flag": True},
        {"note": "text", "allnull": None, "flag": False},
        {"note": None, "allnull": None, "flag": True},
    ])

    # NOTE: integer-valued floats (1e16, 9999999999999998.0, 2.0) are excluded:
    # after JSON.parse, JavaScript cannot tell them apart from ints, so the TS
    # engine would classify the column differently. Documented fixture limitation.
    add("floats", [
        {"v": 0.1, "w": 1.5},
        {"v": -2.5, "w": 3.14159},
        {"v": 0.00001, "w": 1.5e-7},
        {"v": 0.0001, "w": -0.125},
        {"v": 123456.789, "w": 98765.4321},
    ])

    add("ints", [
        {"n": 0, "big": 9007199254740991},
        {"n": -5, "big": 123456789},
        {"n": 9007199254740990, "big": 1},
    ])

    add("modal_ties", [
        {"status": "ok", "n": 1},
        {"status": "bad", "n": 2},
        {"status": "ok", "n": 3},
        {"status": "bad", "n": 4},
    ])

    add("defaultable", [
        {"plan": "premium_enterprise_annual", "id": i} for i in range(10)
    ] )
    # override two rows with plain exception words (space/quote exceptions make the
    # X-line undecodable in the Python codec itself - see default_with_specials)
    samples[-1][1][4]["plan"] = "free"
    samples[-1][1][9]["plan"] = "trial"

    add("default_with_specials", [
        {"plan": "premium_enterprise_annual", "id": i} for i in range(10)
    ])
    samples[-1][1][4]["plan"] = "free tier"

    add("unicode", [
        {"café": "Ünïcødé", "数据": "日本語", "mixed": "café and 数据"},
        {"café": "plain ascii", "数据": "中文", "mixed": "plain"},
    ])

    add("bools_mixed", [
        {"m": True, "s": 1},
        {"m": False, "s": 2.5},
        {"m": "text", "s": None},
        {"m": None, "s": "tail"},
    ])

    add("single_row", [{"a": 1, "b": "x"}])

    add("empty_table", [])

    return samples


def main():
    # The optimize selector resolves a tokenizer internally; swap in a
    # character-count counter so every recorded figure is deterministic and
    # tokenizer-free (the TS side ranks by characters too).
    opt_mod.get_counter = lambda alias: CharCounter()

    out = {"meta": {"generated_by": "web/scripts/generate_parity_fixture.py",
                    "counter": "character count (no tokenizer)",
                    "known_js_limitations": [
                        "whole-valued floats and -0.0 parse as JS ints (excluded)",
                        "integers beyond Number.MAX_SAFE_INTEGER lose precision (excluded)",
                        "non-BMP characters differ between Python len() and JS string length (excluded)",
                    ]},
           "samples": []}

    for name, data in build_samples():
        entry = {"name": name, "data": data, "formats": {}}
        for fmt, make in FORMATS.items():
            codec = make()
            try:
                encoded = codec.encode(data)
            except Exception as exc:  # encode refusal is part of the contract
                entry["formats"][fmt] = {"encode_error": f"{type(exc).__name__}: {exc}"}
                continue
            rt = {"payload": encoded.payload, "legend": encoded.legend}
            try:
                decoded = codec.decode(encoded.payload)
                rt["round_trip_ok"] = bool(decoded == data)
                rt["round_trip_error"] = None
            except Exception as exc:
                rt["round_trip_ok"] = False
                rt["round_trip_error"] = f"{type(exc).__name__}: {exc}"
            entry["formats"][fmt] = rt

        # optimize() selection under the same character-count counter
        try:
            r = opt_mod.optimize(data)
            entry["optimize"] = {
                "format": r.format,
                "payload": r.payload,
                "legend": r.legend,
                "payload_chars": r.payload_tokens,
                "input_chars": r.input_tokens,
                "selection": r.selection,
            }
        except Exception as exc:
            entry["optimize"] = {"error": f"{type(exc).__name__}: {exc}"}

        out["samples"].append(entry)

    dest = Path(__file__).parent / "fixtures" / "engine_parity.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {dest}")
    for s in out["samples"]:
        rt = {f: v.get("round_trip_ok", v.get("encode_error", "?")) for f, v in s["formats"].items()}
        sel = s["optimize"].get("format", s["optimize"].get("error"))
        print(f"  {s['name']:24s} round-trips={rt} optimize={sel}")


if __name__ == "__main__":
    main()