"""Property-based round-trip tests for every lossless table codec.

The generators deliberately include adversarial strings: delimiters, quotes,
backslashes, newlines, leading/trailing spaces, unicode, and values that look like
structural markers (``RUN 3 `` / ``EXC 1: `` / ``#1`` / ``id=1..2``).
"""

from __future__ import annotations

import math

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from entropy42.codecs import (
    CompactTable,
    DeltaCodec,
    DictCodec,
    MinifiedJSON,
    OffuCodec,
    RawJSON,
    RLECodec,
    TypedCSV,
)
from entropy42.codecs.cic import CIC
from entropy42.codecs.offu_v2 import OffuV2
from entropy42.tokenizers import get_counter

NASTY_STRINGS = st.one_of(
    st.text(alphabet=st.characters(blacklist_categories=["Cs"]), max_size=12),
    st.sampled_from(
        [
            "",
            "a,b",
            "a|b",
            "a\nb",
            'a"b',
            "a\\b",
            " leading",
            "trailing ",
            "RUN 3 ",
            "EXC 1: x",
            "#1",
            "id=1..2",
            "true",
            "null",
            "123",
            "DEFAULT x=1",
            "SYM a=b",
            "=",
            ":",
            "µ",
            "日本",
            "emoji🙂",
            "tab\there",
        ]
    ),
)


@st.composite
def scalar_strategy(draw, allow_null=True):
    kinds = ["str", "int", "float", "bool"] + (["null"] if allow_null else [])
    kind = draw(st.sampled_from(kinds))
    if kind == "str":
        return draw(NASTY_STRINGS)
    if kind == "int":
        return draw(st.integers(min_value=-(10**9), max_value=10**9))
    if kind == "float":
        return draw(
            st.floats(allow_nan=False, allow_infinity=False, width=64).filter(math.isfinite)
        )
    if kind == "bool":
        return draw(st.booleans())
    return None


def _homogeneous_column(values):
    ts = {type(v) for v in values if v is not None}
    return len(ts) <= 1


@st.composite
def flat_table(draw, n_rows=st.integers(min_value=0, max_value=25), with_id=True):
    n = draw(n_rows) if not isinstance(n_rows, int) else n_rows
    n_cols = draw(st.integers(min_value=1, max_value=4))
    kinds = [draw(st.sampled_from(["str", "int", "float", "bool", "null"])) for _ in range(n_cols)]

    def gen_col(kind, i):
        if kind == "str":
            return draw(NASTY_STRINGS)
        if kind == "int":
            return draw(st.integers(min_value=-(10**6), max_value=10**6))
        if kind == "float":
            return draw(st.floats(allow_nan=False, allow_infinity=False))
        if kind == "bool":
            return draw(st.booleans())
        return None

    cols = [f"c{i}" for i in range(n_cols)]
    if with_id:
        cols = ["id"] + cols
    rows = []
    for i in range(n):
        row = {}
        if with_id:
            row["id"] = i + 1
        for c, k in zip(cols[-n_cols:], kinds, strict=True):
            row[c] = gen_col(k, i)
        rows.append(row)
    return rows


LOSSLESS_CODECS = [
    TypedCSV(),
    CompactTable(),
    RLECodec(),
    DeltaCodec(),
    DictCodec(),
    OffuCodec(coverage=0.0),  # coverage 0 => partial mode listing everything
    OffuCodec(coverage=0.95),
    OffuCodec(coverage=0.95, label="users"),
    OffuV2(counter=get_counter("cl100k")),
    CIC(counter=get_counter("cl100k")),
    CIC(counter=get_counter("cl100k"), shared_dicts=False, local_search=False),
]


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(flat_table())
@pytest.mark.parametrize(
    "codec", LOSSLESS_CODECS, ids=lambda c: f"{c.name}-{getattr(c, 'coverage', '')}"
)
def test_table_codec_roundtrip(codec, rows):
    if not rows:
        # every codec requires a non-empty table; skip empty tables
        return
    try:
        enc = codec.encode(rows)
    except ValueError:
        # OFFU refuses a table it cannot represent truthfully (e.g. full mode
        # needs a contiguous id); refusing is acceptable, corruption is not.
        assert codec.name in ("offu",)
        return
    dec = codec.decode(enc.payload)
    assert dec == rows


@settings(max_examples=200, deadline=None)
@given(
    st.one_of(
        st.dictionaries(
            NASTY_STRINGS,
            st.one_of(st.integers(), st.text(max_size=8), st.booleans(), st.none()),
            max_size=5,
        ),
        st.lists(st.dictionaries(st.text(max_size=4), st.integers(), max_size=4), max_size=6),
        st.lists(flat_table(n_rows=3, with_id=False), max_size=3),
    )
)
@pytest.mark.parametrize("codec", [RawJSON(), MinifiedJSON()])
def test_json_codecs_roundtrip(codec, doc):
    enc = codec.encode(doc)
    assert codec.decode(enc.payload) == doc


@pytest.mark.parametrize("codec", LOSSLESS_CODECS, ids=lambda c: c.name)
def test_malformed_payloads_raise(codec):
    for bad in ["", "garbage", "a,b,c\n1,2", "EXC not-an-int: {}", "RUN 3 |x"]:
        with pytest.raises((ValueError, KeyError, IndexError, AssertionError)):
            codec.decode(bad)


def test_cic_delta_emits_differences():
    """Regression: plain delta once anchored every row and silently equalled raw."""
    counter = get_counter("cl100k")
    cic = CIC(counter=counter)
    body = cic._encode_mode("delta", [100, 105, 111, 118], {})
    assert body.split() == ["delta", "100", "5", "6", "7"]
    doc = [{"id": i, "t": 1_700_000_000 + 7 * i} for i in range(1, 201)]
    enc = cic.encode(doc)
    raw = cic._encode_mode("raw", [r["t"] for r in doc], {})
    assert counter.count(enc.payload) < counter.count("t:int " + raw)
    assert cic.decode(enc.payload) == doc
