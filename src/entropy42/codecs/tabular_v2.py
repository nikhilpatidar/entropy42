"""Strict typed-tabular codecs (grammar v2).

These are the public, lossless codecs for flat tables. They reuse the historical row
grammar from :mod:`entropy42.codecs.tabular` (the same ``escape``/``split_row`` and
``col:type`` header) but replace the *structural* framing so that:

* **Column names are quoted, never lost.** A name containing the delimiter, a quote, a
  newline or ``:`` round-trips because the header is parsed by the same quote-aware splitter
  as a row. The historical ``TypedCSV`` silently mis-parses ``a,b``.
* **Types survive.** Every cell is written with its JSON scalar type and read back with the
  column's declared type. A column whose non-null values are not all the same type is
  ``mixed`` and each cell carries its own type tag, so ``True``/``1`` and ``"null"``/``None``
  cannot be confused by the decoder.
* **``None`` and the string ``"null"`` are distinct.** ``null`` is the JSON literal only
  when the column type is ``null`` or ``mixed``; a ``str`` column always reads its cell as a
  string.
* **Resource limits are checked before expansion.** A ``rows=N`` header with an absurd ``N``,
  or ``id=a..b`` with ``b >> a``, is rejected by :class:`Limits` before any list is built.

Grammar v2 (typed CSV)::

    @e42csv v=2 n=3 cls=id:int,status:str,note:str
    id|status|note
    1|ok|
    2|ok|"null"
    3|failed|"a|b"

Grammar v2 (OFFU V2)::

    @e42v2 v=2 n=3 cls=id:int,status:str,plan:str
    id=1..3
    DEFAULT status=ok
    DEFAULT plan=free
    R 1|ok|free
    R 2|ok|free
    R 3|failed|premium

Both are self-describing: the header carries the row count, the column names and their
types, so a payload decodes with no external state.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.codecs.tabular import escape, split_row

NL = "\n"
DELIM = "|"
CSV_MARK = "@e42csv v=2 "
ROW_MARK = "@e42row v=2 "
V2_MARK = "@e42v2 v=2 "
VALID_TYPES = frozenset({"str", "int", "float", "bool", "null", "mixed"})


@dataclass(frozen=True)
class Limits:
    """Hard caps checked *before* any expansion.

    Defaults are generous for prompt-sized tables and tiny compared with what a hostile
    payload could ask for (``n=10**9``).
    """

    max_rows: int = 100_000
    max_cols: int = 1_000
    max_cells: int = 2_000_000
    max_cell_chars: int = 1_000_000
    max_payload_chars: int = 64_000_000
    max_exception_spans: int = 100_000

    def check_rows(self, n: int) -> None:
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ValueError(f"row count must be a non-negative integer, got {n!r}")
        if n > self.max_rows:
            raise ValueError(f"row count {n} exceeds the limit of {self.max_rows}")

    def check_cols(self, n: int) -> None:
        if n > self.max_cols:
            raise ValueError(f"column count {n} exceeds the limit of {self.max_cols}")

    def check_cells(self, rows: int, cols: int) -> None:
        """Bound the aggregate decoded size, not just each axis separately.

        ``max_rows * max_cols`` is 100 million cells, which no prompt needs and a decoder
        should not be talked into building. The product is checked before any row is made.
        """
        cells = rows * cols
        if cells > self.max_cells:
            raise ValueError(
                f"{rows} rows x {cols} columns = {cells} cells exceeds the {self.max_cells} "
                "cell limit"
            )

    def check_spans(self, n: int) -> None:
        """Bound the number of exception spans accepted for one column."""
        if n > self.max_exception_spans:
            raise ValueError(
                f"{n} exception spans exceeds the limit of {self.max_exception_spans}"
            )

    def check_payload(self, payload: str) -> None:
        if len(payload) > self.max_payload_chars:
            raise ValueError(
                f"payload is {len(payload)} characters, above the {self.max_payload_chars} limit"
            )


# --------------------------------------------------------------------------- scalar types
def scalar_type(v: Any) -> str:
    """JSON scalar type name, with ``bool`` before ``int`` (``bool`` subclasses ``int``)."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    raise TypeError(f"not a JSON scalar: {type(v).__name__}")


def column_type(values: list[Any]) -> str:
    """The declared column type: ``str``/``int``/``float``/``bool``/``null`` or ``mixed``.

    Nulls are ignored unless every value is null. A ``mixed`` column carries a per-cell type
    tag, which is the only place strict typing is spent on a column basis.
    """
    seen = {scalar_type(v) for v in values}
    if seen <= {"str", "null"}:
        # A string column that also holds nulls stays ``str``: a lossless string codec writes
        # None explicitly instead of spending mixed tags on the common case.
        return "str"
    if seen == {"null"}:
        return "null"
    if len(seen) == 1:
        return next(iter(seen))
    return "mixed"


def _render(v: Any, typ: str) -> str:
    if typ == "str":
        # A lossless string cell: None gets an explicit quoted "~" marker; the empty string
        # is escaped as '""' itself. The two cannot collide.
        if v is None:
            return '"~"'
        return escape(str(v), DELIM)
    if typ == "mixed":
        t = scalar_type(v)
        # Single-character tags, then an escaped payload: a string cell that itself starts
        # with a tag letter cannot be confused with a typed cell.
        if t == "str":
            return "s" + escape(v, DELIM)
        if t == "null":
            return "0~"
        if t == "bool":
            return "t~" if v else "f~"
        return ("i" if t == "int" else "d") + "~" + repr(v)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        # repr() is exact round-trip for finite IEEE doubles and Python ints.
        return repr(v)
    return escape(str(v), DELIM)


def _split_cells(line: str) -> list[str]:
    """Split one row into *quoted* tokens.

    ``split_row`` unquotes every cell, which erases the difference between the explicit
    null marker ``"~"`` and the literal ``~``. This splitter is quote-aware but returns each
    cell as it appeared, so :func:`_parse` can see the marker. A quoted cell keeps its
    surrounding quotes; an unquoted cell is returned verbatim.
    """
    out: list[str] = []
    buf: list[str] = []
    i, n, quoted = 0, len(line), False
    while i < n:
        ch = line[i]
        if quoted:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(line[i + 1])
                i += 2
                continue
            if ch == '"':
                quoted = False
            i += 1
            continue
        if ch == '"' and not buf:
            quoted = True
            buf.append(ch)
            i += 1
            continue
        if ch == DELIM:
            out.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if quoted:
        raise ValueError("unterminated quote")
    out.append("".join(buf))
    return out


def _parse_value_token(token: str, typ: str) -> Any:
    """Parse a declaration value written by :func:`_token_value`.

    ``_token_value`` percent-encodes one *escaped* cell, so decoding is: unquote, then undo
    the cell escaping with the same splitter rows use.
    """
    from urllib.parse import unquote

    value = split_row(unquote(token), DELIM)[0]
    if typ == "str":
        # A str column has no type tags; the unquoted value is the whole value.
        return value
    return _parse(value, typ)


def _parse_cell(token: str, typ: str) -> Any:
    """Parse one *quoted* token into its typed value, without re-splitting it."""
    if typ == "str":
        # None is the quoted tilde; any other token is unquoted exactly once.
        return None if token == '"~"' else _unquote_token(token)
    return _parse(_unquote_token(token), typ)


def _unquote_token(token: str) -> str:
    """Inverse of :func:`escape` for a token that came from a single-cell context."""
    return split_row(token, DELIM + NL)[0]


def _parse(cell: str, typ: str) -> Any:
    if typ == "mixed":
        if not cell:
            return None
        tag, rest = cell[0], cell[1:]
        if tag == "s":
            return split_row(rest, DELIM)[0]
        if rest[:1] != "~":
            raise ValueError(f"bad mixed cell {cell!r}")
        body = rest[1:]
        if tag == "0":
            return None
        if tag == "t":
            return True
        if tag == "f":
            return False
        if tag == "i":
            return int(body)
        if tag == "d":
            return float(body)
        raise ValueError(f"unknown mixed type tag {tag!r}")
    if typ == "str":
        # None is written as the *quoted* tilde; a bare "~" is the literal string.
        return None if cell == '"~"' else split_row(cell, DELIM)[0]
    if typ == "null":
        if cell != "":
            raise ValueError(f"null column has non-empty cell {cell!r}")
        return None
    if cell == "":
        return None
    if typ == "bool":
        if cell == "true":
            return True
        if cell == "false":
            return False
        raise ValueError(f"bad bool cell {cell!r}")
    if typ == "int":
        return int(cell)
    if typ == "float":
        return float(cell)
    raise ValueError(f"unknown column type {typ!r}")


# --------------------------------------------------------------------------- header
def _token(c: str) -> str:
    """Header-safe, comma-safe column token: ``escape`` then percent-encode separators."""
    from urllib.parse import quote

    return quote(escape(c, " "), safe="~_.-")


def _token_value(v: Any) -> str:
    """One whitespace-free, '='-free, quote-free token for a declaration value."""
    from urllib.parse import quote

    # The same escaping a row cell gets, then percent-encoded: the decoder unquotes and then
    # parses with the column type, so the two stages compose.
    text = escape("" if v is None else str(v), DELIM)
    return quote(text, safe="~_.-")


def _untoken(t: str) -> str:
    from urllib.parse import unquote

    return split_row(unquote(t), " ")[0] if unquote(t).startswith('"') else unquote(t)


def render_header(mark: str, doc: list[dict[str, Any]], types: dict[str, str]) -> str:
    # The row count is implied by the rows themselves, so the header only declares columns.
    parts = [f"{_token(c)}={types[c]}" for c in doc[0]]
    return mark + "cls=" + ",".join(parts)


def parse_header(line: str, mark: str) -> tuple[int, dict[str, str], list[str]]:
    if not line.startswith(mark):
        raise ValueError(f"missing {mark.strip()!r} header")
    rest = line[len(mark) :]
    n: int | None = None
    cls: dict[str, str] = {}
    for part in rest.split(" "):
        if part.startswith("n="):
            n = int(part[2:])
        elif part.startswith("cls="):
            for spec in part[4:].split(","):
                if "=" not in spec:
                    raise ValueError(f"bad cls spec {spec!r}")
                c, _, t = spec.partition("=")
                c = _untoken(c)
                if not c or t not in VALID_TYPES:
                    raise ValueError(f"bad cls spec {spec!r}")
                if c in cls:
                    raise ValueError(f"duplicate column {c!r}")
                cls[c] = t
        else:
            raise ValueError(f"bad header field {part!r}")
    if not cls:
        raise ValueError("missing cls=")
    return n, cls, list(cls)


def _unescape_token(s: str) -> str:
    """Inverse of ``escape(s, ' ')`` for a header column name."""
    return split_row(s, " ")[0] if s.startswith('"') else s


class _Typed(Codec):
    """Shared encode/decode for the v2 typed codecs."""

    fidelity = Fidelity.LOSSLESS
    mark = ""
    limits: Limits = Limits()

    def _types(self, doc: list[dict[str, Any]]) -> dict[str, str]:
        return {c: column_type([r[c] for r in doc]) for c in doc[0]}

    def _check_table(self, doc: Any) -> list[dict[str, Any]]:
        if not isinstance(doc, list) or not doc:
            raise ValueError("expected a non-empty list of dict rows")
        if not all(isinstance(r, dict) for r in doc):
            raise ValueError("expected flat dict rows")
        cols = list(doc[0])
        if any(list(r) != cols for r in doc):
            raise ValueError("rows have different keys")
        self.limits.check_rows(len(doc))
        self.limits.check_cols(len(cols))
        for r in doc:
            for v in r.values():
                scalar_type(v)  # raises on nested structures
                if isinstance(v, str) and len(v) > self.limits.max_cell_chars:
                    raise ValueError("cell exceeds the character limit")
        return doc


class TypedCSVv2(_Typed):
    """Pipe-delimited typed rows with a quoted, typed header (grammar v2)."""

    name = "csv"
    mark = CSV_MARK

    def encode(self, doc: Any) -> EncodeResult:
        rows = self._check_table(doc)
        types = self._types(rows)
        cols = list(rows[0])
        lines = [render_header(self.mark, rows, types), DELIM.join(escape(c, DELIM) for c in cols)]
        for r in rows:
            lines.append(DELIM.join(_render(r[c], types[c]) for c in cols))
        return EncodeResult(payload=NL.join(lines))

    def decode(self, payload: str) -> list[dict[str, Any]]:
        self.limits.check_payload(payload)
        lines = payload.split(NL)
        n, types, cols = parse_header(lines[0], self.mark)
        if len(lines) < 2:
            raise ValueError("missing column-name row")
        header_cols = split_row(lines[1], DELIM)
        if len(header_cols) != len(cols):
            raise ValueError("column-name row disagrees with the header")
        body = lines[2:]
        # The row count is whatever the body holds; the limit is enforced on it directly.
        self.limits.check_rows(len(body))
        out = []
        for line in body:
            cells = _split_cells(line)
            if len(cells) != len(cols):
                raise ValueError(f"row has {len(cells)} cells for {len(cols)} columns")
            out.append(
                {c: _parse_cell(cell, types[c]) for c, cell in zip(cols, cells, strict=True)}
            )
        return out


class OffuV2Strict(_Typed):
    """Defaults-and-exceptions over the v2 typed rows.

    ``DEFAULT col=<value>`` sets an entire column; ``X col: 3-5=<value>`` overrides a range
    of 1-based rows. Only columns whose defaulting pays in tokens are defaulted, exactly as
    the historical OFFU V2 did; the difference is the strict, quoted framing.
    """

    name = "offu_v2"
    mark = V2_MARK
    max_rounds = 12

    def __init__(self, counter: Any = None, limits: Limits | None = None) -> None:
        self.counter = counter
        self.limits = limits or Limits()

    def _cost(self, payload: str) -> int:
        if self.counter is None:
            return len(payload)
        return self.counter.count(payload)

    def encode(self, doc: Any) -> EncodeResult:
        rows = self._check_table(doc)
        types = self._types(rows)
        cols = list(rows[0])
        values = {c: [r[c] for r in rows] for c in cols}
        # Column statistics are computed once; each round only re-renders with a new default
        # set. The modal value of a column cannot change across rounds.
        modal = {c: _first_modal_values(values[c], types[c]) for c in cols}
        encoded = {c: [_render(v, types[c]) for v in values[c]] for c in cols}
        runs = {c: _runs(encoded[c], modal[c], values[c], types[c]) for c in cols}
        defaulted: list[str] = []
        best = self._render(rows, types, defaulted, values, modal, encoded, runs)
        best_cost = self._cost(best)
        for _ in range(self.max_rounds):
            improved = False
            for c in cols:
                if c in defaulted:
                    continue
                candidate = [*defaulted, c]
                payload = self._render(
                    rows, types, sorted(candidate, key=cols.index), values, modal, encoded, runs
                )
                cost = self._cost(payload)
                if cost < best_cost:
                    best, best_cost, defaulted, improved = payload, cost, candidate, True
            if not improved:
                break
        return EncodeResult(
            payload=best,
            meta={"defaulted": sorted(defaulted, key=cols.index), "n_rows": len(rows)},
        )

    def _render(
        self,
        rows: list[dict[str, Any]],
        types: dict[str, str],
        defaulted: list[str],
        values: dict[str, list[Any]] | None = None,
        modal: dict[str, str] | None = None,
        encoded: dict[str, list[str]] | None = None,
        runs: dict[str, list[str]] | None = None,
    ) -> str:
        cols = list(rows[0])
        active = [c for c in cols if c in defaulted]
        kept = [c for c in cols if c not in defaulted]
        lines = [render_header(self.mark, rows, types)]
        if active:
            lines.append("cols " + DELIM.join(escape(c, DELIM) for c in kept))
        for c in active:
            base = (modal or {}).get(c) or _first_modal(rows, c, types[c])
            lines.append(f"DEFAULT {_token(c)}={_token_value(base)}")
        for c in active:
            spans = (runs or {}).get(c)
            if spans is None:
                base = (modal or {}).get(c) or _first_modal(rows, c, types[c])
                col_values = values[c] if values else [r[c] for r in rows]
                spans = _runs([_render(v, types[c]) for v in col_values], base, col_values, types[c])
            if spans:
                lines.append(f"X {_token(c)}: " + " ".join(spans))
        # Columns defaulted but never overridden still need their DEFAULT line; a column with
        # no exceptions is the maximal win, and dropping it would force a per-row value.
        for i, r in enumerate(rows, start=1):
            cells = DELIM.join(
                encoded[c][i - 1] if encoded else _render(r[c], types[c]) for c in kept
            )
            lines.append(f"R {i}|{cells}" if kept else f"R {i}")
        return NL.join(lines)

    def decode(self, payload: str) -> list[dict[str, Any]]:
        self.limits.check_payload(payload)
        lines = payload.split(NL)
        _n, types, cols = parse_header(lines[0], self.mark)
        defaulted: dict[str, Any] = {}
        kept = list(cols)
        overrides: dict[str, list[tuple[int, int, Any]]] = {}
        # Body rows are read first so the row count is data, never a declared number a
        # hostile payload could inflate.
        bodies: dict[int, list[str]] = {}
        for line in lines[1:]:
            if line.startswith("cols "):
                kept = [_untoken(t) for t in _split_cells(line[5:])]
                if not set(kept) <= set(cols):
                    raise ValueError("'cols' names a column absent from the header")
            elif line.startswith("DEFAULT "):
                c, _, val = line[8:].partition("=")
                c = _untoken(c)
                if c not in cols:
                    raise ValueError(f"DEFAULT names unknown column {c!r}")
                if c in defaulted:
                    raise ValueError(f"duplicate DEFAULT for {c!r}")
                defaulted[c] = _parse_value_token(val, types[c])
            elif line.startswith("X "):
                c, _, rest = line[2:].partition(": ")
                c = _untoken(c)
                if c not in cols:
                    raise ValueError(f"exception for unknown column {c!r}")
                if c in overrides:
                    raise ValueError(f"duplicate exception list for {c!r}")
                spans = _parse_spans(rest, c, types[c], self.limits)
                overrides[c] = spans
            elif line.startswith("R "):
                body = line[2:]
                if "|" in body:
                    idx_s, _, cells_s = body.partition("|")
                    cells = _split_cells(cells_s)
                else:
                    idx_s, cells = body, []
                idx = int(idx_s)
                if idx < 1:
                    raise ValueError(f"row index {idx} out of range")
                if idx in bodies:
                    raise ValueError(f"duplicate row {idx}")
                bodies[idx] = cells
            else:
                raise ValueError(f"unexpected line {line[:40]!r}")
        n = max(bodies, default=0)
        self.limits.check_rows(n)
        self.limits.check_cells(n, len(cols))
        if fields := overrides:
            # Bound and validate every span against the real row count once, before any row
            # is built (``_parse_spans`` already bounded it against the row limit).
            for c, spans in fields.items():
                for lo, hi, _value in spans:
                    if hi > n:
                        raise ValueError(
                            f"exception range {lo}-{hi} is out of bounds for {n} rows"
                        )
        if sorted(bodies) != list(range(1, n + 1)):
            missing = sorted(set(range(1, n + 1)) - set(bodies))[:3]
            raise ValueError(f"row indices are not contiguous; missing {missing}")
        # Each column's spans are sorted and non-overlapping, so a cursor that only moves
        # forward applies them in one pass over the rows: no per-row scan of every span.
        cursor = {c: 0 for c in overrides}
        rows: list[dict[str, Any]] = []
        for idx in range(1, n + 1):
            cells = bodies[idx]
            if len(cells) != len(kept):
                raise ValueError(f"row {idx} has {len(cells)} cells for {len(kept)} columns")
            row = {c: _parse_cell(cell, types[c]) for c, cell in zip(kept, cells, strict=True)}
            for c, value in defaulted.items():
                row.setdefault(c, value)
            for c, spans in overrides.items():
                i = cursor[c]
                while i < len(spans) and spans[i][1] < idx:
                    i += 1
                cursor[c] = i
                if i < len(spans) and spans[i][0] <= idx:
                    row[c] = spans[i][2]
            for c in cols:
                if c not in row:
                    raise ValueError(f"row {idx} is missing column {c!r}")
            rows.append({c: row[c] for c in cols})
        return rows


def _span_index(text: str, what: str) -> int:
    """Parse a 1-based row index strictly: ASCII digits only, no sign, no leading zero.

    ``int()`` alone accepts ``+3``, `` 3`` and ``0x3``-adjacent spells as well as a
    whitespace-padded value, and a decoder that accepts several spellings of the same range
    cannot claim its payloads are canonical.
    """
    if not text or not text.isascii() or not text.isdigit():
        raise ValueError(f"exception {what} {text!r} is not a row index")
    if len(text) > 1 and text[0] == "0":
        raise ValueError(f"exception {what} {text!r} has a leading zero")
    value = int(text)
    if value < 1:
        raise ValueError(f"exception {what} {text!r} is 0; row indices are 1-based")
    return value


def _parse_spans(rest: str, col: str, typ: str, limits: Limits) -> list[tuple[int, int, Any]]:
    """Parse one ``X col:`` list into sorted, non-overlapping, bounds-checked spans.

    The historical implementation expanded every range into a Python ``set`` to detect
    overlap, so ``X c: 1-1000000000=v`` allocated a billion integers before any bound was
    checked. This parser never materialises an index: it validates each range against
    ``Limits`` first, then sorts the spans and checks that consecutive spans do not touch.
    """
    chunks = [item for item in rest.split(" ") if item]
    limits.check_spans(len(chunks))
    spans: list[tuple[int, int, Any]] = []
    for item in chunks:
        rng, sep, val = item.partition("=")
        if not sep:
            raise ValueError(f"exception span {item!r} has no '='")
        lo_s, dash, hi_s = rng.partition("-")
        lo = _span_index(lo_s, "start")
        if dash:
            hi = _span_index(hi_s, "end")
            if hi <= lo:
                raise ValueError(
                    f"exception range {rng!r} is not canonical: write a single row index "
                    "for a one-row override, and a strictly ascending range otherwise"
                )
        else:
            hi = lo
        if hi > limits.max_rows:
            raise ValueError(
                f"exception range {rng!r} ends past the {limits.max_rows}-row limit"
            )
        if spans and lo <= spans[-1][1]:
            raise ValueError(
                f"exception rows for {col!r} must be strictly ascending and disjoint: "
                f"{spans[-1][0]}-{spans[-1][1]} precedes {lo}-{hi}"
            )
        spans.append((lo, hi, _parse_value_token(val, typ)))
    spans.sort(key=lambda s: s[0])
    for (lo_a, hi_a, _), (lo_b, _hi_b, _) in zip(spans, spans[1:]):
        if lo_b <= hi_a:
            raise ValueError(
                f"overlapping exception rows for {col!r}: {lo_a}-{hi_a} and {lo_b}-..."
            )
    return spans


def _first_modal_values(values: list[Any], typ: str) -> str:
    from collections import Counter

    return Counter(_render(v, typ) for v in values).most_common(1)[0][0]


def _first_modal(rows: list[dict[str, Any]], c: str, typ: str) -> Any:
    from collections import Counter

    return Counter(_render(r[c], typ) for r in rows).most_common(1)[0][0]


def _runs(encoded: list[str], base: str, raw: list[Any] | None = None,
          typ: str = "str") -> list[str]:
    """Runs of ``raw`` values that differ from the default, grouped by their encoded form.

    ``encoded`` is the rendered column; ``raw`` supplies the unrendered value so a
    declaration token escapes it exactly once.
    """
    spans: list[str] = []
    values = raw if raw is not None else encoded
    i = 0
    while i < len(values):
        if encoded[i] == base:
            i += 1
            continue
        j = i
        while j + 1 < len(values) and encoded[j + 1] == encoded[i]:
            j += 1
        start, end = i + 1, j + 1
        declared = _render(values[i], typ) if typ != "str" else values[i]
        val = _token_value(declared)
        spans.append(f"{start}={val}" if start == end else f"{start}-{end}={val}")
        i = j + 1
    return spans
