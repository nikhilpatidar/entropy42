"""Semantic OFFU candidate: a readable, reversible rendering of a defaults-and-exceptions table.

Format (all lines are literal text; nothing is computed for the reader):

    Table: 1000 rows.
    columns: id, status, verified, plan
    id: numbered 1 to 1000
    status: "active" for every row, except {7: "suspended", 37: "suspended"}
    verified: true for every row, except {7: false}
    plan: "free" for every row, except {95: "premium"}

The parser is strict and round-trip verified. No statistical summaries are emitted: the
exception list is the information, not an answer.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from entropy42.codecs.tabular import fmt_scalar, parse_scalar


def _lit(v: Any) -> str:
    s = fmt_scalar(v)
    if isinstance(v, str):
        return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return s


def _unlit(s: str) -> str:
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1].replace('\\"', '"').replace('\\\\', '\\')
    return s


def render(doc: list[dict]) -> str:
    cols = list(doc[0].keys())
    n = len(doc)
    lines = [f"Table: {n} rows.", "columns: " + ", ".join(cols)]
    for c in cols:
        vals = [r[c] for r in doc]
        top, freq = Counter((type(v).__name__, v) for v in vals).most_common(1)[0]
        default = top[1]
        if freq / n >= 0.5:
            exc = [(i + 1, v) for i, v in enumerate(vals)
                   if (type(v).__name__, v) != (type(default).__name__, default)]
            body = ", ".join(f"{i}: {_lit(v)}" for i, v in exc)
            lines.append(f'{c}: {_lit(default)} for every row, except {{{body}}}' if exc
                         else f"{c}: {_lit(default)} for every row")
        elif all(isinstance(v, int) and not isinstance(v, bool) for v in vals) and (
                len(vals) == 1 or all(b - a == vals[1] - vals[0]
                                      for a, b in zip(vals, vals[1:]))):
            step = 0 if len(vals) == 1 else vals[1] - vals[0]
            lines.append(f"{c}: arithmetic sequence start={vals[0]}, step={step}")
        else:
            # no dominant default: list values in row order, explicitly labelled
            lines.append(f"{c}: row values in order: " + " | ".join(_lit(v) for v in vals))
    return "\n".join(lines)


NUM = re.compile(r"^(-?\d+(?:\.\d+)?)$")


def _parse_value(tok: str) -> Any:
    tok = tok.strip()
    raw = _unlit(tok)
    if tok.startswith('"'):
        return raw
    if raw in ("True", "true"):
        return True
    if raw in ("False", "false"):
        return False
    if NUM.match(raw):
        return float(raw) if "." in raw else int(raw)
    return raw


def parse(text: str) -> list[dict]:
    lines = [x for x in text.split("\n") if x.strip()]
    m = re.match(r"^Table: (\d+) rows\.$", lines[0]) if lines else None
    if not m:
        raise ValueError("bad semantic header")
    n = int(m.group(1))
    cols = [c.strip() for c in lines[1].split(":", 1)[1].split(",")]
    series: dict[str, list[Any]] = {}
    for line in lines[2:]:
        name, body = line.split(":", 1)
        name = name.strip()
        body = body.strip()
        if " for every row" in body:
            default_part, _, exc_part = body.partition(", except {")
            default = _parse_value(default_part.replace(" for every row", ""))
            vals = [default] * n
            if exc_part:
                if not exc_part.endswith("}"):
                    raise ValueError("bad exception block")
                entries = exc_part[:-1]
                # split on ", " only outside quotes
                parts, buf, q = [], "", False
                for ch in entries:
                    if ch == '"':
                        q = not q
                    if ch == "," and not q:
                        parts.append(buf)
                        buf = ""
                    else:
                        buf += ch
                if buf.strip():
                    parts.append(buf)
                for p in parts:
                    pos, _, val = p.strip().partition(":")
                    i = int(pos.strip())
                    if not 1 <= i <= n:
                        raise ValueError("exception out of range")
                    vals[i - 1] = _parse_value(val)
            series[name] = vals
        elif body.startswith("arithmetic sequence start="):
            m2 = re.match(r"arithmetic sequence start=(-?\d+), step=(-?\d+)$", body)
            if not m2:
                raise ValueError("bad sequence line")
            a, step = int(m2.group(1)), int(m2.group(2))
            series[name] = [a + i * step for i in range(n)]
        elif "row values in order:" in body:
            toks = body.split("row values in order:", 1)[1].split(" | ")
            vals = [_parse_value(t) for t in toks]
            if len(vals) != n:
                raise ValueError(f"{name}: expected {n} values, got {len(vals)}")
            series[name] = vals
        else:
            raise ValueError(f"unparsable column line: {line[:60]}")
    out = []
    for i in range(n):
        out.append({c: series[c][i] for c in cols})
    return out


def roundtrip(doc: list[dict]) -> bool:
    return parse(render(doc)) == doc
