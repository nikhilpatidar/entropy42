"""Paired statistics for the comprehension evaluations: exact McNemar and bootstrap CIs.

A small difference between formats on the same questions is compared pairwise (discordant
pairs only), so dataset difficulty cancels out. Nothing here turns "not significant" into
"better", and nothing here turns a perfect score into a claim of equivalence.

Two corrections live here, and both were needed:

* **Clustered bootstrap.** The unit of independence is the *case* (one table), not the
  question: several questions about the same table are correlated, so resampling questions
  as if they were independent produces an interval that is too narrow. The bootstrap
  therefore resamples cases with replacement when the caller supplies cluster labels.
* **Multiplicity.** A report that compares many arms against one baseline runs many tests.
  :func:`holm_bonferroni` adjusts the p-values so a report can say which of them survive a
  family-wise correction, instead of quoting the raw p of the luckiest arm.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from scipy import stats

#: Below this many pairs a confidence interval is reported with an explicit caveat: the
#: interval is wide, discrete and, on a perfect score, degenerate.
SMALL_SAMPLE_PAIRS = 10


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

    @property
    def n_discordant(self) -> int:
        return self.a_only + self.b_only


def mcnemar(a_correct: list[bool], b_correct: list[bool], fmt_a: str, fmt_b: str) -> McNemar:
    if len(a_correct) != len(b_correct):
        raise ValueError("paired lists must be the same length")
    a_only = sum(1 for x, y in zip(a_correct, b_correct, strict=True) if x and not y)
    b_only = sum(1 for x, y in zip(a_correct, b_correct, strict=True) if y and not x)
    p: float | None
    if a_only + b_only == 0:
        # No discordant pair: the two arms agreed on every case. The exact test has no
        # information here, and p = 1 is "no evidence of a difference", NOT equivalence.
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


def holm_bonferroni(p_values: Sequence[float | None]) -> list[float | None]:
    """Holm-Bonferroni step-down adjusted p-values, in the order given.

    ``None`` entries (a test that could not be run) pass through unchanged and are excluded
    from the family size. The returned values are the *adjusted* p-values: compare them to
    alpha, not the raw ones.
    """
    indexed = [(i, p) for i, p in enumerate(p_values) if p is not None]
    m = len(indexed)
    adjusted: list[float | None] = [None] * len(p_values)
    if m == 0:
        return adjusted
    running = 0.0
    for rank, (i, p) in enumerate(sorted(indexed, key=lambda pair: pair[1])):
        value = min(1.0, (m - rank) * p)
        running = max(running, value)
        adjusted[i] = running
    return adjusted


def bootstrap_accuracy_diff(
    a_correct: list[bool],
    b_correct: list[bool],
    n_boot: int = 5000,
    seed: int = 0,
    clusters: Sequence[str] | None = None,
) -> tuple[float, float, float]:
    """Paired bootstrap of accuracy(a) - accuracy(b); returns (point, lo, hi) at 95%.

    The pairing is preserved: each bootstrap resample draws *pairs*, never independent
    observations from the two arms, so the interval is for the difference on the same
    cases.

    ``clusters`` labels the pair each observation belongs to (the case, i.e. the table).
    When it is given, the bootstrap resamples whole clusters with replacement -- the
    cluster bootstrap the protocol asks for -- so that correlated questions about the same
    table are not treated as independent samples. When it is ``None`` each pair is its own
    cluster, which is only appropriate when the pairs really are independent.
    """
    if len(a_correct) != len(b_correct):
        raise ValueError("paired lists must be the same length")
    rng = random.Random(seed)
    n = len(a_correct)
    if n == 0:
        return (0.0, 0.0, 0.0)
    diffs = [int(a) - int(b) for a, b in zip(a_correct, b_correct, strict=True)]
    point = sum(diffs) / n

    if clusters is None:
        group_sums = diffs
        group_sizes = [1] * n
    else:
        if len(clusters) != n:
            raise ValueError("clusters must have one label per pair")
        buckets: dict[str, list[int]] = {}
        for i, key in enumerate(clusters):
            buckets.setdefault(key, []).append(diffs[i])
        group_sums = [sum(v) for _, v in sorted(buckets.items())]
        group_sizes = [len(v) for _, v in sorted(buckets.items())]

    k = len(group_sums)
    boot: list[float] = []
    for _ in range(n_boot):
        total = 0
        count = 0
        for _ in range(k):
            pick = rng.randrange(k)
            total += group_sums[pick]
            count += group_sizes[pick]
        boot.append(total / count)
    boot.sort()
    lo = boot[int(0.025 * n_boot)]
    hi = boot[int(0.975 * n_boot) - 1]
    return (point, lo, hi)


def small_sample_caveat(n_pairs: int, n_discordant: int = 0) -> str | None:
    """The caveat that must accompany a comparison with this many pairs, if any.

    Returns ``None`` when no caveat is needed. Two situations need one: a small number of
    pairs, where the interval is wide and the test has little power; and a comparison with
    no discordant pair at all, where a zero-width interval is a ceiling effect and says
    nothing about equality at larger samples.
    """
    if n_discordant == 0:
        return (
            "no discordant pairs: the arms agreed on every case. This is a ceiling effect, "
            "not evidence of equal accuracy."
        )
    if n_pairs < SMALL_SAMPLE_PAIRS:
        return (
            f"small sample: {n_pairs} paired cases. The interval is wide and discrete; a "
            "non-significant result is not evidence that the arms are equivalent."
        )
    return None
