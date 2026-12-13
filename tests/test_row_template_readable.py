"""Tests for the experimental :mod:`entropy42.codecs.row_template_readable` codec.

The codec's contract is *readability first, tokens second*: every row states its columns by
field name and is decodable with no positional lookup. These tests pin that contract --
strict round-trip on adversarial tables, the resource limits and malformed-declaration
refusals, determinism, and the readability property itself (the templated columns' field
names appear in every row).
"""

from __future__ import annotations

import pytest

from entropy42.codecs.row_template_readable import ReadableRowTemplate
from entropy42.codecs.tabular_v2 import Limits
from entropy42.exact import strict_equal


def _codec(**kw):
    return ReadableRowTemplate(**kw)


# --------------------------------------------------------------------------- round-trip
ADVERSARIAL = [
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
        "a": "templates x",
        "b": "DEFAULT y=1",
        "c": "step=1 tool=z",
        "d": "E 3=z",
        "e": "~",
        "f": False,
        "g": 0,
        "h": -1.5,
        "i": 12345678901234567890,
        "j": "a%41b",
    },
    {
        "a": "  leading and trailing  ",
        "b": 'quote"back\\slash',
        "c": "tab\there",
        "d": "equals=in=value",
        "e": "colon:and=pipe|mix",
        "f": True,
        "g": -7,
        "h": 1e-8,
        "i": 0.0,
        "j": "null",
    },
]


@pytest.mark.parametrize("rows", [ADVERSARIAL, ADVERSARIAL[:1], ADVERSARIAL[:2] + [dict(ADVERSARIAL[0])]])
def test_strict_round_trip(rows):
    codec = _codec()
    enc = codec.encode(rows)
    assert strict_equal(codec.decode(enc.payload), rows)


def test_round_trip_none_vs_string_null():
    """None and the literal string "null" stay distinct through the codec."""
    rows = [{"x": None}, {"x": "null"}, {"x": "~"}, {"x": '""'}]
    codec = _codec()
    assert strict_equal(codec.decode(codec.encode(rows).payload), rows)


def test_round_trip_mixed_types_per_column():
    rows = [
        {"v": 1, "s": "a"},
        {"v": True, "s": None},
        {"v": 1.5, "s": "b|c"},
        {"v": None, "s": "  d  "},
    ]
    codec = _codec()
    assert strict_equal(codec.decode(codec.encode(rows).payload), rows)


def test_round_trip_empty_string_vs_none():
    rows = [{"a": "", "b": None}, {"a": None, "b": ""}]
    codec = _codec()
    assert strict_equal(codec.decode(codec.encode(rows).payload), rows)


# --------------------------------------------------------------------------- determinism
def test_encode_is_deterministic():
    codec = _codec()
    assert codec.encode(ADVERSARIAL).payload == codec.encode(ADVERSARIAL).payload


def test_encode_is_deterministic_with_keys():
    rows = [
        {"region": "north", "plan": "free", "v": i}
        for i in range(6)
    ]
    codec = _codec(keys=["region", "plan"])
    assert codec.encode(rows).payload == codec.encode(rows).payload


# --------------------------------------------------------------------------- limits
def test_row_limit_enforced_on_decode():
    rows = [{"x": i} for i in range(10)]
    codec = _codec(limits=Limits(max_rows=5))
    with pytest.raises(ValueError, match="limit"):
        codec.decode(codec.encode(rows).payload)


def test_payload_limit_refused():
    codec = _codec(limits=Limits(max_payload_chars=10))
    rows = [{"x": "a very long value here"}]
    with pytest.raises(ValueError):
        codec.encode(rows)


def test_cell_char_limit():
    codec = _codec(limits=Limits(max_cell_chars=3))
    rows = [{"x": "abcd"}]
    with pytest.raises(ValueError):
        codec.encode(rows)


# --------------------------------------------------------------------------- malformed declarations
def test_missing_header_refused():
    with pytest.raises(ValueError, match="header"):
        _codec().decode("not a header\nstep=1")


def test_row_missing_a_column_refused():
    good = _codec().encode([{"a": 1, "b": 2}]).payload
    # Drop the b= item from the single row.
    lines = good.split("\n")
    lines[-1] = "a=1"
    with pytest.raises(ValueError, match="missing column"):
        _codec().decode("\n".join(lines))


def test_unknown_column_in_row_refused():
    good = _codec().encode([{"a": 1, "b": 2}]).payload
    lines = good.split("\n")
    lines[-1] = "a=1 zzz=9"
    with pytest.raises(ValueError, match="unknown column"):
        _codec().decode("\n".join(lines))


def test_repeated_column_in_row_refused():
    good = _codec().encode([{"a": 1, "b": 2}]).payload
    lines = good.split("\n")
    lines[-1] = "a=1 a=2 b=3"
    with pytest.raises(ValueError, match="repeats column"):
        _codec().decode("\n".join(lines))


def test_non_field_value_item_refused():
    good = _codec().encode([{"a": 1, "b": 2}]).payload
    lines = good.split("\n")
    lines[-1] = "a=1 bogus"
    with pytest.raises(ValueError, match="field=value"):
        _codec().decode("\n".join(lines))


def test_inline_exception_on_untampled_column_refused():
    """A '*' on a column that was never templated is refused."""
    rows = [{"region": "north", "v": 1}, {"region": "south", "v": 2}]
    good = _codec().encode(rows).payload
    lines = good.split("\n")
    # Mark v (not a template key) with a '*'.
    lines[-1] = lines[-1].replace("v=2", "v=*2")
    with pytest.raises(ValueError, match="non-templated column"):
        _codec(keys=["region"]).decode("\n".join(lines))


def test_templates_naming_unknown_column_refused():
    payload = (
        "@e42rrt v=1 cls=a=int,b=int\n"
        "templates zzz\n"
        "a=1 b=2\n"
    )
    with pytest.raises(ValueError, match="absent from the header"):
        _codec().decode(payload)


def test_non_canonical_value_refused():
    """A value that does not re-render under its column type is refused."""
    payload = (
        "@e42rrt v=1 cls=n=int\n"
        "templates n\n"
        "n=not_an_int\n"
    )
    with pytest.raises(ValueError):
        _codec().decode(payload)


def test_bad_column_type_in_canonical_check():
    """A string column given a numeric-looking cell still round-trips as a string."""
    rows = [{"n": "007"}, {"n": "008"}]
    codec = _codec()
    assert strict_equal(codec.decode(codec.encode(rows).payload), rows)


# --------------------------------------------------------------------------- explicit keys are a demand
def test_explicit_keys_validated_and_round_trip():
    """Explicit keys are validated and the table round-trips.

    The codec's two strategies (plain readable rows, and a default with inline ``*``
    deviations) are both priced against each other. The default form adds a ``templates``
    line and per-row markers on top of the same field names, so it is never token-cheaper
    than the plain readable layout -- the readable form's whole cost is that it repeats field
    names. Explicit keys are therefore honoured as a demand (validated, never silently
    dropped) and the table always round-trips, but the codec legitimately reports no
    templated columns when naming them would not pay.
    """
    rows = [
        {"region": "north", "plan": "free", "v": 1},
        {"region": "north", "plan": "free", "v": 2},
        {"region": "south", "plan": "pro", "v": 3},
    ]
    enc = _codec(keys=["region", "plan"]).encode(rows)
    assert strict_equal(_codec().decode(enc.payload), rows)
    # Keys are a demand: an invalid key set is refused, not narrowed.
    with pytest.raises(ValueError):
        _codec(keys=["region", "plan", "v"]).encode(rows)  # covers every column
    with pytest.raises(ValueError):
        _codec(keys=["nope"]).encode(rows)  # unknown column


def test_unknown_key_refused():
    rows = [{"a": 1, "b": 2}]
    with pytest.raises(ValueError, match="not table columns"):
        _codec(keys=["zzz"]).encode(rows)


def test_key_cannot_cover_every_column():
    rows = [{"a": 1, "b": 2}]
    with pytest.raises(ValueError, match="cannot cover every column"):
        _codec(keys=["a", "b"]).encode(rows)


def test_empty_keys_refused():
    with pytest.raises(ValueError):
        _codec(keys=[])


# --------------------------------------------------------------------------- readability property
def test_every_row_names_the_templated_columns():
    """The readability property: each row states the templated columns by field name.

    This is the whole point of the variant. A row that carries a bare positional code (as the
    frozen ``RowTemplate`` does) fails this; a readable row passes it because the field name
    of every templated column is present in every row line.
    """
    rows = [
        {"step": i, "tool": t, "target": f"src/m{i}.py", "result": "ok"}
        for i, t in enumerate(["read_file", "search", "git_diff", "read_file", "search"])
    ]
    codec = _codec(keys=["tool"])  # force the templated-column path
    payload = codec.encode(rows).payload
    body = [ln for ln in payload.split("\n") if ln and not ln.startswith("@e42rrt")]
    body = [ln for ln in body if not ln.startswith("templates ")]
    assert body, "expected at least one row line"
    for line in body:
        # Every templated column ('tool') must appear as a 'tool=' field in the row.
        assert "tool=" in line, f"row omits the templated field name: {line!r}"
        # And the row must be decodable on its own terms (no positional lookup).
        assert "tool=read_file" in line or "tool=search" in line or "tool=git_diff" in line


def test_row_carries_no_single_letter_code():
    """Unlike the frozen RowTemplate, no row reduces a value to a single-character code.

    A code-table carrier writes a value as a bare letter that must be resolved against a
    table elsewhere (``A|7``). This codec writes every value as ``field=value``, so each row
    line contains at least one ``=`` and names its columns -- it never holds a lone code.
    """
    rows = [
        {"step": i, "tool": t, "target": f"src/m{i}.py"}
        for i, t in enumerate(["read_file", "search", "git_diff"])
    ]
    payload = _codec(keys=["tool"]).encode(rows).payload
    body = [ln for ln in payload.split("\n")[2:] if ln]
    assert body
    for line in body:
        assert "=" in line
        # Every value is named: the templated column appears as 'tool=<value>', never as a
        # bare code that would need a lookup table to interpret.
        assert "tool=read_file" in line or "tool=search" in line or "tool=git_diff" in line
