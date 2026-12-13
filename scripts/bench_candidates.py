#!/usr/bin/env python
"""Offline token benchmark for the four candidate codecs in ``codecs.candidates``.

Usage:
    .venv/bin/python scripts/bench_candidates.py [--out results/candidates-offline.json]

Every number written here is measured on this machine against a tokenizer that was actually
loaded. If tiktoken (or its cl100k blob) cannot be loaded, the run says so, skips the token
columns, and writes ``tokens: null`` -- it never substitutes an estimate for a measurement.
No network, no API calls.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs.candidates import CANDIDATES
from entropy42.codecs.tabular_v2 import OffuV2Strict, TypedCSVv2
from entropy42.exact import strict_equal

ENCODING = "cl100k"

# --------------------------------------------------------------------------- fixtures
# Every fixture is generated here, deterministically, with no random seed and no I/O. The
# shapes are the ones the candidates were built for; a fixture that no candidate was built
# for is included too, because "does not pay" is a result.
REGIONS = ("eu-west", "us-east", "ap-south")
PLANS = ("free", "pro", "team")


def default_heavy(n: int) -> list[dict[str, Any]]:
    """One dominant value per categorical column, exceptions interleaved, not clustered."""
    return [
        {
            "id": i,
            "status": "active" if i % 9 else "pending_review",
            "region": REGIONS[i % len(REGIONS)] if i % 5 else "us-east",
            "plan": "free",
            "amount": round(i * 1.5, 2),
        }
        for i in range(n)
    ]


def multi_default(n: int) -> list[dict[str, Any]]:
    """One dominant value plus a *common secondary*: no run to compress, so OFFU pays per row."""
    cycle = ("active", "active", "active", "pending_review", "error")
    return [
        {"id": i, "status": cycle[i % 5], "note": f"row {i % 4}"} for i in range(n)
    ]


def clustered_default(n: int) -> list[dict[str, Any]]:
    """The case single-default OFFU was built for: exceptions arrive in long runs."""
    return [
        {
            "id": i,
            "status": "pending_review" if (i // 40) % 2 else "active",
            "region": REGIONS[(i // 25) % 3],
            "plan": PLANS[(i // 60) % 3],
        }
        for i in range(n)
    ]


def group_structured(n: int) -> list[dict[str, Any]]:
    """A key column partitions the table; one column's default depends on that key."""
    rows = []
    for i in range(n):
        block = i // 20
        region = REGIONS[block % 3]
        rows.append(
            {
                "region": region,
                "plan": PLANS[block % 3],
                "tier": "gold" if region == "eu-west" else "silver",
                "v": (i % 13) if i % 17 else 999,
            }
        )
    return rows


def correlated(n: int) -> list[dict[str, Any]]:
    """Two columns that never vary independently: a joint template is the natural code."""
    return [
        {
            "plan": "free" if i % 2 else "pro",
            "region": "us-east" if i % 2 else "eu-west",
            "tier": "gold" if i % 3 else "silver",
            "v": i,
        }
        for i in range(n)
    ]


def linear_walk(n: int) -> list[dict[str, Any]]:
    """Numeric columns with almost no repetition: nothing here should compress."""
    x = y = 0
    rows = []
    for i in range(n):
        x += 1 if i % 3 else -2
        y -= 3 if i % 7 else 5
        rows.append({"step": i, "x": x, "y": y, "label": f"s{i % 97}"})
    return rows


def adversarial(n: int) -> list[dict[str, Any]]:
    """Pipes, quotes, newlines, unicode, empty strings, None vs "null", True vs 1, +/-0.0."""
    base = [
        {
            "a": 'x|y "z"',
            "b": "line\nbreak",
            "c": "",
            "d": None,
            "e": "null",
            "f": True,
            "g": 1,
            "h": 1.0,
            "i": 0.0,
            "j": "-0.0",
        },
        {
            "a": "",
            "b": None,
            "c": "null",
            "d": "é中\U0001f600",
            "e": None,
            "f": 1,
            "g": True,
            "h": 1,
            "i": -0.0,
            "j": "",
        },
        {
            "a": "cols x",
            "b": "DEFAULT y=1",
            "c": "ROWS indexed",
            "d": "E 3=z",
            "e": "~",
            "f": False,
            "g": 0,
            "h": -1.5,
            "i": 12345678901234567890,
            "j": "a%41b",
        },
    ]
    out = [base[i % len(base)] for i in range(n)]
    return [dict(r) for r in out]


FIXTURES = {
    "default-heavy-600": lambda: default_heavy(600),
    "default-heavy-1000": lambda: default_heavy(1000),
    "multi-default-300": lambda: multi_default(300),
    "clustered-default-600": lambda: clustered_default(600),
    "group-structured-600": lambda: group_structured(600),
    "correlated-600": lambda: correlated(600),
    "linear-walk-600": lambda: linear_walk(600),
    "adversarial-30": lambda: adversarial(30),
}


# --------------------------------------------------------------------------- tokenizer
def load_counter() -> tuple[Any, str]:
    """The real cl100k counter, or a note explaining why there is none.

    Returns ``(counter_or_None, note)``. The caller must report ``tokens: null`` when the
    counter is None -- writing an estimate under a token column would be fabrication.
    """
    try:
        from entropy42.tokenizers import get_counter

        counter = get_counter(ENCODING)
    except Exception as exc:  # pragma: no cover - depends on the environment
        return None, f"{ENCODING} unavailable ({type(exc).__name__}: {exc}); token columns skipped"
    if not counter.measured or counter.surrogate:  # pragma: no cover
        return None, "only a surrogate counter is available; token columns skipped"
    return counter, f"measured with tiktoken {ENCODING}"


def toon_codec() -> Any:
    """TOON, imported lazily, or None with a printed reason.

    ``ToonCodec`` itself constructs without touching ``toon_format`` -- it imports it inside
    ``encode`` -- so the package is probed here and the arm is dropped before the table is
    built, rather than recording a refusal for every fixture.
    """
    try:
        import toon_format  # noqa: F401
    except Exception as exc:
        print(f"note: toon_format is not installed ({exc}); TOON is excluded from the table")
        return None
    from entropy42.codecs.external import ToonCodec

    return ToonCodec()


def json_payload(doc: Any) -> str:
    return json.dumps(doc, separators=(",", ":"), ensure_ascii=False)


def timed(fn: Any) -> tuple[Any, float]:
    started = time.perf_counter()
    result = fn()
    return result, (time.perf_counter() - started) * 1000.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/candidates-offline.json")
    args = ap.parse_args()

    counter, note = load_counter()
    print(note)
    toon = toon_codec()

    # Baselines are fixed codecs; candidates are constructed with the same counter so their
    # strategy search is priced in the same units the table reports.
    def arms() -> dict[str, Any]:
        base: dict[str, Any] = {
            # JSON is the baseline: minified text, priced by the counter below.
            "json": None,
            "typed_csv_v2": TypedCSVv2(),
            "offu_v2_strict": OffuV2Strict(counter),
        }
        if toon is not None:
            base["toon"] = toon
        for cls in CANDIDATES:
            base[f"candidate:{cls.name}"] = cls(counter)
        return base

    results: dict[str, Any] = {
        "encoding": ENCODING if counter else None,
        "tokens_measured": bool(counter),
        "tokenizer_note": note,
        "offline": True,
        "fixtures": {},
    }

    for name, build in FIXTURES.items():
        doc = build()
        codec_arms = arms()
        row: dict[str, Any] = {"n_rows": len(doc), "n_cols": len(doc[0]), "codecs": {}}
        if counter is not None:
            row["json_tokens"] = counter.count(json_payload(doc))
        json_tokens = row.get("json_tokens")

        for label, codec in codec_arms.items():
            if label == "json":
                # JSON is a baseline, not a codec: its payload is the minified document.
                entry = {"encoder_ms": 0.0, "decoder_ms": 0.0, "round_trip_strict": True}
                if counter is not None:
                    entry["payload_tokens"] = counter.count(json_payload(doc))
                    if json_tokens:
                        entry["ratio_vs_json"] = 1.0
                row["codecs"][label] = entry
                continue
            entry: dict[str, Any] = {}
            try:
                res, enc_ms = timed(lambda c=codec, d=doc: c.encode(d))
                back, dec_ms = timed(lambda c=codec, p=res.payload: c.decode(p))
            except Exception as exc:
                row["codecs"][label] = {
                    "error": f"{type(exc).__name__}: {exc}",
                    "round_trip_strict": None,
                }
                continue
            entry["encoder_ms"] = round(enc_ms, 3)
            entry["decoder_ms"] = round(dec_ms, 3)
            entry["round_trip_strict"] = strict_equal(back, doc)
            if counter is not None:
                entry["payload_tokens"] = counter.count(res.payload)
                if json_tokens:
                    entry["ratio_vs_json"] = round(entry["payload_tokens"] / json_tokens, 4)
            row["codecs"][label] = entry

        # Ratios against the two reference payloads, computed from measurements only.
        csv_tokens = row["codecs"].get("typed_csv_v2", {}).get("payload_tokens")
        for label, entry in row["codecs"].items():
            if csv_tokens and entry.get("payload_tokens"):
                entry["ratio_vs_csv"] = round(entry["payload_tokens"] / csv_tokens, 4)
        results["fixtures"][name] = row

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}")

    # Summary: payload tokens per fixture, or the refusal that caused one.
    labels = ["json_ref", "typed_csv_v2", "offu_v2_strict"] + (["toon"] if toon else []) + [
        f"candidate:{c.name}" for c in CANDIDATES
    ]
    header = ["fixture", "rows", "json"] + [c.split(":")[-1] for c in labels[1:]]
    print()
    print("payload tokens (ratio to minified JSON); " + header[0])
    print(" | ".join(header))
    for fname, row in results["fixtures"].items():
        cells = [fname, str(row["n_rows"]), str(row.get("json_tokens", "-"))]
        for label in labels[1:]:
            entry = row["codecs"].get(label, {})
            tokens = entry.get("payload_tokens")
            if tokens and row.get("json_tokens"):
                cells.append(f"{tokens} ({tokens / row['json_tokens']:.3f})")
            elif entry.get("error"):
                cells.append("refused")
            else:
                cells.append("-")
        print(" | ".join(cells))

    print()
    print("round-trip strict equality and timings")
    for fname, row in results["fixtures"].items():
        for label in labels[1:]:
            entry = row["codecs"].get(label, {})
            if entry.get("error"):
                print(f"  {fname:22} {label:22} REFUSED {entry['error']}")
            else:
                print(
                    f"  {fname:22} {label:22} strict={entry['round_trip_strict']!s:5} "
                    f"enc={entry['encoder_ms']:.2f}ms dec={entry['decoder_ms']:.2f}ms"
                )
    return 0


if __name__ == "__main__":
    sys.exit(main())
