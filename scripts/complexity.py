"""Reconstruction-complexity features for lossless representations.

These are *theoretical decoding operations*, not measurements of internal model computation.
Each representation is scored on a small, interpretable rubric:

  depth        maximum chain of dependent reconstructions before a value is known
  arith_ops    arithmetic operations per value retrieved (worst column)
  lookups      dictionary/index lookups per retrieved value
  positions    positional (ordinal) mappings the reader must maintain
  membership   exception-membership checks per value
  cross        cross-column alignment steps (e.g. id -> row index)
  implicit     count of rules the reader must hold simultaneously

Scored by inspecting the payload grammar (cheap, no model call).
"""
from __future__ import annotations


def score_payload(payload: str, *, has_id_lookup: bool = False,
                  question_kind: str = "") -> dict:
    lines = payload.split("\n")[1:]
    depth = arith = lookups = positions = membership = cross = implicit = 0
    for line in lines:
        spec, _, rest = line.partition(" ")
        col, _, typ = spec.partition(":")
        mode = rest.split(" ", 1)[0] if rest else ""
        body = rest.split(" ", 1)[1] if " " in rest else ""
        if mode in ("raw", "const"):
            continue
        if mode == "dict":
            depth = max(depth, 1)
            lookups += 1
            implicit += 1
        elif mode == "rle":
            depth = max(depth, 1)
            positions += 1
            implicit += 1
        elif mode == "deflt":
            depth = max(depth, 1)
            membership += 1
            implicit += 1
        elif mode == "seq":
            depth = max(depth, 1)
            arith += 1
            implicit += 1
        elif mode.startswith("delta") or mode.startswith("dadelta"):
            k = 1 if mode == "delta" else int("".join(c for c in mode if c.isdigit()) or 1)
            steps = len(body.split()) if body else 0
            depth = max(depth, max(1, steps // max(k, 1)))
            arith += max(1, steps // max(k, 1))
            positions += 1
            implicit += 2
    if has_id_lookup:
        cross += 1
        positions += 1
    return {"depth": depth, "arith_ops": arith, "lookups": lookups,
            "positions": positions, "membership": membership,
            "cross": cross, "implicit": implicit,
            "payload_tokens": 0}
