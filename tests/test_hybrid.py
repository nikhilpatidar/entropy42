"""Exact-roundtrip tests for the E24-B hybrid carrier and its encodings."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import hybrid as H

from entropy42.datasets.synthetic import FAMILIES

ADVERSARIAL = [
    {"id": 1, "txt": "a | b", "num": 10, "cat": "x, y"},
    {"id": 2, "txt": "p: q", "num": 12, "cat": "x, y"},
    {"id": 3, "txt": "", "num": 13, "cat": "a=b"},
    {"id": 4, "txt": '"quoted"', "num": 40, "cat": "a=b"},
    {"id": 5, "txt": "line\nbreak", "num": 41, "cat": "x, y"},
    {"id": 6, "txt": "π≈3", "num": 41, "cat": "a=b"},
    {"id": 7, "txt": " except 3=4", "num": 50, "cat": "a=b"},
    {"id": 8, "txt": "back\\slash", "num": 52, "cat": "x, y"},
    {"id": 9, "txt": "[1]", "num": 53, "cat": "z|w"},
]


def test_plain_roundtrip():
    H.verify(FAMILIES["event_log"](n=40, seed=97001).doc)


@pytest.mark.parametrize("kind", [k for k in H.OMITTED_KINDS if k != "default"])
def test_every_omitted_kind_roundtrips(kind):
    doc = FAMILIES["agent_state"](n_steps=40, seed=97002).doc
    cols = {
        "refs": "tool",
        "dict": "tool",
        "inv": "result",
        "runs": "result",
        "seq": "step",
        "formula": "step",
        "anchor": "step",
        "delta": "step",
        "offsets": "step",
        "for8": "step",
        "resid": "step",
    }
    if kind == "refs":
        H.verify(doc, refs={"tool": "refs"})
    else:
        H.verify(doc, encodings={cols[kind]: kind})


def test_refs_and_encodings_together():
    doc = FAMILIES["event_log"](n=60, seed=97003).doc
    H.verify(doc, encodings={"t": "for8", "id": "formula"}, refs={"status": "refs"})


def test_adversarial_values_with_refs():
    H.verify(ADVERSARIAL, refs={"cat": "refs"})


def test_adversarial_inverted_and_runs():
    H.verify(ADVERSARIAL, encodings={"txt": "inv"})
    H.verify(ADVERSARIAL, encodings={"num": "runs"})


def test_delta_and_offsets_on_irregular_numbers():
    H.verify(ADVERSARIAL, encodings={"num": "delta"})
    H.verify(ADVERSARIAL, encodings={"num": "offsets"})


def test_resid_skips_unsuitable_column():
    assert H.encoded_line("resid", "num", [5, 1, 9, 2, 7, 0, 4, 8]) is None


def test_dict_rejects_too_many_values():
    vals = [f"v{i}" for i in range(40)]
    assert H.encoded_line("dict", "c", vals) is None
    assert H.encoded_line("refs", "c", vals) is None


def test_rows_keep_only_non_omitted_columns():
    doc = FAMILIES["event_log"](n=20, seed=97004).doc
    text = H.render(doc, encodings={"t": "delta"}, refs={"status": "refs"})
    first = next(ln for ln in text.split("\n") if ln.startswith("1: "))
    assert first.count("|") == len(doc[0]) - 2  # id, job, status(inline)
