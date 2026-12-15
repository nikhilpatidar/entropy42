"""Tests for the paired statistics: clustering, multiplicity and the caveats.

These are the corrections that changed published numbers, so each one is pinned here:

* the bootstrap resamples cases (clusters), not questions;
* p-values are adjusted for multiplicity with Holm-Bonferroni;
* a comparison with no discordant pair is flagged as a ceiling effect, not equivalence;
* a small sample is flagged as a small sample.

Every fixture is synthetic.
"""

from __future__ import annotations

import pytest

from entropy42.evaluators.stats import (
    SMALL_SAMPLE_PAIRS,
    bootstrap_accuracy_diff,
    holm_bonferroni,
    mcnemar,
    small_sample_caveat,
    wilson_ci,
)


# ------------------------------------------------------------------ cluster bootstrap
def _correlated_fixture(n_cases: int, questions_per_case: int = 4):
    """Questions inside one case agree with each other; cases disagree with each other.

    Each case is either "a wins" or "b wins", so the questions inside a case are perfectly
    correlated. Treating them as independent samples would make the interval far too
    narrow; the cluster bootstrap has to reflect the case as the unit of independence.
    """
    a_correct: list[bool] = []
    b_correct: list[bool] = []
    clusters: list[str] = []
    for c in range(n_cases):
        a_wins = c % 2 == 0
        for q in range(questions_per_case):
            a_correct.append(a_wins)
            b_correct.append(not a_wins)
            clusters.append(f"case-{c}")
    return a_correct, b_correct, clusters


def test_the_cluster_bootstrap_is_wider_than_the_unclustered_one():
    """Resampling questions as if they were independent understates the uncertainty."""
    a, b, clusters = _correlated_fixture(n_cases=20)
    _, lo_un, hi_un = bootstrap_accuracy_diff(a, b, n_boot=2000, seed=0)
    _, lo_cl, hi_cl = bootstrap_accuracy_diff(a, b, n_boot=2000, seed=0, clusters=clusters)
    width_un = hi_un - lo_un
    width_cl = hi_cl - lo_cl
    assert width_cl > width_un


def test_the_cluster_bootstrap_resamples_whole_cases():
    """Every pair inside a case moves together: the resampled difference moves in case steps.

    With 10 cases of 4 questions each, a resample of whole cases can only produce a
    difference that is a multiple of 1/10. A bootstrap that resampled the 40 questions
    independently would produce steps of 1/40 instead -- that is the signature of the
    mistake this correction removes.
    """
    n_cases = 10
    a, b, clusters = _correlated_fixture(n_cases=n_cases)
    point, lo, hi = bootstrap_accuracy_diff(a, b, n_boot=500, seed=1, clusters=clusters)
    assert point == pytest.approx(0.0, abs=1e-9)
    for value in (lo, hi):
        assert -1.0 <= value <= 1.0
        # A whole number of cases: the value is a multiple of 1/n_cases.
        assert value * n_cases == pytest.approx(round(value * n_cases), abs=1e-9)


def test_the_cluster_bootstrap_needs_one_label_per_pair():
    a, b, _ = _correlated_fixture(n_cases=3)
    with pytest.raises(ValueError, match="one label per pair"):
        bootstrap_accuracy_diff(a, b, clusters=["only-one"])


def test_the_unclustered_bootstrap_is_unchanged_by_the_refactor():
    """The default path keeps the original estimator: a paired difference over pairs."""
    a = [True, True, False, False, True, False, True, False]
    b = [True, False, False, True, True, True, False, False]
    point, lo, hi = bootstrap_accuracy_diff(a, b, n_boot=1000, seed=7)
    assert point == pytest.approx(sum(int(x) - int(y) for x, y in zip(a, b)) / len(a))
    assert lo <= point <= hi


def test_the_bootstrap_preserves_the_pairing():
    """The difference is computed on matched pairs, not on two independent samples."""
    a = [True] * 10
    b = [False] * 10
    point, lo, hi = bootstrap_accuracy_diff(a, b, n_boot=500, seed=0)
    assert point == pytest.approx(1.0)
    assert lo == pytest.approx(1.0)
    assert hi == pytest.approx(1.0)


def test_the_bootstrap_of_empty_input_is_zero():
    assert bootstrap_accuracy_diff([], []) == (0.0, 0.0, 0.0)


# ------------------------------------------------------------------ multiplicity
def test_holm_adjusts_the_smallest_p_value_the_least():
    """Holm step-down: (m - rank) * p, then made monotone by the running maximum."""
    adjusted = holm_bonferroni([0.01, 0.02, 0.03])
    # rank 1: 3 * 0.01 = 0.03; rank 2: 2 * 0.02 = 0.04; rank 3: 1 * 0.03 = 0.03, raised to
    # the running maximum 0.04 so the adjusted values stay monotone.
    assert adjusted == pytest.approx([0.03, 0.04, 0.04])


def test_holm_is_monotone_in_the_sorted_order():
    adjusted = holm_bonferroni([0.04, 0.01, 0.02])
    assert adjusted == pytest.approx([0.04, 0.03, 0.04])
    ordered = [v for _, v in sorted(zip([0.04, 0.01, 0.02], adjusted, strict=True))]
    assert ordered == sorted(ordered)


def test_holm_never_exceeds_one():
    adjusted = holm_bonferroni([0.9, 0.95])
    assert all(v is not None and v <= 1.0 for v in adjusted)


def test_holm_excludes_a_missing_test_from_the_family_size():
    """A test that could not be run must not make the others look worse."""
    with_none = holm_bonferroni([0.01, None, 0.02])
    without = holm_bonferroni([0.01, 0.02])
    assert with_none[0] == pytest.approx(without[0])
    assert with_none[2] == pytest.approx(without[1])
    assert with_none[1] is None


def test_holm_of_an_empty_family_is_empty():
    assert holm_bonferroni([]) == []
    assert holm_bonferroni([None, None]) == [None, None]


def test_holm_adjustment_is_at_least_the_raw_p_value():
    raw = [0.001, 0.02, 0.3, 0.4]
    for r, a in zip(raw, holm_bonferroni(raw), strict=True):
        assert a >= r


# ------------------------------------------------------------------ caveats
def test_a_ceiling_effect_is_flagged():
    caveat = small_sample_caveat(n_pairs=40, n_discordant=0)
    assert caveat is not None
    assert "ceiling effect" in caveat


def test_a_small_sample_is_flagged():
    caveat = small_sample_caveat(n_pairs=SMALL_SAMPLE_PAIRS - 1, n_discordant=4)
    assert caveat is not None
    assert "small sample" in caveat


def test_a_large_sample_with_discordant_pairs_needs_no_caveat():
    assert small_sample_caveat(n_pairs=200, n_discordant=30) is None


def test_the_ceiling_caveat_takes_precedence_over_the_small_sample_one():
    caveat = small_sample_caveat(n_pairs=3, n_discordant=0)
    assert "ceiling effect" in caveat


# ------------------------------------------------------------------ McNemar
def test_mcnemar_counts_the_discordant_pairs():
    res = mcnemar([True, True, False, False], [False, False, True, True], "a", "b")
    assert res.a_only == 2
    assert res.b_only == 2
    assert res.n_discordant == 4
    assert res.accuracy_delta == pytest.approx(0.0)


def test_mcnemar_with_no_discordant_pair_is_p_one_not_equivalence():
    res = mcnemar([True, True], [True, True], "a", "b")
    assert res.p_value == 1.0
    assert res.n_discordant == 0


def test_mcnemar_rejects_mismatched_lengths():
    with pytest.raises(ValueError, match="same length"):
        mcnemar([True], [True, False], "a", "b")


def test_wilson_ci_brackets_the_estimate():
    lo, hi = wilson_ci(8, 10)
    assert lo < 0.8 < hi
    assert wilson_ci(0, 0) == (0.0, 0.0)
