"""OFFU: defaults-and-exceptions codec (Approach A: executable information codec).

Target: tables where most rows equal a table-wide default and a minority of rows
deviate. The representation states the rule and lists the exceptions, instead of
enumerating every row.

Payload grammar::

    @t n=1000 cls=id=int,status=str,verified=bool,plan=str
    id=1..1000
    EXPLICIT a:int,c:str            # only in partial mode
    DEFAULT status=active
    DEFAULT verified=true
    key=id                          # or key=row0
    EXC 1000: {"status":"suspended","verified":false,"plan":"premium"}
    1|x                             # data rows (partial mode only)
    ...

Unambiguous by construction: structural lines begin with a fixed marker word;
data rows that would collide with ``EXC <int>: `` are rendered with a quoted first
cell (the decoder's split_row unquotes it).

Lossless for homogeneous columns (a column is never "mixed"); a mixed column makes
``encode`` raise rather than silently lose types.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.codecs.tabular import (
    VALID_TYPES,
    column_type,
    escape,
    fmt_scalar,
    is_flat_table,
    parse_scalar,
    render_row,
    split_row,
)

NL = "\n"
DELIM = "|"
EXC_MARKER = re.compile(r"^EXC \d+: ")
ID_RANGE = re.compile(r"^id=-?\d+\.\.-?\d+( step -?\d+)?$")
ROW_PREFIX = "R "


def _contiguous_range(values: list[Any]) -> tuple[int, int, int] | None:
    if not values or not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    if len(values) < 2:
        return (values[0], values[0], 1)
    step = values[1] - values[0]
    if step == 0:
        return None
    if any(b - a != step for a, b in zip(values, values[1:])):
        return None
    return (values[0], values[-1], step)


def _defaults(doc: list[dict], cols: list[str], coverage: float) -> dict[str, Any]:
    out: dict[str, Any] = {}
    n = len(doc)
    for c in cols:
        cnt = Counter((type(r[c]).__name__, r[c]) for r in doc)
        (_, top), freq = cnt.most_common(1)[0]
        if freq / n >= coverage:
            out[c] = top
    return out


class OffuCodec(Codec):
    name = "offu"
    fidelity = Fidelity.LOSSLESS

    def __init__(self, coverage: float = 0.85, label: str = "t") -> None:
        self.coverage = coverage
        self.label = label

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("OFFU requires a flat table")
        cols = list(doc[0].keys())
        types = {c: column_type([r[c] for r in doc]) for c in cols}
        if any(t == "mixed" for t in types.values()):
            raise ValueError("OFFU refuses mixed-typed columns (would be lossy)")
        n = len(doc)

        id_col = "id" if "id" in cols else None
        id_range = _contiguous_range([r[id_col] for r in doc]) if id_col else None
        defaults = _defaults(doc, cols, self.coverage)
        if id_col and id_range is not None:
            defaults.pop(id_col, None)  # rendered as a range instead
        use_id_key = id_col is not None and id_range is not None

        def key_of(i: int) -> Any:
            return doc[i][id_col] if use_id_key else i

        exc: list[tuple[Any, dict[str, Any]]] = []
        for i, r in enumerate(doc):
            dev = {
                c: r[c]
                for c, v in defaults.items()
                if (type(r[c]).__name__, r[c]) != (type(v).__name__, v)
            }
            if dev:
                exc.append((key_of(i), dev))

        explicit = [c for c in cols if c not in defaults and c != id_col]
        full = not explicit
        if full and id_col and id_range is None:
            # id is neither constant-defaulted nor contiguous: not expressible.
            raise ValueError("full OFFU needs a contiguous id (or no id column)")

        lines = [f"@{self.label} n={n} cls=" + ",".join(f"{c}={types[c]}" for c in cols)]
        if id_range is not None:
            a, b, step = id_range
            lines.append(f"id={a}..{b}" if step == 1 else f"id={a}..{b} step {step}")
        if not full:
            lines.append("EXPLICIT " + ",".join(f"{c}:{types[c]}" for c in explicit))
        for c, v in defaults.items():
            lines.append(f"DEFAULT {c}={escape(fmt_scalar(v), DELIM)}")
        lines.append(f"key={'id' if use_id_key else 'row0'}")
        for k, dev in exc:
            body = json.dumps(dev, ensure_ascii=False, separators=(",", ":"))
            lines.append(f"EXC {k}: {body}")
        if not full:
            for r in doc:
                lines.append(ROW_PREFIX + render_row([fmt_scalar(r[c]) for c in explicit], DELIM))

        return EncodeResult(
            payload=NL.join(lines),
            legend=(
                "DEFAULT states a value for every row; each EXC line overrides the "
                "listed fields for one row (keyed by id, or 0-based row number when "
                "key=row0). Rows not listed are all-default."
            ),
            meta={
                "mode": "full" if full else "partial",
                "n_rows": n,
                "n_exceptions": len(exc),
                "defaulted": sorted(defaults),
                "explicit": explicit,
                "types": types,
            },
        )

    def decode(self, payload: str) -> list[dict[str, Any]]:
        lines = payload.split(NL)
        head = lines[0]
        if not head.startswith("@"):
            raise ValueError("missing OFFU header")
        n: int | None = None
        cls: dict[str, str] = {}
        for part in head[1:].split(" ")[1:]:
            if part.startswith("n="):
                n = int(part[2:])
            elif part.startswith("cls="):
                for spec in part[4:].split("|" if "|" in part else ","):
                    c, sep, t = spec.partition("=")
                    if not sep or not c or t not in VALID_TYPES:
                        raise ValueError(f"bad cls spec {spec!r}")
                    cls[c] = t
            else:
                raise ValueError(f"bad header field {part!r}")
        if n is None or not cls:
            raise ValueError("missing n= or cls= in header")
        cols = list(cls)

        defaults: dict[str, str] = {}
        id_vals: list[int] | None = None
        explicit: list[str] = []
        key = "row0"
        body: list[str] = []
        for line in lines[1:]:
            if ID_RANGE.match(line):
                spec = line[3:]
                if " step " in spec:
                    rng, _, st = spec.partition(" step ")
                    a, _, b = rng.partition("..")
                    id_vals = list(range(int(a), int(b) + 1, int(st)))
                else:
                    a, _, b = spec.partition("..")
                    id_vals = list(range(int(a), int(b) + 1))
            elif line.startswith("EXPLICIT "):
                explicit = [p.partition(":")[0] for p in line[9:].split(",")]
            elif line.startswith("DEFAULT "):
                c, _, v = line[8:].partition("=")
                defaults[c] = split_row(v, DELIM)[0] if v.startswith('"') else v
            elif line.startswith("key="):
                key = line[4:]
            elif EXC_MARKER.match(line):
                k, _, js = line[4:].partition(": ")
                parsed = json.loads(js)
                body.append(("EXC", int(k), parsed))
            elif line.startswith(ROW_PREFIX):
                body.append(("ROW", None, line[len(ROW_PREFIX) :]))
            else:
                raise ValueError(f"unrecognised OFFU line: {line!r}")

        rows: list[dict[str, Any]] = []
        row_iter = (b for b in body if b[0] == "ROW")
        for i in range(n):
            row: dict[str, Any] = {}
            for c in cols:
                if c == "id" and id_vals is not None:
                    row[c] = id_vals[i]
                elif c in defaults:
                    row[c] = defaults[c]
                else:
                    row[c] = None
            if explicit:
                try:
                    _, _, line = next(row_iter)
                except StopIteration:
                    raise ValueError("not enough data rows") from None
                cells = split_row(line, DELIM, expected=len(explicit))
                row.update(zip(explicit, cells, strict=True))
            rows.append(row)

        id_to_row = (
            {v: i for i, v in enumerate(id_vals)} if key == "id" and id_vals is not None else {}
        )
        for kind, k, payload_row in body:
            if kind != "EXC":
                continue
            i = id_to_row.get(k, k)
            for c, v in payload_row.items():
                rows[i][c] = v

        # Cast everything to the declared column types.
        out: list[dict[str, Any]] = []
        for row in rows:
            rec = {}
            for c in cols:
                v = row[c]
                t = cls[c]
                if t in ("str", "mixed"):
                    rec[c] = v if isinstance(v, str) else fmt_scalar(v)
                elif isinstance(v, str):
                    rec[c] = parse_scalar(v, t)
                else:
                    rec[c] = v
            out.append(rec)
        return out
