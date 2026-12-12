"""Dataset ground-truth tests.

Answers must be recomputable independently from the document; these tests
recompute them with straightforward code so a bug in the generator's queryset is
caught before it can contaminate a comprehension experiment.
"""
from __future__ import annotations

import pytest

from entropy42.datasets import all_datasets, build, event_log, users_defaults


def test_all_families_build_deterministically():
    a = all_datasets()
    b = all_datasets()
    for name in a:
        assert a[name].doc == b[name].doc
        assert [(q.q, q.answer) for q in a[name].queries] == [
            (q.q, q.answer) for q in b[name].queries
        ]


def test_seed_changes_document():
    assert users_defaults(seed=1).doc != users_defaults(seed=2).doc


def test_users_defaults_ground_truth_recomputed():
    ds = users_defaults(n=200, n_exc=9, seed=99)
    rows = ds.doc
    assert len(rows) == 200
    suspended = sum(1 for r in rows if r["status"] == "suspended")
    assert ds.queries[0].answer == str(suspended)
    premium = [str(r["id"]) for r in rows if r["plan"] == "premium"]
    assert ds.queries[1].answer == ",".join(premium)
    assert ds.queries[2].answer == str(sum(1 for r in rows if not r["verified"]))
    # every answer is a function of the doc, never a literal
    assert all(set(r) == {"id", "status", "verified", "plan"} for r in rows)


def test_users_defaults_is_actually_redundant():
    rows = users_defaults(n=1000, n_exc=3, seed=5).doc
    from collections import Counter

    for col in ("status", "verified", "plan"):
        top = Counter((type(r[col]).__name__, r[col]) for r in rows).most_common(1)[0]
        assert top[1] / len(rows) > 0.99, col


def test_event_log_run_count_is_maximal_runs():
    ds = event_log(n=300, seed=4)
    rows = ds.doc
    runs = sum(1 for a, b in zip(rows, rows[1:]) if a["status"] != b["status"]) + 1
    assert ds.queries[0].answer == str(runs)
    # timestamps strictly increase
    assert all(b["t"] > a["t"] for a, b in zip(rows, rows[1:]))


def test_incompressible_has_no_repetition():
    ds = build("incompressible", n=100, seed=3)
    nonces = [r["nonce"] for r in ds.doc]
    assert len(set(nonces)) == len(nonces)
    assert all(len(n) == 24 for n in nonces)


def test_every_family_has_answerable_queries():
    for ds in all_datasets().values():
        assert ds.queries and ds.brief
        for q in ds.queries:
            assert q.answer != "" or q.kind == "set"


@pytest.mark.parametrize("name", ["users_defaults", "event_log", "cat_lookup",
                                  "numeric_grid", "agent_state", "incompressible"])
def test_flat_tables_are_flat(name):
    from entropy42.codecs.tabular import is_flat_table

    assert is_flat_table(build(name).doc)