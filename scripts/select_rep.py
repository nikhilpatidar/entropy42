"""Frozen per-table representation selector, derived from E24-A/E24-B only.

E24-B result this encodes: of the row-aligned representations, OFFU V2 beat typed CSV on
default-structured tables and lost to it on a linear numeric walk; every compressed
primitive that removed a row from the prompt (index streams, offsets, frame-of-reference,
multi-column omission) lost accuracy. So the selector's candidate set is exactly the
row-aligned, accuracy-verified representations:

    typed CSV, OFFU V2, minified JSON

and it picks the candidate with the fewest prompt tokens (payload plus its legend, the same
text run_single sends), requiring an exact round-trip through that codec's decoder. No
statistic of the *question* is consulted, and no result from the evaluation suite is.

This is a pre-registered rule: it was fixed from E24-B before the selector suite was
generated. `choose` returns (name, payload, legend) and records its pricing for the report.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from entropy42.evaluators.comprehension import Condition, build_codec, encode_for_condition  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

CANDIDATES = (("csv", "typed_csv"), ("offu_v2", "offu_v2"), ("json", "minjson"))


def price(payload: str, legend: str, counter) -> int:
    return counter.count(payload + (("\n" + legend) if legend else ""))


def choose(doc, counter=None) -> tuple[str, str, str, dict[str, int]]:
    counter = counter or get_counter("cl100k")
    priced: dict[str, int] = {}
    best: tuple[int, str, str, str] | None = None
    for name, codec in CANDIDATES:
        enc = encode_for_condition(doc, Condition(name, codec), counter)
        if build_codec(codec, counter).decode(enc.payload) != doc:
            raise AssertionError(f"{name} does not round-trip: selector must never emit a lossy arm")
        cost = price(enc.payload, enc.legend, counter)
        priced[name] = cost
        if best is None or cost < best[0]:
            best = (cost, name, enc.payload, enc.legend)
    assert best is not None
    return best[1], best[2], best[3], priced


if __name__ == "__main__":
    from entropy42.datasets.synthetic import FAMILIES

    c = get_counter("cl100k")
    for fam, kw in [("event_log", dict(n=300, seed=99001)),
                    ("users_defaults", dict(n=300, seed=99002)),
                    ("numeric_grid", dict(n=200, seed=99003))]:
        doc = FAMILIES[fam](**kw).doc
        print(fam, choose(doc, c)[0], choose(doc, c)[3])
