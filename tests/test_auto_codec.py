"""Tests for automatic codec selection."""
from __future__ import annotations

import pytest

from entropy42.codecs import Codec, CompactTable, EncodeResult, MinifiedJSON
from entropy42.codecs.auto import AutoCodec
from entropy42.codecs.base import Fidelity
from entropy42.datasets import users_defaults
from entropy42.tokenizers import get_counter


class Corrupt(Codec):
    name = "corrupt"
    fidelity = Fidelity.LOSSLESS

    def encode(self, doc):
        return EncodeResult(payload="tiny")

    def decode(self, payload):
        return ["wrong"]


class Lossy(Codec):
    name = "lossy"
    fidelity = Fidelity.LOSSY_TASK

    def encode(self, doc):
        return EncodeResult(payload="x")

    def decode(self, payload):
        return []


def test_refuses_lossy_candidates_by_default():
    with pytest.raises(ValueError, match="lossless"):
        AutoCodec({"lossy": Lossy()}, counter=get_counter("cl100k"))


def test_skips_candidates_that_fail_roundtrip():
    doc = users_defaults(n=20, n_exc=2).doc
    auto = AutoCodec({"corrupt": Corrupt(), "compact": CompactTable()},
                     counter=get_counter("cl100k"))
    enc = auto.encode(doc)
    assert enc.meta["chosen"] == "compact"
    assert auto.decode(enc.payload) == doc
    assert any(s.get("skipped") == "round-trip mismatch" for s in auto.log)


def test_skips_table_codec_on_non_table_documents():
    doc = "not a table"
    auto = AutoCodec({"compact": CompactTable(), "minjson": MinifiedJSON()},
                     counter=get_counter("cl100k"))
    enc = auto.encode(doc)
    assert enc.meta["chosen"] == "minjson"
    assert auto.decode(enc.payload) == doc


def test_picks_smallest_token_cost():
    doc = users_defaults(n=50, n_exc=2).doc
    auto = AutoCodec({"compact": CompactTable(), "minjson": MinifiedJSON()},
                     counter=get_counter("cl100k"))
    enc = auto.encode(doc)
    assert enc.meta["chosen"] == "compact"
    assert enc.meta["tokens"] > 0


def test_unknown_codec_header_raises():
    auto = AutoCodec({"compact": CompactTable()}, counter=get_counter("cl100k"))
    with pytest.raises(ValueError, match="unknown codec"):
        auto.decode("!codec=nope\nx")