"""Alternative reversible column encodings for E24 (semantic accessibility experiments).

Each renderer returns ONE line `col: body`; each parser returns the value list. All are exact.
Mechanisms:
  dict_abbrev    meaningful abbreviations + row indices
  inv_ranges     inverted dictionary: value -> row ranges
  seq_formula    explicit formula with row indexing
  seq_anchor8    absolute value every 8 rows, deltas in between
  delta_anchor8  same idea for arbitrary int columns (k=8)
  delta_for8     frame-of-reference: per block of 8, a base and 8 offsets
  delta_for16    frame-of-reference with blocks of 16
No arithmetic is performed for the reader beyond what the line states.
"""
from __future__ import annotations

import re
from collections import Counter, OrderedDict
from typing import Any

from entropy42.codecs.tabular import fmt_scalar, parse_scalar


def lit(v: Any) -> str:
    """Quote strings; leave numbers/bools bare so types round-trip."""
    if isinstance(v, str):
        return '"' + fmt_scalar(v).replace('\\', '\\\\').replace('"', '\\"') + '"'
    return fmt_scalar(v)


def unlit(s: str) -> str:
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1].replace('\\"', '"').replace('\\\\', '\\')
    return s


def _split_top(s: str, sep: str = ", ") -> list[str]:
    parts, buf, q = [], "", False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == '"':
            q = not q
        if not q and s.startswith(sep, i):
            parts.append(buf)
            buf = ""
            i += len(sep)
            continue
        buf += ch
        i += 1
    if buf:
        parts.append(buf)
    return parts


# ---------------------------------------------------------------- dictionary
def dict_abbrev(col: str, vals: list[Any]) -> str:
    uniq: OrderedDict[str, str] = OrderedDict()
    for t in [fmt_scalar(v) for v in vals]:
        if t not in uniq:
            uniq[t] = f"v{len(uniq) + 1}"
    code_of = {t: c for t, c in uniq.items()}
    header = ", ".join(f"{c}={t}" for t, c in uniq.items())
    body = " ".join(code_of[fmt_scalar(v)] for v in vals)
    return f"{col}: dictionary ({header}); rows: {body}"


DICT_RE = re.compile(r"^dictionary \((.*)\); rows: (.*)$", re.S)


def parse_dict_abbrev(body: str, typ: str) -> list[Any]:
    m = DICT_RE.match(body)
    if not m:
        raise ValueError("bad dictionary line")
    pairs = {}
    for item in _split_top(m.group(1)):
        code, _, word = item.partition("=")
        pairs[code.strip()] = word.strip()
    out = []
    for tok in m.group(2).split():
        if tok not in pairs:
            raise ValueError(f"unknown code {tok}")
        out.append(parse_scalar(unlit(pairs[tok]), typ))
    return out


# ---------------------------------------------------------------- inverted
def inv_ranges(col: str, vals: list[Any]) -> str:
    pos: dict[str, list[int]] = {}
    for i, v in enumerate(vals, 1):
        pos.setdefault(fmt_scalar(v), []).append(i)
    parts = []
    for value, idxs in sorted(pos.items(), key=lambda kv: kv[1][0]):
        runs = []
        start = prev = idxs[0]
        for x in idxs[1:]:
            if x == prev + 1:
                prev = x
                continue
            runs.append((start, prev))
            start = prev = x
        runs.append((start, prev))
        rng = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in runs)
        parts.append(f"{lit(parse_scalar(value, 'str'))}: rows {rng}")
    return f"{col}: inverted {{{'; '.join(parts)}}}"


INV_RE = re.compile(r"^inverted \{(.*)\}$", re.S)


def parse_inv_ranges(body: str, typ: str) -> list[Any]:
    m = INV_RE.match(body)
    if not m:
        raise ValueError("bad inverted line")
    spans = _split_top(m.group(1), "; ")
    entries = []
    for sp in spans:
        value, _, rows = sp.partition(": rows ")
        value = value.strip()
        for tok in rows.split(", "):
            a, _, b = tok.partition("-")
            lo = int(a)
            hi = int(b) if b else lo
            entries.extend((i, value) for i in range(lo, hi + 1))
    entries.sort()
    if [i for i, _ in entries] != list(range(1, len(entries) + 1)):
        raise ValueError("inverted index does not cover rows exactly once")
    return [parse_scalar(unlit(v), typ) for _, v in entries]


# ---------------------------------------------------------------- sequences
def seq_formula(col: str, vals: list[Any]) -> str | None:
    if not vals or not all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
        return None
    step = 0 if len(vals) == 1 else vals[1] - vals[0]
    if len(vals) > 1 and any(b - a != step for a, b in zip(vals, vals[1:])):
        return None
    return f"{col}: value(row) = {vals[0]} + (row - 1) * {step}, for rows 1..{len(vals)}"


FORM_RE = re.compile(r"^value\(row\) = (-?\d+) \+ \(row - 1\) \* (-?\d+), for rows 1\.\.(\d+)$")


def parse_seq_formula(body: str, typ: str) -> list[Any]:
    m = FORM_RE.match(body)
    if not m:
        raise ValueError("bad formula")
    a, step, n = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return [a + i * step for i in range(n)]


def seq_anchor(col: str, vals: list[Any], k: int = 8) -> str | None:
    if not vals or not all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
        return None
    out = []
    for i, v in enumerate(vals):
        if i % k == 0 or i == 0:
            out.append(f"[{v}]")
        else:
            out.append(str(v - vals[i - 1]))
    return f"{col}: absolute every {k}; " + " ".join(out)


def parse_seq_anchor(body: str, typ: str, k: int = 8) -> list[Any]:
    m = re.match(r"^absolute every (\d+); (.*)$", body, re.S)
    if not m:
        raise ValueError("bad anchor line")
    k = int(m.group(1))
    toks = m.group(2).split()
    vals: list[int] = []
    for i, t in enumerate(toks):
        if t.startswith("["):
            v = int(t[1:-1])
        else:
            v = vals[i - 1] + int(t)
        vals.append(v)
    return vals


def delta_for(col: str, vals: list[Any], block: int = 8) -> str | None:
    if not vals or not all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
        return None
    parts = []
    for start in range(0, len(vals), block):
        blk = vals[start:start + block]
        base = min(blk)
        offs = " ".join(str(v - base) for v in blk)
        parts.append(f"[base {base}: {offs}]")
    return f"{col}: frame of reference, blocks of {block}; " + " ".join(parts)


FOR_RE = re.compile(r"\[base (-?\d+): ([\d \-]+)\]")


def parse_delta_for(body: str, typ: str) -> list[Any]:
    out = []
    for m in FOR_RE.finditer(body):
        base = int(m.group(1))
        out.extend(base + int(x) for x in m.group(2).split())
    return out
