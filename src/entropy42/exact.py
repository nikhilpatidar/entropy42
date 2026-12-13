"""Type-sensitive exact equality for the lossless-encoding guarantee.

Python's ``==`` is not a proof of reconstruction: ``True == 1``, ``1 == 1.0``, ``1 ==
Decimal(1)`` and ``0.0 == -0.0`` all hold, so a codec that turns a boolean into an integer
would pass an ``==`` check. The public lossless contract is stricter: the decoded object must
have the same recursive type and the same value, integers must round-trip without float
coercion, and floats must match bit-for-bit (so ``-0.0`` and ``0.0`` differ, and a NaN can
only equal a NaN).

The comparison is recursive over the JSON data model (dict, list, str, int, bool, float,
None). Anything else raises ``UnsupportedInputError`` at validation time, before a codec
sees it, so a comparison failure here is about the *codec*, not the input.
"""

from __future__ import annotations

import math
from typing import Any


def strict_equal(a: Any, b: Any) -> bool:
    """True iff ``a`` and ``b`` are recursively identical in type and value.

    Rules:

    * same outer type required (``bool`` is not ``int``; ``int`` is not ``float``);
    * dict: same key set, keys each strict-equal (JSON keys are strings, so this is string
      equality) and values strict-equal;
    * list: same length, elementwise strict-equal;
    * float: equal if both are NaN, otherwise identical bit patterns via ``math.copysign`` on
      zeros plus exact equality (which is exact for finite IEEE doubles);
    * int/str/None/bool: ``is``-identity semantics for singletons, value equality for the rest.
    """
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return False
        return all(strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(strict_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, float):
        if math.isnan(a) or math.isnan(b):
            return math.isnan(a) and math.isnan(b)
        if a != b:
            return False
        # +0.0 == -0.0 but they are distinguishable values.
        return math.copysign(1.0, a) == math.copysign(1.0, b)
    return a == b


def first_difference(a: Any, b: Any, path: str = "$") -> str | None:
    """Human-readable path of the first strict type/value difference, or None."""
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} != {type(b).__name__}"
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return f"{path}: keys {sorted(a)} != {sorted(b)}"
        for k in a:
            d = first_difference(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: length {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            d = first_difference(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    if isinstance(a, float):
        if math.isnan(a) != math.isnan(b):
            return f"{path}: NaN mismatch"
        if a != b or math.copysign(1.0, a) != math.copysign(1.0, b):
            return f"{path}: float {a!r} != {b!r}"
        return None
    if a != b:
        return f"{path}: {a!r} != {b!r}"
    return None
