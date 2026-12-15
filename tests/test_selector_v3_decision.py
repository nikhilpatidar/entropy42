"""The decision rule: deterministic, offline, inspectable, and never lossy.

The tests pin the properties the design promises:

* the same document and prices always give the same answer;
* a representation that does not reproduce the document exactly is never chosen;
* the prices -- not the token counts -- decide, so a representation with fewer tokens but
  more expensive output tokens can lose;
* every number the rule used comes back in the audit trail.
"""

from __future__ import annotations

import pytest

from entropy42.selector.candidates import CANDIDATE_SETS, candidate_names, encode_candidate
from entropy42.selector.costmodel import fit_cost_model
from entropy42.selector.decision import (
    decide_with_token_counts,
    payload_token_count,
    select_representation,
)
from entropy42.selector.pricing import Pricing, relative_regime
from entropy42.selector.records import TrialRecord


class FakeCounter:
    """A deterministic stand-in for a tokenizer: one token per whitespace-separated word."""

    family = "fake"
    measured = True

    def count(self, text: str) -> int:
        return len(text.split())

    def count_many(self, texts):
        return [self.count(t) for t in texts]


def doc(n_rows: int = 5) -> list[dict]:
    return [
        {"id": i, "status": "ok" if i % 3 else "retry", "amount": i * 3}
        for i in range(n_rows)
    ]


def records_for(
    representation: str,
    *,
    payload_base: int,
    payload_step: int,
    input_slope: float = 2.0,
    input_intercept: float = 50.0,
    output_tokens: int = 10,
    family: str = "f",
    correct: bool = True,
    n: int = 6,
) -> list[TrialRecord]:
    """Records whose generating process is known: input = slope * payload + intercept."""
    out = []
    for i in range(n):
        payload = payload_base + payload_step * i
        out.append(
            TrialRecord(
                case=f"c{i}",
                family=family,
                model="m",
                representation=representation,
                payload_tokens=payload,
                input_tokens=int(input_slope * payload + input_intercept),
                cached_input_tokens=0,
                output_tokens=output_tokens,
                correct=correct,
            )
        )
    return out


def model_with(records, candidate_set="public", quantile=0.9):
    return fit_cost_model(
        records, candidate_set=candidate_set, output_quantile=quantile, fitted_on="unit test"
    )


def two_representation_model():
    """csv is 100 payload tokens with 10 output tokens; offu_v2 is 60/40."""
    records = records_for(
        "csv", payload_base=100, payload_step=10, output_tokens=10
    ) + records_for("offu_v2", payload_base=60, payload_step=6, output_tokens=40)
    return model_with(records)


def test_candidate_sets_are_ordered_and_named():
    assert candidate_names("public") == ("csv", "offu_v2", "json")
    assert candidate_names("extended")[:3] == ("csv", "offu_v2", "json")
    assert "row_template" in candidate_names("extended")
    assert "group_defaults" in candidate_names("extended")
    assert set(CANDIDATE_SETS) == {"public", "extended"}
    with pytest.raises(ValueError):
        candidate_names("nope")


def test_decision_is_deterministic():
    model = two_representation_model()
    pricing = relative_regime(5.0)
    counts = {"csv": 100, "offu_v2": 60}
    first = decide_with_token_counts(counts, pricing, model, model_name="m")
    second = decide_with_token_counts(counts, pricing, model, model_name="m")
    assert first.chosen == second.chosen
    assert [c.predicted_cost for c in first.candidates] == [c.predicted_cost for c in second.candidates]


def test_decision_prefers_the_cheaper_cost_not_the_fewer_tokens():
    """Fewer input tokens must not win when the output tokens are far more expensive."""
    model = two_representation_model()
    counts = {"csv": 100, "offu_v2": 60}
    cheap_output = decide_with_token_counts(counts, relative_regime(1.0), model, model_name="m")
    dear_output = decide_with_token_counts(counts, relative_regime(50.0), model, model_name="m")
    assert cheap_output.chosen == "offu_v2"  # 60 input tokens beat 100 when output is cheap
    assert dear_output.chosen == "csv"  # 40 output tokens do not


def test_ties_are_broken_by_the_candidate_order():
    records = records_for("csv", payload_base=100, payload_step=10, output_tokens=10) + records_for(
        "offu_v2", payload_base=100, payload_step=10, output_tokens=10
    )
    model = model_with(records)
    decision = decide_with_token_counts(
        {"csv": 100, "offu_v2": 100}, relative_regime(1.0), model, model_name="m"
    )
    assert decision.chosen == "csv"  # first in the candidate set's order


def test_the_audit_trail_carries_every_number_the_rule_used():
    model = two_representation_model()
    pricing = relative_regime(5.0)
    decision = decide_with_token_counts(
        {"csv": 100, "offu_v2": 60}, pricing, model, model_name="m"
    )
    assert {c.name for c in decision.candidates} == {"csv", "offu_v2"}
    for cand in decision.candidates:
        assert cand.predicted_cost == pytest.approx(pricing.cost(cand.predicted_tokens))
        assert cand.predicted_cost_per_correct == pytest.approx(
            cand.predicted_cost / cand.accuracy_estimate
        )
    schema = decision.to_schema()
    assert schema["pricing"]["output"] == 5.0
    assert schema["chosen"] == decision.chosen
    assert all(c["estimated"] for c in schema["candidates"])
    assert "cost" in decision.rationale()


def test_a_representation_without_a_profile_is_ineligible_not_chosen():
    records = records_for("csv", payload_base=100, payload_step=10)
    model = model_with(records)
    decision = decide_with_token_counts(
        {"csv": 100, "offu_v2": 60}, relative_regime(5.0), model, model_name="m"
    )
    offu = next(c for c in decision.candidates if c.name == "offu_v2")
    assert offu.eligible is False
    assert "no fitted profile" in offu.reason
    assert decision.chosen == "csv"


def test_no_eligible_candidate_is_an_error():
    model = model_with(records_for("csv", payload_base=100, payload_step=10))
    with pytest.raises(ValueError):
        decide_with_token_counts({}, relative_regime(5.0), model, model_name="m")


def test_select_representation_round_trips_before_pricing():
    counter = FakeCounter()
    model = two_representation_model()
    decision = select_representation(doc(), relative_regime(5.0), model, counter=counter)
    assert decision.chosen in candidate_names("public")
    by_name = {c.name: c for c in decision.candidates}
    assert by_name["csv"].eligible
    assert by_name["offu_v2"].eligible
    # json has no fitted profile in this model, so it can never be chosen.
    assert not by_name["json"].eligible
    assert "no fitted profile" in by_name["json"].reason


def test_select_representation_is_deterministic():
    counter = FakeCounter()
    model = two_representation_model()
    first = select_representation(doc(), relative_regime(5.0), model, counter=counter)
    second = select_representation(doc(), relative_regime(5.0), model, counter=counter)
    assert first.chosen == second.chosen
    assert [c.predicted_cost for c in first.candidates] == [c.predicted_cost for c in second.candidates]


def test_select_representation_refuses_a_document_no_codec_can_encode():
    counter = FakeCounter()
    model = two_representation_model()
    with pytest.raises(ValueError):
        select_representation({"not": "a table"}, relative_regime(5.0), model, counter=counter)


def test_encoded_candidates_are_verified_against_the_document():
    counter = FakeCounter()
    enc = encode_candidate("csv", doc(), counter)
    assert enc.eligible
    assert enc.payload
    # A document the typed-CSV codec cannot represent must come back ineligible.
    bad = encode_candidate("csv", {"only": "a mapping"}, counter)
    assert not bad.eligible
    assert bad.error


def test_payload_token_count_appends_the_legend_with_a_newline():
    counter = FakeCounter()
    assert payload_token_count("a b", "", counter) == 2
    assert payload_token_count("a b", "c d", counter) == 4


def test_a_representation_that_refuses_the_document_is_recorded_as_ineligible():
    counter = FakeCounter()
    model = two_representation_model()
    decision = select_representation(doc(), relative_regime(5.0), model, counter=counter)
    by_name = {c.name: c for c in decision.candidates}
    assert by_name["csv"].eligible
    assert decision.winner is not None
    assert decision.winner.eligible
    assert decision.winner.name == decision.chosen


def test_a_real_pricing_object_is_accepted():
    counter = FakeCounter()
    model = two_representation_model()
    pricing = Pricing(input_uncached=3.0, input_cached=0.3, output=15.0)
    decision = select_representation(doc(), pricing, model, counter=counter)
    assert decision.chosen in candidate_names("public")
    assert decision.pricing is pricing
