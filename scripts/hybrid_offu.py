"""Hybrid OFFU: a row-aligned table whose columns use only experimentally supported primitives.

Evidence this is built from:
  * row alignment is what carries comprehension (E24-A: row-preserving layouts 16/16, bare
    column lists 14/16);
  * explicit default-plus-exceptions is the most robust primitive (E22 +0.833; E24-A E/F 16/16);
  * RLE and delta cost accuracy on the same information (E20 13–17 pp; E22 delta −0.417);
  * dictionary indices and semantic reference codes were at parity in E22/E24-A.

So, per column, the hybrid tries — cheapest first — only the primitives that kept accuracy:
semantic `refs` codes (inline, row-aligned), explicit `default c = v except …`, the dictionary,
inverted/runs forms and, for monotone numeric columns, `seq`/`formula`. It never uses CIC's
`delta` or `rle`. Each candidate is priced in cl100k prompt tokens and the cheapest is kept;
if no candidate beats inline values, the column stays inline.

`render` returns (text, choices); `parse` is the inverse; `verify` asserts it.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import hybrid as H  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

# Encodings the hybrid may use, in no particular order (each is priced).
ALLOWED = ("refs", "dict", "inv", "runs", "seq", "formula", "anchor", "offsets", "for8", "resid")
DEFAULT_MIN_SHARE = 0.5


def _default_line(col: str, values: list[Any]) -> str | None:
    """`default c = v except i=v …` — E24-A arm E's primitive, as an omitted-column form."""
    from collections import Counter

    top, freq = Counter((type(v).__name__, v) for v in values).most_common(1)[0]
    if freq / len(values) < DEFAULT_MIN_SHARE or freq == len(values):
        return None
    d = top[1]
    exc = [(i + 1, v) for i, v in enumerate(values) if v != d]
    body = " ".join(f"{i}={H._tok(v)}" for i, v in exc)
    return f"enc {col} default: {H._tok(d)}" + (f" except {body}" if body else "")


def _parse_default(c: str, rest: str, rows: list[dict], t: str, n: int) -> None:
    head, _, exc = H._partition_unquoted(rest, " except ")
    d = H._raw(head, t)
    for i in range(1, n + 1):
        rows[i - 1][c] = d
    if exc:
        for item in H._split_top(exc, " "):
            i_s, _, v = H._partition_unquoted(item, "=")
            rows[int(i_s) - 1][c] = H._raw(v, t)


H._PARSE_KIND["default"] = _parse_default
H.OMITTED_KINDS = tuple(H.OMITTED_KINDS) + ("default",)
H._EXTRA_ENCODERS["default"] = _default_line


def _candidate(col: str, values: list[Any], kind: str) -> str | None:
    if kind == "default":
        return _default_line(col, values)
    return H.encoded_line(kind, col, values)


def choose(doc: list[dict], counter=None) -> tuple[str, dict[str, str], dict[str, str]]:
    """Pick, per column, the cheapest supported encoding; returns (text, encodings, refs)."""
    counter = counter or get_counter("cl100k")
    encodings: dict[str, str] = {}
    refs: dict[str, str] = {}
    cur = counter.count(H.render(doc))
    improved = True
    while improved:
        improved = False
        for col in doc[0]:
            if col in encodings or col in refs:
                continue
            values = [r[col] for r in doc]
            for kind in ("default",) + ALLOWED:
                line = _candidate(col, values, kind)
                if line is None:
                    continue
                if kind == "refs":
                    trial_enc, trial_refs = dict(encodings), {**refs, col: "refs"}
                else:
                    trial_enc, trial_refs = {**encodings, col: kind}, dict(refs)
                try:
                    text = H.render(doc, trial_enc, trial_refs)
                except ValueError:
                    continue
                cost = counter.count(text)
                if cost < cur:
                    cur, encodings, refs = cost, trial_enc, trial_refs
                    improved = True
                    break
    return H.render(doc, encodings, refs), encodings, refs


def render(doc: list[dict], counter=None) -> str:
    return choose(doc, counter)[0]


def parse(text: str) -> list[dict]:
    return H.parse(text)


def verify(doc: list[dict], counter=None) -> dict[str, str]:
    text, encodings, _ = choose(doc, counter)
    back = H.parse(text)
    if back != doc:
        raise AssertionError("hybrid OFFU does not round-trip")
    return encodings


if __name__ == "__main__":
    from entropy42.datasets.synthetic import FAMILIES

    c = get_counter("cl100k")
    for fam, kw in [("event_log", dict(n=300, seed=98001)),
                    ("agent_state", dict(n_steps=120, seed=98003)),
                    ("cat_lookup", dict(n=300, seed=98002))]:
        doc = FAMILIES[fam](**kw).doc
        print(fam, verify(doc), c.count(render(doc)), "plain", c.count(H.render(doc)))
