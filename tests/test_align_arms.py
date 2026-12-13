"""Exact-reconstruction tests for the E24-A alignment arms."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import align_arms as A

from entropy42.datasets.synthetic import FAMILIES


@pytest.mark.parametrize("arm", A.ARMS)
def test_adversarial_values_roundtrip(arm):
    A.verify(A.ADVERSARIAL_DOC, arm)


@pytest.mark.parametrize("arm", A.ARMS)
@pytest.mark.parametrize(
    "fam,kw",
    [
        ("users_defaults", dict(n=40, n_exc=3, seed=95001)),
        ("event_log", dict(n=60, seed=95001)),
        ("cat_lookup", dict(n=40, seed=95001)),
        ("numeric_grid", dict(n=25, seed=95001)),
    ],
)
def test_synthetic_roundtrip(arm, fam, kw):
    A.verify(FAMILIES[fam](**kw).doc, arm)


@pytest.mark.parametrize("arm", A.ARMS)
def test_every_value_appears_once(arm):
    """Identical information: each scalar is present in the payload, no rows dropped."""
    doc = FAMILIES["users_defaults"](n=30, n_exc=3, seed=95002).doc
    text = A.render(doc, arm)
    back = A.parse(text, arm)
    assert back == doc
    assert len(back) == len(doc)
