"""Benchmark integrity tests.

These are cheap and catch the failure mode that matters most: a codec that looks
great in the token table but silently corrupts data, or a summary that mixes
tokenizers without labels.
"""

from __future__ import annotations

import pytest

from entropy42.datasets import all_datasets
from entropy42.experiments.bench import (
    LOSSLESS_ONLY,
    benchmark,
    config_hash,
    default_codecs,
    summarise,
)
from entropy42.tokenizers import get_counter


@pytest.fixture(scope="module")
def cells():
    # Restrict to one tokenizer: the property under test is fidelity, not size.
    return benchmark(all_datasets(), encodings=["cl100k"])


def test_every_lossless_codec_roundtrips(cells):
    failures = [
        (c.dataset, c.codec, c.error)
        for c in cells
        if c.codec in LOSSLESS_ONLY and not (c.ok and c.roundtrip_ok)
    ]
    assert not failures, failures


def test_every_codec_produces_a_cell(cells):
    datasets = all_datasets()
    assert len(cells) == len(datasets) * len(default_codecs())
    assert all(c.ok for c in cells), [c for c in cells if not c.ok]


def test_ratios_are_relative_to_minified_json(cells):
    by = {(c.dataset, c.codec): c for c in cells}
    for (ds, codec), c in by.items():
        if codec == "minjson":
            assert c.payload_tokens == c.raw_json_tokens
            assert c.ratio_vs_raw_json == 1.0
        assert c.raw_json_tokens > 0
        assert c.ratio_vs_raw_json >= 0


def test_pretty_json_is_more_expensive_than_minified(cells):
    by = {(c.dataset, c.codec): c for c in cells}
    for ds in {c.dataset for c in cells}:
        assert by[(ds, "raw_json")].payload_tokens > by[(ds, "minjson")].payload_tokens


def test_offu_wins_on_high_redundancy_and_not_elsewhere(cells):
    by = {(c.dataset, c.codec): c for c in cells}
    # Documented behaviour, asserted so a regression is visible.
    assert by[("users_defaults", "offu_85")].ratio_vs_raw_json < 0.05
    assert by[("incompressible", "offu_85")].ratio_vs_raw_json > 0.5


def test_summary_separates_tokenizers(cells):
    table = summarise(cells, encoding="cl100k")
    assert "users_defaults" in table and "offu_85" in table
    assert "1.00" in table


def test_config_hash_is_stable_and_sensitive():
    a = config_hash({"encodings": ["cl100k"], "x": 1})
    b = config_hash({"x": 1, "encodings": ["cl100k"]})
    c = config_hash({"encodings": ["o200k"], "x": 1})
    assert a == b
    assert a != c


def test_real_tokenizer_reports_measured():
    counter = get_counter("cl100k")
    assert counter.measured is True
    assert counter.count("hello world") > 0
    assert counter.count("") == 0
