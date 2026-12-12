"""Paired statistics for E3: exact McNemar test and bootstrap CIs.

A small difference between formats on the same questions is compared pairwise (discordant
pairs only), so dataset difficulty cancels out. Nothing here turns "not significant" into
"better".
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from scipy import stats


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (centre - margin) / denom), min(1.0, (centre + margin) / denom))


@dataclass
class McNemar:
    fmt_a: str
    fmt_b: str
    n_pairs: int
    a_only: int  # a correct, b wrong
    b_only: int  # a wrong, b correct
    both_correct: int
    both_wrong: int
    p_value: float | None

    @property
    def accuracy_delta(self) -> float:
        return (self.a_only - self.b_only) / self.n_pairs if self.n_pairs else 0.0


def mcnemar(a_correct: list[bool], b_correct: list[bool], fmt_a: str, fmt_b: str) -> McNemar:
    if len(a_correct) != len(b_correct):
        raise ValueError("paired lists must be the same length")
    a_only = sum(1 for x, y in zip(a_correct, b_correct, strict=True) if x and not y)
    b_only = sum(1 for x, y in zip(a_correct, b_correct, strict=True) if y and not x)
    p: float | None
    if a_only + b_only == 0:
        p = 1.0
    else:
        # exact binomial two-sided
        p = stats.binomtest(
            min(a_only, b_only), a_only + b_only, 0.5, alternative="two-sided"
        ).pvalue
    return McNemar(
        fmt_a,
        fmt_b,
        len(a_correct),
        a_only,
        b_only,
        len(a_correct) - a_only - b_only,
        sum(1 for x, y in zip(a_correct, b_correct, strict=True) if not x and not y),
        p,
    )


def bootstrap_accuracy_diff(
    a_correct: list[bool], b_correct: list[bool], n_boot: int = 5000, seed: int = 0
) -> tuple[float, float, float]:
    """Paired bootstrap of accuracy(a) - accuracy(b); returns (point, lo, hi) at 95%."""
    if len(a_correct) != len(b_correct):
        raise ValueError("paired lists must be the same length")
    rng = random.Random(seed)
    n = len(a_correct)
    if n == 0:
        return (0.0, 0.0, 0.0)
    point = sum(a_correct) / n - sum(b_correct) / n
    diffs = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        sa = sum(a_correct[i] for i in idx) / n
        sb = sum(b_correct[i] for i in idx) / n
        diffs.append(sa - sb)
    diffs.sort()
    lo = diffs[int(0.025 * n_boot)]
    hi = diffs[int(0.975 * n_boot) - 1]
    return (point, lo, hi)
