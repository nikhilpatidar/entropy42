"""OFFU V2 — token-aware, column-oriented defaults-and-exceptions codec.

Differences from V1 (`offu.OffuCodec`):

1. **Token-aware default selection.** V1 defaults a column only if its modal value covers a
   fixed 85% of rows. V2 starts from fully explicit rows and greedily adds each column whose
   defaulting *reduces the measured token cost of the whole payload plus legend*; it stops when
   no column helps. The threshold is therefore implicit and per-dataset, not global.
2. **Column-oriented exceptions.** Instead of one JSON object per exception row (which repeats
   every deviating column), V2 emits one line per defaulted column with its exceptions grouped
   by row and collapsed into ranges when consecutive rows share a value.
3. **Cost-aware fallback.** The explicit compact table is always a candidate; if no defaulting
   pays, V2 returns it.

Grammar (self-contained)::

    @v2 n=1000 cls=id=int,status=str,verified=bool,plan=str
    id=1..1000
    EXPLICIT t:int,job:str
    DEFAULT status=active
    BODY
    R 1700000008|job1
    X status: 3="suspended" 7-9="failed"
    key=row

Row keys in `X` lines are 1-based row numbers. Values are escaped for a space-delimited list.
"""

from __future__ import annotations

from collections import Counter
from typing import Any
from urllib.parse import quote, unquote

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.codecs.tabular import (
    column_type,
    fmt_scalar,
    is_flat_table,
    parse_scalar,
    render_row,
    split_row,
)
from entropy42.codecs.tabular_codecs import CompactTable
from entropy42.tokenizers import get_counter

NL = "\n"
DELIM = "|"
ROW_PREFIX = "R "

#: Bounds the historical v1 decoder enforces on its own declared extents. These mirror
#: :class:`entropy42.codecs.tabular_v2.Limits`, so v1 and v2 agree on what is a prompt-sized
#: table. The decoder checks them itself -- using its own ``int()`` parses -- so a payload can
#: never make it allocate more than this, whatever a pre-validating parser believes.
HISTORICAL_MAX_ROWS = 100_000
HISTORICAL_MAX_CELLS = 2_000_000


def _contiguous_ids(values: list[Any]) -> tuple[int, int] | None:
    if not values or not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    if any(b - a != 1 for a, b in zip(values, values[1:])):
        return None
    return (values[0], values[-1])


class OffuV2(Codec):
    name = "offu_v2"
    fidelity = Fidelity.LOSSLESS

    def __init__(self, counter: Any = None, max_rounds: int = 12) -> None:
        self.counter = counter or get_counter("cl100k")
        self.max_rounds = max_rounds

    # ------------------------------------------------------------------ plumbing
    def _cost(self, payload: str, legend: str) -> int:
        return self.counter.count(payload) + (self.counter.count(legend) if legend else 0)

    @staticmethod
    def _modal(doc: list[dict], col: str) -> Any:
        return Counter((type(r[col]).__name__, r[col]) for r in doc).most_common(1)[0][0][1]

    @staticmethod
    def _render_value(v: Any) -> str:
        """Percent-encode the value so space-delimited entry lists stay unambiguous.

        A quoted value after `k=` is not recognised by the row scanner (quoting only opens a
        cell), so embedded spaces must be escaped rather than quoted.
        """
        return quote(fmt_scalar(v), safe="~_.-")

    def _encode_with(
        self, doc: list[dict], cols: list[str], types: dict[str, str], defaults: dict[str, Any]
    ) -> tuple[str, str]:
        n = len(doc)
        id_range = _contiguous_ids([r.get("id") for r in doc]) if "id" in cols else None
        explicit = [c for c in cols if c not in defaults and not (c == "id" and id_range)]
        lines = [f"@v2 n={n} cls=" + ",".join(f"{c}={types[c]}" for c in cols)]
        if id_range:
            lines.append(f"id={id_range[0]}..{id_range[1]}")
        if explicit:
            lines.append("EXPLICIT " + ",".join(f"{c}:{types[c]}" for c in explicit))
        for c, v in defaults.items():
            lines.append(f"DEFAULT {c}={self._render_value(v)}")
        lines.append("key=row")
        if explicit:
            lines.append("BODY")
            for r in doc:
                lines.append(ROW_PREFIX + render_row([fmt_scalar(r[c]) for c in explicit], DELIM))

        any_exc = False
        for c, v in defaults.items():
            # rows (1-based) whose value differs from the default
            diffs: list[tuple[int, Any]] = [
                (i + 1, r[c])
                for i, r in enumerate(doc)
                if (type(r[c]).__name__, r[c]) != (type(v).__name__, v)
            ]
            if not diffs:
                continue
            any_exc = True
            parts: list[str] = []
            sentinel = object()
            run_val: Any = sentinel
            run_start: int | None = None
            prev_idx: int | None = None
            for idx, val in [*diffs, (None, sentinel)]:
                if run_val is sentinel:
                    run_val, run_start, prev_idx = val, idx, idx
                    continue
                if val == run_val and idx == prev_idx + 1:
                    prev_idx = idx
                    continue
                if prev_idx == run_start:
                    parts.append(f"{run_start}={self._render_value(run_val)}")
                else:
                    parts.append(f"{run_start}-{prev_idx}={self._render_value(run_val)}")
                run_val, run_start, prev_idx = val, idx, idx
            lines.append(f"X {c}: " + " ".join(parts))

        legend = (
            (
                "OFFU v2 table: `@v2 n=N` gives the row count; `id=1..N` lists a contiguous id "
                "column; `EXPLICIT` names the columns shown per row in the `R ` body lines "
                "(pipe-separated, in EXPLICIT order); each `DEFAULT col=value` applies to all N "
                "rows unless overridden; each `X col: p=v ...` line lists exceptions at 1-based "
                "row positions, `p=v` or `a-b=v` (all rows a..b share v). `key=row` means "
                "positions are row numbers. Rows not listed are default."
            )
            if any_exc
            else ""
        )
        return NL.join(lines), legend

    # ------------------------------------------------------------------ encode
    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("OFFU V2 requires a flat table")
        cols = list(doc[0].keys())
        types = {c: column_type([r[c] for r in doc]) for c in cols}
        if any(t == "mixed" for t in types.values()):
            raise ValueError("OFFU V2 refuses mixed-typed columns")

        baseline = CompactTable().encode(doc)
        best_payload, best_legend = baseline.payload, baseline.legend
        best_cost = self._cost(best_payload, best_legend)
        defaults: dict[str, Any] = {}
        chosen: list[str] = []

        for _ in range(self.max_rounds):
            best_try: tuple[float, str, str, str] | None = None
            for c in cols:
                if c in defaults or c == "id":
                    continue
                value = self._modal(doc, c)
                trial = {**defaults, c: value}
                payload, legend = self._encode_with(doc, cols, types, trial)
                cost = self._cost(payload, legend)
                improvement = best_cost - cost
                if improvement > 0 and (best_try is None or improvement > best_try[0]):
                    best_try = (improvement, c, payload, legend)
            if best_try is None:
                break
            _, col, payload, legend = best_try
            defaults[col] = self._modal(doc, col)
            chosen.append(col)
            best_payload, best_legend, best_cost = payload, legend, self._cost(payload, legend)

        return EncodeResult(
            payload=best_payload,
            legend=best_legend,
            meta={
                "defaulted": chosen,
                "n_defaulted": len(chosen),
                "payload_tokens": best_cost
                - (self.counter.count(best_legend) if best_legend else 0),
                "fallback_to_explicit": not chosen,
                "n_rows": len(doc),
            },
        )

    # ------------------------------------------------------------------ decode
    def decode(self, payload: str) -> list[dict[str, Any]]:
        if not payload.startswith("@v2 "):
            # encode() falls back to a compact table when no defaulting pays; decode it.
            return CompactTable().decode(payload)
        lines = payload.split(NL)
        head = lines[0]
        n: int | None = None
        cls: dict[str, str] = {}
        for part in head[4:].split(" "):
            if part.startswith("n="):
                n = int(part[2:])
            elif part.startswith("cls="):
                for spec in part[4:].split(","):
                    c, sep, t = spec.partition("=")
                    if (
                        not sep
                        or not c
                        or t not in {"str", "int", "float", "bool", "null", "mixed"}
                    ):
                        raise ValueError(f"bad cls spec {spec!r}")
                    cls[c] = t
            else:
                raise ValueError(f"bad header field {part!r}")
        if n is None or not cls:
            raise ValueError("missing n= or cls=")
        # The header is trusted to size the table, so bound it before a single row is built.
        # ``int()`` here is the same parse the rest of this decoder uses, so no spelling can
        # slip past this check and then be expanded below.
        if n > HISTORICAL_MAX_ROWS:
            raise ValueError(
                f"v1 header declares {n} rows, above the {HISTORICAL_MAX_ROWS}-row limit"
            )
        if n * len(cls) > HISTORICAL_MAX_CELLS:
            raise ValueError(
                f"v1 header decodes to {n * len(cls)} cells, above the "
                f"{HISTORICAL_MAX_CELLS} limit"
            )
        cols = list(cls)

        defaults: dict[str, Any] = {}
        explicit: list[str] = []
        id_vals: list[int] | None = None
        rows_raw: list[list[str]] = []
        exceptions: dict[str, list[tuple[int, int, str]]] = {}
        span_writes = 0
        in_body = False
        for line in lines[1:]:
            if line.startswith("id=") and ".." in line:
                a, _, b = line[3:].partition("..")
                lo, hi = int(a), int(b)
                # Bound the span on the parsed integers, before range() materialises it.
                if abs(hi - lo) + 1 > HISTORICAL_MAX_ROWS:
                    raise ValueError(
                        f"v1 id range {line[3:]!r} spans more than {HISTORICAL_MAX_ROWS} values"
                    )
                id_vals = list(range(lo, hi + 1))
            elif line.startswith("EXPLICIT "):
                explicit = [p.partition(":")[0] for p in line[9:].split(",")]
            elif line.startswith("DEFAULT "):
                c, _, v = line[8:].partition("=")
                defaults[c] = unquote(v)
            elif line.startswith("key="):
                continue
            elif line == "BODY":
                in_body = True
            elif line.startswith("X "):
                c, _, rest = line[2:].partition(":")
                entries: list[tuple[int, int, str]] = []
                for part in rest.split():
                    key, _, val = part.partition("=")
                    if "-" in key:
                        a, _, b = key.partition("-")
                        lo, hi = int(a), int(b)
                    else:
                        lo = hi = int(key)
                    if hi < lo:
                        raise ValueError(f"v1 exception range {key!r} is not ascending")
                    # Bounds are checked on the parsed indices, before application writes them
                    # into the table: a span outside 1..n is a corrupt payload, and negative
                    # indices would otherwise wrap around to the end of the row list.
                    if lo < 1 or hi > n:
                        raise ValueError(
                            f"v1 exception range {key!r} is outside rows 1..{n}"
                        )
                    # Every span is applied one row at a time; bound the running total so a
                    # payload of many near-full-table spans cannot multiply the row limit.
                    span_writes += hi - lo + 1
                    if span_writes > HISTORICAL_MAX_CELLS:
                        raise ValueError(
                            f"v1 exception spans write more than {HISTORICAL_MAX_CELLS} cells"
                        )
                    entries.append((lo, hi, unquote(val)))
                exceptions[c] = entries
            elif in_body and line.startswith(ROW_PREFIX):
                cells = line[len(ROW_PREFIX) :]
                rows_raw.append(split_row(cells, DELIM, expected=len(explicit)) if explicit else [])
            elif line == "":
                continue
            else:
                raise ValueError(f"unrecognised line {line!r}")

        if len(rows_raw) != n and explicit:
            raise ValueError(f"expected {n} rows, got {len(rows_raw)}")

        out: list[dict[str, Any]] = []
        for i in range(n):
            rec: dict[str, Any] = {}
            for c in cols:
                if c == "id" and id_vals is not None:
                    rec[c] = id_vals[i]
                elif c in defaults:
                    rec[c] = defaults[c]
                elif explicit:
                    rec[c] = rows_raw[i][explicit.index(c)]
                else:
                    raise ValueError(f"column {c!r} is neither defaulted, id-range nor explicit")
            out.append(rec)

        for c, entries in exceptions.items():
            for a, b, val in entries:
                for idx in range(a, b + 1):
                    out[idx - 1][c] = val

        # cast by declared type
        final: list[dict[str, Any]] = []
        for rec in out:
            row = {}
            for c in cols:
                v, t = rec[c], cls[c]
                if t in ("str", "mixed"):
                    row[c] = v if isinstance(v, str) else fmt_scalar(v)
                elif isinstance(v, str):
                    row[c] = parse_scalar(v, t)
                else:
                    row[c] = v
            final.append(row)
        return final
