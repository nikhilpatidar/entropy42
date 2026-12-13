"""An experimental *readable* row-template codec.

Why this exists
---------------

E25 measured a fact this codec was built to explain: under the answer-only policy the
cached responses carry the **same 23-character visible answer** for every representation,
yet the billed *output* tokens differ a lot (e.g. on one retrieval case csv 44,
``row_template`` 123, ``offu_v2`` 79 for the same answer). The excess is hidden reasoning:
billed, not visible. So the *input carrier* changes how long a model reasons before it
answers, even when the answer is identical.

The frozen :class:`entropy42.codecs.candidates.RowTemplate` carrier asks a reader to do a
**two-hop positional lookup**. A retrieval question -- "what is the target of the row with
step 127?" -- forces the reader to (1) find row 127, read the one-character template code
that sits in its first cell (say ``Q``), then (2) jump back up to a 62-line ``TPL`` code
table to resolve ``Q`` into ``write_file|src/module_6.py``. The values are never written
where they are asked for; the reader must cross-reference a code table by position. That
indirection is what the extra output tokens buy. Typed CSV answers in a single hop: the
value is already in the row, under a column name.

This codec keeps the row-aligned template idea but removes the indirection. Every row is
self-explanatory:

* a ``templates:`` section declares the templated columns;
* every row writes each templated column's value **inline, beside its field name**, so a
  row answers a retrieval question in a single hop with no code table to consult
  (``step=127 tool=read_file target=src/module_1.py result=skipped note=""``);
* when the table has a single repeated value (the ``default-heavy`` shape), the value is
  declared once and a row that **deviates** marks the deviation inline beside itself
  (``status=pending_review*``) -- an exception that never leaves the row it describes.

Readability is the goal and tokens are secondary: a row that repeats a templated field name
is larger than a row carrying a bare code. This is measured honestly against typed CSV in
``scripts/bench_row_template_readable.py`` even though it loses on tokens.

Grammar (``@e42rrt v=1``)::

    @e42rrt v=1 cls=step=int,tool=str,target=str,result=str,note=str
    templates tool|target
    step=1 tool=read_file target=src/module_1.py result=skipped note=""
    step=2 tool=read_file target=src/module_2.py result=ok note=cached
    step=3 tool=search target=src/module_3.py result=error note="a|b"
    ...

Line 1 is the typed header (shared v2 framing). Line 2 (``templates``) names the templated
columns with ``|``. Lines 3+ are rows: ``field=value`` items separated by single spaces,
every column named, a value quoted when it holds a space, an inline ``*`` marking a
deviation from a declared default. There are no positional code lookups and no
single-character codes anywhere.

The values are escaped for the *space* delimiter (not the ``|`` a row uses elsewhere), so a
value that contains ``|``, a quote or a newline is quoted and survives the space split
intact. Like every other codec here it reuses the v2 typed header, the
:func:`entropy42.codecs.tabular_v2._parse_cell` value syntax and :class:`Limits` checked
before expansion, and refuses, with ``ValueError``, a table or a payload it cannot represent
rather than degrading silently.
"""

from __future__ import annotations

import re
from typing import Any

from entropy42.codecs.base import EncodeResult, Fidelity
from entropy42.codecs.tabular import escape, split_row
from entropy42.codecs.tabular_v2 import (
    DELIM,
    NL,
    Limits,
    _parse_cell,
    _render,
    _token,
    _Typed,
    _untoken,
    parse_header,
    render_header,
)

MARK = "@e42rrt v=1 "
# A row line always opens with a column name followed by '=', and a column name is
# percent-encoded so it never contains a space. A structural line opens with the bare word
# ``templates``. No data row can therefore look like a declaration, so nothing is quoted to
# disambiguate -- but we still refuse the impossible, defensively.
_MARKER = re.compile(r"^templates\b")


def _field_token(c: str) -> str:
    """A column name as a readable ``field`` token (percent-encoded, identifier-safe)."""
    return _token(c)


def _render_sp(v: Any, typ: str) -> str:
    """Render a cell value escaped for the *space* delimiter.

    A row separates its ``field=value`` items with single spaces, so a value that contains a
    space (or a quote, a newline, a tab) is wrapped in quotes by :func:`escape`; a value that
    contains ``|`` is left alone because ``|`` is not the item delimiter here. This is the
    inverse of :func:`_split_fields` + :func:`_parse_sp`.
    """
    if typ == "str":
        if v is None:
            return '"~"'
        return escape(str(v), " ")
    r = _render(v, typ)
    return escape(r, " ") if " " in r else r


def _split_fields(line: str) -> list[str]:
    """Split one row into ``field=value`` items at unquoted spaces.

    A ``"`` opens a quoted value only at the start of the value (right after ``=``), and a
    quoted run -- including its backslash escapes -- is never split on. This is the inverse
    of :func:`_render_sp` joined with spaces.
    """
    out: list[str] = []
    buf: list[str] = []
    i, n, quoted, vstart = 0, len(line), False, True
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
        if ch == '"' and vstart:
            quoted = True
            buf.append(ch)
            i += 1
            continue
        if ch == "=":
            vstart = True  # the value's first character may open a quote
            buf.append(ch)
            i += 1
            continue
        if ch == " ":
            out.append("".join(buf))
            buf = []
            vstart = True
            i += 1
            continue
        buf.append(ch)
        vstart = False
        i += 1
    if quoted:
        raise ValueError("unterminated quote")
    out.append("".join(buf))
    return out


def _parse_sp(token: str, typ: str) -> Any:
    """Parse one ``value`` token written by :func:`_render_sp` back to its typed value."""
    if typ == "str":
        return None if token == '"~"' else split_row(token, " ")[0]
    return _parse_cell(split_row(token, " ")[0], typ)


class ReadableRowTemplate(_Typed):
    """Row templates whose rows are readable directly, with no positional code lookup.

    See the module docstring for the mechanism this codec is built to test. It is an
    *experimental variant*: the frozen
    :class:`~entropy42.codecs.candidates.RowTemplate` and the E25 results it explains are
    unchanged.
    """

    fidelity = Fidelity.LOSSLESS
    name = "row_template_readable"
    mark = MARK

    def __init__(
        self, counter: Any = None, limits: Limits | None = None, keys: list[str] | None = None
    ) -> None:
        super().__init__()
        self.counter = counter
        self.limits = limits or Limits()
        if keys is not None and not keys:
            raise ValueError("keys must be a non-empty list of column names, or None")
        self.keys = list(keys) if keys else None

    # ---- cost ---------------------------------------------------------------------
    def _cost(self, payload: str) -> int:
        if self.counter is None:
            return len(payload)
        return self.counter.count(payload)

    def _prepared(self, doc: Any) -> dict[str, Any]:
        rows = self._check_table(doc)
        types = self._types(rows)
        cols = list(rows[0])
        encoded = {c: [_render(r[c], types[c]) for r in rows] for c in cols}
        return {"rows": rows, "types": types, "cols": cols, "encoded": encoded}

    # ---- encode -------------------------------------------------------------------
    def encode(self, doc: Any) -> EncodeResult:
        ctx = self._prepared(doc)
        # Two strategies, priced against each other in the units the benchmark reports:
        #   explicit -- every column inlined in every row, no default, no ``templates`` line;
        #   default  -- one dominant value per templated column declared once, rows inline the
        #               field and mark a deviation inline with ``*``.
        best = self._render_explicit(ctx)
        best_cost = self._cost(best)
        for keys in self._default_candidates(ctx):
            modal = {c: self._modal([_render_sp(r[c], ctx["types"][c]) for r in ctx["rows"]]) for c in keys}
            candidate = self._render_default(ctx, keys, modal)
            cost = self._cost(candidate)
            if cost < best_cost:
                best, best_cost = candidate, cost
        self.limits.check_payload(best)
        used_keys = self._keys_of(best)
        return EncodeResult(
            payload=best,
            legend=self._legend(used_keys),
            meta={
                "template_keys": used_keys,
                "strategy": "default" if used_keys else "explicit",
                "n_rows": len(ctx["rows"]),
            },
        )

    def _default_candidates(self, ctx: dict[str, Any]) -> list[list[str]]:
        """Contiguous column windows worth declaring a default over, cheapest-looking first.

        A column that is unique per row can never have a dominant value, so it is dropped
        before windowing; the window stays contiguous because a default is read as one
        declared value and a scattered set of columns is not. An explicit key set is a demand
        and is used as given.
        """
        cols: list[str] = ctx["cols"]
        encoded: dict[str, list[str]] = ctx["encoded"]
        n = len(ctx["rows"])
        if self.keys is not None:
            unknown = [k for k in self.keys if k not in cols]
            if unknown:
                raise ValueError(f"template columns are not table columns: {unknown}")
            if len(set(self.keys)) != len(self.keys):
                raise ValueError(f"template columns repeat: {self.keys}")
            if len(self.keys) >= len(cols):
                raise ValueError("a template cannot cover every column: a row would carry no field")
            return [list(self.keys)]
        usable = [c for c in cols if len(set(encoded[c])) < n]
        out: list[list[str]] = []
        for width in range(1, min(len(usable), len(cols)) + 1):
            for start in range(len(usable) - width + 1):
                out.append(usable[start : start + width])
        return out

    @staticmethod
    def _modal(values: list[str]) -> str:
        """Most common rendered cell; ties broken by first appearance."""
        from collections import Counter

        counts = Counter(values)
        best: str | None = None
        for v in dict.fromkeys(values):
            if best is None or counts[v] > counts[best]:
                best = v
        assert best is not None
        return best

    def _render_explicit(self, ctx: dict[str, Any]) -> str:
        cols, types = ctx["cols"], ctx["types"]
        lines = [render_header(self.mark, ctx["rows"], types)]
        for i in range(len(ctx["rows"])):
            items = [f"{_field_token(c)}={_render_sp(self._raw(ctx, c, i), types[c])}" for c in cols]
            lines.append(" ".join(items))
        return NL.join(lines)

    def _raw(self, ctx: dict[str, Any], c: str, i: int) -> Any:
        """The original (unrendered) value, so :func:`_render_sp` escapes it exactly once."""
        return ctx["rows"][i][c]

    def _render_default(
        self, ctx: dict[str, Any], keys: list[str], modal: dict[str, str]
    ) -> str:
        cols, types = ctx["cols"], ctx["types"]
        lines = [render_header(self.mark, ctx["rows"], types)]
        lines.append("templates " + DELIM.join(_field_token(c) for c in keys))
        for i in range(len(ctx["rows"])):
            items = []
            for c in cols:
                val = _render_sp(ctx["rows"][i][c], types[c])
                if c in keys and val != modal[c]:
                    val = "*" + val  # inline exception, beside the row that carries it
                items.append(f"{_field_token(c)}={val}")
            lines.append(" ".join(items))
        return NL.join(lines)

    def _keys_of(self, payload: str) -> list[str]:
        for line in payload.split(NL):
            if line.startswith("templates "):
                return [_untoken(t) for t in line[len("templates ") :].split(DELIM) if t]
        return []

    def _legend(self, keys: list[str]) -> str:
        if not keys:
            return (
                "Each row names every column as field=value; no default is declared because no "
                "column repeats enough for one to pay."
            )
        return (
            f"Columns {', '.join(keys)} repeat, so each row restates their value inline beside "
            "the field name (readable in one hop). A row whose value differs from the most "
            "common one marks the deviation with a trailing '*' beside that field."
        )

    # ---- decode -------------------------------------------------------------------
    def decode(self, payload: str) -> list[dict[str, Any]]:
        self.limits.check_payload(payload)
        lines = payload.split(NL)
        if not lines or not lines[0].startswith(self.mark):
            raise ValueError(f"missing {self.mark.strip()!r} header")
        _n, types, cols = parse_header(lines[0], self.mark)
        keys: list[str] = []
        body = lines[1:]
        if body and body[0].startswith("templates "):
            keys = self._parse_templates(body[0], cols)
            body = body[1:]
        if not body:
            raise ValueError("payload has no rows")
        rows = [self._parse_row(line, keys, cols, types) for line in body]
        self.limits.check_rows(len(rows))
        for i, r in enumerate(rows):
            missing = [c for c in cols if c not in r]
            if missing:
                raise ValueError(f"row {i + 1} is missing column {missing[0]!r}")
            rows[i] = {c: r[c] for c in cols}
        return rows

    def _parse_templates(self, line: str, cols: list[str]) -> list[str]:
        _, _, rest = line.partition(" ")
        keys = [_untoken(t) for t in rest.split(DELIM) if t]
        if not keys or len(set(keys)) != len(keys):
            raise ValueError("'templates' must name distinct columns")
        unknown = [k for k in keys if k not in cols]
        if unknown:
            raise ValueError(f"'templates' names a column absent from the header: {unknown}")
        return keys

    def _parse_row(
        self, line: str, keys: list[str], cols: list[str], types: dict[str, str]
    ) -> dict[str, Any]:
        if not line:
            raise ValueError("empty row line")
        if _MARKER.match(line):
            raise ValueError(f"row line looks like a declaration: {line[:40]!r}")
        out: dict[str, Any] = {}
        seen: set[str] = set()
        for item in _split_fields(line):
            field, eq, rest = item.partition("=")
            if not eq:
                raise ValueError(f"row item {item!r} is not field=value")
            c = _untoken(field)
            if c not in cols:
                raise ValueError(f"row names unknown column {c!r}")
            if c in seen:
                raise ValueError(f"row repeats column {c!r}")
            seen.add(c)
            # An inline exception marker on a templated column. The '*' only flags that the
            # value deviates from the most common one; it carries no information the decoder
            # needs, and a marker on a column that was never templated is refused.
            if rest.startswith("*"):
                if c not in keys:
                    raise ValueError(f"inline exception '*' on non-templated column {c!r}")
                rest = rest[1:]
            value = _parse_sp(rest, types[c])
            # Integrity: a value that does not re-render identically under its column type was
            # not produced by this codec, so it is refused rather than decoded surprisingly.
            if _render_sp(value, types[c]) != rest:
                raise ValueError(f"value {rest!r} is not canonical for column type {types[c]!r}")
            out[c] = value
        return out
