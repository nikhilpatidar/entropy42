"""Adapters exposing external tabular formats as entropy42 codecs.

The competitors are third-party reference implementations (TOON `toon-format`, JTON, ONTO).
They are imported lazily so this repository's primary environment keeps passing its tests
without those packages installed; only the competitive harness needs them.
"""

from __future__ import annotations

from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity


class _External(Codec):
    fidelity = Fidelity.LOSSLESS
    legend = ""

    def _enc(self, doc: Any) -> str:  # pragma: no cover - overridden
        raise NotImplementedError

    def _dec(self, s: str) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError

    def encode(self, doc: Any) -> EncodeResult:
        return EncodeResult(payload=self._enc(doc), legend=self.legend)

    def decode(self, payload: str) -> Any:
        return self._dec(payload)


class ToonCodec(_External):
    name = "toon"
    legend = (
        "Data is in TOON (Token-Oriented Object Notation), a line-oriented JSON superset. "
        "A field named `key[N]{a,b,c}:` declares N records whose fields a,b,c follow, one "
        "record per following indented line with values comma-separated in that order. "
        "Nested objects are indented further; values use JSON scalar syntax; a bare value "
        "means a one-element list. Blank values are empty strings.\n"
        "Example:\n"
        "items[2]{id,name}:\n"
        "  1,Alice\n"
        "  2,Bob\n"
        "decodes to [{id:1,name:'Alice'},{id:2,name:'Bob'}]."
    )

    def _enc(self, doc: Any) -> str:
        import toon_format

        return toon_format.dumps(doc)

    def _dec(self, s: str) -> Any:
        import toon_format

        return toon_format.loads(s)


class JtonCodec(_External):
    name = "jton"

    def __init__(self) -> None:
        import jton

        self.legend = jton.format_hint("zen_grid")

    def _enc(self, doc: Any) -> str:
        import jton

        return jton.dumps(doc)

    def _dec(self, s: str) -> Any:
        import jton

        return jton.loads(s)


class OntoCodec(_External):
    name = "onto"
    legend = (
        "Data is in ONTO. Line 1 is `Entity[N]:` where N is the record count. Each following "
        "line is one field: `name: v1|v2|...|vN`, exactly N pipe-separated values, the i-th "
        "value belonging to the i-th record, so fields align by position. Nested objects are "
        "declared as `name:` followed by indented sub-fields. Values are JSON scalars; a list "
        "value is its elements joined by `^`; an empty value is null; backticks `x` quote a "
        "string that would otherwise look like a number or bool."
    )

    def _enc(self, doc: Any) -> str:
        import onto

        return onto.dumps(doc, entity_name="T")

    def _dec(self, s: str) -> Any:
        import onto

        return onto.loads(s)
