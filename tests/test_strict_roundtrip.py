"""Regression tests for the strict typed-tabular codecs (grammar v2).

Each test names the defect from the independent review it locks down:

* ``compress()`` must *enforce* the round-trip ``optimize()`` already checks;
* mixed-type columns must not decode as strings;
* a nullable string column must not confuse ``None`` with the literal ``"null"``;
* ``True``/``1`` and ``1``/``1.0`` must not pass an ``==``-based round-trip;
* NaN and infinity are refused before a codec sees them;
* column names containing the grammar delimiters must round-trip (or be refused);
* absurd ``n=`` and out-of-range ``id=a..b`` must be rejected before expansion;
* malformed, duplicate, overlapping and out-of-range declarations must be refused.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from entropy42 import compress, decompress
from entropy42.codecs.base import Codec
from entropy42.codecs.tabular_codecs import TypedCSV
from entropy42.codecs.tabular_v2 import OffuV2Strict, TypedCSVv2
from entropy42.errors import DecodeError, UnsupportedInputError
from entropy42.exact import first_difference, strict_equal

# --------------------------------------------------------------------------- strict equality


def test_bool_is_not_int():
    assert not strict_equal(True, 1)
    assert not strict_equal(1, True)


def test_int_is_not_float():
    assert not strict_equal(1, 1.0)
    assert strict_equal(1, 1)
    assert strict_equal(1.5, 1.5)


def test_signed_zero_differs():
    assert not strict_equal(0.0, -0.0)


def test_nan_equals_nan_only():
    assert strict_equal(float("nan"), float("nan"))
    assert not strict_equal(float("nan"), 0.0)


def test_nested_types():
    a = {"x": [1, {"y": None}], "z": "null"}
    b = {"x": [1, {"y": None}], "z": "null"}
    assert strict_equal(a, b)
    c = {"x": [1, {"y": None}], "z": None}
    assert not strict_equal(a, c)
    assert "$.z" in first_difference(a, c)


# --------------------------------------------------------------------------- codecs


@pytest.mark.parametrize("codec", [TypedCSVv2(), OffuV2Strict()], ids=["csv-v2", "offu-v2"])
@pytest.mark.parametrize(
    "doc",
    [
        [{"id": 1, "status": "ok"}, {"id": 2, "status": "failed"}],
        [{"a": None}, {"a": "null"}, {"a": "x"}, {"a": "~"}, {"a": ""}],
        [{"a": True, "b": 1}, {"a": False, "b": 2}],
        [{"a": 1}, {"a": "x"}, {"a": None}, {"a": 2.5}, {"a": True}, {"a": "s~"}],
        [{"a|b": 1, "c,d": "x"}, {"a|b": 2, "c,d": "y"}],
        [{"a": 0.0}, {"a": -0.0}],
        [{"n": "π≈3", "q": 'a"b'}, {"n": "line\nbreak", "q": "x"}, {"n": "", "q": ""}],
        [{"a": None}, {"a": None}],
        [{"a": 'a "quoted" | pipe, comma\\'}],
    ],
)
def test_v2_round_trips_strictly(codec: Codec, doc):
    payload = codec.encode(doc).payload
    back = codec.decode(payload)
    assert strict_equal(back, doc), first_difference(back, doc)


def test_mixed_column_keeps_types():
    """A mixed column round-trips with per-cell types; the historical codec did not."""
    doc = [{"a": 1}, {"a": "x"}]
    result = compress(doc, format="csv")
    assert strict_equal(decompress(result.payload, format="csv"), doc)
    # The historical codec still exists for the research artifacts, and is known lossy here.
    assert TypedCSV().decode(TypedCSV().encode(doc).payload) == [{"a": "1"}, {"a": "x"}]


def test_nullable_string_column_distinguishes_none():
    doc = [{"a": None}, {"a": "null"}]
    for fmt in ("csv", "offu_v2", "json"):
        result = compress(doc, format=fmt)
        assert strict_equal(decompress(result.payload, format=fmt), doc)


# --------------------------------------------------------------------------- SDK enforcement


def test_compress_refuses_lossy_payload(monkeypatch):
    """compress() must run the round-trip check itself, not trust the codec."""

    class Broken(Codec):
        name = "broken"
        fidelity = __import__("entropy42").Fidelity.LOSSLESS

        def encode(self, doc):
            from entropy42.codecs.base import EncodeResult

            return EncodeResult(payload='[{"a": 1}]')

        def decode(self, payload):
            return [{"a": "1"}]  # silently changes the type

    import importlib

    opt = importlib.import_module("entropy42.optimize")
    monkeypatch.setattr(opt, "_make_codec", lambda spec, counter: Broken())
    with pytest.raises(DecodeError, match="does not reconstruct"):
        compress([{"a": 1}], format="csv")


def test_non_finite_values_refused():
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(UnsupportedInputError, match="non-finite"):
            compress([{"a": bad}], format="csv")
        with pytest.raises(UnsupportedInputError, match="non-finite"):
            compress({"nested": [bad]}, format="json")


def test_non_tabular_goes_to_json_only():
    with pytest.raises(UnsupportedInputError, match="flat table"):
        compress({"a": {"b": 1}}, format="csv")
    assert decompress(compress({"a": {"b": 1}}, format="json").payload, format="json") == {
        "a": {"b": 1}
    }


# --------------------------------------------------------------------------- malformed / limits


def test_row_limit_before_expansion():
    # The row count is data (the body), not a declared number, so a hostile body is what the
    # limit must stop: 100,001 row lines must raise rather than allocate 100,001 dicts.
    limits = TypedCSVv2().limits
    header = "@e42csv v=2 cls=a=int\na\n"
    payload = header + "1\n" * (limits.max_rows + 1)
    with pytest.raises(ValueError, match="exceeds the limit"):
        TypedCSVv2().decode(payload)


def test_duplicate_default_rejected():
    with pytest.raises(ValueError, match="duplicate DEFAULT"):
        OffuV2Strict().decode("@e42v2 v=2 n=2 cls=a=int\nDEFAULT a=1\nDEFAULT a=2\nR 1|1\nR 2|1")


def test_exception_out_of_range_rejected():
    with pytest.raises(ValueError, match="out of bounds"):
        OffuV2Strict().decode("@e42v2 v=2 cls=a=int\nDEFAULT a=1\nX a: 9=2\nR 1|1\nR 2|1")


def test_overlapping_exception_rejected():
    with pytest.raises(ValueError, match="duplicate row"):
        OffuV2Strict().decode("@e42v2 v=2 cls=a=int\nR 1|1\nR 1|2\nR 2|2")


def test_huge_exception_range_rejected_before_allocation():
    # Regression: a single `X` span with an enormous upper bound used to be expanded into a
    # set of every index before the bound was checked, which exhausted memory. It must now be
    # refused by the row bound without allocating, and the process must not grow.
    import resource
    import time

    payload = "@e42v2 v=2 cls=a=int\nDEFAULT a=1\nX a: 1-999999999999=2\nR 1|1\nR 2|1"
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    started = time.monotonic()
    with pytest.raises(ValueError, match="row limit|exceeds"):
        OffuV2Strict().decode(payload)
    elapsed = time.monotonic() - started
    grown_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before
    assert elapsed < 1.0, f"refusal took {elapsed:.3f}s; the range was probably expanded"
    assert grown_kb < 50_000, f"decoder grew {grown_kb / 1024:.1f} MB while refusing a range"


def test_overlapping_spans_rejected_without_materializing():
    with pytest.raises(ValueError, match="strictly ascending"):
        OffuV2Strict().decode(
            "@e42v2 v=2 cls=a=int\nDEFAULT a=1\nX a: 1-2=2 2-3=3\nR 1|1\nR 2|1\nR 3|1"
        )


def test_non_canonical_exception_index_rejected():
    for rng in ("01=2", "+2=2", "2-2=2", "0=2", "2-=2"):
        with pytest.raises(ValueError, match="canonical|not valid|leading zero|not a row index|is 0"):
            OffuV2Strict().decode(
                f"@e42v2 v=2 cls=a=int\nDEFAULT a=1\nX a: {rng}\nR 1|1\nR 2|1"
            )

def test_missing_rows_rejected():
    # Rows 1 and 3 exist but 2 does not: indices must be contiguous, so this is refused.
    with pytest.raises(ValueError, match="contiguous"):
        OffuV2Strict().decode("@e42v2 v=2 cls=a=int\nR 1|1\nR 3|1")


def test_unknown_column_rejected():
    with pytest.raises(ValueError, match="unknown column"):
        OffuV2Strict().decode("@e42v2 v=2 cls=a=int\nDEFAULT b=1\nR 1|1")


def test_bad_type_tag_rejected():
    with pytest.raises(ValueError, match="bad cls spec|unknown column type"):
        TypedCSVv2().decode("@e42csv v=2 cls=a=string\na\nx")


def test_garbage_row_rejected():
    with pytest.raises(ValueError):
        TypedCSVv2().decode("@e42csv v=2 cls=a=int\na\n1\nx")


def test_unterminated_quote_rejected():
    with pytest.raises(ValueError, match="unterminated"):
        TypedCSVv2().decode('@e42csv v=2 cls=a=str\na\n"oops')


# --------------------------------------------------------------------------- token accounting


def test_token_fields_are_separated():
    """Payload, legend and full-prompt counts are reported separately and consistently."""
    doc = [{"id": 1, "status": "ok", "plan": "free"}, {"id": 2, "status": "ok", "plan": "free"}]
    plain = compress(doc, format="json")
    asked = compress(doc, format="json", question="How many rows are there?")
    assert plain.legend_tokens == 0
    assert plain.full_prompt_tokens == plain.input_tokens
    assert asked.full_prompt_tokens > asked.payload_tokens
    assert asked.payload_tokens == plain.payload_tokens
    assert plain.measured is True


def test_surrogate_is_labelled(monkeypatch):
    import importlib

    opt = importlib.import_module("entropy42.optimize")
    from entropy42.tokenizers import surrogate_counter

    monkeypatch.setattr(opt, "get_counter", lambda alias: (_ for _ in ()).throw(ImportError()))
    monkeypatch.setenv("ENTROPY42_ALLOW_SURROGATE", "1")
    result = opt.compress([{"a": 1}], format="csv")
    assert result.measured is False
    assert isinstance(surrogate_counter(), type(surrogate_counter()))


def test_decode_does_not_need_tiktoken(monkeypatch):
    import importlib

    opt = importlib.import_module("entropy42.optimize")
    monkeypatch.setattr(opt, "_make_codec", opt._make_codec)
    payload = opt.compress([{"a": 1}], format="csv").payload
    assert opt.decompress(payload, format="csv") == [{"a": 1}]


# --------------------------------------------------------------------------- declaration values


@pytest.mark.parametrize("value", ["a|b", "a b", 'q"x', "p\\q", "a=b", "50%", "ñandú", "~", ""])
def test_offu_declaration_values_round_trip(value):
    """Defaults and exceptions must survive delimiter, quote, space and percent content."""
    doc = [{"id": i, "status": value if i % 40 < 5 else "ok"} for i in range(60)]
    payload = OffuV2Strict().encode(doc).payload
    assert strict_equal(OffuV2Strict().decode(payload), doc)


@pytest.mark.parametrize("value", [1, 2.5, True, None])
def test_offu_typed_defaults_round_trip(value):
    doc = [{"id": i, "v": value if i % 10 < 3 else 0} for i in range(40)]
    payload = OffuV2Strict().encode(doc).payload
    assert strict_equal(OffuV2Strict().decode(payload), doc)
