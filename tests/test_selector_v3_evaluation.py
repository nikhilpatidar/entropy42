"""The held-out evaluation: arms, splits, and the honesty of the split itself.

The tests pin the properties the reported numbers depend on:

* every arm is priced on the same cells, so the comparison is like-for-like;
* a failed attempt is paid for -- the metric is total cost over *correct* answers;
* the fitted model never sees the family it is evaluated on, neither in its coefficients
  nor in its one hyper-parameter;
* the oracle is a real upper bound, not a per-cell greedy that happens to look good.
"""

from __future__ import annotations

import pytest
from test_selector_v3_fixtures import families, fit, synthetic_corpus

from entropy42.selector.costmodel import fit_cost_model
from entropy42.selector.evaluation import (
    evaluate_selector,
    fixed_split,
    leave_one_family_out,
    render_report,
    split_by_family_index,
)
from entropy42.selector.records import TrialRecord

RATIOS = (1.0, 5.0, 50.0)


def a_record(**kwargs) -> TrialRecord:
    base = dict(
        case="c",
        family="f",
        model="m",
        representation="csv",
        payload_tokens=100,
        input_tokens=200,
        cached_input_tokens=0,
        output_tokens=10,
        correct=True,
    )
    base.update(kwargs)
    return TrialRecord(**base)


def test_split_by_family_index_is_positional():
    fams = ("a", "b", "c", "d")
    fit_fams, eval_fams = split_by_family_index(fams)
    assert fit_fams == ["a", "c"]
    assert eval_fams == ["b", "d"]
    assert not set(fit_fams) & set(eval_fams)
    # It does not depend on the order the families are given in.
    assert split_by_family_index(("d", "c", "b", "a")) == (["a", "c"], ["b", "d"])


def test_every_arm_is_priced_on_the_same_cells():
    records = synthetic_corpus()
    model = fit(records)
    report = evaluate_selector(model, records, price_ratios=RATIOS, candidate_set="public")
    for ratio in RATIOS:
        cells = {report.arm(name, ratio).n_cells for name in ("selector", "selector:min-prompt", "oracle")}
        assert len(cells) == 1


def test_a_failed_attempt_is_paid_for():
    """The metric is total cost over correct answers, so failures cost money."""
    records = [
        a_record(case="c1", correct=True, input_tokens=100, output_tokens=10),
        a_record(case="c2", correct=False, input_tokens=100, output_tokens=10),
    ]
    model = fit(records)
    report = evaluate_selector(model, records, price_ratios=(1.0,), candidate_set="public")
    arm = report.arm("always:csv", 1.0)
    assert arm.n_cells == 2
    assert arm.correct == 1
    # Both attempts are priced; only one of them counts towards the denominator.
    assert arm.total_cost == pytest.approx(2 * (100 * 1.0 + 10 * 1.0) / 1e6)
    assert arm.cost_per_correct == pytest.approx(arm.total_cost / 1)


def test_the_metric_is_never_a_combined_token_count():
    records = synthetic_corpus()
    model = fit(records)
    report = evaluate_selector(model, records, price_ratios=(1.0,), candidate_set="public")
    arm = report.arm("selector", 1.0)
    total = (
        arm.total_input_uncached + arm.total_input_cached + arm.total_output
    )
    # The arm reports the three classes separately; the headline number is dollars.
    assert arm.cost_per_correct != total
    assert arm.cost_per_correct == pytest.approx(arm.total_cost / arm.correct)


def test_the_fitted_model_never_sees_the_evaluated_family():
    records = synthetic_corpus()
    fit_fams = ["fam_a", "fam_c"]
    _report, info = fixed_split(
        records, fit_fams, candidate_set="public", price_ratios=RATIOS
    )
    model = info["model"]
    # The support of a profile is exactly the number of fitting records behind it.
    prof = model.profile("csv", "m1")
    assert prof is not None
    expected = sum(
        1
        for r in records
        if r.representation == "csv" and r.model == "m1" and r.family in fit_fams
    )
    assert prof.support == expected
    assert expected < sum(1 for r in records if r.representation == "csv" and r.model == "m1")


def test_the_evaluated_family_cannot_move_the_fit():
    """Perturbing the held-out family changes neither the coefficients nor the knob."""
    records = synthetic_corpus()
    fit_fams = ["fam_a", "fam_c"]
    _report, info = fixed_split(records, fit_fams, candidate_set="public", price_ratios=RATIOS)
    before = info["model"].to_schema()

    perturbed = [
        r
        if r.family in fit_fams
        else TrialRecord(
            case=r.case,
            family=r.family,
            model=r.model,
            representation=r.representation,
            payload_tokens=r.payload_tokens,
            input_tokens=r.input_tokens * 7,
            cached_input_tokens=r.cached_input_tokens * 7,
            output_tokens=r.output_tokens * 7,
            correct=not r.correct,
        )
        for r in records
    ]
    _report2, info2 = fixed_split(
        perturbed, fit_fams, candidate_set="public", price_ratios=RATIOS
    )
    assert info2["model"].to_schema() == before
    assert info2["output_quantile"] == info["output_quantile"]


def test_leave_one_family_out_evaluates_every_document_exactly_once():
    records = synthetic_corpus()
    report, lofo = leave_one_family_out(records, candidate_set="public", price_ratios=(1.0,))
    total_cells = len({(r.case, r.model) for r in records})
    assert report.arm("selector", 1.0).n_cells == total_cells
    assert len(lofo["folds"]) == len(families())
    assert sorted(lofo["fold_reports"]) == sorted(families())


def test_a_fold_report_covers_only_the_held_out_family():
    records = synthetic_corpus()
    _report, lofo = leave_one_family_out(records, candidate_set="public", price_ratios=(1.0,))
    for held, fold_report in lofo["fold_reports"].items():
        expected = len({(r.case, r.model) for r in records if r.family == held})
        assert fold_report.arm("selector", 1.0).n_cells == expected
        # The fold's own model was fitted on the other families.
        fold = next(f for f in lofo["folds"] if f["held_out_family"] == held)
        prof = fold["model"].profile("csv", "m1")
        assert prof is not None
        assert prof.support == sum(
            1
            for r in records
            if r.representation == "csv" and r.model == "m1" and r.family != held
        )


def test_the_oracle_is_an_upper_bound_on_the_selector():
    records = synthetic_corpus()
    model = fit(records)
    report = evaluate_selector(model, records, price_ratios=RATIOS, candidate_set="public")
    for ratio in RATIOS:
        oracle = report.arm("oracle", ratio)
        assert oracle.cost_per_correct <= report.arm("selector", ratio).cost_per_correct
        assert oracle.cost_per_correct <= report.arm("always:csv", ratio).cost_per_correct


def test_the_min_prompt_arm_picks_the_fewest_payload_tokens():
    """In the synthetic corpus offu_v2 always has the shorter payload."""
    records = synthetic_corpus()
    model = fit(records)
    report = evaluate_selector(model, records, price_ratios=(1.0,), candidate_set="public")
    arm = report.arm("selector:min-prompt", 1.0)
    offu = [r for r in records if r.representation == "offu_v2"]
    assert arm.total_output == sum(r.output_tokens for r in offu)
    assert arm.n_cells == len(offu)


def test_pricing_the_output_side_beats_the_frozen_min_prompt_rule():
    """The headline result, on the synthetic corpus: prices beat token counts."""
    records = synthetic_corpus()
    model = fit(records)
    report = evaluate_selector(model, records, price_ratios=RATIOS, candidate_set="public")
    for ratio in RATIOS:
        selector = report.arm("selector", ratio)
        min_prompt = report.arm("selector:min-prompt", ratio)
        assert selector.cost_per_correct <= min_prompt.cost_per_correct


def test_the_report_renders_every_arm():
    records = synthetic_corpus()
    model = fit(records)
    report = evaluate_selector(model, records, price_ratios=RATIOS, candidate_set="public")
    text = render_report(report, title="unit test")
    assert "unit test" in text
    assert "selector" in text
    assert "always:csv" in text
    assert "oracle" in text


def test_a_model_fitted_on_nothing_has_no_profiles():
    model = fit_cost_model([], candidate_set="public", output_quantile=0.9)
    assert model.profile("csv", "m") is None
    assert model.pooled == {}
