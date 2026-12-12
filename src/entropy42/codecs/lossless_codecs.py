"""Run-length, dictionary (symbol substitution) and delta codecs for flat tables.

Grammar conventions (self-contained, unambiguous):

* Every payload starts with a typed header ``col:type,...``.
* Structural lines always begin with an uppercase marker word (``SYM ``, ``RUN ``)
  or a marker regex; data rows are protected against collision by quoting their
  first cell when needed.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.codecs.tabular import (
    column_type,
    escape,
    fmt_scalar,
    is_flat_table,
    parse_scalar,
    parse_typed_header,
    parse_typed_header_flags,
    render_row_protected,
    split_row,
)

NL = "\n"
DELIM = "|"
RUN_MARKER = re.compile(r"^RUN \d+ \|")


def _typed_header(cols: list[str], types: list[str]) -> str:
    return ",".join(f"{c}:{t}" for c, t in zip(cols, types, strict=True))


def _parse_header(line: str) -> tuple[list[str], list[str]]:
    return parse_typed_header(line, ",")


def _cell_values(row: dict[str, Any], cols: list[str]) -> list[str]:
    return [fmt_scalar(row[c]) for c in cols]


def _decode_row(line: str, cols: list[str], types: list[str]) -> dict[str, Any]:
    cells = split_row(line, DELIM, expected=len(cols))
    out = {}
    for c, t, s in zip(cols, types, cells, strict=True):
        out[c] = s if t in ("str", "mixed") else parse_scalar(s, t)
    return out


class RLECodec(Codec):
    """Run-length encoding over consecutive identical rows. Lossless."""

    name = "rle"
    fidelity = Fidelity.LOSSLESS

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("RLE requires a flat table")
        cols = list(doc[0].keys())
        types = [column_type([r[c] for r in doc]) for c in cols]
        lines = [_typed_header(cols, types)]
        runs = 0
        i = 0
        while i < len(doc):
            j = i
            cells_i = _cell_values(doc[i], cols)
            while j + 1 < len(doc) and _cell_values(doc[j + 1], cols) == cells_i:
                j += 1
            n = j - i + 1
            body = render_row_protected(cells_i, DELIM, RUN_MARKER)
            lines.append(f"RUN {n} {body}" if n > 1 else body)
            runs += 1
            i = j + 1
        return EncodeResult(payload=NL.join(lines), meta={"n_rows": len(doc), "runs": runs})

    def decode(self, payload: str) -> list[dict[str, Any]]:
        lines = payload.split(NL)
        cols, types = _parse_header(lines[0])
        out: list[dict[str, Any]] = []
        for line in lines[1:]:
            if m := RUN_MARKER.match(line):
                n = int(line.split(" ")[1])
                row = _decode_row(line[m.end() :], cols, types)
                out.extend([dict(row) for _ in range(n)])
            else:
                out.append(_decode_row(line, cols, types))
        return out


class DeltaCodec(Codec):
    """Monotone integer columns with a small difference alphabet become deltas.

    Header marks such columns with a trailing ``~``. First value absolute;
    subsequent values are differences. Lossless. Null cells are left as ``null``
    and reset the run (the next non-null value is absolute again).
    """

    name = "delta"
    fidelity = Fidelity.LOSSLESS

    def __init__(
        self,
        max_delta: int = 256,
        max_distinct_delta_frac: float = 0.25,
        anchor_every: int | None = None,
    ) -> None:
        self.max_delta = max_delta
        self.max_distinct_delta_frac = max_distinct_delta_frac
        # Periodically emit an absolute value instead of a difference, so a reader can
        # resynchronise without reconstructing the whole chain. Position-based, so the
        # decoder needs no markers.
        self.anchor_every = anchor_every
        self.name = "delta" if anchor_every is None else f"delta_a{anchor_every}"

    def _eligible(self, vals: list[Any]) -> bool:
        if not vals or not all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            return False
        if not all(b >= a for a, b in zip(vals, vals[1:])):
            return False
        deltas = [b - a for a, b in zip(vals, vals[1:])]
        if not deltas:
            return False
        if any(abs(d) > self.max_delta for d in deltas):
            return False
        return len(set(deltas)) <= max(4, int(len(deltas) * self.max_distinct_delta_frac))

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("Delta requires a flat table")
        cols = list(doc[0].keys())
        types = [column_type([r[c] for r in doc]) for c in cols]
        delta_cols = {
            c
            for c, t in zip(cols, types, strict=True)
            if t == "int" and self._eligible([r[c] for r in doc])
        }
        head = ",".join(
            f"{c}:{t}{'~' if c in delta_cols else ''}" for c, t in zip(cols, types, strict=True)
        )
        lines = [head]
        prev: dict[str, int] = {}
        for i, row in enumerate(doc):
            cells = []
            anchor = self.anchor_every is not None and i % self.anchor_every == 0
            for c in cols:
                v = row[c]
                if c in delta_cols:
                    if v is None:
                        cells.append("null")
                        prev.pop(c, None)
                    elif c in prev and not anchor:
                        cells.append(str(v - prev[c]))
                        prev[c] = v
                    else:
                        cells.append(str(v))
                        prev[c] = v
                else:
                    cells.append(fmt_scalar(v))
            lines.append(",".join(escape(x, ",") for x in cells))
        return EncodeResult(payload=NL.join(lines), meta={"delta_cols": sorted(delta_cols)})

    def decode(self, payload: str) -> list[dict[str, Any]]:
        lines = payload.split(NL)
        cols, types, is_delta = parse_typed_header_flags(lines[0], ",")
        out = []
        prev: dict[str, int] = {}
        for i, line in enumerate(lines[1:]):
            cells = split_row(line, ",", expected=len(cols))
            anchor = self.anchor_every is not None and i % self.anchor_every == 0
            rec = {}
            for c, t, d, s in zip(cols, types, is_delta, cells, strict=True):
                if d:
                    if s == "null":
                        rec[c] = None
                        prev.pop(c, None)
                    else:
                        v = int(s)
                        v = v if (anchor or c not in prev) else prev[c] + v
                        prev[c] = v
                        rec[c] = v
                else:
                    rec[c] = s if t in ("str", "mixed") else parse_scalar(s, t)
            out.append(rec)
        return out


class DictCodec(Codec):
    """Symbol substitution for repeated strings. Lossless; dictionary embedded.

    Parameters
    ----------
    counter:
        optional ``TokenCounter``. When supplied, a value is substituted when the
        *token* savings (freq * count(value) - freq * count(symbol) - dictionary
        cost) are positive. Without a counter, character savings are used as a
        documented proxy.
    """

    name = "dict"
    fidelity = Fidelity.LOSSLESS

    def __init__(
        self,
        counter: Any = None,
        min_freq: int = 3,
        max_symbols: int = 128,
        min_len: int = 4,
    ) -> None:
        self.counter = counter
        self.min_freq = min_freq
        self.max_symbols = max_symbols
        self.min_len = min_len

    def _cost(self, value: str, symbol: str, freq: int) -> float:
        if self.counter is not None:
            return (
                freq * self.counter.count(value)
                - freq * self.counter.count(symbol)
                - self.counter.count(f"{symbol}={value}; ")
            )
        return float((len(value) - len(symbol)) * freq - len(value) - 5)

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("Dict requires a flat table")
        cols = list(doc[0].keys())
        types = [column_type([r[c] for r in doc]) for c in cols]
        all_strings = {r[c] for r in doc for c in cols if isinstance(r[c], str)}
        counts: Counter[str] = Counter(
            r[c] for r in doc for c in cols if isinstance(r[c], str) and len(r[c]) >= self.min_len
        )
        # A prefix that cannot collide with any literal value in the table.
        prefix = "#"
        while any(s.startswith(prefix) and s[1:].isdigit() for s in all_strings):
            prefix += "~"
        chosen: dict[str, str] = {}
        for k, (value, freq) in enumerate(counts.most_common()):
            if len(chosen) >= self.max_symbols:
                break
            if freq < self.min_freq:
                continue
            symbol = f"{prefix}{len(chosen) + 1}"
            if self._cost(value, symbol, freq) > 0:
                chosen[value] = symbol
        lines = [_typed_header(cols, types)]
        if chosen:
            lines.append(
                "SYM " + "; ".join(f"{sym}={escape(val, ',')}" for val, sym in chosen.items())
            )
        for r in doc:
            cells = []
            for c in cols:
                v = r[c]
                cells.append(chosen[v] if isinstance(v, str) and v in chosen else fmt_scalar(v))
            lines.append(",".join(escape(x, ",") for x in cells))
        return EncodeResult(
            payload=NL.join(lines),
            meta={"n_symbols": len(chosen), "n_rows": len(doc)},
        )

    def decode(self, payload: str) -> list[dict[str, Any]]:
        lines = payload.split(NL)
        cols, types = _parse_header(lines[0])
        rev: dict[str, str] = {}
        i = 1
        if i < len(lines) and lines[i].startswith("SYM "):
            for part in lines[1][4:].split("; "):
                sym, _, val = part.partition("=")
                rev[sym] = split_row(val, ",")[0] if val.startswith('"') else val
            i = 2
        out = []
        for line in lines[i:]:
            cells = split_row(line, ",", expected=len(cols))
            rec = {}
            for c, t, s in zip(cols, types, cells, strict=True):
                if s in rev:
                    rec[c] = rev[s]
                else:
                    rec[c] = s if t in ("str", "mixed") else parse_scalar(s, t)
            out.append(rec)
        return out
