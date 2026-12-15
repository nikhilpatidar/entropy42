"""Backward-compatibility tests: v0.1.0 payloads must still decode under grammar v2.

v0.1.0 exposed typed CSV and OFFU V2; grammar v2 replaced both with ``@e42csv``/``@e42v2``
markers. Payloads written by v0.1.0 are still on disk, so they must still decode. These
tests generate the fixtures with the *historical* codecs themselves -- which are unchanged
since v0.1.0 -- and then read them back through
:mod:`entropy42.codecs.historical`.

Each test names the property it locks down:

* a v1 payload decodes to data that is ``strict_equal`` to the source (not merely ``==``:
  ``True == 1`` and ``-0.0 == 0.0``, so ``==`` cannot certify a lossless transform);
* adversarial values survive: pipes, quotes, embedded newlines, tabs, trailing spaces,
  unicode, ``-0.0`` distinct from ``0.0``, ints past 2**53, and ``bool`` not collapsing to
  ``int``;
* ``None`` and the literal string ``"null"`` in a *string* column are the one shape v1
  cannot recover, and the tests assert that documented loss rather than hide it;
* :func:`detect_format` classifies every fixture, and refuses grammar v2 as not historical;
* grammar v2 payloads still decode through the current public :func:`entropy42.decompress`;
* a hostile ``@v2 n=100000000`` header is refused before the historical decoder allocates.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import entropy42
from entropy42.codecs.historical import (
    CSV_V1,
    CSV_V2,
    JSON,
    MAX_ROWS,
    OFFU_V2_V1,
    OFFU_V2_V2,
    UNKNOWN,
    HistoricalLimitError,
    NotHistoricalError,
    decode_historical,
    detect_format,
)
from entropy42.codecs.offu_v2 import OffuV2
from entropy42.codecs.tabular_codecs import MinifiedJSON, TypedCSV
from entropy42.errors import DecodeError
from entropy42.exact import strict_equal
from entropy42.optimize import decompress as sdk_decompress

# --------------------------------------------------------------------------- fixtures

# Every historical codec accepts a flat table of JSON scalars. The fixtures below are the
# shapes a real v0.1.0 user would have had on disk: a small one, a repetitive one that makes
# OFFU V2's defaulting pay (so the ``@v2`` grammar is actually exercised, not just its
# compact-table fallback), and one stuffed with adversarial values.
SMALL = [{"id": 1, "status": "ok"}, {"id": 2, "status": "failed"}]

REPETITIVE = [
    {"id": i, "status": "ok" if i % 3 else "bad", "plan": "free", "verified": i % 2 == 0}
    for i in range(1, 40)
]

# Adversarial values, with ``None`` confined to a column that is *typed int*: a column whose
# non-null values are all strings is typed ``str`` by v1's ``column_type``, and that is the
# one place v1 loses information (see test_none_in_a_string_column_is_not_recoverable).
ADVERSARIAL = [
    {
        "pipe": "a|b",
        "comma": "c,d",
        "quote": 'he said "hi"',
        "newline": "line1\nline2",
        "tab": "tab\there",
        "trailing": "end ",
        "empty": "",
        "unicode": "héllo → 日本 🀄",
        "nullable": None,
        "flag": True,
        "count": 1,
        "zero": -0.0,
        "small": 0.5,
        "huge": 10**25,
        "negative": -(2**62),
    },
    {
        "pipe": "|",
        "comma": ",",
        "quote": "'",
        "newline": "\n",
        "tab": "\t",
        "trailing": " start",
        "empty": "x",
        "unicode": "",
        "nullable": 7,
        "flag": False,
        "count": 2,
        "zero": 0.0,
        "small": -1.25e-8,
        "huge": -(10**25),
        "negative": 2**62 + 1,
    },
]

ALL_NULL = [{"a": None, "b": None}, {"a": None, "b": None}]

SINGLE_COLUMN = [{"id": 1}, {"id": 2}]

FIXTURES = {
    "small": SMALL,
    "repetitive": REPETITIVE,
    "adversarial": ADVERSARIAL,
    "all_null": ALL_NULL,
    "single_column": SINGLE_COLUMN,
}

#: The historical codecs, exactly as v0.1.0's registry built them.
HISTORICAL_CODECS = {"csv": TypedCSV, "offu_v2": OffuV2, "json": MinifiedJSON}


def payloads_for(data: list[dict]):
    """Yield ``(format_name, payload)`` for a fixture, encoded by the historical codecs."""
    for name, codec_cls in HISTORICAL_CODECS.items():
        yield name, codec_cls().encode(data).payload


# --------------------------------------------------------------------------- decoding


@pytest.mark.parametrize("fixture", sorted(FIXTURES))
@pytest.mark.parametrize("fmt", ["csv", "offu_v2"])
def test_v1_tabular_payload_round_trips_exactly(fixture, fmt):
    """A v1 typed-CSV or OFFU V2 payload decodes to data strict-equal to its source."""
    data = FIXTURES[fixture]
    payload = dict(payloads_for(data))[fmt]
    decoded = decode_historical(payload)
    assert strict_equal(decoded, data), "v1 payload did not reconstruct exactly"


def test_offu_v2_fixture_exercises_both_v1_grammars():
    """The fixtures reach both v1 spellings, not just the compact-table fallback.

    v0.1.0's OFFU V2 encoder falls back to a compact pipe table whenever no column's
    defaulting pays, which is the common case for a small table. If every fixture landed on
    the fallback the ``@v2`` grammar would never be tested.
    """
    small_payload = dict(payloads_for(SMALL))["offu_v2"]
    repetitive_payload = dict(payloads_for(REPETITIVE))["offu_v2"]
    assert small_payload.startswith("id:"), "small table should take the compact fallback"
    assert repetitive_payload.startswith("@v2 "), "repetitive table should use the @v2 grammar"
    assert detect_format(repetitive_payload) == OFFU_V2_V1


@pytest.mark.parametrize("fixture", sorted(FIXTURES))
def test_json_payload_is_recognised_but_not_historical(fixture):
    """Minified JSON decodes through the public path, not the historical one.

    JSON was always lossless and needs no retroactive decoder, so ``decode_historical``
    refuses it and :func:`detect_format` still names it.
    """
    data = FIXTURES[fixture]
    payload = MinifiedJSON().encode(data).payload
    assert detect_format(payload) == JSON
    with pytest.raises(NotHistoricalError):
        decode_historical(payload)


def test_adversarial_values_survive_individually():
    """Name the values that must not be mangled, so a regression points at one of them."""
    data = ADVERSARIAL
    for fmt in ("csv", "offu_v2"):
        decoded = decode_historical(dict(payloads_for(data))[fmt])
        # -0.0 and 0.0 are == but distinct; strict_equal is the only test that can tell.
        assert strict_equal(decoded[0]["zero"], -0.0)
        assert not strict_equal(decoded[1]["zero"], -0.0)
        # bools must not become ints.
        assert decoded[0]["flag"] is True
        assert decoded[1]["flag"] is False
        # ints past 2**53 must not become floats.
        assert decoded[0]["huge"] == 10**25
        assert isinstance(decoded[0]["huge"], int)
        assert not isinstance(decoded[0]["huge"], float)
        assert decoded[0]["pipe"] == "a|b"
        assert decoded[1]["pipe"] == "|"
        assert decoded[1]["comma"] == ","
        assert decoded[0]["quote"] == 'he said "hi"'
        assert decoded[0]["newline"] == "line1\nline2"
        assert decoded[0]["tab"] == "tab\there"
        assert decoded[0]["trailing"] == "end "
        assert decoded[1]["trailing"] == " start"
        assert decoded[0]["empty"] == ""
        assert decoded[0]["unicode"] == "héllo → 日本 🀄"
        assert decoded[1]["unicode"] == ""
        assert decoded[1]["negative"] == 2**62 + 1


def test_none_in_a_string_column_is_not_recoverable():
    """The one v0.1.0 shape that cannot be recovered -- asserted, not hidden.

    v1's ``column_type`` types a column from its non-null values, so a column holding
    ``None`` and strings is typed ``str``; ``parse_scalar("null", "str")`` returns the
    *string* ``"null"``. ``None`` and the literal ``"null"`` therefore collapse to the same
    cell. This is a property of the historical codec, which is unchanged since v0.1.0, and
    "fixing" it here would break payloads that already round-tripped.
    """
    data = [{"s": None, "t": "x"}, {"s": "null", "t": "y"}]
    payload = TypedCSV().encode(data).payload
    decoded = decode_historical(payload)
    # Both source values come back as the string "null": the distinction is gone.
    assert decoded[0]["s"] == "null" and decoded[1]["s"] == "null"
    assert not strict_equal(decoded, data)
    # ... but a None in a column typed something else does survive: "n" is typed int.
    kept = [{"s": "x", "n": None}, {"s": "y", "n": 2}]
    assert strict_equal(decode_historical(TypedCSV().encode(kept).payload), kept)


def test_trailing_newline_is_tolerated():
    """``decompress`` strips a trailing newline; ``decode_historical`` must too."""
    payload = dict(payloads_for(SMALL))["csv"]
    assert strict_equal(decode_historical(payload + "\n"), SMALL)
    assert strict_equal(decode_historical(payload + "\n\n"), SMALL)


# --------------------------------------------------------------------------- detection


def test_detector_classifies_every_historical_fixture():
    for fixture, data in sorted(FIXTURES.items()):
        csv_payload = dict(payloads_for(data))["csv"]
        assert detect_format(csv_payload) == CSV_V1, fixture

        offu_payload = dict(payloads_for(data))["offu_v2"]
        if offu_payload.startswith("@v2 "):
            assert detect_format(offu_payload) == OFFU_V2_V1, fixture
        elif fixture == "single_column":
            # One column means no delimiter to distinguish a compact table from typed CSV;
            # both decode identically, so either label routes correctly.
            assert detect_format(offu_payload) in (CSV_V1, OFFU_V2_V1), fixture
        else:
            # The compact-table fallback: a comma type header over pipe-delimited rows.
            assert detect_format(offu_payload) == OFFU_V2_V1, fixture
        assert strict_equal(decode_historical(offu_payload), data), fixture


def test_detector_classifies_grammar_v2():
    data = [{"id": 1, "status": "ok"}, {"id": 2, "status": "failed"}]
    for fmt, expected in (("csv", CSV_V2), ("offu_v2", OFFU_V2_V2)):
        payload = entropy42.compress(data, format=fmt).payload
        assert payload.startswith("@e42"), fmt
        assert detect_format(payload) == expected, fmt


def test_labelled_compact_table_is_recognised():
    """``@name|col:type,...`` decodes: the label is joined with ``|``, columns stay comma."""
    from entropy42.codecs.tabular_codecs import CompactTable

    data = [{"id": 1, "s": "a|b"}, {"id": 2, "s": "c"}]
    payload = CompactTable(label="users").encode(data).payload
    assert payload.startswith("@users|")
    assert detect_format(payload) == OFFU_V2_V1
    assert strict_equal(decode_historical(payload), data)


def test_detector_never_raises():
    """Detection routes a payload; the decoder produces the real failure."""
    for payload in ["", "   ", "\n\n", "garbage", "@unknown x=1", 42, None]:
        assert detect_format(payload) == UNKNOWN


def test_detection_does_not_validate_json():
    """A payload opening with ``{`` is named json even when it is not valid JSON.

    Detection reads the header and stops; it never parses. Validation belongs to the
    decoder, so a malformed document is still routed to the JSON path and fails there.
    """
    assert detect_format("{not json") == JSON
    with pytest.raises(DecodeError):
        entropy42.decompress("{not json", format="json")


def test_v2_payloads_are_refused_as_not_historical():
    data = [{"id": 1, "status": "ok"}]
    for fmt in ("csv", "offu_v2"):
        payload = entropy42.compress(data, format=fmt).payload
        with pytest.raises(NotHistoricalError, match="grammar v2"):
            decode_historical(payload)


# --------------------------------------------------------------------------- v2 unchanged


@pytest.mark.parametrize("fixture", sorted(FIXTURES))
def test_v2_payloads_still_decode_through_the_public_api(fixture):
    """Grammar v2 is untouched by any of this: ``decompress`` still round-trips."""
    data = FIXTURES[fixture]
    if fixture == "all_null":
        # An all-null column is refused by the strict v2 codecs; not a regression.
        pytest.skip("all-null columns are not representable in grammar v2")
    for fmt in ("csv", "offu_v2", "json"):
        payload = entropy42.compress(data, format=fmt).payload
        assert strict_equal(entropy42.decompress(payload, format=fmt), data), fmt


# --------------------------------------------------------------------------- resource limits


@pytest.mark.parametrize(
    "header",
    [
        "@v2 n=100000000 cls=id=int,status=str",
        "@v2 n=100000000 cls=status=str",
        f"@v2 n={MAX_ROWS + 1} cls=id=int",
    ],
)
def test_hostile_row_count_is_refused_before_allocating(header):
    """A huge declared ``n`` is a refusal, not an out-of-memory kill.

    ``OffuV2.decode`` builds one dict per declared row from the header alone. Only the
    guard raises ``HistoricalLimitError``, so the exception type proves the decoder never
    ran -- which is what keeps a hostile payload from exhausting memory.
    """
    with pytest.raises(HistoricalLimitError, match="refusing"):
        decode_historical(header)


def test_hostile_id_range_is_refused_before_allocating():
    """``id=a..b`` materialises ``b - a + 1`` integers before any row is read.

    The ``n=`` check alone does not cover this: the range below declares ``n=5``, so only
    the extent check catches it. Unchecked, it is a ``MemoryError``.
    """
    payload = "@v2 n=5 cls=id=int,status=str\nid=1..100000000\nDEFAULT status=ok"
    with pytest.raises(HistoricalLimitError, match="id range"):
        decode_historical(payload)


def test_a_payload_at_the_limit_is_not_refused():
    """The guard refuses over the limit, not at it -- a legal 100k-row payload decodes."""
    data = [{"id": i, "status": "ok"} for i in range(1, MAX_ROWS + 1)]
    payload = TypedCSV().encode(data).payload
    assert detect_format(payload) == CSV_V1
    decoded = decode_historical(payload)
    assert len(decoded) == MAX_ROWS
    assert strict_equal(decoded[-1], data[-1])


# --------------------------------------------------------------------------- documented usage
#
# ``entropy42.decompress(payload)`` with no explicit format is meant to auto-detect: for a
# v0.1.0 payload it routes to :func:`decode_historical`, and for everything else to the
# current registry. Wiring that lives in ``optimize.py``; the call a caller makes is:
#
#     >>> from entropy42.codecs.historical import decode_historical, detect_format
#     >>> payload = TypedCSV().encode([{"id": 1, "status": "ok"}]).payload
#     >>> detect_format(payload)
#     'csv-v1'
#     >>> decode_historical(payload)
#     [{'id': 1, 'status': 'ok'}]
#
# v2 payloads keep working through the current public format:
#
#     >>> entropy42.compress([{"id": 1, "status": "ok"}], format="csv").format
#     'csv'


# --------------------------------------------------------------------------- explicit format
#
# A caller that knows the grammar passes ``format=``. That must still reach the historical
# decoder for a payload of the *same* grammar -- otherwise the explicit argument regresses
# every v0.1.0 file, and ``format=None`` alone would be the only working spelling. A wrong
# claim stays an error rather than decoding garbage.


def test_explicit_format_decodes_a_matching_v1_offu_payload():
    payload = OffuV2().encode(REPETITIVE).payload
    assert detect_format(payload) == OFFU_V2_V1
    assert strict_equal(sdk_decompress(payload, format="offu_v2"), REPETITIVE)


def test_explicit_format_decodes_a_matching_v1_csv_payload():
    payload = TypedCSV().encode(SMALL).payload
    assert detect_format(payload) == CSV_V1
    assert strict_equal(sdk_decompress(payload, format="csv"), SMALL)


def test_explicit_format_mismatch_is_still_an_error():
    payload = OffuV2().encode(SMALL).payload
    with pytest.raises(DecodeError, match="missing '@e42csv"):
        sdk_decompress(payload, format="csv")
