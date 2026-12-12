"""E24-B hybrid carrier: a row-block table with column encodings declared above the rows.

The carrier is the E24-A `row_blocks4` layout (one line per row, blocks of four, `r: v1 | v2 …`)
extended with two kinds of header lines:

    @hybrid n=N size=4
    types: id:int, t:int, job:str, status:str
    refs status: A="ok" B="retry" C="failed"      # column stays in rows; cells are codes
    enc t delta: 1700000001 +2 +5 +3 ...          # column omitted from rows; rebuilt by index
    rows 1-4:
    1: 1 | "job1" | A
    …

Every row block lists only the non-omitted columns, in `types:` order. Omitted columns are
reconstructed from their declaration *by row index*, so alignment of every remaining column is
preserved — the property E24-A showed comprehension depends on.

Encoders (all exact; `render`/`parse` are inverses, asserted by `verify`):

    refs    semantic references: inline short codes for a small vocabulary (row-aligned)
    dict    CIC dictionary: word list + 1-based indices               (baseline primitive)
    inv     inverted dictionary: value -> row ranges                  (grouped by value)
    runs    grouped ranges: consecutive rows sharing a value become one span
    seq     arithmetic series, CIC `start,step`
    formula explicit closed form `value(row) = a + (row-1)*d`
    anchor  absolute value every k rows, deltas in between
    delta   CIC delta: first value absolute, then differences
    offsets independent numerical offsets from a single base
    for8    frame of reference: per-block base, then offsets
    resid   formula plus residual corrections

No arithmetic is performed for the reader beyond what each declaration states.
"""
from __future__ import annotations

import json
import re
from collections import OrderedDict
from typing import Any

from entropy42.codecs.tabular import fmt_scalar, parse_scalar

KINDS = ("refs", "dict", "inv", "runs", "seq", "formula", "anchor", "delta", "offsets",
         "for8", "resid", "default")
OMITTED_KINDS = tuple(k for k in KINDS if k != "refs")

_REF_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _tok(v: Any) -> str:
    """One token per value (strings JSON-quoted so spaces, pipes and empties survive)."""
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    return fmt_scalar(v)


def _split_top(s: str, sep: str) -> list[str]:
    """Split on `sep` outside double-quoted spans (JSON escaping aware)."""
    parts, buf, q, esc, i = [], "", False, False, 0
    while i < len(s):
        ch = s[i]
        if esc:
            buf += ch
            esc = False
        elif ch == "\\" and q:
            buf += ch
            esc = True
        elif ch == '"':
            q = not q
            buf += ch
        elif not q and s.startswith(sep, i):
            parts.append(buf.strip())
            buf = ""
            i += len(sep)
            continue
        else:
            buf += ch
        i += 1
    parts.append(buf.strip())
    return parts


def _find_unquoted(s: str, needle: str) -> int:
    q, esc, i = False, False, 0
    while i < len(s):
        ch = s[i]
        if esc:
            esc = False
        elif ch == "\\" and q:
            esc = True
        elif ch == '"':
            q = not q
        elif not q and s.startswith(needle, i):
            return i
        i += 1
    return -1


def _partition_unquoted(s: str, needle: str) -> tuple[str, str, str]:
    i = _find_unquoted(s, needle)
    if i < 0:
        return s, "", ""
    return s[:i], needle, s[i + len(needle):]


def _unquote(tok: str) -> Any:
    tok = tok.strip()
    if tok.startswith('"'):
        return json.loads(tok)
    return tok


def _raw(tok: str, typ: str) -> Any:
    if typ == "str":
        return _unquote(tok)
    return parse_scalar(tok, typ)


def _types_line(types: list[tuple[str, str]]) -> str:
    return "types: " + ", ".join(f"{c}:{t}" for c, t in types)


def _untype(line: str) -> list[tuple[str, str]]:
    out = []
    for part in _split_top(line[len("types: "):], ","):
        name, _, t = part.rpartition(":")
        out.append((name.strip(), t.strip()))
    return out


def _ref_codes(values: list[Any]) -> tuple[list[str], list[str]] | None:
    """Map values to A..Z codes. Returns None when more than 26 distinct values exist."""
    uniq: list[str] = list(OrderedDict.fromkeys(_tok(v) for v in values))
    if len(uniq) > len(_REF_ALPHABET):
        return None
    code_of = {t: _REF_ALPHABET[i] for i, t in enumerate(uniq)}
    return [code_of[_tok(v)] for v in values], uniq


# ---------------------------------------------------------------- encoders
def _enc_refs(col: str, values: list[Any]) -> str | None:
    """Inline codes; the column stays in the rows. Only 2..8 distinct values."""
    got = _ref_codes(values)
    if got is None:
        return None
    codes, uniq = got
    if not (2 <= len(uniq) <= 8):
        return None
    return f"refs {col}: " + " ".join(f"{_REF_ALPHABET[i]}={t}"
                                     for i, t in enumerate(uniq))


def _enc_dict(col: str, values: list[Any]) -> str | None:
    got = _ref_codes(values)
    if got is None:
        return None
    codes, uniq = got
    if len(uniq) < 2:
        return None
    idx = [_REF_ALPHABET.index(c) + 1 for c in codes]
    return (f"enc {col} dict: " + ",".join(uniq) + "#"
            + " ".join(str(i) for i in idx))


def _enc_inv(col: str, values: list[Any]) -> str | None:
    pos: OrderedDict[str, list[int]] = OrderedDict()
    for i, v in enumerate(values, 1):
        pos.setdefault(_tok(v), []).append(i)
    if len(pos) < 2:
        return None
    parts = []
    for t, idxs in sorted(pos.items(), key=lambda kv: kv[1][0]):
        runs, start, prev = [], idxs[0], idxs[0]
        for x in idxs[1:]:
            if x == prev + 1:
                prev = x
                continue
            runs.append((start, prev))
            start = prev = x
        runs.append((start, prev))
        rng = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in runs)
        parts.append(f"{t}: {rng}")
    return f"enc {col} inv: " + "; ".join(parts)


def _enc_runs(col: str, values: list[Any]) -> str | None:
    spans, start = [], 0
    for i in range(1, len(values) + 1):
        if i == len(values) or _tok(values[i]) != _tok(values[start]):
            a, b = start + 1, i
            spans.append(f"{a}" if a == b else f"{a}-{b}")
            spans[-1] += f"={_tok(values[start])}"
            start = i
    if len(spans) < 2:
        return None
    return f"enc {col} runs: " + "; ".join(spans)


def _enc_seq(col: str, values: list[Any]) -> str | None:
    if not values or not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    step = 0 if len(values) == 1 else values[1] - values[0]
    if any(b - a != step for a, b in zip(values, values[1:])):
        return None
    if step == 0:
        return None
    return f"enc {col} seq: {values[0]},{step}"


def _enc_formula(col: str, values: list[Any]) -> str | None:
    s = _enc_seq(col, values)
    if s is None:
        return None
    a, step = values[0], values[1] - values[0]
    return f"enc {col} formula: value(row) = {a} + (row - 1) * {step}"


def _enc_anchor(col: str, values: list[Any], k: int = 8) -> str | None:
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    toks = []
    for i, v in enumerate(values):
        toks.append(f"[{v}]" if i % k == 0 else str(v - values[i - 1]))
    return f"enc {col} anchor: {k}; " + " ".join(toks)


def _enc_delta(col: str, values: list[Any]) -> str | None:
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    toks = [str(values[0])] + [str(b - a) for a, b in zip(values, values[1:])]
    return f"enc {col} delta: " + " ".join(toks)


def _enc_offsets(col: str, values: list[Any]) -> str | None:
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    base = values[0]
    return f"enc {col} offsets: {base}; " + " ".join(str(v - base) for v in values)


def _enc_for(col: str, values: list[Any], block: int = 8) -> str | None:
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    parts = []
    for start in range(0, len(values), block):
        blk = values[start:start + block]
        base = min(blk)
        parts.append(f"[base {base}: " + " ".join(str(v - base) for v in blk) + "]")
    return f"enc {col} for8: {block}; " + " ".join(parts)


def _enc_resid(col: str, values: list[Any]) -> str | None:
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return None
    step = 0 if len(values) == 1 else values[1] - values[0]
    a = values[0]
    corrections = [(i + 1, values[i] - (a + i * step)) for i in range(len(values))]
    corrections = [(i, r) for i, r in corrections if r]
    if len(corrections) > len(values) // 2:
        return None
    body = " ".join(f"{i}={r:+d}" for i, r in corrections)
    return f"enc {col} resid: value(row) = {a} + (row - 1) * {step}; " + (body or "(none)")


ENCODERS = {
    "refs": _enc_refs, "dict": _enc_dict, "inv": _enc_inv, "runs": _enc_runs,
    "seq": _enc_seq, "formula": _enc_formula, "anchor": _enc_anchor, "delta": _enc_delta,
    "offsets": _enc_offsets, "for8": _enc_for, "resid": _enc_resid,
}


def encoded_line(kind: str, col: str, values: list[Any]) -> str | None:
    """Return the declaration line for `col`, or None when this kind cannot encode it."""
    fn = ENCODERS.get(kind)
    if fn is None:  # extended kinds registered by callers (e.g. hybrid_offu's `default`)
        return _EXTRA_ENCODERS.get(kind, lambda c, v: None)(col, values)
    return fn(col, values)


_EXTRA_ENCODERS: dict[str, Any] = {}


# ---------------------------------------------------------------- render / parse
def render(doc: list[dict], encodings: dict[str, str] | None = None,
           refs: dict[str, str] | None = None, size: int = 4) -> str:
    """Render `doc` with `encodings` (col -> kind) omitted from rows and `refs` (col -> kind)
    kept in rows as codes. Other columns are inline values."""
    encodings = encodings or {}
    refs = refs or {}
    cols = list(doc[0])
    n = len(doc)
    types = []
    for c in cols:
        vals = {type(r[c]).__name__ for r in doc}
        types.append((c, vals.pop() if len(vals) == 1 else "mixed"))
    lines = [f"@hybrid n={n}", _types_line(types)]
    code_of: dict[str, dict[str, str]] = {}
    for c, kind in refs.items():
        values = [r[c] for r in doc]
        if kind != "refs":
            raise ValueError("inline encodings must be 'refs'")
        line = _enc_refs(c, values)
        got = _ref_codes(values)
        if line is None or got is None:
            raise ValueError(f"{c}: refs needs 2..8 distinct values")
        lines.append(line)
        codes, uniq = got
        code_of[c] = {t: _REF_ALPHABET[i] for i, t in enumerate(uniq)}
    for c, kind in encodings.items():
        values = [r[c] for r in doc]
        line = encoded_line(kind, c, values)
        if line is None:
            raise ValueError(f"{c}: {kind} cannot encode these values")
        lines.append(line)
    kept = [c for c in cols if c not in encodings]
    for start in range(0, n, size):
        stop = min(start + size, n)
        lines.append(f"rows {start + 1}-{stop}:")
        for i in range(start, stop):
            cells = []
            for c in kept:
                cells.append(code_of[c][_tok(doc[i][c])] if c in refs else _tok(doc[i][c]))
            lines.append(f"{i + 1}: " + " | ".join(cells))
    return "\n".join(lines)


_DECL_RE = re.compile(r"^enc (\S+) (\w+): ?(.*)$", re.S)


def parse(text: str) -> list[dict]:
    lines = text.split("\n")
    if not lines or not lines[0].startswith("@hybrid "):
        raise ValueError("missing @hybrid header")
    n = int([p for p in lines[0].split() if p.startswith("n=")][0][2:])
    types = _untype(lines[1])
    typ = dict(types)
    vocab: dict[str, dict[str, str]] = {}
    omitted: dict[str, str] = {}
    rows: list[dict] = [{} for _ in range(n)]
    body = lines[2:]
    kept = [c for c, _ in types]
    row_lines: list[str] = []
    for line in body:
        if line.startswith("refs "):
            c, _, rest = line[len("refs "):].partition(": ")
            vocab[c] = {}
            for item in _split_top(rest, " "):
                code, _, t = _partition_unquoted(item, "=")
                vocab[c][code] = t
            continue
        m = _DECL_RE.match(line)
        if m:
            c, kind, rest = m.group(1), m.group(2), m.group(3)
            if kind not in OMITTED_KINDS:
                raise ValueError(f"unknown encoding kind {kind!r}")
            omitted[c] = kind
            _PARSE_KIND[kind](c, rest, rows, typ[c], n)
            kept = [x for x in kept if x != c]
            continue
        if line.startswith("rows "):
            continue
        row_lines.append(line)
    for line in row_lines:
        m = re.match(r"^(\d+): (.*)$", line)
        if not m:
            raise ValueError(f"bad row line {line!r}")
        i = int(m.group(1))
        cells = _split_top(m.group(2), "|") if kept else []
        if len(cells) != len(kept):
            raise ValueError(f"row {i}: {len(cells)} cells for {len(kept)} columns")
        for c, cell in zip(kept, cells, strict=True):
            if c in vocab:
                if cell not in vocab[c]:
                    raise ValueError(f"row {i}: unknown code {cell!r} for {c}")
                rows[i - 1][c] = _raw(vocab[c][cell], typ[c])
            else:
                rows[i - 1][c] = _raw(cell, typ[c])
    return rows


def _int(s: str) -> int:
    return int(s)


def _p_dict(c, rest, rows, t, n):
    words_s, _, idx_s = rest.partition("#")
    words = _split_top(words_s, ",")
    idx = [int(x) for x in idx_s.split()]
    if len(idx) != n:
        raise ValueError(f"{c}: dict has {len(idx)} indices, expected {n}")
    for i, k in enumerate(idx, 1):
        rows[i - 1][c] = _raw(words[k - 1], t)


def _p_inv(c, rest, rows, t, n):
    seen = 0
    for item in _split_top(rest, ";"):
        word, _, rng = _partition_unquoted(item, ": ")
        for span in _split_top(rng, ","):
            a, _, b = span.partition("-")
            for i in range(int(a), (int(b) if b else int(a)) + 1):
                rows[i - 1][c] = _raw(word, t)
                seen += 1
    if seen != n:
        raise ValueError(f"{c}: inv covers {seen} rows, expected {n}")


def _p_runs(c, rest, rows, t, n):
    seen = 0
    for item in _split_top(rest, ";"):
        span, _, word = _partition_unquoted(item, "=")
        a, _, b = span.partition("-")
        for i in range(int(a), (int(b) if b else int(a)) + 1):
            rows[i - 1][c] = _raw(word, t)
            seen += 1
    if seen != n:
        raise ValueError(f"{c}: runs cover {seen} rows, expected {n}")


def _p_seq(c, rest, rows, t, n):
    a, _, step = rest.partition(",")
    a, step = int(a), int(step)
    for i in range(1, n + 1):
        rows[i - 1][c] = a + (i - 1) * step


_FORM_RE = re.compile(r"^value\(row\) = (-?\d+) \+ \(row - 1\) \* (-?\d+)$")


def _p_formula(c, rest, rows, t, n):
    m = _FORM_RE.match(rest)
    if not m:
        raise ValueError(f"{c}: bad formula {rest!r}")
    a, d = int(m.group(1)), int(m.group(2))
    for i in range(1, n + 1):
        rows[i - 1][c] = a + (i - 1) * d


def _p_anchor(c, rest, rows, t, n):
    k_s, _, toks_s = rest.partition("; ")
    k = int(k_s)
    vals = []
    for i, tok in enumerate(toks_s.split()):
        if tok.startswith("["):
            v = int(tok[1:-1])
        elif not vals:
            raise ValueError(f"{c}: first anchor token is not absolute")
        else:
            v = vals[i - 1] + int(tok)
        vals.append(v)
    if len(vals) != n:
        raise ValueError(f"{c}: anchor has {len(vals)} values, expected {n}")
    for i, v in enumerate(vals, 1):
        rows[i - 1][c] = v


def _p_delta(c, rest, rows, t, n):
    toks = [int(x) for x in rest.split()]
    if len(toks) != n:
        raise ValueError(f"{c}: delta has {len(toks)} tokens, expected {n}")
    vals = [toks[0]]
    for d in toks[1:]:
        vals.append(vals[-1] + d)
    for i, v in enumerate(vals, 1):
        rows[i - 1][c] = v


def _p_offsets(c, rest, rows, t, n):
    base_s, _, off_s = rest.partition("; ")
    base = int(base_s)
    offs = [int(x) for x in off_s.split()]
    if len(offs) != n:
        raise ValueError(f"{c}: offsets has {len(offs)} values, expected {n}")
    for i, o in enumerate(offs, 1):
        rows[i - 1][c] = base + o


_FOR_RE = re.compile(r"\[base (-?\d+): ([\d \-]+)\]")


def _p_for(c, rest, rows, t, n):
    block_s, _, body = rest.partition("; ")
    vals = []
    for m in _FOR_RE.finditer(body):
        base = int(m.group(1))
        vals.extend(base + int(x) for x in m.group(2).split())
    if len(vals) != n:
        raise ValueError(f"{c}: for8 has {len(vals)} values, expected {n}")
    for i, v in enumerate(vals, 1):
        rows[i - 1][c] = v


_RESID_RE = re.compile(r"^value\(row\) = (-?\d+) \+ \(row - 1\) \* (-?\d+); (.*)$", re.S)


def _p_resid(c, rest, rows, t, n):
    m = _RESID_RE.match(rest)
    if not m:
        raise ValueError(f"{c}: bad resid {rest!r}")
    a, d = int(m.group(1)), int(m.group(2))
    corr_s = m.group(3).strip()
    corr = {}
    if corr_s and corr_s != "(none)":
        for item in corr_s.split():
            i_s, _, r = item.partition("=")
            corr[int(i_s)] = int(r)
    for i in range(1, n + 1):
        rows[i - 1][c] = a + (i - 1) * d + corr.get(i, 0)


_PARSE_KIND = {
    "dict": _p_dict, "inv": _p_inv, "runs": _p_runs, "seq": _p_seq, "formula": _p_formula,
    "anchor": _p_anchor, "delta": _p_delta, "offsets": _p_offsets, "for8": _p_for,
    "resid": _p_resid,
}


def verify(doc: list[dict], encodings: dict[str, str] | None = None,
           refs: dict[str, str] | None = None) -> None:
    text = render(doc, encodings, refs)
    back = parse(text)
    if back != doc:
        for i, (a, b) in enumerate(zip(back, doc, strict=False)):
            if a != b:
                raise AssertionError(f"row {i + 1} differs:\n  got  {a}\n  want {b}")
        raise AssertionError(f"length {len(back)} != {len(doc)}")
