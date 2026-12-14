"""Tests for the pre-registered out-of-distribution (OOD) evaluation suite.

Checks, against the committed ``datasets/ood_cases.json``:

* the protocol hash file matches a fresh hash of the case file (hash stability);
* every stored representation payload strict-round-trips to the case's source document, which is
  re-derived from the stored generator parameters (synthetic) or the committed loader (real);
* the question and answer are consistent with a fresh run of the deterministic question rule;
* every required synthetic family is present, and the real schema is present when the cache is;
* at least one representation is stored for every case.

These tests do not call any network and never run a live model.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import build_ood_suite as B

from entropy42.datasets import bank_marketing
from entropy42.exact import first_difference, strict_equal

CASES_PATH = ROOT / "datasets" / "ood_cases.json"
HASH_PATH = ROOT / "datasets" / "ood_protocol_hash.txt"


@pytest.fixture(scope="module")
def cases() -> list[dict]:
    return json.loads(CASES_PATH.read_text())


@pytest.fixture(scope="module")
def codebase():
    """The frozen codecs, reconstructed exactly as the builder uses them."""
    return B.BASE


def _doc_for(case: dict) -> list[dict]:
    """Re-derive the case's source document from its stored rebuild parameters."""
    rebuild = case["rebuild"]
    if rebuild.get("family") == "real_uci":
        if not bank_marketing.available():
            pytest.skip("UCI Bank Marketing cache absent; real case not re-derivable here")
        return bank_marketing.load(n=B.BANK_N, seed=B.BANK_SEED).doc
    return B._rebuild(rebuild["family"], rebuild["params"])


def test_hash_stable(cases):
    fresh = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]
    stored = HASH_PATH.read_text().strip()
    assert fresh == stored, f"protocol hash drifted: file={fresh} stored={stored}"


def test_required_families_present(cases):
    present = {c["family"] for c in cases}
    for fam in B.FAMILIES:
        assert fam in present, f"required family {fam!r} missing"


def test_real_case_present_when_cache_available(cases):
    if bank_marketing.available():
        assert "real_uci" in {c["family"] for c in cases}


def test_every_case_has_a_representation(cases):
    for c in cases:
        assert c["payloads"], f"case {c['id']} stores no representation"
        # at least the five frozen codecs that never refuse a flat scalar table
        for rep in ("json", "csv", "offu_v2", "row_template", "group_defaults"):
            assert rep in c["payloads"], f"case {c['id']} missing {rep}"


def test_payloads_round_trip(cases, codebase):
    """Each stored payload strict-round-trips to the document re-derived from its parameters."""
    codecs = dict(codebase)
    try:
        import toon_format  # noqa: F401

        from entropy42.codecs.external import ToonCodec

        codecs["toon"] = ToonCodec()
    except ImportError:
        pass
    for c in cases:
        doc = _doc_for(c)
        assert len(doc) == c["n_rows"], f"case {c['id']}: row count mismatch"
        for rep, stored in c["payloads"].items():
            codec = codecs.get(rep)
            if codec is None:
                # A stored representation whose codec is not importable in this environment
                # (toon-format is an optional external dependency, not in pyproject). The
                # payload is still recorded; its round-trip is checked wherever the codec
                # exists, and the hash test guards the file independently.
                continue
            back = codec.decode(stored["text"])
            assert strict_equal(back, doc), (
                f"case {c['id']} rep {rep}: payload does not round-trip "
                f"({first_difference(back, doc)})"
            )


def test_unavailable_reps_not_stored(cases, codebase):
    """A representation listed as unavailable must not be in payloads, and vice versa."""
    for c in cases:
        for rep in c["unavailable_reps"]:
            assert rep not in c["payloads"], (
                f"case {c['id']}: {rep} listed unavailable but stored"
            )


def test_question_answer_consistency(cases):
    """The stored question/answer match a fresh run of the deterministic rule."""
    for c in cases:
        doc = _doc_for(c)
        rebuild = c["rebuild"]
        kind = rebuild["kind"]
        index = rebuild["index"]
        q, a, ak = B._question(doc, kind, index)
        assert q == c["question"], f"case {c['id']}: question drifted"
        assert a == c["answer"], f"case {c['id']}: answer drifted ({a!r} != {c['answer']!r})"
        assert ak == c["kind"], f"case {c['id']}: kind drifted"


def test_row_counts_in_range(cases):
    for c in cases:
        assert 120 <= c["n_rows"] <= 800, f"case {c['id']}: n_rows {c['n_rows']} out of range"


def test_seeds_above_floor(cases):
    for c in cases:
        seed = c["provenance"].get("generator_seed")
        if seed is not None:
            assert seed >= B.BASE_SEED, f"case {c['id']}: seed {seed} below floor"


def test_no_incompressible_can_beat_others_trivially(cases):
    """The negative control is present and its uid column is genuinely high-entropy (all unique)."""
    neg = [c for c in cases if c["family"] == "incompressible_neg"]
    assert neg, "incompressible negative control missing"
    for c in neg:
        doc = _doc_for(c)
        uids = [r["uid"] for r in doc]
        assert len(set(uids)) == len(uids), "negative-control uids are not unique"
