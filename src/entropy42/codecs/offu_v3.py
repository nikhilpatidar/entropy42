"""OFFU V3: V2 with explicit row identifiers (and optional periodic anchors).

Phase IV showed a model failing to connect `id=1..60` with the implicit order of BODY rows
("there's no explicit id column"). V3 keeps V2's grammar and adds an identifier on every row —
or on every k-th row — so references to an id do not require positional inference.

The transform is applied to V2's payload and inverted on decode, so V2's grammar stays the
single source of truth. Both variants remain lossless.
"""
from __future__ import annotations

from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.codecs.offu_v2 import OffuV2

NL = "\n"


class OffuV3(Codec):
    name = "offu_v3"
    fidelity = Fidelity.LOSSLESS

    def __init__(self, counter: Any = None, anchor_every: int | None = None,
                 label: str = "ids") -> None:
        self.inner = OffuV2(counter=counter)
        self.anchor_every = anchor_every  # None => id on every row
        self.label = label
        self.name = f"offu_v3_{label}"

    def encode(self, doc: Any) -> EncodeResult:
        res = self.inner.encode(doc)
        if not res.payload.startswith("@v2 "):
            # V2 fell back to a compact table; nothing to label.
            return res
        lines = res.payload.split(NL)
        out = []
        body = False
        row_no = 0
        for line in lines:
            if line == "BODY":
                body = True
                out.append(line)
                continue
            if line.startswith("X ") or line.startswith("@v2 "):
                out.append(line)
                continue
            if body and line.startswith("R "):
                row_no += 1
                if self.anchor_every is None:
                    out.append(f"R {row_no} {line[2:]}")
                elif row_no % self.anchor_every == 1 or self.anchor_every == 1:
                    out.append(f"A {row_no} {line[2:]}")
                else:
                    out.append(line)
                continue
            out.append(line)
        out[0] = out[0].replace("@v2 ", "@v3 ", 1)
        legend = res.legend
        extra = ("Rows carry their id after `R ` (anchors after `A `); "
                 "every row's id is explicit." if self.anchor_every is None else
                 f"Rows are numbered from 1; every {self.anchor_every}st row carries its id after `A `.")
        legend = (legend + " " + extra).strip()
        return EncodeResult(payload=NL.join(out), legend=legend,
                            meta={**res.meta, "v3": True,
                                  "anchor_every": self.anchor_every})

    def decode(self, payload: str) -> Any:
        if not payload.startswith("@v3 "):
            return self.inner.decode(payload)
        lines = payload.split(NL)
        out = [lines[0].replace("@v3 ", "@v2 ", 1)]
        body = False
        row_no = 0
        for line in lines[1:]:
            if line == "BODY":
                body = True
                out.append(line)
                continue
            if body and line.startswith("R ") and line[2:3].isdigit():
                # strip the explicit row id we added
                parts = line.split(" ", 2)
                row_no = int(parts[1])
                rest = parts[2] if len(parts) > 2 else ""
                out.append(("R " + rest) if rest else "R ")
                continue
            if body and line.startswith("A "):
                parts = line.split(" ", 2)
                row_no = int(parts[1])
                rest = parts[2] if len(parts) > 2 else ""
                out.append(("R " + rest) if rest else "R ")
                continue
            if body and line.startswith("R "):
                row_no += 1
            out.append(line)
        return self.inner.decode(NL.join(out))