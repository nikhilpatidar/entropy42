"""Tests for the public Entropy42 SDK (optimize, compress, decompress)."""

from __future__ import annotations

import pytest

from entropy42 import (
    DecodeError,
    FormatError,
    UnsupportedInputError,
    compress,
    decompress,
    optimize,
)

# ------------------------------------------------------------------ fixtures


def sample_table():
    """A flat table with mixed types, some structure for OFFU to exploit."""
    return [
        {"id": 1, "name": "Ann", "status": "active", "score": 3.5, "active": True},
        {"id": 2, "name": "Bo", "status": "active", "score": 4.5, "active": False},
        {"id": 3, "name": "Cy", "status": "suspended", "score": 2.0, "active": True},
        {"id": 4, "name": "Di", "status": "active", "score": 1.0, "active": True},
        {"id": 5, "name": "Ed", "status": "active", "score": 5.0, "active": False},
    ]


def default_structured_table():
    """A table where most values repeat, so OFFU V2 defaults pay."""
    return [{"id": i, "status": "active" if i != 3 else "suspended"} for i in range(1, 11)]


# ------------------------------------------------------------------ round-trip


class TestRoundTrip:
    """Every public format must round-trip exactly."""

    @pytest.mark.parametrize("fmt", ["csv", "offu_v2", "json"])
    def test_optimize_round_trip(self, fmt):
        data = sample_table()
        result = optimize(data, format=fmt)
        assert decompress(result.payload, format=result.format) == data

    @pytest.mark.parametrize("fmt", ["csv", "offu_v2", "json"])
    def test_compress_round_trip(self, fmt):
        data = sample_table()
        result = compress(data, format=fmt)
        assert decompress(result.payload, format=result.format) == data

    @pytest.mark.parametrize("fmt", ["cic", "offu_v3", "delta", "dict", "rle", "compact"])
    def test_experimental_round_trip(self, fmt):
        data = sample_table()
        result = compress(data, format=fmt, allow_experimental=True)
        assert result.experimental is True
        assert decompress(result.payload, format=result.format) == data

    @pytest.mark.parametrize("fmt", ["cic", "offu_v3", "delta", "dict", "rle", "compact"])
    def test_experimental_needs_opt_in(self, fmt):
        # Experimental formats must be reached behind an explicit name *and* an explicit flag.
        data = sample_table()
        with pytest.raises(FormatError, match="experimental"):
            compress(data, format=fmt)

    def test_experimental_flag_on_optimize(self):
        data = sample_table()
        with pytest.raises(FormatError, match="experimental"):
            optimize(data, format="cic")
        result = optimize(data, format="cic", allow_experimental=True)
        assert result.experimental is True

    def test_auto_selects_and_round_trips(self):
        data = sample_table()
        result = optimize(data)
        # Whatever it picks, it must round-trip.
        assert decompress(result.payload, format=result.format) == data
        assert result.format in {"csv", "offu_v2", "json"}

    def test_json_for_nested(self):
        data = {"users": [{"id": 1}, {"id": 2}], "meta": {"count": 2}}
        result = optimize(data, format="json")
        assert decompress(result.payload, format=result.format) == data


# ------------------------------------------------------------------ adversarial values


class TestAdversarial:
    """Values with delimiters, quotes, newlines, unicode, empty strings."""

    def test_pipes_and_quotes(self):
        data = [
            {"col": "a|b", "other": 'he said "hi"'},
            {"col": "c|d", "other": "back\\slash"},
        ]
        for fmt in ["csv", "offu_v2", "json"]:
            result = compress(data, format=fmt)
            assert decompress(result.payload, format=result.format) == data

    def test_newlines_in_values(self):
        data = [{"text": "line1\nline2"}, {"text": "plain"}]
        for fmt in ["csv", "offu_v2", "json"]:
            result = compress(data, format=fmt)
            assert decompress(result.payload, format=result.format) == data

    def test_unicode(self):
        # Escapes keep this source file ASCII while still exercising non-ASCII values.
        data = [
            {"name": "h\u00e9llo\u2713", "val": None},
            {"name": "\u65e5\u672c", "val": 42},
        ]
        for fmt in ["csv", "offu_v2", "json"]:
            result = compress(data, format=fmt)
            assert decompress(result.payload, format=result.format) == data

    def test_empty_strings(self):
        data = [{"a": "", "b": ""}, {"a": "x", "b": "y"}]
        for fmt in ["csv", "offu_v2", "json"]:
            result = compress(data, format=fmt)
            assert decompress(result.payload, format=result.format) == data


# ------------------------------------------------------------------ unsupported input


class TestUnsupportedInput:
    """Non-flat-table and non-JSON-serialisable inputs must raise."""

    def test_auto_rejects_nested(self):
        with pytest.raises(UnsupportedInputError, match="flat table"):
            optimize({"rows": [{"a": 1}]})

    def test_auto_rejects_empty_list(self):
        with pytest.raises(UnsupportedInputError, match="flat table"):
            optimize([])

    def test_auto_rejects_list_of_ints(self):
        with pytest.raises(UnsupportedInputError, match="flat table"):
            optimize([1, 2, 3])

    def test_compress_csv_rejects_nested(self):
        with pytest.raises(UnsupportedInputError, match="flat table"):
            compress({"nested": {"a": 1}}, format="csv")

    def test_non_json_serialisable(self):
        class NotSerializable:
            pass

        with pytest.raises(UnsupportedInputError, match="JSON-serialisable"):
            optimize(NotSerializable(), format="json")

    def test_non_string_keys_rejected(self):
        # JSON object keys are always strings, so {1: "a"} cannot round-trip exactly.
        with pytest.raises(UnsupportedInputError, match="non-string key"):
            optimize([{1: "a"}], format="json")

    def test_nested_non_string_keys_rejected(self):
        with pytest.raises(UnsupportedInputError, match="non-string key"):
            optimize({"rows": [{1: "a"}]}, format="json")

    def test_mixed_columns_falls_to_json(self):
        # TypedCSV and OFFU V2 cannot exact-round-trip mixed columns; auto should pick json.
        data = [{"a": 1}, {"a": "x"}]
        result = optimize(data)
        assert result.format == "json"
        assert decompress(result.payload, format=result.format) == data


# ------------------------------------------------------------------ malformed payloads


class TestMalformedPayload:
    """decompress must raise DecodeError on garbage."""

    @pytest.mark.parametrize("fmt", ["csv", "offu_v2", "json"])
    def test_random_garbage(self, fmt):
        with pytest.raises(DecodeError, match="could not decode"):
            decompress("this is not valid at all", format=fmt)

    def test_truncated_csv(self):
        # Header says 3 cols but rows have 1.
        with pytest.raises(DecodeError):
            decompress("a:str,b:int,c:str\nonly_one\nrow", format="csv")

    def test_invalid_format_name(self):
        with pytest.raises(FormatError, match="unknown format"):
            decompress("anything", format="nonexistent")


# ------------------------------------------------------------------ token accounting


class TestTokenAccounting:
    """input_tokens must equal counter.count of the assembled prompt (or payload+legend)."""

    def test_no_question_payload_plus_legend(self):
        from entropy42.tokenizers import get_counter

        data = sample_table()
        result = optimize(data)
        counter = get_counter(result.tokenizer)
        expected = counter.count(result.payload)
        if result.legend:
            expected = counter.count(result.payload + "\n" + result.legend)
        assert result.input_tokens == expected

    def test_with_question_uses_assemble_prompt(self):
        from entropy42.prompt import assemble_prompt
        from entropy42.tokenizers import get_counter

        data = sample_table()
        q = "How many are active?"
        result = optimize(data, question=q)
        counter = get_counter(result.tokenizer)
        expected = counter.count(assemble_prompt(result.payload, result.legend, q))
        assert result.input_tokens == expected

    def test_source_tokens_is_minified_json(self):
        from entropy42.tokenizers import get_counter

        data = sample_table()
        result = optimize(data)
        import json

        counter = get_counter(result.tokenizer)
        expected = counter.count(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        assert result.source_tokens == expected

    def test_ratio(self):
        data = sample_table()
        result = optimize(data)
        assert result.ratio == pytest.approx(result.source_tokens / result.input_tokens)


# ------------------------------------------------------------------ determinism


class TestDeterminism:
    """Same input -> same output, same rationale."""

    def test_same_result_twice(self):
        data = sample_table()
        r1 = optimize(data)
        r2 = optimize(data)
        assert r1.format == r2.format
        assert r1.payload == r2.payload
        assert r1.selection == r2.selection
        assert r1.input_tokens == r2.input_tokens

    def test_selector_returns_lowest_token_candidate(self):
        data = sample_table()
        result = optimize(data)
        candidates = result.selection["candidates"]
        exact = [c for c in candidates if c.get("exact_round_trip")]
        winner_tok = next(c["prompt_tokens"] for c in exact if c["format"] == result.format)
        for c in exact:
            assert winner_tok <= c["prompt_tokens"]


# ------------------------------------------------------------------ Result dataclass


class TestResult:
    def test_frozen(self):
        data = sample_table()
        result = optimize(data)
        with pytest.raises(AttributeError):
            result.format = "changed"  # type: ignore[misc]

    def test_to_dict_keys(self):
        data = sample_table()
        result = optimize(data)
        d = result.to_dict()
        assert set(d.keys()) >= {
            "format",
            "payload",
            "legend",
            "input_tokens",
            "payload_tokens",
            "source_tokens",
            "ratio",
            "selection",
            "experimental",
            "tokenizer",
            "question",
        }

    def test_experimental_flag(self):
        data = sample_table()
        r = compress(data, format="csv")
        assert r.experimental is False
        r = compress(data, format="cic", allow_experimental=True)
        assert r.experimental is True
