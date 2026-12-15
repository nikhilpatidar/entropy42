"""Tests for the shared economics schema (Agent 3's canonical implementation).

Every fixture here is synthetic: no model is called and nothing is spent. The tests pin
the rules the site export and the offline reports both depend on -- three priced token
classes, null for a genuinely unknown class, a cost per correct answer that includes the
attempts which scored zero, and a ranking that never uses the combined token count.
"""

from __future__ import annotations

import pytest

from entropy42.evaluators.economics import (
    RELATIVE_PRICING,
    Attempt,
    EconomicsError,
    Pricing,
    TokenClasses,
    aggregate_attempts,
    cost_per_correct_answer,
    cost_usd,
    economics_record,
    rank_by_cost_per_correct,
)

PRICING = Pricing(
    input_uncached=3.0,
    input_cached=0.3,
    output=15.0,
    observed="2026-12-15",
    source="unit test vector",
)


def _pricing(**kw):
    base = dict(
        input_uncached=3.0,
        input_cached=0.3,
        output=15.0,
        observed="2026-12-15",
        source="unit test vector",
    )
    base.update(kw)
    return Pricing(**base)


# ---------------------------------------------------------------- pricing
def test_relative_pricing_is_the_published_vector():
    """The project's published cost model: input 1, cached 0.1x, output 5x."""
    assert RELATIVE_PRICING.input_uncached == 1.0
    assert RELATIVE_PRICING.input_cached == 0.1
    assert RELATIVE_PRICING.output == 5.0
    assert RELATIVE_PRICING.unit == "per_million_tokens"
    assert RELATIVE_PRICING.observed == "2026-12-13"
    assert "no vendor price is claimed" in RELATIVE_PRICING.source


def test_relative_pricing_is_not_labelled_as_dollars():
    """A ratio is not a dollar amount, and the record must not pretend it is one."""
    assert RELATIVE_PRICING.currency == "relative_units"


def test_pricing_requires_a_source():
    with pytest.raises(EconomicsError, match="source"):
        _pricing(source="")


def test_pricing_rejects_a_negative_price():
    with pytest.raises(EconomicsError, match=">= 0"):
        _pricing(output=-1.0)


def test_pricing_rejects_an_all_zero_vector():
    with pytest.raises(EconomicsError, match="positive price"):
        _pricing(input_uncached=0.0, input_cached=0.0, output=0.0)


def test_pricing_dict_has_the_schema_shape():
    d = PRICING.to_dict()
    assert set(d) == {
        "observed",
        "source",
        "currency",
        "unit",
        "input_uncached",
        "input_cached",
        "output",
        "basis",
    }
    assert d["input_uncached"] == 3.0 and d["input_cached"] == 0.3 and d["output"] == 15.0


# ---------------------------------------------------------------- token classes
def test_cached_input_is_split_out_and_never_counted_twice():
    tokens = TokenClasses.from_api(input_tokens=1000, output_tokens=200, cached_input_tokens=400)
    assert tokens.input_cached == 400
    assert tokens.input_uncached == 600
    assert tokens.total == 1200


def test_cached_input_larger_than_the_input_is_rejected():
    with pytest.raises(EconomicsError, match="subset"):
        TokenClasses.from_api(input_tokens=100, output_tokens=1, cached_input_tokens=500)


def test_an_unknown_class_is_none_and_not_zero():
    tokens = TokenClasses.from_api(input_tokens=None, output_tokens=None)
    assert tokens.input_uncached is None
    assert tokens.output is None
    assert tokens.total is None


def test_derived_total_tokens_is_null_when_a_class_is_null():
    tokens = TokenClasses(input_uncached=10, input_cached=None, output=5)
    assert tokens.total is None
    record = economics_record(model="m", pricing=PRICING, tokens=tokens)
    assert record["derived"]["total_tokens"] is None


def test_adding_an_unknown_class_keeps_the_sum_unknown():
    known = TokenClasses(10, 0, 5)
    unknown = TokenClasses(None, None, None, complete=False)
    assert (known + unknown).input_uncached is None
    assert (known + unknown).output is None


def test_unreported_usage_is_an_estimate_not_a_measurement():
    tokens = TokenClasses.from_api(
        input_tokens=100, output_tokens=20, cached_input_tokens=0, usage_reported=False
    )
    assert tokens.complete is False
    assert tokens.estimated is True
    assert tokens.to_dict()["estimated"] is True


# ---------------------------------------------------------------- cost
def test_each_class_is_priced_at_its_own_rate():
    tokens = TokenClasses(input_uncached=1_000_000, input_cached=1_000_000, output=1_000_000)
    cost = cost_usd(tokens, PRICING)
    assert cost["input_uncached"] == pytest.approx(3.0)
    assert cost["input_cached"] == pytest.approx(0.3)
    assert cost["output"] == pytest.approx(15.0)
    assert cost["total"] == pytest.approx(18.3)


def test_cost_is_never_derived_from_a_combined_token_count():
    """Two splits with the same total tokens price differently: that is the whole point."""
    a = TokenClasses(input_uncached=1_000_000, input_cached=0, output=1_000_000)
    b = TokenClasses(input_uncached=0, input_cached=1_000_000, output=1_000_000)
    assert a.total == b.total
    assert cost_usd(a, PRICING)["total"] != cost_usd(b, PRICING)["total"]


def test_an_unknown_class_makes_the_cost_unknown_not_zero():
    tokens = TokenClasses(input_uncached=None, input_cached=0, output=100)
    cost = cost_usd(tokens, PRICING)
    assert cost["input_uncached"] is None
    assert cost["total"] is None


def test_cost_per_correct_answer_is_none_when_nothing_was_correct():
    assert cost_per_correct_answer(1.23, 0) is None


def test_cost_per_correct_answer_divides_the_total_by_the_correct_answers():
    assert cost_per_correct_answer(1.0, 4) == pytest.approx(0.25)


# ---------------------------------------------------------------- attempts
def test_aggregate_attempts_counts_retries_and_failures_separately():
    attempts = [
        Attempt(ok=False, retry=False, usage_reported=False),
        Attempt(ok=True, retry=True, input_tokens=100, output_tokens=10, cached_input_tokens=40),
    ]
    tokens, totals = aggregate_attempts(attempts)
    assert totals.attempts == 2
    assert totals.retries == 1
    assert totals.failures == 1
    assert totals.attempts_without_usage == 1
    # The failed attempt's usage was never captured, so the class is unknown.
    assert tokens.output is None


def test_a_failed_attempt_with_reported_usage_is_still_charged():
    attempts = [
        Attempt(ok=False, input_tokens=500, output_tokens=50, cached_input_tokens=0),
        Attempt(ok=True, input_tokens=100, output_tokens=10, cached_input_tokens=0),
    ]
    tokens, totals = aggregate_attempts(attempts)
    assert totals.failures == 1
    assert tokens.input_uncached == 600
    assert tokens.output == 60


def test_the_record_carries_the_attempt_accounting():
    attempts = [
        Attempt(ok=False, usage_reported=False),
        Attempt(ok=True, input_tokens=100, output_tokens=10),
    ]
    tokens, totals = aggregate_attempts(attempts)
    record = economics_record(
        model="m",
        pricing=PRICING,
        tokens=tokens,
        correct_answers=1,
        attempts=totals.attempts,
        retries=totals.retries,
        failed_attempts=totals.failures,
        attempts_without_usage=totals.attempts_without_usage,
    )
    assert record["attempts"] == 2
    assert record["failed_attempts"] == 1
    assert record["attempts_without_usage"] == 1
    assert record["usage_complete"] is False
    assert record["correct"] is True


def test_a_complete_cell_reports_usage_complete():
    tokens, totals = aggregate_attempts([Attempt(ok=True, input_tokens=10, output_tokens=1)])
    record = economics_record(
        model="m",
        pricing=PRICING,
        tokens=tokens,
        correct_answers=1,
        attempts=totals.attempts,
        attempts_without_usage=totals.attempts_without_usage,
    )
    assert record["usage_complete"] is True
    assert record["cost_per_correct_answer"] == pytest.approx(record["cost_usd"]["total"])


# ---------------------------------------------------------------- ranking
def _record(model, cpc, correct=True, total_tokens=0):
    return {
        "model": model,
        "correct": correct,
        "cost_per_correct_answer": cpc,
        "derived": {"total_tokens": total_tokens},
    }


def test_ranking_never_uses_the_combined_token_count():
    """A token-hungry but accurate arm outranks a token-cheap but wrong one.

    The wrong arm has no cost per correct answer at all -- the schema leaves it null --
    so it sorts last even though it spent almost nothing.
    """
    records = [
        _record("many-tokens-accurate", 0.010, correct=True, total_tokens=10_000_000),
        _record("few-tokens-wrong", None, correct=False, total_tokens=100),
    ]
    ranked = rank_by_cost_per_correct(records)
    assert [r["model"] for r in ranked] == ["many-tokens-accurate", "few-tokens-wrong"]


def test_ranking_does_not_break_ties_on_the_token_count():
    """Equal cost per correct answer, different token counts: correctness breaks the tie."""
    records = [
        _record("cheap-tokens", 0.010, correct=True, total_tokens=100),
        _record("many-tokens", 0.010, correct=True, total_tokens=10_000_000),
    ]
    ranked = rank_by_cost_per_correct(records)
    # Both are correct and equally expensive per correct answer, so the model id decides;
    # the combined token count is not consulted.
    assert [r["model"] for r in ranked] == ["cheap-tokens", "many-tokens"]


def test_ranking_puts_an_unknown_cost_last():
    records = [_record("unknown", None), _record("known", 0.5)]
    ranked = rank_by_cost_per_correct(records)
    assert [r["model"] for r in ranked] == ["known", "unknown"]


def test_ranking_breaks_ties_by_correctness_then_model():
    records = [
        _record("b", 0.5, correct=False),
        _record("a", 0.5, correct=True),
    ]
    ranked = rank_by_cost_per_correct(records)
    assert [r["model"] for r in ranked] == ["a", "b"]


def test_ranking_ignores_the_billed_figure_even_when_it_reorders():
    """The billed basis must not rank, even where it would reverse the order.

    This is the real E24-Selection qwen case: on the billed basis the selector looks
    cheaper than OFFU V2 (0.00163 vs 0.00231) and on the every-trial-priced basis it does
    not (0.00344 vs 0.00340). Only the headline may decide.
    """
    records = [
        {
            "model": "selector",
            "cost_per_correct_answer": 0.0034353,
            "billed_cost_per_correct_answer": 0.0016258,
            "correct": True,
        },
        {
            "model": "offu_v2",
            "cost_per_correct_answer": 0.0034048,
            "billed_cost_per_correct_answer": 0.0023149,
            "correct": True,
        },
    ]
    ranked = rank_by_cost_per_correct(records)
    assert [r["model"] for r in ranked] == ["offu_v2", "selector"]


def test_ranking_puts_a_billed_figure_with_no_headline_last():
    """A record that carries only a billed figure has no rankable cost."""
    records = [
        {"model": "billed-only", "billed_cost_per_correct_answer": 0.001, "correct": True},
        {"model": "headline", "cost_per_correct_answer": 0.5, "correct": True},
    ]
    ranked = rank_by_cost_per_correct(records)
    assert [r["model"] for r in ranked] == ["headline", "billed-only"]
