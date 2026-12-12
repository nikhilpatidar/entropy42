"""Row-alignment arms for E24-A: identical values, different layout.

Every arm renders the *same* table losslessly. Only the spatial arrangement changes, so any
difference in comprehension or output length is attributable to alignment rather than to
compression or information.

Arms
----
row_explicit   one line per row, columns separated by ` | `           (A: full row alignment)
col_lists      one line per column, bare value lists                     (B: no alignment)
col_anchor8    column lists, every 8th value tagged with its row index     (C: periodic anchors)
row_blocks4    blocks of 4 complete rows                                  (D: local row blocks)
defaults_rows  per-column defaults + row lines for irregular columns      (E: default + rows)
structural     default groups sharing exception rows + block-aligned groups (F: structural hybrid)

`render(doc, arm)` and `parse(text, arm)` are exact inverses; `verify(doc, arm)` asserts it.
Types are stated once in a `types:` line so parsing is unambiguous and identical across arms.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from entropy42.codecs.tabular import fmt_scalar, parse_scalar

ARMS = ("row_explicit", "col_lists", "col_anchor8", "row_blocks4",
        "defaults_rows", "structural")

LEGENDS = {
    "row_explicit": (
        "Table format: `@rows n=N` then a `types:` line, then one line per row: "
        "`[row] v1 | v2 | ...` in column order."),
    "col_lists": (
        "Table format: `@cols n=N` then a `types:` line, then one line per column: "
        "`name: v1 v2 ...` listing all N values in row order."),
    "col_anchor8": (
        "Table format: `@cols n=N anchor=8` then a `types:` line, then one line per column. "
        "Values are in row order; every 8th value is prefixed `#row:` with its 1-based row "
        "number (e.g. `#9:val`), so row positions can be recovered."),
    "row_blocks4": (
        "Table format: `@blocks n=N size=4` then a `types:` line, then blocks of up to 4 "
        "rows. Each block starts `rows i-j:` and holds lines `r: v1 | v2 | ...`."),
    "defaults_rows": (
        "Table format: `@table n=N` then a `types:` line, then `default <col> = <v> "
        "except <i>=<v> ...` for each column whose value is constant on most rows, then "
        "`explicit cols: ...` and one line per row `[i] v1 | v2 ...` for the remaining "
        "columns only."),
    "structural": (
        "Table format: `@table n=N` then a `types:` line. `group <cols> = (<values>) except "
        "<i>=(<values>) ...` groups columns that share the same default and the same "
        "exception rows. `explicit cols: ...` then 4-row blocks `rows i-j:` with "
        "`r: v1 | v2 ...` for the remaining columns."),
}


def _tok(v: Any) -> str:
    """One token per value: quoted strings (JSON) so spaces and empties survive."""
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    return fmt_scalar(v)


def _types(doc: list[dict], cols: list[str]) -> str:
    out = []
    for c in cols:
        vals = {type(r[c]).__name__ for r in doc}
        t = (vals.pop() if len(vals) == 1 else "mixed")
        out.append(f"{c}:{t}")
    return "types: " + ", ".join(out)


def _untype(types_line: str) -> dict[str, str]:
    types = {}
    for part in types_line[len("types: "):].split(", "):
        name, _, t = part.rpartition(":")
        types[name] = t
    return types


def _val(tok: str, typ: str) -> Any:
    if typ == "str":
        return json.loads(tok) if tok.startswith('"') else tok
    return parse_scalar(tok, typ)


def _split_top(s: str, sep: str) -> list[str]:
    """Split on `sep` outside double-quoted spans (JSON escaping aware)."""
    parts, buf, q, esc = [], "", False, False
    i = 0
    while i < len(s):
        ch = s[i]
        if esc:
            buf += ch
            esc = False
            i += 1
            continue
        if ch == "\\" and q:
            buf += ch
            esc = True
            i += 1
            continue
        if ch == '"':
            q = not q
            buf += ch
            i += 1
            continue
        if not q and s.startswith(sep, i):
            parts.append(buf.strip())
            buf = ""
            i += len(sep)
            continue
        buf += ch
        i += 1
    parts.append(buf.strip())
    return parts


def _split_pipe(s: str) -> list[str]:
    return _split_top(s, "|")


def _find_unquoted(s: str, needle: str) -> int:
    q, esc = False, False
    i = 0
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


def _default_col(vals: list[Any]) -> tuple[Any, list[tuple[int, Any]]] | None:
    top, freq = Counter((type(v).__name__, v) for v in vals).most_common(1)[0]
    if freq / len(vals) < 0.5 or freq == len(vals):
        return None
    d = top[1]
    exc = [(i + 1, v) for i, v in enumerate(vals)
           if (type(v).__name__, v) != (type(d).__name__, d)]
    return d, exc


def render(doc: list[dict], arm: str) -> str:
    cols = list(doc[0])
    n = len(doc)
    head = {"row_explicit": f"@rows n={n}",
            "col_lists": f"@cols n={n}",
            "col_anchor8": f"@cols n={n} anchor=8",
            "row_blocks4": f"@blocks n={n} size=4",
            "defaults_rows": f"@table n={n}",
            "structural": f"@table n={n}"}[arm]
    lines = [head, _types(doc, cols)]

    if arm == "row_explicit":
        for i, r in enumerate(doc, 1):
            lines.append(f"[{i}] " + " | ".join(_tok(r[c]) for c in cols))
    elif arm in ("col_lists", "col_anchor8"):
        for c in cols:
            toks = []
            for i, r in enumerate(doc, 1):
                t = _tok(r[c])
                if arm == "col_anchor8" and i % 8 == 0:
                    t = f"#{i}:{t}"
                toks.append(t)
            lines.append(f"{c}: " + " ".join(toks))
    elif arm == "row_blocks4":
        size = 4
        for start in range(0, n, size):
            stop = min(start + size, n)
            lines.append(f"rows {start + 1}-{stop}:")
            for i in range(start, stop):
                lines.append(f"{i + 1}: " + " | ".join(_tok(doc[i][c]) for c in cols))
    elif arm == "defaults_rows":
        explicit = []
        for c in cols:
            d = _default_col([r[c] for r in doc])
            if d is None:
                explicit.append(c)
                continue
            dv, exc = d
            lines.append(f"default {c} = {_tok(dv)}"
                         + (" except " + " ".join(f"{i}={_tok(v)}" for i, v in exc)
                            if exc else ""))
        lines.append("explicit cols: " + ", ".join(explicit))
        for i, r in enumerate(doc, 1):
            lines.append(f"[{i}] " + " | ".join(_tok(r[c]) for c in explicit))
    elif arm == "structural":
        defaults = {}
        explicit = []
        for c in cols:
            d = _default_col([r[c] for r in doc])
            if d is None:
                explicit.append(c)
            else:
                defaults[c] = d
        # group columns that share both the default exception rows and shape
        groups: dict[tuple, list[str]] = {}
        for c, d in defaults.items():
            key = (tuple(i for i, _ in d[1]), tuple(_tok(v) for _, v in d[1]))
            groups.setdefault(key, []).append(c)
        for (rows, exvals), members in groups.items():
            if len(members) >= 2:
                dv = "(" + ", ".join(_tok(defaults[m][0]) for m in members) + ")"
                lines.append("group " + ", ".join(members) + " = " + dv
                             + (" except " + " ".join(
                                 f"{i}=(" + ", ".join(exvals[k] for _ in members) + ")"
                                 for k, i in enumerate(rows)) if rows else ""))
            else:
                c = members[0]
                dv, exc = defaults[c]
                lines.append(f"default {c} = {_tok(dv)}"
                             + (" except " + " ".join(f"{i}={_tok(v)}" for i, v in exc)
                                if exc else ""))
        lines.append("explicit cols: " + ", ".join(explicit))
        size = 4
        for start in range(0, n, size):
            stop = min(start + size, n)
            if stop - start <= 1 and n > 1:
                for i in range(start, stop):
                    lines.append(f"{i + 1}: " + " | ".join(_tok(doc[i][c]) for c in explicit))
                continue
            lines.append(f"rows {start + 1}-{stop}:")
            for i in range(start, stop):
                lines.append(f"{i + 1}: " + " | ".join(_tok(doc[i][c]) for c in explicit))
    return "\n".join(lines)


def parse(text: str, arm: str) -> list[dict]:
    lines = text.split("\n")
    if not lines or not lines[0].startswith("@"):
        raise ValueError("missing header")
    n = int([p for p in lines[0].split() if p.startswith("n=")][0][2:])
    types = _untype(lines[1])
    cols = list(types)
    body = lines[2:]
    rows: list[dict] = [{} for _ in range(n)]

    def put(c: str, i: int, tok: str) -> None:
        rows[i - 1][c] = _val(tok, types[c])

    if arm == "row_explicit":
        for line in body:
            m = re.match(r"^\[(\d+)\] (.*)$", line)
            if not m:
                raise ValueError(f"bad row line {line!r}")
            i = int(m.group(1))
            vals = _split_pipe(m.group(2))
            assert len(vals) == len(cols)
            for c, t in zip(cols, vals, strict=True):
                put(c, i, t)
    elif arm in ("col_lists", "col_anchor8"):
        for line in body:
            c, _, rest = line.partition(": ")
            toks = _split_top(rest, " ")
            if arm == "col_lists":
                assert len(toks) == n, (c, len(toks))
                for i, t in enumerate(toks, 1):
                    put(c, i, t)
            else:
                i = 0
                for t in toks:
                    if t.startswith("#"):
                        i_s, _, t = t.partition(":")
                        i = int(i_s[1:])
                    else:
                        i += 1
                    put(c, i, t)
    elif arm == "defaults_rows":
        cols = []
        for line in body:
            if line.startswith("default "):
                _apply_default_line(line, rows, types)
                continue
            if line.startswith("explicit cols: "):
                tail = line.split(": ", 1)[1]
                cols = tail.split(", ") if tail else []
                continue
            m = re.match(r"^\[(\d+)\] (.*)$", line)
            if not m:
                raise ValueError(f"bad row line {line!r}")
            i = int(m.group(1))
            vals = _split_pipe(m.group(2))
            assert len(vals) == len(cols), (line, len(vals), cols)
            for c, t in zip(cols, vals, strict=True):
                put(c, i, t)
    elif arm in ("row_blocks4", "structural"):
        # row_blocks4 lists every column on every row line; structural lists only the
        # columns named after `explicit cols:`. Initialising both to `types` is wrong for
        # structural (its `explicit cols:` line overrides), but it is the only way
        # row_blocks4 ever gets a column order — it emits no `explicit cols:` line.
        cols = list(types) if arm == "row_blocks4" else []
        for line in body:
            if line.startswith("rows "):
                continue
            if line.startswith("default ") or line.startswith("group ") or \
                    line.startswith("explicit cols: "):
                if arm == "row_blocks4":
                    raise ValueError("unexpected default line in row_blocks4")
                if line.startswith("explicit cols: "):
                    tail = line.split(": ", 1)[1]
                    cols = tail.split(", ") if tail else []
                else:
                    _apply_default_line(line, rows, types)
                continue
            m = re.match(r"^(\d+): (.*)$", line)
            if not m:
                raise ValueError(f"bad block line {line!r}")
            i = int(m.group(1))
            vals = _split_pipe(m.group(2))
            assert len(vals) == len(cols), (line, len(vals), cols)
            for c, t in zip(cols, vals, strict=True):
                put(c, i, t)
    else:
        raise KeyError(arm)
    return rows


def _apply_default_line(line: str, rows: list[dict], types: dict[str, str]) -> None:
    if line.startswith("default "):
        head, _, exc = _partition_unquoted(line[len("default "):], " except ")
        c, _, dv = _partition_unquoted(head, " = ")
        d = _val(dv, types[c])
        for r in rows:
            r[c] = d
        if exc:
            for item in _split_top(exc, " "):
                i_s, _, v = item.partition("=")
                rows[int(i_s) - 1][c] = _val(v, types[c])
    else:  # group a, b = (x, y) except 3=(u, v) 5=(w, z)
        head, _, exc = _partition_unquoted(line[len("group "):], " except ")
        names_s, _, vals_s = _partition_unquoted(head, " = ")
        names = [x.strip() for x in names_s.split(",")]
        vals = _split_paren(vals_s)
        for r in rows:
            for c, v in zip(names, vals, strict=True):
                r[c] = _val(v, types[c])
        if exc:
            for item in _split_group_items(exc):
                i_s, _, v = _partition_unquoted(item, "=")
                i = int(i_s)
                for c, raw in zip(names, _split_paren(v), strict=True):
                    rows[i - 1][c] = _val(raw, types[c])


def _split_paren(s: str) -> list[str]:
    s = s.strip()
    if not (s.startswith("(") and s.endswith(")")):
        raise ValueError(f"expected parenthesised list, got {s!r}")
    return _split_top(s[1:-1], ",")


def _split_group_items(s: str) -> list[str]:
    """Split group exceptions on spaces *outside* parentheses and quotes.

    A group exception is `row=(v1, v2)`. Splitting on spaces with `_split_top` alone
    tears `3=(1, 2)` into `3=(1,` and `2)`, because the inner `", "` is outside quotes.
    """
    items, buf, q, esc, depth, i = [], "", False, False, 0, 0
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
        elif not q and ch == "(":
            depth += 1
            buf += ch
        elif not q and ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"unbalanced ')' in {s!r}")
            buf += ch
        elif not q and depth == 0 and ch.isspace():
            if buf:
                items.append(buf)
                buf = ""
        else:
            buf += ch
        i += 1
    if q or depth != 0:
        raise ValueError(f"unbalanced quotes/parentheses in {s!r}")
    if buf:
        items.append(buf)
    return items


def verify(doc: list[dict], arm: str) -> None:
    text = render(doc, arm)
    back = parse(text, arm)
    if back != doc:
        for i, (a, b) in enumerate(zip(back, doc, strict=False)):
            if a != b:
                raise AssertionError(f"{arm}: row {i + 1} differs:\n  got  {a}\n  want {b}")
        raise AssertionError(f"{arm}: length {len(back)} != {len(doc)}")


ADVERSARIAL_DOC = [
    {"id": 1, "txt": 'a | b', "flag": True, "note": "ok"},
    {"id": 2, "txt": 'x, y', "flag": True, "note": "ok"},
    {"id": 3, "txt": 'p: q', "flag": False, "note": ' except 3=4'},
    {"id": 4, "txt": '[1]', "flag": True, "note": "ok"},
    {"id": 5, "txt": '"quoted"', "flag": True, "note": " = "},
    {"id": 6, "txt": "back\\slash", "flag": True, "note": "line\nbreak"},
    {"id": 7, "txt": "", "flag": True, "note": "π≈3"},
    {"id": 8, "txt": "a] b", "flag": True, "note": "ok"},
]


def _self_test() -> None:
    counter = get_counter("cl100k")
    print(f"== adversarial doc n={len(ADVERSARIAL_DOC)}")
    for arm in ARMS:
        verify(ADVERSARIAL_DOC, arm)
        print(f"  {arm:14s} ok  tokens={counter.count(render(ADVERSARIAL_DOC, arm))}")
    for fam, kw in [("users_defaults", dict(n=40, n_exc=3, seed=95001)),
                    ("event_log", dict(n=60, seed=95001)),
                    ("cat_lookup", dict(n=40, seed=95001))]:
        doc = FAMILIES[fam](**kw).doc
        print(f"== {fam} n={len(doc)}")
        for arm in ARMS:
            verify(doc, arm)
            print(f"  {arm:14s} ok  tokens={counter.count(render(doc, arm))}")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "src"))
    from entropy42.datasets.synthetic import FAMILIES  # noqa: E402
    from entropy42.tokenizers import get_counter  # noqa: E402

    _self_test()
