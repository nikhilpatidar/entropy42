"""Codecs for free text (code, logs, diffs) and generic JSON documents.

`RawText` is the identity baseline: payload == document. `LineDedup` is a lossless
line-dictionary codec: unique lines get ids, the body is a run-length list of ids. It pays when
lines repeat (logs, diffs, boilerplate) and costs extra when they do not — which is exactly the
kind of failure this project must report.
"""
from __future__ import annotations

from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity

NL = "\n"


class ColumnarLines(Codec):
    """Transpose a regular line-oriented text into columns, then select a table codec.

    Applies only when every line splits (single spaces, `n_fields - 1` max splits) into the
    same number of fields and rejoining reproduces the line byte-for-byte; irregular text is
    refused rather than silently mangled.

    The transposed table is encoded by an `AutoCodec` portfolio (compact table, delta,
    dictionary, OFFU V2), so column-wise structure — monotone timestamps, repeated levels —
    becomes available to codecs that would otherwise never see it.
    """

    name = "columnar_lines"
    fidelity = Fidelity.LOSSLESS

    def __init__(self, n_fields: int, counter: Any = None) -> None:
        if n_fields < 2:
            raise ValueError("n_fields must be >= 2")
        from entropy42.tokenizers import get_counter

        self.n_fields = n_fields
        self.counter = counter or get_counter("cl100k")

    def _portfolio(self):
        from entropy42.codecs import CompactTable, DeltaCodec, DictCodec
        from entropy42.codecs.auto import AutoCodec
        from entropy42.codecs.offu_v2 import OffuV2

        return AutoCodec(
            {
                "compact": CompactTable(),
                "delta": DeltaCodec(),
                "dict": DictCodec(counter=self.counter),
                "offu_v2": OffuV2(counter=self.counter),
            },
            counter=self.counter,
        )

    def encode(self, doc: Any) -> EncodeResult:
        if not isinstance(doc, str):
            raise ValueError("ColumnarLines requires a string document")
        lines = doc.split(NL) if doc else []
        rows = []
        for ln in lines:
            fields = ln.split(" ", self.n_fields - 1)
            if len(fields) != self.n_fields:
                raise ValueError(f"non-uniform field count in line: {ln[:60]!r}")
            if " ".join(fields) != ln:
                raise ValueError(f"line is not single-space separated: {ln[:60]!r}")
            rows.append({f"c{i}": f for i, f in enumerate(fields)})
        if not rows:
            raise ValueError("empty document")
        enc = self._portfolio().encode(rows)
        return EncodeResult(payload=enc.payload,
                            meta={"n_lines": len(rows), "n_fields": self.n_fields,
                                  "inner": enc.meta.get("chosen")})

    def decode(self, payload: str) -> str:
        rows = self._portfolio().decode(payload)
        return NL.join(" ".join(str(r[f"c{i}"]) for i in range(self.n_fields)) for r in rows)


class RawText(Codec):
    name = "raw_text"
    fidelity = Fidelity.LOSSLESS

    def encode(self, doc: Any) -> EncodeResult:
        if not isinstance(doc, str):
            raise ValueError("RawText requires a string document")
        return EncodeResult(payload=doc)

    def decode(self, payload: str) -> str:
        return payload


class LineDedup(Codec):
    """Line dictionary + run-length encoded index list. Lossless for any text.

    Grammar::

        @lines n=5 u=3
        0=alpha
        1=beta
        2=gamma
        I 1-2:0 3:1 4-5:2
    """

    name = "line_dedup"
    fidelity = Fidelity.LOSSLESS

    def encode(self, doc: Any) -> EncodeResult:
        if not isinstance(doc, str):
            raise ValueError("LineDedup requires a string document")
        lines = doc.split(NL) if doc else []
        index: dict[str, int] = {}
        uniq: list[str] = []
        ids: list[int] = []
        for ln in lines:
            if ln not in index:
                index[ln] = len(uniq)
                uniq.append(ln)
            ids.append(index[ln])
        out = [f"@lines n={len(lines)} u={len(uniq)}"]
        out.extend(f"{i}={text}" for i, text in enumerate(uniq))
        parts: list[str] = []
        i = 0
        while i < len(ids):
            j = i
            while j + 1 < len(ids) and ids[j + 1] == ids[i]:
                j += 1
            parts.append(f"{i + 1}-{j + 1}:{ids[i]}" if j > i else f"{i + 1}:{ids[i]}")
            i = j + 1
        out.append("I " + " ".join(parts))
        return EncodeResult(payload=NL.join(out),
                            meta={"n_lines": len(lines), "n_unique": len(uniq)})

    def decode(self, payload: str) -> str:
        lines = payload.split(NL)
        if not lines or not lines[0].startswith("@lines "):
            raise ValueError("missing @lines header")
        fields = dict(p.split("=", 1) for p in lines[0][7:].split(" ") if "=" in p)
        n, u = int(fields["n"]), int(fields["u"])
        table = lines[1:1 + u]
        if len(table) != u:
            raise ValueError("truncated line table")
        uniq = []
        for entry in table:
            idx, sep, text = entry.partition("=")
            if not sep or not idx.isdigit():
                raise ValueError(f"bad table entry {entry!r}")
            uniq.append(text)
        if len(uniq) != u:
            raise ValueError("table size mismatch")
        body = lines[1 + u:]
        if len(body) != 1 or not body[0].startswith("I "):
            raise ValueError("missing index line")
        out: list[str] = []
        for part in body[0][2:].split(" "):
            if not part:
                continue
            span, _, idx = part.partition(":")
            if "-" in span:
                a, _, b = span.partition("-")
                count = int(b) - int(a) + 1
            else:
                count = 1
            out.extend([uniq[int(idx)]] * count)
        if len(out) != n:
            raise ValueError(f"expected {n} lines, got {len(out)}")
        return NL.join(out)