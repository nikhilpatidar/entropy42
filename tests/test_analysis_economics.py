"""Tests for the economics layer of the offline analysis.

The economics records produced by ``scripts/analysis`` follow the contract in
``agent-briefs/shared-economics-schema.md``.  These tests pin the parts of that
contract that a future edit could quietly break: the three token classes, the
per-class dollars, the null-not-zero rule for a class the records do not carry,
the bounds that a null figure must carry, and the rule that nothing is ranked by
a combined token count.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from analysis.analysis import (
    GroupSummary,
    economics_record,
    rank_by_cost,
    summarise_experiment,
)
from analysis.pricing import REPOSITORY_PRICING, Pricing
from analysis.records import (
    EXPERIMENTS_BY_NAME,
    attribute_attempts,
    build_prompt_index,
    load_attempt_log,
    load_trials,
)

#: The keys the shared schema requires in every economics record.
REQUIRED_KEYS = {
    "model",
    "experiment",
    "representation",
    "pricing",
    "tokens",
    "derived",
    "cost_usd",
    "bounds",
    "usage_complete",
    "attempts_without_usage",
    "correct",
    "attempts",
    "cost_per_correct_answer",
    "estimated",
}

TOKEN_CLASSES = ("input_uncached", "input_cached", "output")


def build_records() -> list[dict]:
    """One economics record per (experiment, model, representation) cell."""
    records = []
    for name, spec in EXPERIMENTS_BY_NAME.items():
        trials = load_trials(spec)
        index = build_prompt_index(spec)
        log = load_attempt_log(ROOT / spec.attempts if spec.attempts else None)
        attribution = None
        if log is not None and index is not None:
            attribution = attribute_attempts(spec, index, log, trials)
        for summary in summarise_experiment(trials, attribution):
            records.append(economics_record(summary, REPOSITORY_PRICING))
    return records


def test_every_record_has_the_schema_keys() -> None:
    records = build_records()
    assert records
    for record in records:
        assert REQUIRED_KEYS <= set(record), record["representation"]
        assert set(record["tokens"]) == set(TOKEN_CLASSES)
        assert set(record["cost_usd"]) == set(TOKEN_CLASSES) | {"total"}
        assert set(record["bounds"]["cost_usd"]) == {"lower", "upper"}
        assert set(record["bounds"]["cost_per_correct_answer"]) == {"lower", "upper"}


def test_the_pricing_block_states_the_regime_and_its_date() -> None:
    for record in build_records():
        pricing = record["pricing"]
        assert pricing["observed"] == REPOSITORY_PRICING.observed
        assert pricing["unit"] == "per_million_tokens"
        assert pricing["currency"] == REPOSITORY_PRICING.currency
        assert pricing["basis"]
        assert pricing["input_uncached"] == REPOSITORY_PRICING.input_uncached
        assert pricing["input_cached"] == REPOSITORY_PRICING.input_cached
        assert pricing["output"] == REPOSITORY_PRICING.output
        # The cached price is the repository's 0.1x ratio, not a quote, and says so.
        assert "input_cached" in pricing["estimated_fields"]


def test_dollars_are_computed_class_by_class_from_the_token_counts() -> None:
    pricing = REPOSITORY_PRICING
    for record in build_records():
        for cls in TOKEN_CLASSES:
            tokens = record["tokens"][cls]
            cost = record["cost_usd"][cls]
            if tokens is None:
                assert cost is None, (record["representation"], cls)
                continue
            expected = tokens * getattr(pricing, cls) / 1e6
            assert abs(cost - expected) < 1e-9, (record["representation"], cls)


def test_the_total_is_the_sum_of_the_classes_and_is_null_when_a_class_is_null() -> None:
    for record in build_records():
        classes = [record["cost_usd"][cls] for cls in TOKEN_CLASSES]
        if any(value is None for value in classes):
            assert record["cost_usd"]["total"] is None
            assert record["derived"]["total_tokens"] is None
        else:
            assert record["cost_usd"]["total"] == sum(classes)
            tokens = [record["tokens"][cls] for cls in TOKEN_CLASSES]
            assert record["derived"]["total_tokens"] == sum(tokens)


def test_an_unknown_class_is_null_and_never_zero() -> None:
    """The four stores with no cache breakdown report a null cached class."""
    without = {"e20-main-v1", "e21-v1", "e22-v1", "e23-v1"}
    for record in build_records():
        if record["experiment"] in without:
            assert record["tokens"]["input_cached"] is None
            assert record["cost_usd"]["input_cached"] is None
            assert record["cost_usd"]["total"] is None
            assert record["derived"]["total_tokens"] is None
            assert record["cost_per_correct_answer"] is None
        else:
            assert record["tokens"]["input_cached"] is not None


def test_a_null_figure_always_carries_bounds() -> None:
    for record in build_records():
        bounds = record["bounds"]
        if record["cost_usd"]["total"] is None or record["cost_per_correct_answer"] is None:
            assert bounds["applies"] is True
            assert bounds["basis"]
            assert bounds["estimated"] is True
            lower = bounds["cost_usd"]["lower"]
            upper = bounds["cost_usd"]["upper"]
            assert lower is not None
            assert upper is not None
            assert upper >= lower
            if record["correct"]:
                assert bounds["cost_per_correct_answer"]["lower"] == lower / record["correct"]
                assert bounds["cost_per_correct_answer"]["upper"] == upper / record["correct"]


def test_cost_per_correct_answer_is_the_total_cost_over_the_correct_answers() -> None:
    for record in build_records():
        correct = record["correct"]
        if record["cost_usd"]["total"] is None or correct == 0:
            assert record["cost_per_correct_answer"] is None
            continue
        assert record["cost_per_correct_answer"] == record["cost_usd"]["total"] / correct
        assert record["cost_per_correct_answer_marker"] in {">=", "="}


def test_a_cell_with_a_failed_attempt_is_not_presented_as_exact() -> None:
    """A failed attempt burned tokens the relay did not report, so the figure is a bound."""
    seen_incomplete = False
    for record in build_records():
        if record["attempts_without_usage"]:
            seen_incomplete = True
            assert record["usage_complete"] is False
            if record["cost_per_correct_answer"] is not None:
                assert record["cost_per_correct_answer_marker"] == ">="
                assert record["estimated"] is True
        else:
            assert record["usage_complete"] is True
    assert seen_incomplete


def test_the_records_cite_their_source_and_row_count() -> None:
    for record in build_records():
        provenance = record["provenance"]
        assert provenance["trial_store"].endswith(".trials.jsonl")
        assert provenance["rows"] > 0
        assert provenance["script"] == "scripts/analysis/run_analysis.py"


def test_nothing_is_ranked_by_a_combined_token_count() -> None:
    """A cell that sends many tokens but is cheap is not ranked last."""
    many_tokens = GroupSummary(
        experiment="x",
        model="m",
        representation="many_tokens",
        n_trials=2,
        n_e2e=2,
        input_tokens=2_000_000,
        cached_input_tokens=2_000_000,
        output_tokens=100,
    )
    few_tokens = GroupSummary(
        experiment="x",
        model="m",
        representation="few_tokens",
        n_trials=2,
        n_e2e=2,
        input_tokens=100,
        cached_input_tokens=0,
        output_tokens=1_000_000,
    )
    ranked = rank_by_cost([few_tokens, many_tokens], REPOSITORY_PRICING)
    assert [summary.representation for summary, _ in ranked] == ["many_tokens", "few_tokens"]
    # ... even though the combined token count says the opposite.
    assert (many_tokens.input_tokens + many_tokens.output_tokens) > (
        few_tokens.input_tokens + few_tokens.output_tokens
    )


def test_the_ranking_is_by_cost_then_by_correctness() -> None:
    first = GroupSummary(
        experiment="x", model="m", representation="a", n_trials=4, n_e2e=4,
        input_tokens=1000, cached_input_tokens=0, output_tokens=100,
    )
    second = GroupSummary(
        experiment="x", model="m", representation="b", n_trials=4, n_e2e=2,
        input_tokens=1000, cached_input_tokens=0, output_tokens=100,
    )
    ranked = rank_by_cost([second, first], REPOSITORY_PRICING)
    assert [summary.representation for summary, _ in ranked] == ["a", "b"]


def test_the_price_formula_matches_the_hand_calculation() -> None:
    pricing = Pricing(
        observed="2026-12-10",
        source="test",
        currency="USD",
        unit="per_million_tokens",
        input_uncached=15.0,
        input_cached=1.5,
        output=75.0,
    )
    assert pricing.cost(1_000_000, 0, 0) == 15.0
    assert pricing.cost(0, 1_000_000, 0) == 1.5
    assert pricing.cost(0, 0, 1_000_000) == 75.0
    assert pricing.cost(500_000, 500_000, 1_000_000) == 7.5 + 0.75 + 75.0


def test_the_relative_vector_agrees_with_the_canonical_definition() -> None:
    """The relative vector must be the one the scoring path publishes.

    ``entropy42.evaluators.economics`` is the canonical definition of the price
    vector (shared schema rule 10).  When that module is present in the tree the
    analysis must use its numbers verbatim; when it is absent the analysis falls
    back to a mirror of it, and this test is the only thing that would notice the
    mirror drifting away from the original.
    """
    from analysis.pricing import CANONICAL_RELATIVE_PRICING, RELATIVE_PRICING

    if CANONICAL_RELATIVE_PRICING is None:
        pytest.skip("entropy42.evaluators.economics is not in this tree")
    assert RELATIVE_PRICING.input_uncached == CANONICAL_RELATIVE_PRICING.input_uncached
    assert RELATIVE_PRICING.input_cached == CANONICAL_RELATIVE_PRICING.input_cached
    assert RELATIVE_PRICING.output == CANONICAL_RELATIVE_PRICING.output
    assert RELATIVE_PRICING.currency == CANONICAL_RELATIVE_PRICING.currency
    assert RELATIVE_PRICING.unit == CANONICAL_RELATIVE_PRICING.unit
    assert RELATIVE_PRICING.observed == CANONICAL_RELATIVE_PRICING.observed


def test_the_published_ood_numbers_are_reproduced() -> None:
    """The relative-regime figures must agree with reports/OOD_V1.md."""
    from analysis.analysis import relative_cost_per_correct

    spec = EXPERIMENTS_BY_NAME["ood-v1"]
    trials = load_trials(spec)
    summaries = summarise_experiment(trials)
    published = {
        ("deepseek-v4.1-flash-1017", "csv"): 0.0056,
        ("deepseek-v4.1-flash-1017", "json"): 0.0078,
        ("deepseek-v4.1-flash-1017", "offu_v2"): 0.0066,
        ("deepseek-v4.1-flash-1017", "toon"): 0.0053,
        ("deepseek-v4.1-flash-1017", "row_template"): 0.0062,
        ("deepseek-v4.1-flash-1017", "group_defaults"): 0.0070,
        ("qwen3.8-flash", "csv"): 0.0055,
        ("qwen3.8-flash", "json"): 0.0073,
        ("qwen3.8-flash", "offu_v2"): 0.0064,
        ("qwen3.8-flash", "toon"): 0.0051,
        ("qwen3.8-flash", "row_template"): 0.0067,
        ("qwen3.8-flash", "group_defaults"): 0.0071,
    }
    for summary in summaries:
        key = (summary.model, summary.representation)
        if key in published:
            value = relative_cost_per_correct(summary, 5.0)
            assert value is not None
            assert abs(value - published[key]) < 5e-5, key


def test_the_exported_records_are_json_serialisable_and_schema_shaped() -> None:
    from analysis.run_analysis import Context, build_json

    ctx = Context(ROOT)
    payload = build_json(ctx)
    text = json.dumps(payload)
    assert "input_uncached" in text
    assert payload["pricing"]["currency"] == "relative_units"
    assert payload["pricing"]["basis"]
    assert len(payload["records"]) == len(build_records())


def test_the_committed_report_totals_are_not_stale() -> None:
    """The report's totals must still be the numbers the records give.

    A checked-in report that has drifted away from the records is the one
    failure an offline analysis cannot detect on its own, so the totals row of
    every experiment and the whole-set figure are recomputed here and looked
    for in the committed text.
    """
    from analysis.run_analysis import Context

    ctx = Context(ROOT)
    text = (ROOT / "reports/ECONOMICS_ANALYSIS.md").read_text()
    measured = 0.0
    for spec in EXPERIMENTS_BY_NAME.values():
        records = [economics_record(s, REPOSITORY_PRICING) for s in ctx.summaries_for(spec.name)]
        lower = sum(r["bounds"]["cost_usd"]["lower"] for r in records)
        upper = sum(r["bounds"]["cost_usd"]["upper"] for r in records)
        measured += lower
        row = f"| {spec.name} | {len(records)} | {lower:,.4f} | {upper:,.4f} |"
        assert row in text, spec.name
    assert f"**${measured:,.2f}**" in text
