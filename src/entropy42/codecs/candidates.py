"""Experimental lossless table representations (candidate codecs).

These four codecs are *candidates*: they are not registered in :mod:`entropy42.registry`
and are not part of the public contract. They test one hypothesis from E24-B
(:mod:`reports.E24B_PRIMITIVES`): a representation can beat OFFU V2 on tokens only if it
keeps every row on its own line and never asks the reader to reconstruct a value from a
position.

Every primitive here is *row-aligned*:

* a column may be replaced by a default -- one value, or one value per key group -- but the
  rows that remain are still one line each;
* a column may be replaced by short inline codes, but the code sits **in** its row;
* a repeated tuple of correlated columns is emitted once as a template and referenced by a
  code that sits **in** its row.

Nothing here uses independent offsets, frame-of-reference, formula-plus-residual or
multi-column positional streams: E24-B measured those at 0/8, 3/8 and 9/24 comprehension
even where their prompts were the smallest.

Grammars (v1 of each candidate)::

    @e42gd v=1 cls=id=int,status=str,note=str
    cols id|note
    DEFAULT2 status=ok|retry|failed
    ROWS ordered
    1|A|first
    2|B|""
    3|A|third

    @e42gk v=1 cls=region=str,plan=str,v=int
    cols region|v
    GROUP region
    ROWS indexed
    GDEF north: plan=free
    GDEF south: plan=premium
    GX south: plan: 2=premium_plus
    1|north|3
    2|south|4
    3|south|5
    4|south|6

    @e42rt v=1 cls=plan=str,region=str,v=int
    TPLKEYS plan|region
    cols v
    ROWS ordered
    TPL 0=free|us-east
    TPL 1=pro|eu-west
    A|7
    B|9
    A|2

    @e42se v=1 cls=id=int,status=str
    cols id|status
    ROWS ordered
    E status=ok
    E status: 3=retry
    1|ok|7
    2|ok|8
    3|retry|9

In the first payload ``status`` is outside every row: ``DEFAULT2`` declares its closed
literal set once and each row carries a one-character code in its place. In the second,
``GX`` names a row *within* its own group, so those rows carry an index; where nothing
points at a row by position, no index is paid for.

A row carries no marker word. ``ROWS indexed`` means every row line opens with its
one-based index and a delimiter; ``ROWS ordered`` means rows appear in order with no index,
which is the cheapest form and is what a payload uses when nothing points at a row by
position. A row line whose first cell would read as a declaration is quoted, so the two can
never be confused.

All four share the v2 typed framing -- the quoted, typed header, the ``_render``/
``_parse_cell`` cell syntax and ``Limits`` checked before expansion -- and refuse, with
``ValueError``, a table or a payload they cannot represent rather than degrading silently.

Declaration lines are unambiguous by construction rather than by escaping heuristics: a
column name is percent-encoded (:func:`~entropy42.codecs.tabular_v2._token`), so it never
contains a space, ``=``, ``:`` or ``|``; a declaration *value* -- a default, an exception, a
group key -- is percent-encoded unless every character of it is one ``quote`` would leave
alone, so it can never break the space- and colon-delimited item lists it sits in, and a
value that merely contains ``%`` is encoded rather than read back as something else
(:func:`_safe_text` and :func:`_declared` are that pair). Ordinary values stay readable.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from string import ascii_letters, ascii_lowercase, ascii_uppercase, digits
from typing import Any
from urllib.parse import quote, unquote

from entropy42.codecs.base import EncodeResult, Fidelity
from entropy42.codecs.tabular_v2 import (
    DELIM,
    NL,
    Limits,
    _parse_cell,
    _render,
    _split_cells,
    _token,
    _Typed,
    _untoken,
    parse_header,
    render_header,
)

# --------------------------------------------------------------------------- constants
EXPLICIT = "explicit"
DEFAULT = "default"
SET = "set"
GROUP = "group"
TEMPLATE = "template"

CODE_ALPHABET = ascii_uppercase + ascii_lowercase + digits
MAX_SET_MEMBERS = 62
MAX_TEMPLATE_WIDTH = 8
MAX_GROUP_COLUMNS = 4
# The characters urllib.parse.quote never escapes; a key cell made only of these is stored
# verbatim and the decoder's unquote is then the identity.
_KEY_SAFE = frozenset(ascii_letters + digits + "_.-~")
# Every structural prefix a decoder recognises. A data row whose first cell happens to start
# with one of these is quoted, so a payload's rows can never be mistaken for declarations.
_MARKER = re.compile(r"^(?:cols |DEFAULT2? |X |E |GDEF |GX |GROUP |TPLKEYS |TPL |ROWS )")


# --------------------------------------------------------------------------- helpers
def _distinct(values: list[str]) -> list[str]:
    """Distinct rendered cells, in first-appearance order (deterministic)."""
    return list(dict.fromkeys(values))


def _modal(values: list[str]) -> str:
    """Most common rendered cell; ties broken by first appearance."""
    counts = Counter(values)
    best: str | None = None
    for v in dict.fromkeys(values):
        if best is None or counts[v] > counts[best]:
            best = v
    assert best is not None
    return best


def _safe_text(rendered: str) -> str:
    """A rendered cell written inside a space-delimited item list.

    A declaration lists several items separated by single spaces, so an item may not contain
    one. Percent-encoding is the inverse of :func:`_declared`, and it is injective because
    exactly the cells ``quote`` would escape are encoded: an unencoded cell therefore holds no
    ``%``, ``unquote`` is the identity on it, and a cell that merely contains ``%`` is encoded
    rather than read back as something else. ``retry`` and ``eu-west`` stay readable; a value
    with a space, a quote or a percent sign pays for the ambiguity it would otherwise cause.
    """
    if rendered and all(ch in _KEY_SAFE for ch in rendered):
        return rendered
    return quote(rendered, safe="")


def _declared(token: str, typ: str) -> Any:
    """Parse a *declaration* literal: percent-decode, then require it to be canonical."""
    return _canonical(unquote(token), typ)


def _runs(values: list[str], base: str) -> list[str]:
    """``start[-end]=value`` spans of the cells that differ from ``base``.

    Consecutive equal cells collapse into one span, so a *clustered* exception costs one item
    no matter how long the run is. An interleaved exception costs one item per row, which is
    exactly when the set and template codecs pay off instead.
    """
    spans: list[str] = []
    i = 0
    while i < len(values):
        if values[i] == base:
            i += 1
            continue
        j = i
        while j + 1 < len(values) and values[j + 1] == values[i]:
            j += 1
        start, end = i + 1, j + 1
        val = _safe_text(values[i])
        spans.append(f"{start}={val}" if start == end else f"{start}-{end}={val}")
        i = j + 1
    return spans


def _group_runs(values: list[str], idxs: list[int], base: str) -> list[str]:
    """:func:`_runs` over one group's rows, numbered *within the group*.

    A ``GX`` exception is counted from the first row of its own group, so the group's member
    list is the coordinate space -- not the table's. That keeps a declaration readable against
    the group it belongs to instead of against a row order the reader would have to reconstruct.
    """
    local = [values[i] for i in idxs]
    spans = _runs(local, base)
    return spans


def _parse_spans(rest: str, n: int | None) -> list[tuple[int, int, str]]:
    """Parse ``start[-end]=value`` items out of an exception list.

    Items are separated by single spaces and a value never contains one (see
    :func:`_safe_text`). The first ``=`` splits the range from the value, so a value that
    contains ``=`` survives; the range is bounds-checked against ``n`` before it is used.
    """
    out: list[tuple[int, int, str]] = []
    for item in rest.split(" "):
        if not item:
            continue
        span, sep, val = item.partition("=")
        if not sep:
            raise ValueError(f"exception item {item!r} has no '='")
        lo_s, _, hi_s = span.partition("-")
        try:
            lo = int(lo_s)
            hi = int(hi_s) if hi_s else lo
        except ValueError as exc:
            raise ValueError(f"exception range {span!r} is not a row range") from exc
        if lo < 1 or lo > hi:
            raise ValueError(f"exception range {span!r} is not a valid range")
        if n is not None and hi > n:
            raise ValueError(f"exception range {span!r} is out of bounds for {n} rows")
        out.append((lo, hi, val))
    return out


def _canonical(token: str, typ: str) -> Any:
    """Parse a rendered cell and require it to re-render identically.

    The integrity check on every declared literal: a payload carrying a value its own
    declared column type cannot reproduce was not produced by this codec, so it is rejected
    instead of decoded into something surprising.
    """
    value = _parse_cell(token, typ)
    if _render(value, typ) != token:
        raise ValueError(f"cell {token!r} is not canonical for column type {typ!r}")
    return value


def _canonical_members(tokens: list[str], typ: str) -> list[Any]:
    out = []
    for t in tokens:
        if t in out:
            raise ValueError(f"duplicate literal {t!r} in a declaration")
        out.append(_canonical(t, typ))
    return out


def _row_index(text: str, n: int) -> int:
    try:
        idx = int(text)
    except ValueError as exc:
        raise ValueError(f"row index {text!r} is not an integer") from exc
    if idx < 1:
        raise ValueError(f"row index {idx} is not positive")
    if n is not None and idx > n:
        raise ValueError(f"row index {idx} out of range for {n} rows")
    return idx


def _decode_rows(
    lines: list[str], mark: str, limits: Limits
) -> tuple[int | None, dict[str, str], list[str]]:
    if not lines:
        raise ValueError("empty payload")
    n, types, cols = parse_header(lines[0], mark)
    if n is not None:
        limits.check_rows(n)
    return n, types, cols


def _finish(
    rows: list[dict[str, Any]], cols: list[str], n: int | None, seen: set[int]
) -> list[dict[str, Any]]:
    # The header no longer declares a row count; the row bodies are the count, so the limit
    # is applied to what was actually decoded.
    if n is None:
        n = max(seen, default=0)
        if sorted(seen) != list(range(1, n + 1)):
            raise ValueError("row indices are not contiguous")
    if len(seen) != n:
        raise ValueError(f"expected {n} rows, found {len(seen)}")
    out = []
    for r in rows:
        missing = [c for c in cols if c not in r]
        if missing:
            raise ValueError(f"row is missing column {missing[0]!r}")
        out.append({c: r[c] for c in cols})
    return out


class _Candidate(_Typed):
    """Shared validation, cost plumbing and greedy strategy search.

    The search is coordinate descent, one column at a time: with the other columns fixed,
    each column tries every strategy it supports and keeps the cheapest rendering of the
    *whole* payload. Ties keep the earlier strategy in the documented order and the cost
    function is deterministic, so the same table always encodes to the same payload.
    """

    fidelity = Fidelity.LOSSLESS
    mark = ""
    limits: Limits = Limits()

    def __init__(self, counter: Any = None, limits: Limits | None = None) -> None:
        self.counter = counter
        self.limits = limits or Limits()

    def _cost(self, payload: str) -> int:
        if self.counter is None:
            return len(payload)
        return self.counter.count(payload)

    def _prepared(self, doc: Any) -> dict[str, Any]:
        """Validate the table against ``Limits`` and pre-render every cell once."""
        rows = self._check_table(doc)
        types = self._types(rows)
        cols = list(rows[0])
        encoded = {c: [_render(r[c], types[c]) for r in rows] for c in cols}
        return {"rows": rows, "types": types, "cols": cols, "encoded": encoded}

    def _search(
        self,
        ctx: dict[str, Any],
        options: dict[str, list[str]],
        render: Any,
        ok: Callable[[dict[str, str]], bool] = lambda _: True,
        max_rounds: int = 8,
    ) -> tuple[str, dict[str, str]]:
        cols: list[str] = ctx["cols"]
        assign = {c: EXPLICIT for c in cols}
        if not ok(assign):  # pragma: no cover - a codec whose only start is unusable
            raise ValueError("no usable strategy assignment for this table")
        best = render(assign)
        best_cost = self._cost(best)
        for _ in range(max_rounds):
            improved = False
            for c in cols:
                for opt in options[c]:
                    if opt == assign[c]:
                        continue
                    trial = dict(assign)
                    trial[c] = opt
                    if not ok(trial):
                        continue
                    payload = render(trial)
                    cost = self._cost(payload)
                    if cost < best_cost:
                        best, best_cost, assign, improved = payload, cost, trial, True
            if not improved:
                break
        self.limits.check_payload(best)
        return best, assign


# --------------------------------------------------------------------------- 1. GroupedDefaults
class GroupedDefaults(_Candidate):
    """Defaults with a *set* of literals, plus per-row exceptions.

    Three strategies per column, priced against each other:

    ``explicit``
        the column appears in every row (typed CSV behaviour).
    ``set``
        ``DEFAULT2 col=a|b|c`` declares the column's closed literal set, most common member
        first. The column stays **in** every row and each cell is a short code (``#``,
        ``#1``, ...), so an exception sits inside its own row. This is the answer to a column
        with one dominant value *and* a common secondary value: OFFU V2 pays one exception
        item per run, and when the two values interleave there is no run to compress.
    ``default``
        ``DEFAULT col=v`` plus ``X col: 3-5=v`` exceptions -- the OFFU V2 primitive. It wins
        when the exceptions are clustered, because a whole run costs one item.

    A column with more than ``max_set_members`` distinct values has no ``set`` option.
    """

    name = "grouped_defaults"
    mark = "@e42gd v=1 "
    max_set_members = MAX_SET_MEMBERS

    def encode(self, doc: Any) -> EncodeResult:
        ctx = self._prepared(doc)
        cols: list[str] = ctx["cols"]
        encoded: dict[str, list[str]] = ctx["encoded"]
        members: dict[str, list[str]] = {}
        for c in cols:
            uniq = _distinct(encoded[c])
            if len(uniq) <= self.max_set_members:
                counts = Counter(encoded[c])
                members[c] = sorted(uniq, key=lambda m: (-counts[m], encoded[c].index(m)))
        codes = {c: {m: CODE_ALPHABET[i] for i, m in enumerate(members[c])} for c in members}
        options = {c: [EXPLICIT] + ([SET] if c in members else []) + [DEFAULT] for c in cols}
        payload, assign = self._search(
            ctx,
            options,
            lambda a: self._render(ctx, a, members, codes),
            ok=lambda a: any(v != DEFAULT for v in a.values()),
        )
        return EncodeResult(
            payload=payload,
            meta={
                "strategies": {c: assign[c] for c in cols},
                "n_rows": len(ctx["rows"]),
                "set_members": {c: len(members[c]) for c in members},
            },
        )

    def _render(
        self,
        ctx: dict[str, Any],
        assign: dict[str, str],
        members: dict[str, list[str]],
        codes: dict[str, dict[str, str]],
    ) -> str:
        types, cols, encoded = ctx["types"], ctx["cols"], ctx["encoded"]
        declared = [c for c in cols if assign[c] != EXPLICIT]
        in_rows = [c for c in cols if assign[c] != DEFAULT]
        lines = [render_header(self.mark, ctx["rows"], types)]
        indexed = False
        if declared:
            lines.append("cols " + DELIM.join(_token(c) for c in in_rows))
        for c in cols:
            if assign[c] == SET:
                # Members are rendered cells already: escape() has run once, in _render, and
                # escaping again would put a second layer in front of the decoder.
                lines.append("DEFAULT2 " + _token(c) + "=" + DELIM.join(members[c]))
        for c in cols:
            if assign[c] == DEFAULT:
                base = _modal(encoded[c])
                lines.append("DEFAULT " + _token(c) + "=" + _safe_text(base))
                spans = _runs(encoded[c], base)
                if spans:
                    lines.append("X " + _token(c) + ": " + " ".join(spans))
                    indexed = True
        lines.append(_rows_marker(indexed))
        for i in range(len(ctx["rows"])):
            cells = [
                codes[c][encoded[c][i]] if assign[c] == SET else encoded[c][i] for c in in_rows
            ]
            lines.append(_row_line(i + 1, cells, indexed))
        return NL.join(lines)

    def decode(self, payload: str) -> list[dict[str, Any]]:
        self.limits.check_payload(payload)
        lines = payload.split(NL)
        # The header declares no row count; the body does. Collect rows first.
        n, types, cols = _decode_rows(lines, self.mark, self.limits)
        in_rows = list(cols)
        sets: dict[str, list[Any]] = {}
        codes: dict[str, dict[str, str]] = {}
        defaults: dict[str, Any] = {}
        body: list[tuple[int, list[str]]] = []
        overrides: list[tuple[str, int, int, Any]] = []
        seen: set[int] = set()
        ordered_next = 1
        indexed = True
        for line in lines[1:]:
            if line == "ROWS indexed":
                indexed = True
            elif line == "ROWS ordered":
                indexed = False
            elif line.startswith("cols "):
                in_rows = [_untoken(t) for t in line[5:].split(DELIM)]
                if len(set(in_rows)) != len(in_rows):
                    raise ValueError("'cols' repeats a column")
                if not set(in_rows) <= set(cols):
                    raise ValueError("'cols' names a column absent from the header")
            elif line.startswith("DEFAULT2 "):
                name, _, rest = line[9:].partition("=")
                c = _untoken(name)
                if c not in cols:
                    raise ValueError(f"DEFAULT2 names unknown column {c!r}")
                if c in sets or c in defaults:
                    raise ValueError(f"duplicate declaration for {c!r}")
                tokens = _split_cells(rest)
                if not tokens:
                    raise ValueError(f"DEFAULT2 for {c!r} declares an empty literal set")
                if len(tokens) > self.max_set_members:
                    raise ValueError(f"literal set for {c!r} exceeds {self.max_set_members}")
                sets[c] = _canonical_members(tokens, types[c])
                codes[c] = {CODE_ALPHABET[i]: _render(v, types[c]) for i, v in enumerate(sets[c])}
            elif line.startswith("DEFAULT "):
                name, _, rest = line[8:].partition("=")
                c = _untoken(name)
                if c not in cols:
                    raise ValueError(f"DEFAULT names unknown column {c!r}")
                if c in defaults or c in sets:
                    raise ValueError(f"duplicate declaration for {c!r}")
                defaults[c] = _declared(rest, types[c])
            elif line.startswith("X "):
                name, _, rest = line[2:].partition(": ")
                c = _untoken(name)
                if c not in defaults:
                    raise ValueError(f"exception for non-defaulted column {c!r}")
                for lo, hi, val in _parse_spans(rest, None):
                    overrides.append((c, lo, hi, _declared(val, types[c])))
            else:
                idx, cells = _split_row(line, None, indexed)
                if indexed:
                    if idx in seen:
                        raise ValueError(f"duplicate row {idx}")
                    seen.add(idx)
                else:
                    if len(body) >= self.limits.max_rows:
                        raise ValueError("more row lines than the limit")
                    idx = ordered_next
                    ordered_next += 1
                    seen.add(idx)
                body.append((idx, cells))
        n = max(seen, default=0)
        self.limits.check_rows(n)
        if len(seen) != n:
            raise ValueError(f"row indices are not contiguous (found {len(seen)} of {n})")
        rows: list[dict[str, Any]] = [{} for _ in range(n)]
        for c, lo, hi, value in overrides:
            if hi > n:
                raise ValueError(f"exception range {lo}-{hi} is out of bounds for {n} rows")
            for idx in range(lo, hi + 1):
                rows.setdefault(idx, {})[c] = value
        for idx, cells in body:
            if len(cells) != len(in_rows):
                raise ValueError(f"row {idx} has {len(cells)} cells for {len(in_rows)} columns")
            for c, cell in zip(in_rows, cells, strict=True):
                if c in codes:
                    if cell not in codes[c]:
                        raise ValueError(f"row {idx}: {cell!r} is not a code of column {c!r}")
                    rows[idx - 1][c] = _canonical(codes[c][cell], types[c])
                else:
                    rows[idx - 1][c] = _parse_cell(cell, types[c])
        for c, value in defaults.items():
            if c is None:  # a key-wide default applies to every column not otherwise set
                for r in rows:
                    for col in cols:
                        r.setdefault(col, value)
            else:
                for r in rows:
                    r.setdefault(c, value)
        return _finish(rows, cols, n, seen)


def _split_row(body: str, n: int | None, indexed: bool = True) -> tuple[int, list[str]]:
    """Split one ``R`` line into its row index and its quoted cells.

    With ``indexed=False`` the rows carry no index: they appear in order and the decoder
    numbers them. The ``ROWS`` declaration line says which of the two a payload uses, so the
    two forms are never ambiguous.
    """
    if not indexed:
        cells = _split_cells(body) if body else []
        return -1, cells
    if DELIM in body:
        idx_s, _, cells_s = body.partition(DELIM)
        return _row_index(idx_s, n), _split_cells(cells_s)
    return _row_index(body, n), []


def _row_line(i: int, cells: list[str], indexed: bool) -> str:
    """One row line.

    Rows carry no marker word: the payload's declarations are recognised by their prefixes
    and a row that would look like one is quoted instead (:func:`_protect`). A row that
    nothing points at also carries no index -- it simply follows the previous row, which is
    what a plain typed-CSV row does. The index is paid for exactly when an exception names a
    row, and then it is the row's first field.
    """
    body = (
        f"{i}|" + DELIM.join(cells)
        if indexed and cells
        else (str(i) if indexed else DELIM.join(cells))
    )
    if not body:
        raise ValueError("a row must carry at least one column")
    if _MARKER.match(body):
        return _protect(i, cells, indexed)
    return body


def _protect(i: int, cells: list[str], indexed: bool) -> str:
    """Quote the first cell of a row that would otherwise read as a declaration.

    The cell is already escaped for the delimiter; quoting it again escapes that layer, and
    the decoder's ``_parse_cell`` removes exactly one layer, so the value survives.
    """
    head = f"{i}|" if indexed else ""
    quoted = '"' + cells[0].replace("\\", "\\\\").replace('"', '\\"') + '"'
    body = head + DELIM.join([quoted, *cells[1:]])
    if _MARKER.match(body):  # absurd but must be impossible
        raise RuntimeError("could not disambiguate a row from a declaration line")
    return body


def _rows_marker(indexed: bool) -> str:
    return "ROWS indexed" if indexed else "ROWS ordered"


def _take_rows(line: str, n: int | None, seen: set[int], indexed: bool) -> tuple[int, list[str]]:
    """Consume one row line, numbering it from 1 when the payload carries no index."""
    idx, cells = _split_row(line, n, indexed)
    if indexed:
        if idx in seen:
            raise ValueError(f"duplicate row {idx}")
        seen.add(idx)
        return idx, cells
    idx = len(seen) + 1
    seen.add(idx)
    return idx, cells


# --------------------------------------------------------------------------- 2. GroupDefaults
class GroupDefaults(_Candidate):
    """Defaults conditioned on a *key group*: one default per group of rows.

    ``GROUP region`` names the key columns; ``GDEF <key>: col=value`` states the default for
    the rows sharing that key; ``GX <key>: col: 2=value`` overrides rows *within* one group,
    counted from the first row of that group. Every other row keeps its own line, so an
    exception never leaves the row block it belongs to.

    The key may be several columns; the group key is then the tuple, compared cell by cell,
    so ``("north", "free")`` and ``("north", "pro")`` are different groups.

    Without an explicit ``keys`` the codec picks the single column that minimises the number
    of within-group exceptions, breaking ties by fewer groups and then by column order, so
    the choice is deterministic.
    """

    name = "group_defaults"
    mark = "@e42gk v=1 "
    max_group_columns = MAX_GROUP_COLUMNS

    def __init__(
        self, counter: Any = None, limits: Limits | None = None, keys: list[str] | None = None
    ) -> None:
        super().__init__(counter=counter, limits=limits)
        if keys is not None and not keys:
            raise ValueError("keys must be a non-empty list of column names, or None")
        self.keys = list(keys) if keys else None

    def encode(self, doc: Any) -> EncodeResult:
        ctx = self._prepared(doc)
        cols: list[str] = ctx["cols"]
        encoded: dict[str, list[str]] = ctx["encoded"]
        keys = self._choose_keys(ctx)
        # Without a key there is nothing to condition on, so the codec emits the plain
        # row-aligned layout instead of inventing a group that covers the whole table.
        options = {c: [EXPLICIT] + ([GROUP] if keys and c not in keys else []) for c in cols}
        groups = _group_indices(encoded, ctx["rows"], keys)
        payload, assign = self._search(ctx, options, lambda a: self._render(ctx, a, keys, groups))
        return EncodeResult(
            payload=payload,
            meta={
                "strategies": {c: assign[c] for c in cols},
                "keys": keys,
                "n_rows": len(ctx["rows"]),
                "n_groups": len(groups),
                "grouped": [c for c in cols if assign[c] == GROUP],
            },
        )

    def _choose_keys(self, ctx: dict[str, Any]) -> list[str]:
        """The key columns, or ``[]`` when this table has no key to group on.

        An explicit key set is a demand: an unknown column, a repeated column, a key wider
        than ``max_group_columns`` or one that would cover every column is refused rather
        than narrowed. The automatic choice picks the single column that leaves the fewest
        within-group exceptions, breaking ties by fewer groups and then by column order, and
        returns ``[]`` when every column is unique per row -- a table with no repeated value
        has nothing for a group default to say.
        """
        cols: list[str] = ctx["cols"]
        encoded: dict[str, list[str]] = ctx["encoded"]
        if self.keys is not None:
            unknown = [k for k in self.keys if k not in cols]
            if unknown:
                raise ValueError(f"key columns are not table columns: {unknown}")
            if len(set(self.keys)) != len(self.keys):
                raise ValueError(f"key columns repeat: {self.keys}")
            if len(self.keys) >= len(cols):
                raise ValueError(
                    "a key cannot cover every column: nothing would be left to default"
                )
            if len(self.keys) > self.max_group_columns:
                raise ValueError(f"a key may cover at most {self.max_group_columns} columns")
            return list(self.keys)
        best: tuple[int, int, int] | None = None
        best_key: list[str] = []
        for k in cols:
            if len(set(encoded[k])) == len(encoded[k]):
                continue  # a unique key groups nothing
            groups = _group_indices(encoded, ctx["rows"], [k])
            exceptions = sum(
                len(idxs) - Counter(encoded[k][i] for i in idxs).most_common(1)[0][1]
                for idxs in groups.values()
            )
            rank = (exceptions, len(groups), cols.index(k))
            if best is None or rank < best:
                best, best_key = rank, [k]
        return best_key

    def _render(
        self,
        ctx: dict[str, Any],
        assign: dict[str, str],
        keys: list[str],
        groups: dict[tuple[str, ...], list[int]],
    ) -> str:
        cols, encoded = ctx["cols"], ctx["encoded"]
        grouped = [c for c in cols if assign[c] == GROUP]
        in_rows = [c for c in cols if assign[c] != GROUP]
        indexed = False
        lines = [render_header(self.mark, ctx["rows"], ctx["types"])]
        if grouped:
            lines.append("cols " + DELIM.join(_token(c) for c in in_rows))
            lines.append("GROUP " + DELIM.join(_token(k) for k in keys))
        defaults = {
            key: {c: _modal([encoded[c][i] for i in idxs]) for c in grouped}
            for key, idxs in groups.items()
        }
        if grouped:
            for key, idxs in groups.items():
                cells = DELIM.join(_safe_text(encoded[k][idxs[0]]) for k in keys)
                body = " ".join(f"{_token(c)}={_safe_text(defaults[key][c])}" for c in grouped)
                lines.append("GDEF " + cells + ": " + body)
            for key, idxs in groups.items():
                cells = DELIM.join(_safe_text(encoded[k][idxs[0]]) for k in keys)
                for c in grouped:
                    spans = _group_runs(encoded[c], idxs, defaults[key][c])
                    if spans:
                        lines.append(f"GX {cells}: {_token(c)}: " + " ".join(spans))
                        indexed = True
        lines.append(_rows_marker(indexed))
        for i in range(len(ctx["rows"])):
            rendered = [encoded[c][i] for c in in_rows]
            lines.append(_row_line(i + 1, rendered, indexed))
        return NL.join(lines)

    def decode(self, payload: str) -> list[dict[str, Any]]:
        self.limits.check_payload(payload)
        lines = payload.split(NL)
        # The header declares no row count; the body does. Collect rows first.
        n, types, cols = _decode_rows(lines, self.mark, self.limits)
        in_rows = list(cols)
        keys: list[str] = []
        gdefs: dict[tuple[Any, ...], dict[str, Any]] = {}
        gexc: list[tuple[tuple[Any, ...], str, str]] = []
        grouped: set[str] | None = None
        body: list[tuple[int, list[str]]] = []
        seen: set[int] = set()
        indexed = True
        for line in lines[1:]:
            if line == "ROWS indexed":
                indexed = True
            elif line == "ROWS ordered":
                indexed = False
            elif line.startswith("cols "):
                in_rows = [_untoken(t) for t in line[5:].split(DELIM)]
                if len(set(in_rows)) != len(in_rows):
                    raise ValueError("'cols' repeats a column")
                if not set(in_rows) <= set(cols):
                    raise ValueError("'cols' names a column absent from the header")
            elif line.startswith("GROUP "):
                keys = [_untoken(t) for t in line[6:].split(DELIM)]
                if not keys or len(set(keys)) != len(keys):
                    raise ValueError("GROUP must name distinct columns")
                if any(k not in cols for k in keys):
                    raise ValueError("GROUP names a column absent from the header")
            elif line.startswith("GDEF "):
                if not keys:
                    raise ValueError("GDEF before GROUP")
                keypart, sep, rest = line[5:].partition(": ")
                if not sep:
                    raise ValueError(f"malformed GDEF line {line[:40]!r}")
                key = _decode_key(keypart, keys, types)
                if key in gdefs:
                    raise ValueError(f"duplicate default for group {key!r}")
                declared: dict[str, Any] = {}
                for item in rest.split(" "):
                    if not item:
                        continue
                    c, eq, val = item.partition("=")
                    if not eq:
                        raise ValueError(f"GDEF item {item!r} is malformed")
                    if c not in cols:
                        raise ValueError(f"GDEF names unknown column {c!r}")
                    if c in keys:
                        raise ValueError(f"GDEF defaults a key column {c!r}")
                    if c in declared:
                        raise ValueError(f"duplicate default for {c!r} in group {key!r}")
                    declared[c] = _declared(val, types[c])
                if not declared:
                    raise ValueError(f"GDEF for group {key!r} declares no column")
                if grouped is None:
                    grouped = set(declared)
                elif set(declared) != grouped:
                    raise ValueError("every group must default the same columns")
                gdefs[key] = declared
            elif line.startswith("GX "):
                if not keys:
                    raise ValueError("GX before GROUP")
                keypart, sep, rest = line[3:].partition(": ")
                if not sep:
                    raise ValueError(f"malformed GX line {line[:40]!r}")
                c, colon, items = rest.partition(": ")
                if not colon:
                    raise ValueError(f"GX line {line[:40]!r} does not name a column")
                if c not in (grouped or ()):
                    raise ValueError(f"GX for non-defaulted column {c!r}")
                gexc.append((_decode_key(keypart, keys, types), c, items))
            else:
                idx, cells = _take_rows(line, n, seen, indexed)
                body.append((idx, cells))
        n = max(seen, default=0)
        self.limits.check_rows(n)
        if sorted(seen) != list(range(1, n + 1)):
            raise ValueError("row indices are not contiguous")
        rows: list[dict[str, Any]] = [{} for _ in range(n)]
        for idx, cells in body:
            if len(cells) != len(in_rows):
                raise ValueError(f"row {idx} has {len(cells)} cells for {len(in_rows)} columns")
            for c, cell in zip(in_rows, cells, strict=True):
                rows[idx - 1][c] = _parse_cell(cell, types[c])
        if gdefs and not keys:
            raise ValueError("payload declares group defaults but no GROUP")
        members = _group_indices_decoded(rows, keys)
        for key, declared in gdefs.items():
            idxs = members.get(key)
            if idxs is None:
                raise ValueError(f"default for a group no row belongs to: {key!r}")
            for c, value in declared.items():
                for i in idxs:
                    rows[i][c] = value
        for key, c, items in gexc:
            idxs = members.get(key)
            if idxs is None:
                raise ValueError(f"exception for a group no row belongs to: {key!r}")
            for lo, hi, val in _parse_spans(items, len(idxs)):
                value = _declared(val, types[c])
                for local in range(lo, hi + 1):
                    rows[idxs[local - 1]][c] = value
        return _finish(rows, cols, n, seen)


def _decode_key(keypart: str, keys: list[str], types: dict[str, str]) -> tuple[Any, ...]:
    cells = keypart.split(DELIM)
    if len(cells) != len(keys):
        raise ValueError(f"group key {keypart!r} does not match {len(keys)} key columns")
    return tuple(_canonical(unquote(c), types[k]) for c, k in zip(cells, keys, strict=True))


def _group_indices(
    encoded: dict[str, list[str]], rows: list[dict[str, Any]], keys: list[str]
) -> dict[tuple[str, ...], list[int]]:
    """Row indices per key tuple, in first-appearance order (keyed by rendered cells)."""
    out: dict[tuple[str, ...], list[int]] = {}
    for i in range(len(rows)):
        out.setdefault(tuple(encoded[k][i] for k in keys), []).append(i)
    return out


def _group_indices_decoded(
    rows: list[dict[str, Any]], keys: list[str]
) -> dict[tuple[Any, ...], list[int]]:
    out: dict[tuple[Any, ...], list[int]] = {}
    for i, r in enumerate(rows):
        out.setdefault(tuple(r[k] for k in keys), []).append(i)
    return out


# --------------------------------------------------------------------------- 3. RowTemplate
class RowTemplate(_Candidate):
    """Joint row templates for correlated columns.

    Columns that co-vary are declared once as templates: ``TPLKEYS`` names them, each
    distinct tuple they take together becomes one ``TPL <code>=...`` line, and every row
    keeps its own line carrying a template code plus its remaining columns. A row is never
    encoded by position alone -- the code sits in the row, beside the values that are not
    templated, so the reader reads a row instead of reconstructing one.

    Templates are used only for at most ``max_template_width`` columns and at most
    ``max_template_rows`` distinct tuples, and only when they are cheaper than the plain
    row-aligned layout; otherwise this codec emits the plain layout.
    """

    name = "row_template"
    mark = "@e42rt v=1 "
    max_width = MAX_TEMPLATE_WIDTH

    def __init__(
        self, counter: Any = None, limits: Limits | None = None, keys: list[str] | None = None
    ) -> None:
        super().__init__(counter=counter, limits=limits)
        if keys is not None and (not keys or len(keys) > self.max_width):
            raise ValueError(f"keys must be 1..{self.max_width} column names, or None")
        self.keys = list(keys) if keys else None

    def encode(self, doc: Any) -> EncodeResult:
        ctx = self._prepared(doc)
        cols: list[str] = ctx["cols"]
        encoded: dict[str, list[str]] = ctx["encoded"]
        plain = self._render_plain(ctx)
        best, best_cost, tpl_keys = plain, self._cost(plain), []
        best_tuples: list[tuple[str, ...]] = []
        for keys in self._template_candidates(ctx):
            tuples = self._tuples(ctx, keys)
            if len(tuples) > len(CODE_ALPHABET):
                # One code per template, one character each: a wider vocabulary than the code
                # alphabet cannot be written. An explicit key set is a demand, so it is refused
                # rather than quietly dropped.
                if self.keys is not None:
                    raise ValueError(
                        f"{len(tuples)} distinct row templates need more codes than the "
                        f"{len(CODE_ALPHABET)}-character alphabet holds"
                    )
                continue
            codes = {t: CODE_ALPHABET[i] for i, t in enumerate(tuples)}
            candidate = self._render(ctx, keys, tuples, codes)
            cost = self._cost(candidate)
            if cost < best_cost:
                best, best_cost, tpl_keys, best_tuples = candidate, cost, keys, tuples
        self.limits.check_payload(best)
        used = bool(tpl_keys) and best_cost < self._cost(plain)
        return EncodeResult(
            payload=best,
            meta={
                "template_keys": tpl_keys if used else [],
                # The templates actually written into the winning payload, never the count
                # from whichever candidate happened to be evaluated last.
                "n_templates": len(best_tuples) if used else 0,
                "strategies": {c: (TEMPLATE if used and c in tpl_keys else EXPLICIT) for c in cols},
                "n_rows": len(ctx["rows"]),
            },
        )

    def _template_candidates(self, ctx: dict[str, Any]) -> list[list[str]]:
        """Contiguous column windows worth templating, cheapest-looking first.

        A column that is unique per row can never be part of a template that compresses, so
        it is dropped before windowing; the window itself stays contiguous because a template
        is read as one field of the row and a scattered set of columns is not.
        """
        cols: list[str] = ctx["cols"]
        encoded: dict[str, list[str]] = ctx["encoded"]
        n = len(ctx["rows"])
        if self.keys is not None:
            unknown = [k for k in self.keys if k not in cols]
            if unknown:
                raise ValueError(f"template columns are not table columns: {unknown}")
            return [list(self.keys)]
        usable = [c for c in cols if len(set(encoded[c])) < n]
        out: list[list[str]] = []
        for width in range(1, min(len(usable), self.max_width) + 1):
            for start in range(len(usable) - width + 1):
                out.append(usable[start : start + width])
        return out

    def _tuples(self, ctx: dict[str, Any], keys: list[str]) -> list[tuple[str, ...]]:
        encoded: dict[str, list[str]] = ctx["encoded"]
        return _distinct_tuples(
            [tuple(encoded[c][i] for c in keys) for i in range(len(ctx["rows"]))]
        )

    def _render_plain(self, ctx: dict[str, Any]) -> str:
        cols, encoded = ctx["cols"], ctx["encoded"]
        lines = [render_header(self.mark, ctx["rows"], ctx["types"])]
        # Plain form: every column in every row, so the header's column list is enough.
        lines.append(_rows_marker(False))
        for i in range(len(ctx["rows"])):
            lines.append(_row_line(i + 1, [encoded[c][i] for c in cols], False))
        return NL.join(lines)

    def _render(
        self,
        ctx: dict[str, Any],
        tpl_keys: list[str],
        tuples: list[tuple[str, ...]],
        codes: dict[tuple[str, ...], str],
    ) -> str:
        cols, encoded = ctx["cols"], ctx["encoded"]
        rest = [c for c in cols if c not in tpl_keys]
        lines = [render_header(self.mark, ctx["rows"], ctx["types"])]
        lines.append("TPLKEYS " + DELIM.join(_token(c) for c in tpl_keys))
        if rest:
            lines.append("cols " + DELIM.join(_token(c) for c in rest))
        for i, t in enumerate(tuples):
            lines.append(f"TPL {codes[t]}=" + DELIM.join(t))
        # Nothing points at a row here: a template code sits inside the row, so the row is
        # read, not reconstructed. The index would be pure overhead.
        lines.append(_rows_marker(False))
        for i in range(len(ctx["rows"])):
            head = tuple(encoded[c][i] for c in tpl_keys)
            tail = [encoded[c][i] for c in rest]
            lines.append(_row_line(i + 1, [codes[head], *tail], False))
        return NL.join(lines)

    def decode(self, payload: str) -> list[dict[str, Any]]:
        self.limits.check_payload(payload)
        lines = payload.split(NL)
        n, types, cols = _decode_rows(lines, self.mark, self.limits)
        tpl_keys: list[str] = []
        rest: list[str] | None = None
        code_of: dict[str, list[Any]] = {}
        body: list[tuple[int, list[str]]] = []
        overrides: list[tuple[str, int, int, Any]] = []
        seen: set[int] = set()
        ordered_next = 1
        indexed = True
        body_rows: list[tuple[int, list[str]]] = []
        for line in lines[1:]:
            if line == "ROWS indexed":
                indexed = True
            elif line == "ROWS ordered":
                indexed = False
            elif line.startswith("TPLKEYS "):
                tpl_keys = [_untoken(t) for t in line[8:].split(DELIM)]
                if not tpl_keys or len(set(tpl_keys)) != len(tpl_keys):
                    raise ValueError("TPLKEYS must name distinct columns")
                if any(k not in cols for k in tpl_keys):
                    raise ValueError("TPLKEYS names a column absent from the header")
                if len(tpl_keys) > self.max_width:
                    raise ValueError(f"more than {self.max_width} template columns")
            elif line.startswith("cols "):
                rest = [_untoken(t) for t in line[5:].split(DELIM)]
                if len(set(rest)) != len(rest):
                    raise ValueError("'cols' repeats a column")
                if not set(rest) <= set(cols):
                    raise ValueError("'cols' names a column absent from the header")
                if set(rest) & set(tpl_keys):
                    raise ValueError("'cols' overlaps the template columns")
            elif line.startswith("TPL "):
                code_s, _, body = line[4:].partition("=")
                if not code_s:
                    raise ValueError("a template line declares no code")
                if code_s in code_of:
                    raise ValueError(f"duplicate template code {code_s!r}")
                cells = _split_cells(body)
                if len(cells) != len(tpl_keys):
                    raise ValueError(f"template has {len(cells)} cells for {len(tpl_keys)} columns")
                code_of[code_s] = [
                    _canonical(t, types[k]) for t, k in zip(cells, tpl_keys, strict=True)
                ]
            else:
                idx, cells = _take_rows(line, n, seen, indexed)
                body_rows.append((idx, cells))
        n = max(seen, default=0)
        self.limits.check_rows(n)
        if sorted(seen) != list(range(1, n + 1)):
            raise ValueError("row indices are not contiguous")
        rows: list[dict[str, Any]] = [{} for _ in range(n)]
        row_cols = rest if rest is not None else cols
        for idx, cells in body_rows:
            if not tpl_keys:
                if len(cells) != len(row_cols):
                    raise ValueError(f"row {idx} has {len(cells)} cells, expected {len(row_cols)}")
                for c, cell in zip(row_cols, cells, strict=True):
                    rows[idx - 1][c] = _parse_cell(cell, types[c])
                continue
            if len(row_cols) == len(cols):
                row_cols = [c for c in cols if c not in tpl_keys]
            if len(cells) != 1 + len(row_cols):
                raise ValueError(f"row {idx} has {len(cells)} cells, expected {1 + len(row_cols)}")
            if cells[0] not in code_of:
                raise ValueError(f"row {idx}: {cells[0]!r} is not a declared template code")
            for c, cell in zip(row_cols, cells[1:], strict=True):
                rows[idx - 1][c] = _parse_cell(cell, types[c])
            for c, value in zip(tpl_keys, code_of[cells[0]], strict=True):
                rows[idx - 1][c] = value
        if tpl_keys and not code_of:
            raise ValueError("payload declares template columns but no template")
        if code_of and not tpl_keys:
            raise ValueError("payload declares templates but no TPLKEYS")
        return _finish(rows, cols, n, seen)


def _distinct_tuples(values: list[tuple[str, ...]]) -> list[tuple[str, ...]]:
    """Distinct tuples, in first-appearance order. Tuples, not joined strings: a cell may
    itself contain the delimiter, and two different tuples must not collide."""
    return list(dict.fromkeys(values))


# --------------------------------------------------------------------------- 4. SparseExceptions
class SparseExceptions(_Candidate):
    """Row-aligned sparse exceptions.

    Every row keeps its full, explicit line. A column may declare ``E col=value``, which
    makes that column's default known, and ``E col: 3=retry`` / ``E col: 3-5=retry``, which
    list the rows that deviate -- written **adjacent to the row block**, immediately above
    it, so the reader meets each override before the rows it applies to.

    This is the row-aligned alternative to E24-B's positional streams: the deviation is
    still an exception, but the row it describes is still on screen with its own index and
    its own remaining cells. Nothing is reconstructed from a position.
    """

    name = "sparse_exceptions"
    mark = "@e42se v=1 "

    def encode(self, doc: Any) -> EncodeResult:
        ctx = self._prepared(doc)
        cols: list[str] = ctx["cols"]
        payload, assign = self._search(
            ctx, {c: [EXPLICIT, DEFAULT] for c in cols}, lambda a: self._render(ctx, a)
        )
        return EncodeResult(
            payload=payload,
            meta={"strategies": {c: assign[c] for c in cols}, "n_rows": len(ctx["rows"])},
        )

    def _render(self, ctx: dict[str, Any], assign: dict[str, str]) -> str:
        cols, encoded = ctx["cols"], ctx["encoded"]
        lines = [render_header(self.mark, ctx["rows"], ctx["types"])]
        # No ``cols`` line: this codec keeps every column in every row, so the header's own
        # column list already says what a row holds and repeating it would be pure cost.
        # Declarations first, directly above the block they describe.
        indexed = False
        for c in cols:
            if assign[c] == DEFAULT:
                base = _modal(encoded[c])
                lines.append("E " + _token(c) + "=" + _safe_text(base))
                spans = _runs(encoded[c], base)
                if spans:
                    lines.append("E " + _token(c) + ": " + " ".join(spans))
                    indexed = True
        lines.append(_rows_marker(indexed))
        for i in range(len(ctx["rows"])):
            lines.append(_row_line(i + 1, [encoded[c][i] for c in cols], indexed))
        return NL.join(lines)

    def decode(self, payload: str) -> list[dict[str, Any]]:
        self.limits.check_payload(payload)
        lines = payload.split(NL)
        n, types, cols = _decode_rows(lines, self.mark, self.limits)
        defaults: dict[str, Any] = {}
        overrides: dict[str, dict[int, Any]] = {}
        body: list[tuple[int, list[str]]] = []
        seen: set[int] = set()
        indexed = True
        for line in lines[1:]:
            if line == "ROWS indexed":
                indexed = True
            elif line == "ROWS ordered":
                indexed = False
            elif line.startswith("cols "):
                in_rows = [_untoken(t) for t in line[5:].split(DELIM)]
                if len(set(in_rows)) != len(in_rows):
                    raise ValueError("'cols' repeats a column")
                if set(in_rows) != set(cols):
                    raise ValueError("sparse exceptions keep every column in its row")
            elif line.startswith("E "):
                body_text = line[2:]
                if ": " in body_text:
                    name, _, rest = body_text.partition(": ")
                    c = _untoken(name)
                    if c not in cols:
                        raise ValueError(f"E names unknown column {c!r}")
                    target = overrides.setdefault(c, {})
                    for lo, hi, val in _parse_spans(rest, None):
                        value = _declared(val, types[c])
                        for idx in range(lo, hi + 1):
                            if idx in target:
                                raise ValueError(f"duplicate exception for row {idx} in {c!r}")
                            target[idx] = value
                else:
                    name, eq, val = body_text.partition("=")
                    if not eq:
                        raise ValueError(f"malformed E line {line[:40]!r}")
                    c = _untoken(name)
                    if c not in cols:
                        raise ValueError(f"E names unknown column {c!r}")
                    if c in defaults:
                        raise ValueError(f"duplicate default for {c!r}")
                    defaults[c] = _declared(val, types[c])
            else:
                idx, cells = _take_rows(line, n, seen, indexed)
                body.append((idx, cells))
        n = max(seen, default=0)
        self.limits.check_rows(n)
        if sorted(seen) != list(range(1, n + 1)):
            raise ValueError("row indices are not contiguous")
        for c, target in overrides.items():
            for idx in target:
                if idx > n:
                    raise ValueError(f"exception row {idx} is out of bounds for {n} rows")
        rows: list[dict[str, Any]] = [dict(defaults) for _ in range(n)]
        for idx, cells in body:
            if len(cells) != len(cols):
                raise ValueError(f"row {idx} has {len(cells)} cells for {len(cols)} columns")
            for c, cell in zip(cols, cells, strict=True):
                rows[idx - 1][c] = _parse_cell(cell, types[c])
        for c, target in overrides.items():
            for idx, value in target.items():
                rows[idx - 1][c] = value
        return _finish(rows, cols, n, seen)


CANDIDATES: tuple[type[_Candidate], ...] = (
    GroupedDefaults,
    GroupDefaults,
    RowTemplate,
    SparseExceptions,
)
