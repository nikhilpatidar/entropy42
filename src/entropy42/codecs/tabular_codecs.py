"""Baseline and tabular codecs.

Every codec here implements ``encode``/``decode`` and declares its fidelity.
Lossless codecs are tested with Hypothesis for exact round-trip.
"""
from __future__ import annotations

import json
from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.codecs.tabular import (
    column_type,
    fmt_scalar,
    is_flat_table,
    parse_scalar,
    parse_typed_header,
    render_row,
    split_row,
)

NL = "\n"


class RawJSON(Codec):
    """Pretty-printed JSON, the ubiquitous API/LLM baseline."""

    name = "raw_json"
    fidelity = Fidelity.LOSSLESS

    def __init__(self, indent: int | None = 2) -> None:
        self.indent = indent

    def encode(self, doc: Any) -> EncodeResult:
        return EncodeResult(payload=json.dumps(doc, indent=self.indent, ensure_ascii=False))

    def decode(self, payload: str) -> Any:
        return json.loads(payload)


class MinifiedJSON(Codec):
    name = "minjson"
    fidelity = Fidelity.LOSSLESS

    def encode(self, doc: Any) -> EncodeResult:
        return EncodeResult(
            payload=json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        )

    def decode(self, payload: str) -> Any:
        return json.loads(payload)


class CSVCodec(Codec):
    """Header + comma-separated rows; values rendered as JSON scalars.

    Fidelity: values are preserved exactly as values, but types are not; decoding
    yields string cells. Use ``TypedCSV`` when exact reconstruction is required.
    """

    name = "csv"
    fidelity = Fidelity.LOSSY_EXACT_QA
    delimiter = ","

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("CSV codec requires a flat table")
        cols = list(doc[0].keys())
        lines = [render_row(cols, self.delimiter)]
        for row in doc:
            cells = ["" if row[c] is None else fmt_scalar(row[c]) for c in cols]
            lines.append(render_row(cells, self.delimiter))
        return EncodeResult(payload=NL.join(lines), meta={"n_rows": len(doc)})

    def decode(self, payload: str) -> list[dict[str, str]]:
        if not payload:
            raise ValueError("empty payload")
        lines = payload.split(NL)
        cols = split_row(lines[0], self.delimiter)
        if not cols or any(not c for c in cols) or len(set(cols)) != len(cols):
            raise ValueError(f"bad CSV header {lines[0]!r}")
        out = []
        for line in lines[1:]:
            cells = split_row(line, self.delimiter, expected=len(cols))
            out.append(dict(zip(cols, cells, strict=True)))
        return out


class TypedCSV(Codec):
    """CSV with a type header: ``col:type,col:type``. Lossless."""

    name = "typed_csv"
    fidelity = Fidelity.LOSSLESS
    delimiter = ","

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("TypedCSV requires a flat table")
        cols = list(doc[0].keys())
        types = [column_type([r[c] for r in doc]) for c in cols]
        header = render_row([f"{c}:{t}" for c, t in zip(cols, types, strict=True)], self.delimiter)
        lines = [header]
        for row in doc:
            lines.append(render_row([fmt_scalar(row[c]) for c in cols], self.delimiter))
        return EncodeResult(payload=NL.join(lines), meta={"types": types, "n_rows": len(doc)})

    def decode(self, payload: str) -> list[dict[str, Any]]:
        lines = payload.split(NL)
        cols, types = parse_typed_header(lines[0])
        out = []
        for line in lines[1:]:
            cells = split_row(line, self.delimiter, expected=len(cols))
            rec: dict[str, Any] = {}
            for c, t, s in zip(cols, types, cells, strict=True):
                if t == "mixed":
                    rec[c] = s
                elif s == "" and t != "str":
                    rec[c] = ""
                else:
                    rec[c] = parse_scalar(s, t)
            out.append(rec)
        return out


class CompactTable(Codec):
    """A pipe-delimited, header-tagged table.

    Format::

        users|id:int,name:str,active:bool
        1|Ann|true
        2|Bo|false

    Lossless for flat tables. The leading label (here ``users``) is optional.
    """

    name = "compact_table"
    fidelity = Fidelity.LOSSLESS
    delimiter = "|"

    def __init__(self, label: str | None = None) -> None:
        self.label = label

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("CompactTable requires a flat table")
        cols = list(doc[0].keys())
        types = [column_type([r[c] for r in doc]) for c in cols]
        header = ",".join(f"{c}:{t}" for c, t in zip(cols, types, strict=True))
        if self.label:
            header = f"@{self.label}|{header}"
        lines = [header]
        for row in doc:
            lines.append(render_row([fmt_scalar(row[c]) for c in cols], self.delimiter))
        return EncodeResult(payload=NL.join(lines), meta={"types": types})

    def decode(self, payload: str) -> list[dict[str, Any]]:
        lines = payload.split(NL)
        head = lines[0]
        if head.startswith("@"):
            _, _, head = head.partition("|")
        cols, types = parse_typed_header(head)
        out = []
        for line in lines[1:]:
            cells = split_row(line, self.delimiter, expected=len(cols))
            rec = {}
            for c, t, s in zip(cols, types, cells, strict=True):
                rec[c] = s if t == "mixed" else parse_scalar(s, t)
            out.append(rec)
        return out