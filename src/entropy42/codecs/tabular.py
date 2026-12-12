"""Tabular utilities shared by the tabular codecs.

A "flat table" is a non-empty list[dict] where
* every dict has the same keys (insertion order of the first dict defines columns),
* every value is a JSON scalar: str, int, float, bool, None.

Non-finite floats are rejected (NaN/Inf round-trip badly through text formats).
"""
from __future__ import annotations

import json
import math
import re
from typing import Any

Scalar = str | int | float | bool | None


def is_scalar(v: Any) -> bool:
    if v is None or isinstance(v, (str, bool, int)):
        return True
    if isinstance(v, float):
        return math.isfinite(v)
    return False


def is_flat_table(doc: Any) -> bool:
    if not isinstance(doc, list) or not doc:
        return False
    if not all(isinstance(r, dict) for r in doc):
        return False
    keys = list(doc[0].keys())
    if not all(list(r.keys()) == keys for r in doc):
        return False
    return all(is_scalar(v) for r in doc for v in r.values())


def type_tag(v: Scalar) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    return "str"


def column_type(values: list[Scalar]) -> str:
    """Single type tag for a column, 'mixed' if several, 'null' if all null."""
    tags = {type_tag(v) for v in values if v is not None}
    if not tags:
        return "null"
    if len(tags) == 1:
        return next(iter(tags))
    return "mixed"


def fmt_scalar(v: Scalar) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        # repr() round-trips exactly for finite floats
        return repr(v)
    if isinstance(v, int):
        return str(v)
    return v


def parse_scalar(s: str, tag: str) -> Scalar:
    """Strict parse; raises ValueError when the text is not of the declared type.

    ``null`` is valid for every non-str type (a column typed int may contain holes).
    """
    if tag != "str" and s == "null":
        return None
    if tag == "str":
        return s
    if tag == "null":
        if s != "null":
            raise ValueError(f"expected null, got {s!r}")
        return None
    if tag == "bool":
        if s == "true":
            return True
        if s == "false":
            return False
        raise ValueError(f"bad bool {s!r}")
    if tag == "int":
        return int(s)  # allows +-, rejects float text
    if tag == "float":
        f = float(s)
        if not math.isfinite(f):
            raise ValueError("non-finite float")
        return f
    raise ValueError(f"unknown type tag {tag!r}")


_ESCAPE = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def escape(s: str, delim: str = ",") -> str:
    """Minimal unambiguous escaping for a delimiter-separated cell.

    Values containing the delimiter, a double quote, a backslash, a control
    newline, or leading/trailing spaces are wrapped in double quotes and
    backslash-escaped. Everything else is emitted verbatim to keep tokens low.
    """
    if s == "":
        return '""'
    need = (
        delim in s
        or '"' in s
        or "\\" in s
        or "\n" in s
        or "\r" in s
        or "\t" in s
        or s != s.strip()
    )
    if not need:
        return s
    out = []
    for ch in s:
        out.append(_ESCAPE.get(ch, ch))
    return '"' + "".join(out) + '"'


_UNESCAPE = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", '"': '"'}


def split_row(line: str, delim: str = ",", expected: int | None = None) -> list[str]:
    """Inverse of escape(): parse a row of escaped cells."""
    out: list[str] = []
    i, n = 0, len(line)
    buf: list[str] = []
    quoted = False
    started_quoted = False
    while i < n:
        c = line[i]
        if quoted:
            if c == "\\" and i + 1 < n:
                nxt = line[i + 1]
                buf.append(_UNESCAPE.get(nxt, nxt))
                i += 2
                continue
            if c == '"':
                quoted = False
                i += 1
                continue
            buf.append(c)
            i += 1
            continue
        if c == '"' and not buf:
            quoted = True
            started_quoted = True
            i += 1
            continue
        if c == delim:
            out.append("".join(buf))
            buf = []
            started_quoted = False
            i += 1
            continue
        buf.append(c)
        i += 1
    if quoted:
        raise ValueError("unterminated quote")
    out.append("".join(buf))
    if started_quoted and out[-1] != "":
        # A quoted cell was correctly parsed; nothing more to do.
        pass
    if expected is not None and len(out) != expected:
        raise ValueError(f"expected {expected} cells, got {len(out)}: {line!r}")
    return out


def render_row(cells: list[str], delim: str = ",") -> str:
    return delim.join(escape(c, delim) for c in cells)


VALID_TYPES = frozenset({"str", "int", "float", "bool", "null", "mixed"})


def parse_typed_header_flags(line: str, delim: str = ",") -> tuple[list[str], list[str], list[bool]]:
    """Like parse_typed_header but also returns per-column flag bits (``int~``)."""
    if not line:
        raise ValueError("empty header")
    cols: list[str] = []
    types: list[str] = []
    flags: list[bool] = []
    for spec in split_row(line, delim):
        c, sep, t = spec.partition(":")
        flagged = t.endswith("~")
        if flagged:
            t = t[:-1]
        if not sep or not c or t not in VALID_TYPES:
            raise ValueError(f"bad header column specification {spec!r}")
        cols.append(c)
        types.append(t)
        flags.append(flagged)
    if len(set(cols)) != len(cols):
        raise ValueError("duplicate column names in header")
    return cols, types, flags


def parse_typed_header(line: str, delim: str = ",") -> tuple[list[str], list[str]]:
    """Parse ``col:type, col:type``; raise on anything malformed.

    Decoders must reject garbage rather than silently return an empty table, so
    this is strict: at least one column, no empty names, no unknown type tags,
    no duplicate names.
    """
    cols, types, _ = parse_typed_header_flags(line, delim)
    return cols, types


def force_quote(s: str) -> str:
    return '"' + "".join(_ESCAPE.get(ch, ch) for ch in s) + '"'


def render_row_protected(cells: list[str], delim: str, marker: "re.Pattern[str]") -> str:
    """Render a row; if it would collide with a structural marker, quote cell 0.

    Structural lines (run-length prefixes, exception lines) are recognised by the
    decoder via a regex that could in principle be produced by data. Forcing the
    first cell into quotes when that happens keeps the grammar unambiguous at the
    cost of quoting only the offending rows.
    """
    line = render_row(cells, delim)
    if marker.match(line):
        quoted = [force_quote(cells[0]), *[escape(c, delim) for c in cells[1:]]]
        line = delim.join(quoted)
        if marker.match(line):  # absurd but must be impossible
            raise RuntimeError("could not disambiguate row from marker line")
    return line


def json_scalar_text(v: Scalar) -> str:
    return json.dumps(v, ensure_ascii=False)
