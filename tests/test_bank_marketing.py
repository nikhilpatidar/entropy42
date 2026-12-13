"""Real-data loader tests. Skipped when the licensed dataset is not in the local cache.

The dataset is not committed (personal data), so these tests must pass in a clean checkout by
being skipped, and must exercise the loader when data is present.
"""

from __future__ import annotations

import pytest

from entropy42.datasets import bank_marketing
from entropy42.datasets.synthetic import Dataset

requires_data = pytest.mark.skipif(
    not bank_marketing.available(),
    reason="UCI Bank Marketing not cached; see datasets/SOURCES.md",
)


def test_availability_flag_is_a_bool():
    assert isinstance(bank_marketing.available(), bool)


def test_missing_file_raises_a_helpful_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="SOURCES.md"):
        bank_marketing.load(path=tmp_path / "absent.csv")


def test_hash_mismatch_is_rejected(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("a;b\n1;2\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        bank_marketing.load(path=bad)


@requires_data
def test_loader_shape_and_types():
    ds = bank_marketing.load()
    assert isinstance(ds, Dataset)
    assert len(ds.doc) == 2000
    assert ds.doc[0]["id"] == 1
    assert isinstance(ds.doc[0]["age"], int)
    assert isinstance(ds.doc[0]["emp.var.rate"], float)
    assert isinstance(ds.doc[0]["job"], str)
    assert all(len(r) == len(ds.doc[0]) for r in ds.doc)


@requires_data
def test_loader_is_deterministic():
    assert bank_marketing.load().doc == bank_marketing.load().doc


@requires_data
def test_answers_recompute_from_doc():
    ds = bank_marketing.load()
    rows = ds.doc
    yes = sum(1 for r in rows if r["y"] == "yes")
    never = sum(1 for r in rows if r["pdays"] == 999)
    assert ds.queries[0].answer == str(yes)
    assert ds.queries[2].answer == str(never)
    assert ds.queries[3].answer == max(
        {r["job"] for r in rows}, key=lambda j: sum(1 for r in rows if r["job"] == j)
    )


@requires_data
def test_no_mixed_type_columns():
    from entropy42.codecs.tabular import column_type

    ds = bank_marketing.load()
    for c in ds.doc[0]:
        assert column_type([r[c] for r in ds.doc]) != "mixed", c
