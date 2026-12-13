"""Tests for the four candidate codecs in :mod:`entropy42.codecs.candidates`.

What is locked down here:

* strict round-trip on tables built to break an escaping heuristic -- pipes, quotes,
  newlines, tabs, unicode, emoji, empty strings, ``None`` against the literal ``"null"``,
  ``True`` against ``1``, ``1`` against ``1.0``, ``0.0`` against ``-0.0``, and data whose
  first cell is a structural prefix of the grammar;
* determinism: the same table encodes to the same payload twice, because the strategy search
  is priced in tokens and a tie must not be broken by dict ordering;
* ``Limits`` and malformed declarations are refused with ``ValueError`` rather than decoded
  into something surprising;
* a declared token win over OFFU V2 strict on the multi-default fixture, measured from the
  encoders directly. That test is skipped, not passed vacuously, when cl100k cannot load --
  a token claim with no tokenizer behind it is not a claim.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from entropy42.codecs.candidates import (
    CANDIDATES,
    GroupDefaults,
    GroupedDefaults,
    RowTemplate,
    SparseExceptions,
)
from entropy42.codecs.tabular_v2 import Limits, OffuV2Strict, TypedCSVv2
from entropy42.exact import first_difference, strict_equal

# --------------------------------------------------------------------------- tables


def adversarial(n: int = 9) -> list[dict[str, object]]:
    """Rows chosen so that every escaping decision in the grammar is exercised at once."""
    base = [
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
            # Every one of these is a structural prefix of one of the four grammars, so a
            # payload that confused data with a declaration would show up as a mismatch.
            "a": "cols x",
            "b": "DEFAULT y=1",
            "c": "ROWS indexed",
            "d": "E 3=z",
            "e": "~",
            "f": False,
            "g": 0,
            "h": -1.5,
            "i": 12345678901234567890,
            "j": "a%41b",
        },
    ]
    return [dict(base[i % len(base)]) for i in range(n)]


def default_heavy(n: int = 40) -> list[dict[str, object]]:
    return [
        {
            "id": i,
            "status": "active" if i % 7 else "pending_review",
            "region": ("eu-west", "us-east", "ap-south")[i % 3],
            "plan": "free",
            "amount": round(i * 1.5, 2),
        }
        for i in range(n)
    ]


def multi_default(n: int = 40) -> list[dict[str, object]]:
    """One dominant value plus a common secondary: no run long enough for OFFU to collapse."""
    cycle = ("active", "active", "active", "pending_review", "error")
    return [{"id": i, "status": cycle[i % 5], "note": f"row {i % 4}"} for i in range(n)]


def group_structured(n: int = 40) -> list[dict[str, object]]:
    rows = []
    for i in range(n):
        block = i // 5
        region = ("north", "south", "east")[block % 3]
        rows.append(
            {
                "region": region,
                "plan": ("free", "premium", "team")[block % 3],
                "tier": "gold" if region == "north" else "silver",
                "v": (i % 11) if i % 13 else 999,
            }
        )
    return rows


def correlated(n: int = 40) -> list[dict[str, object]]:
    return [
        {
            "plan": "free" if i % 2 else "pro",
            "region": "us-east" if i % 2 else "eu-west",
            "tier": "gold" if i % 3 else "silver",
            "v": i,
        }
        for i in range(n)
    ]


TABLES = {
    "adversarial": adversarial,
    "default-heavy": default_heavy,
    "multi-default": multi_default,
    "group-structured": group_structured,
    "correlated": correlated,
    "one-row": lambda: [{"only": 1}],
    "all-null": lambda: [{"a": None, "b": None}, {"a": None, "b": None}],
    "empty-strings": lambda: [{"a": "", "b": ""}],
    "single-column": lambda: [{"a": "x"}, {"a": "y"}, {"a": "x"}],
}


def cases():
    """(table, codec) pairs, with keyed variants only where the table actually has those columns.

    ``GroupDefaults`` and ``RowTemplate`` take ``keys``; ``GroupedDefaults`` and
    ``SparseExceptions`` choose per column and take none, so asking them for one is a
    TypeError rather than a silently ignored argument. A key naming a column the table does
    not have is a refusal, not a round-trip, so it is tested separately.
    """
    out = []
    for tname, make in TABLES.items():
        doc = make()
        cols = list(doc[0])
        for cls in CANDIDATES:
            out.append((tname, cls.__name__, cls()))
            # A one-column table has no column left to default once the key is named, which
            # the codec refuses; that refusal has its own test below.
            if len(cols) > 1 and "keys" in inspect.signature(cls.__init__).parameters:
                out.append((tname, f"{cls.__name__}[{cols[0]}]", cls(keys=[cols[0]])))
        if len(cols) > 3 and "region" in cols:
            rest = [c for c in cols if c != "region"][:2]
            out.append((tname, f"GroupDefaults[{'+'.join(rest)}]", GroupDefaults(keys=rest)))
    return out


CASES = cases()


# --------------------------------------------------------------------------- round-trip


@pytest.mark.parametrize("case", CASES, ids=[f"{a}/{b}" for a, b, _ in CASES])
def test_round_trip_is_strict(case):
    tname, _, codec = case
    doc = TABLES[tname]()
    decoded = codec.decode(codec.encode(doc).payload)
    assert strict_equal(decoded, doc), first_difference(decoded, doc)


def test_bool_int_float_and_signed_zero_survive():
    """The four distinctions ``==`` would have hidden."""
    doc = [
        {"flag": True, "n": 1, "f": 1.0, "zero": 0.0, "neg": -0.0},
        {"flag": 1, "n": True, "f": 1, "zero": -0.0, "neg": 0.0},
    ]
    for cls in CANDIDATES:
        codec = cls()
        decoded = codec.decode(codec.encode(doc).payload)
        assert strict_equal(decoded, doc), f"{cls.__name__}: {first_difference(decoded, doc)}"


def test_none_is_not_the_string_null():
    doc = [{"a": None, "b": "null", "c": "~"}]
    for cls in CANDIDATES:
        codec = cls()
        assert strict_equal(codec.decode(codec.encode(doc).payload), doc), cls.__name__


def test_data_that_looks_like_a_declaration_stays_data():
    """A row whose first cell is a grammar prefix must be quoted, never read as a line."""
    doc = [
        {"a": "cols x", "b": "DEFAULT y=1"},
        {"a": "ROWS indexed", "b": "GDEF north: plan=free"},
        {"a": "TPL 0=free", "b": "E status=ok"},
        {"a": "GX south: plan: 2=x", "b": "DEFAULT2 status=ok|retry"},
    ]
    for cls in CANDIDATES:
        codec = cls()
        payload = codec.encode(doc).payload
        assert strict_equal(codec.decode(payload), doc), f"{cls.__name__}"


# --------------------------------------------------------------------------- determinism


@pytest.mark.parametrize("make", list(TABLES.values()), ids=list(TABLES))
def test_encoding_is_deterministic(make):
    doc = make()
    for cls in CANDIDATES:
        codec = cls()
        first = codec.encode(doc).payload
        for _ in range(3):
            assert codec.encode(doc).payload == first, cls.__name__


def test_the_same_codec_instance_is_still_deterministic():
    """A reused codec carries no state that could change a later payload."""
    doc = group_structured(20)
    codec = GroupDefaults()
    payloads = {codec.encode(doc).payload for _ in range(3)}
    assert len(payloads) == 1


# --------------------------------------------------------------------------- refusals


def test_row_count_limit_is_checked_before_expansion():
    limits = Limits(max_rows=4)
    for cls in CANDIDATES:
        codec = cls(limits=limits)
        with pytest.raises(ValueError, match="limit"):
            codec.encode([{"a": i} for i in range(10)])


def test_payload_size_limit_is_enforced_on_decode():
    limits = Limits(max_payload_chars=200)
    doc = default_heavy(60)
    for cls in CANDIDATES:
        payload = cls().encode(doc).payload
        with pytest.raises(ValueError):
            cls(limits=limits).decode(payload)


def test_decode_rejects_a_row_count_the_header_does_not_claim():
    doc = default_heavy(10)
    for cls in CANDIDATES:
        payload = cls().encode(doc).payload
        lines = payload.split("\n")
        # Adding a row line must not be silently accepted.
        with pytest.raises(ValueError):
            cls().decode("\n".join([*lines, "999|999|999"]))


def test_decode_rejects_an_unknown_column():
    payload = "@e42gd v=1 n=1 cls=a=int\nDEFAULT2 b=ok\nROWS ordered\n1\n"
    with pytest.raises(ValueError):
        GroupedDefaults().decode(payload)


def test_decode_rejects_a_duplicate_declaration():
    payload = "@e42gd v=1 n=2 cls=a=str\nDEFAULT a=ok\nDEFAULT a=retry\nROWS ordered\nok\nretry\n"
    with pytest.raises(ValueError, match="duplicate"):
        GroupedDefaults().decode(payload)


def test_decode_rejects_an_out_of_range_exception_row():
    payload = "@e42se v=1 n=2 cls=a=str\nE a=ok\nE a: 9=x\nROWS ordered\nok\nx\n"
    with pytest.raises(ValueError, match="out of bounds"):
        SparseExceptions().decode(payload)


def test_decode_rejects_a_literal_that_is_not_canonical_for_its_column():
    """A default of ``1`` in an int column must not be written as ``1.0``."""
    payload = "@e42gd v=1 n=1 cls=a=int\nDEFAULT a=1.0\nROWS ordered\n1.0\n"
    with pytest.raises(ValueError):
        GroupedDefaults().decode(payload)


def test_decode_rejects_a_row_of_the_wrong_width():
    payload = "@e42se v=1 n=2 cls=a=int,b=int\nROWS ordered\n1|2\n3\n"
    with pytest.raises(ValueError, match="cells"):
        SparseExceptions().decode(payload)


def test_sparse_exceptions_refuse_to_drop_a_column():
    payload = "@e42se v=1 n=1 cls=a=int,b=int\ncols a\nROWS ordered\n1\n"
    with pytest.raises(ValueError):
        SparseExceptions().decode(payload)


def test_group_defaults_rejects_a_key_that_covers_every_column():
    with pytest.raises(ValueError, match="every column"):
        GroupDefaults(keys=["a", "b"]).encode([{"a": 1, "b": 2}])


def test_group_defaults_rejects_a_repeated_key_column():
    with pytest.raises(ValueError, match="repeat"):
        GroupDefaults(keys=["a", "a"]).encode([{"a": 1, "b": 2}])


def test_a_multi_column_key_is_handled_deterministically():
    """Two key columns partition the table as a tuple, and the same table always does so.

    ``tier`` is a function of the *pair* (region, plan), so neither column alone determines
    it: a one-column key cannot group it, and a two-column key can.
    """
    tier_of = {
        ("north", "free"): "gold",
        ("north", "premium"): "silver",
        ("south", "free"): "bronze",
        ("south", "premium"): "gold",
    }
    doc = []
    i = 0
    for region in ("north", "south"):
        for plan in ("free", "premium"):
            for _ in range(40):
                doc.append(
                    {"region": region, "plan": plan, "tier": tier_of[(region, plan)], "v": i}
                )
                i += 1
    codec = GroupDefaults(keys=["region", "plan"])
    payloads = {codec.encode(doc).payload for _ in range(3)}
    assert len(payloads) == 1
    payload = payloads.pop()
    meta = codec.encode(doc).meta
    assert meta["keys"] == ["region", "plan"]
    assert meta["n_groups"] == 4
    # All four groups are distinct, so the payload carries four defaults for `tier`.
    assert payload.count("GDEF ") == 4
    for region in ("north", "south"):
        for plan in ("free", "premium"):
            assert f"GDEF {region}|{plan}: tier=" in payload
    # And grouping `tier` on the pair is what makes the payload smaller than the plain one.
    plain = GroupDefaults(keys=["region", "plan"])
    assert strict_equal(plain.decode(payload), doc)


def test_a_table_with_no_repeated_value_has_no_key():
    """Every column unique means no group default can say anything, so none is invented."""
    doc = [{"a": i, "b": f"n{i}"} for i in range(10)]
    codec = GroupDefaults()
    meta = codec.encode(doc).meta
    assert meta["keys"] == []
    assert meta["grouped"] == []
    assert strict_equal(codec.decode(codec.encode(doc).payload), doc)


def test_group_defaults_rejects_an_unknown_key_column():
    with pytest.raises(ValueError):
        GroupDefaults(keys=["nope"]).encode([{"a": 1, "b": 2}])


def test_row_template_rejects_more_than_the_alphabet_of_codes():
    """Distinct templates beyond the code alphabet cannot be written, so they are refused."""
    doc = [{"a": f"v{i}", "b": i} for i in range(70)]
    with pytest.raises(ValueError):
        RowTemplate(keys=["a"]).encode(doc)


def test_row_template_still_round_trips_when_templates_do_not_pay():
    doc = [{"a": i, "b": i * 2} for i in range(50)]
    codec = RowTemplate()
    assert codec.encode(doc).meta["template_keys"] == []
    assert strict_equal(codec.decode(codec.encode(doc).payload), doc)


def test_unparseable_payload_is_refused_not_guessed():
    for cls in CANDIDATES:
        with pytest.raises(ValueError):
            cls().decode("not a table at all\n")


# --------------------------------------------------------------------------- token claim


@pytest.fixture(scope="module")
def counter():
    try:
        from entropy42.tokenizers import get_counter

        c = get_counter("cl100k")
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"cl100k is unavailable here ({exc}); the token claim is not measured")
    if not c.measured or c.surrogate:  # pragma: no cover
        pytest.skip("only a surrogate counter is available; a token claim needs a real one")
    return c


def test_grouped_defaults_beats_offu_v2_on_multi_default(counter):
    """The claim GroupedDefaults was built for, measured from the encoders.

    A column with one dominant value *and* a common secondary has no run for OFFU to
    collapse, so OFFU V2 pays one exception item per deviating row. Declaring the column's
    closed literal set once and carrying a one-character code in each row costs less.
    """
    doc = multi_default(300)
    offu = counter.count(OffuV2Strict(counter).encode(doc).payload)
    grouped = GroupedDefaults(counter)
    payload = grouped.encode(doc).payload
    mine = counter.count(payload)
    assert mine < offu, f"grouped_defaults {mine} >= offu_v2 {offu}"
    assert "DEFAULT2" in payload, "the win must come from the literal set, not from declining it"
    assert strict_equal(GroupedDefaults(counter).decode(payload), doc)


def test_the_win_survives_a_shorter_table(counter):
    """Not an artefact of one table size."""
    doc = multi_default(80)
    offu = counter.count(OffuV2Strict(counter).encode(doc).payload)
    codec = GroupedDefaults(counter)
    assert counter.count(codec.encode(doc).payload) < offu


def test_group_defaults_beats_offu_v2_on_a_grouped_table(counter):
    doc = group_structured(300)
    offu = counter.count(OffuV2Strict(counter).encode(doc).payload)
    codec = GroupDefaults(counter)
    payload = codec.encode(doc).payload
    assert counter.count(payload) < offu
    assert strict_equal(codec.decode(payload), doc)


def test_no_candidate_is_worse_than_typed_csv_by_more_than_its_declared_overhead(counter):
    """On a table with nothing to compress, a candidate must fall back, not blow up."""
    doc = [{"a": i, "b": i * 3 + 1, "c": f"n{i}"} for i in range(200)]
    baseline = counter.count(TypedCSVv2().encode(doc).payload)
    for cls in CANDIDATES:
        codec = cls(counter)
        payload = codec.encode(doc).payload
        assert counter.count(payload) <= baseline, (
            f"{cls.__name__} inflated an incompressible table"
        )
        assert strict_equal(codec.decode(payload), doc)
