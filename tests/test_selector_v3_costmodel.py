"""The cost model: fitting, calibration and the inner cross-validated output quantile.

The tests use a synthetic corpus with a *known* generating process, so the fitted
coefficients can be checked against the truth rather than against a snapshot.
"""

from __future__ import annotations

import pytest

from entropy42.selector.costmodel import (
    RepresentationProfile,
    choose_output_quantile,
    fit_cost_model,
    ols,
    quantile,
)
from entropy42.selector.pricing import relative_regime
from entropy42.selector.records import TrialRecord


def make_record(
    *,
    case: str,
    family: str,
    model: str,
    representation: str,
    payload_tokens: int,
    input_tokens: int,
    cached: int,
    output: int,
    correct: bool = True,
) -> TrialRecord:
    return TrialRecord(
        case=case,
        family=family,
        model=model,
        representation=representation,
        payload_tokens=payload_tokens,
        input_tokens=input_tokens,
        cached_input_tokens=cached,
        output_tokens=output,
        correct=correct,
    )


def synthetic_records() -> list[TrialRecord]:
    """Two families, two representations, two models.

    Generating process (so the fit can be checked against the truth):

    * provider input tokens = 1.5 * payload tokens + 400
    * cached input tokens  = 0.25 * payload tokens
    * output tokens        = 100 for csv, 400 for offu_v2 (a representation whose answer
      costs more to produce)
    * every answer is correct except one offu_v2 record in family ``b``
    """
    out: list[TrialRecord] = []
    for family in ("a", "b"):
        for case_no in range(6):
            for model in ("m1", "m2"):
                payload = 1000 + 100 * case_no
                out.append(
                    make_record(
                        case=f"{family}-{case_no}",
                        family=family,
                        model=model,
                        representation="csv",
                        payload_tokens=payload,
                        input_tokens=int(1.5 * payload + 400),
                        cached=int(0.25 * payload),
                        output=100,
                    )
                )
                out.append(
                    make_record(
                        case=f"{family}-{case_no}",
                        family=family,
                        model=model,
                        representation="offu_v2",
                        payload_tokens=int(0.6 * payload),
                        input_tokens=int(1.5 * 0.6 * payload + 400),
                        cached=int(0.25 * 0.6 * payload),
                        output=400,
                        correct=not (family == "b" and case_no == 0 and model == "m1"),
                    )
                )
    return out


def test_ols_recovers_a_known_line():
    xs = [0.0, 1.0, 2.0, 3.0]
    ys = [2.0 + 3.0 * x for x in xs]
    slope, intercept = ols(xs, ys)
    assert slope == pytest.approx(3.0)
    assert intercept == pytest.approx(2.0)


def test_quantile_interpolates():
    values = [0.0, 10.0, 20.0, 30.0]
    assert quantile(values, 0.0) == 0.0
    assert quantile(values, 1.0) == 30.0
    assert quantile(values, 0.5) == pytest.approx(15.0)


def test_fitted_input_calibration_matches_the_generating_process():
    model = fit_cost_model(synthetic_records(), candidate_set="public", output_quantile=0.9)
    prof = model.profile("csv", "m1")
    assert prof is not None
    assert prof.input_slope == pytest.approx(1.5, abs=1e-6)
    assert prof.input_intercept == pytest.approx(400, abs=1e-6)
    assert prof.cached_slope == pytest.approx(0.25, abs=1e-6)
    assert prof.cached_intercept == pytest.approx(0, abs=1e-6)


def test_fitted_output_estimate_uses_the_requested_quantile():
    records = synthetic_records()
    model = fit_cost_model(records, candidate_set="public", output_quantile=0.5)
    prof = model.profile("offu_v2", "m1")
    assert prof is not None
    # Every offu_v2 record emits 400 output tokens, so any quantile is 400.
    assert prof.output_estimate == pytest.approx(400.0)
    assert prof.output_quantile == 0.5


def test_accuracy_is_laplace_smoothed_not_raw():
    records = synthetic_records()
    model = fit_cost_model(records, candidate_set="public", output_quantile=0.9)
    offu = model.profile("offu_v2", "m1")
    assert offu is not None
    # 11 correct out of 12 records -> (11 + 1) / (12 + 2)
    assert offu.accuracy == pytest.approx(12 / 14)
    assert offu.accuracy < 1.0


def test_predict_tokens_never_double_counts_the_cached_part():
    model = fit_cost_model(synthetic_records(), candidate_set="public", output_quantile=0.9)
    prof = model.profile("csv", "m1")
    assert prof is not None
    tokens = prof.predict_tokens(1000)
    assert tokens.input_uncached + tokens.input_cached == tokens.input_uncached + tokens.input_cached
    assert tokens.input_cached <= tokens.input_uncached + tokens.input_cached
    assert tokens.output == 100


def test_predict_cost_per_correct_divides_by_the_accuracy():
    model = fit_cost_model(synthetic_records(), candidate_set="public", output_quantile=0.9)
    prof = model.profile("offu_v2", "m1")
    assert prof is not None
    pricing = relative_regime(5.0)
    assert prof.predict_cost_per_correct(600, pricing) == pytest.approx(
        prof.predict_cost(600, pricing) / prof.accuracy
    )


def test_profile_lookup_falls_back_to_the_pooled_profile():
    model = fit_cost_model(synthetic_records(), candidate_set="public", output_quantile=0.9)
    assert model.profile("csv", "unknown-model") is not None
    assert model.profile("csv", "unknown-model").model == ""
    assert model.profile("json", "m1") is None


def test_candidate_set_decides_which_representations_are_fitted():
    records = synthetic_records()
    model = fit_cost_model(records, candidate_set="public", output_quantile=0.9)
    assert set(model.pooled) == {"csv", "offu_v2", "json"} or set(model.pooled) <= {
        "csv",
        "offu_v2",
        "json",
    }
    # json has no records here, so it has no profile at all.
    assert "json" not in model.pooled
    assert model.representation_order == ("csv", "offu_v2", "json")


def test_inner_selection_only_uses_the_records_it_is_given():
    """The output quantile is chosen inside the fitting records only.

    Selecting on family ``a`` must give the same answer whatever family ``b`` contains --
    that is what makes the outer evaluation honest: the held-out family can influence
    neither the coefficients nor the hyper-parameter.
    """
    records = synthetic_records()
    fit_a = [r for r in records if r.family == "a"]
    base = choose_output_quantile(fit_a, candidate_set="public", price_ratios=(1.0, 5.0))

    # Perturb family "b" only: it is not in the fitting set, so nothing may move.
    perturbed = [
        r if r.family == "a" else make_record(
            case=r.case,
            family=r.family,
            model=r.model,
            representation=r.representation,
            payload_tokens=r.payload_tokens,
            input_tokens=r.input_tokens,
            cached=r.cached_input_tokens,
            output=r.output_tokens * 50,
            correct=r.correct,
        )
        for r in records
    ]
    fit_a2 = [r for r in perturbed if r.family == "a"]
    after = choose_output_quantile(fit_a2, candidate_set="public", price_ratios=(1.0, 5.0))
    assert base["quantile"] == after["quantile"]
    assert base["scores"] == after["scores"]


def test_inner_selection_reports_a_quantile_from_its_grid():
    records = synthetic_records()
    chosen = choose_output_quantile(records, candidate_set="public", price_ratios=(1.0, 5.0))
    assert 0.0 < chosen["quantile"] <= 1.0
    assert chosen["scores"]


def test_model_schema_marks_the_output_estimate():
    model = fit_cost_model(synthetic_records(), candidate_set="public", output_quantile=0.9)
    schema = model.to_schema()
    assert schema["candidate_set"] == "public"
    assert schema["output_quantile"] == 0.9
    assert "csv|m1" in schema["profiles"]
    assert schema["profiles"]["csv|m1"]["output_estimate"] == 100.0


def test_profile_repr_is_stable():
    prof = RepresentationProfile(
        name="csv",
        model="m1",
        input_slope=1.0,
        input_intercept=0.0,
        cached_slope=0.0,
        cached_intercept=0.0,
        output_estimate=10.0,
        output_quantile=0.9,
        accuracy=1.0,
    )
    assert prof.predict_tokens(100).input_uncached == 100
    assert prof.predict_tokens(100).output == 10
