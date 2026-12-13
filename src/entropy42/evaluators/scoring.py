"""Deterministic answer normalisation and scoring for E3.

No LLM judge is used. Each question type has a mechanical comparator, and every
non-comparable output is counted as a *parse failure* separately from a wrong answer, so a
format that makes models output unparseable text is distinguishable from one that makes them
answer wrongly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_ANSWER_RE = re.compile(r"(?im)^\s*(?:final\s+)?answer\s*[:\-]\s*(.+?)\s*$")
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass
class Score:
    correct: bool
    parse_failure: bool
    parsed: str | None


def extract_answer(text: str) -> str | None:
    matches = _ANSWER_RE.findall(text)
    if not matches:
        return None
    return matches[-1].strip()


def _norm(s: str) -> str:
    s = s.strip().strip("`'\"").rstrip(".")
    return re.sub(r"\s+", " ", s).lower()


def _as_number(s: str) -> float | None:
    cleaned = s.replace(",", "").replace("_", "").strip()
    m = _NUM_RE.search(cleaned)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def score(kind: str, expected: str, text: str) -> Score:
    raw = extract_answer(text)
    if raw is None:
        return Score(False, True, None)
    got = _norm(raw)
    exp = _norm(expected)
    if kind == "numeric":
        a, b = _as_number(got), _as_number(exp)
        if a is None or b is None:
            return Score(False, True, raw)
        return Score(abs(a - b) < 1e-9, False, raw)
    if kind == "set":

        def parts(s: str) -> list[str]:
            return [p for p in (_norm(x) for x in s.strip("[]{}").split(",")) if p]

        return Score(
            parts(got) == parts(exp) or sorted(parts(got)) == sorted(parts(exp)), False, raw
        )
    if kind == "exact":
        return Score(got == exp, False, raw)
    raise ValueError(f"unknown query kind {kind!r}")
