"""Block-local representation: the container format, the per-block rule, and its assumptions.

The tests pin three things:

* a one-block plan is exactly the single-document selector (the block machinery adds nothing
  but a container);
* the assembled prompt is self-describing -- every block says which format it is in and which
  rows it covers, and carries its own legend;
* the sides of the plan that have never been measured (the output tokens and the accuracy of a
  mixed prompt) are *assumed*, and the plan says so in its schema.
"""

from __future__ import annotations

import pytest
from test_selector_v3_fixtures import FakeCounter, fit, make_doc, records_for

from entropy42.selector.blocks import (
    BlockChoice,
    assemble_block_payload,
    plan_blocks,
    split_rows,
)
from entropy42.selector.costmodel import RepresentationProfile
from entropy42.selector.decision import select_representation
from entropy42.selector.pricing import Pricing, TokenCounts, relative_regime


def a_model():
    """A model with one profile per representation, fitted on a synthetic corpus."""
    records = records_for("csv", payload_base=100, payload_step=10, output_tokens=10) + records_for(
        "offu_v2", payload_base=60, payload_step=6, output_tokens=40
    )
    return fit(records)


def a_choice(index: int, fmt: str, payload: str, legend: str) -> BlockChoice:
    return BlockChoice(
        index=index,
        first_row=index * 2,
        last_row=index * 2 + 2,
        n_rows=2,
        representation=fmt,
        payload=payload,
        legend=legend,
        payload_tokens=len(payload.split()),
        predicted_tokens=TokenCounts(input_uncached=10, input_cached=0, output=5),
        predicted_cost=0.5,
        accuracy_estimate=0.9,
    )


def test_split_rows_covers_every_row_exactly_once():
    ranges = split_rows(10, 3)
    assert ranges == [(0, 4), (4, 8), (8, 10)]
    covered = [row for start, stop in ranges for row in range(start, stop)]
    assert covered == list(range(10))


def test_split_rows_handles_degenerate_inputs():
    assert split_rows(0, 4) == []
    assert split_rows(-3, 4) == []
    with pytest.raises(ValueError):
        split_rows(10, 0)


def test_split_rows_never_makes_more_blocks_than_rows():
    assert split_rows(2, 5) == [(0, 1), (1, 2)]


def test_a_one_block_plan_is_the_single_document_selector():
    counter = FakeCounter()
    model = a_model()
    pricing = relative_regime(5.0)
    doc = make_doc(6)

    single = select_representation(doc, pricing, model, counter=counter)
    plan = plan_blocks(doc, pricing, model, n_blocks=1, counter=counter)

    assert plan.n_blocks == 1
    assert plan.blocks[0].representation == single.chosen
    # The one block carries the whole document, so its payload tokens are the document's.
    assert plan.blocks[0].payload_tokens == single.winner.payload_tokens


def test_the_per_block_rule_picks_the_cheapest_block_local_option():
    """Recompute the choice for each block and check the plan agrees."""
    counter = FakeCounter()
    model = a_model()
    pricing = relative_regime(5.0)
    doc = make_doc(8)
    plan = plan_blocks(doc, pricing, model, n_blocks=2, counter=counter)

    from entropy42.selector.candidates import candidate_names, encode_candidate
    from entropy42.selector.decision import payload_token_count

    for block in plan.blocks:
        chunk = doc[block.first_row : block.last_row]
        best_name = None
        best_score = None
        for name in candidate_names("public"):
            enc = encode_candidate(name, chunk, counter)
            if not enc.eligible:
                continue
            prof = model.profile(name, "")
            if prof is None:
                continue
            n = payload_token_count(enc.payload, enc.legend, counter)
            score = prof.predict_cost_per_correct(n, pricing)
            if best_score is None or score < best_score:
                best_name, best_score = name, score
        assert block.representation == best_name


def test_the_assembled_prompt_is_self_describing():
    blocks = (
        a_choice(0, "csv", "id,amount\n1,2", "Columns: id (integer), amount (integer)"),
        a_choice(1, "offu_v2", "R1 id|1|2", "R1 means a row"),
    )
    payload = assemble_block_payload(blocks)
    assert '<block index="0" rows="0-1" format="csv">' in payload
    assert '<block index="1" rows="2-3" format="offu_v2">' in payload
    assert payload.count("</block>") == 2
    # Each block carries its own legend, so no reader has to guess the format.
    assert "Columns: id (integer), amount (integer)" in payload
    assert "R1 means a row" in payload
    assert "id,amount" in payload


def test_the_plan_charges_for_its_own_container():
    counter = FakeCounter()
    model = a_model()
    plan = plan_blocks(make_doc(6), relative_regime(5.0), model, n_blocks=2, counter=counter)
    assert plan.container_tokens > 0
    assert plan.predicted_input == plan.payload_tokens + plan.container_tokens
    assert plan.payload_tokens == sum(b.payload_tokens for b in plan.blocks)


def test_the_unmeasured_sides_are_assumptions_and_say_so():
    counter = FakeCounter()
    model = a_model()
    plan = plan_blocks(make_doc(6), relative_regime(5.0), model, n_blocks=2, counter=counter)
    schema = plan.to_schema()
    assert schema["estimated"] is True
    assert any("maximum over the blocks" in a for a in schema["assumptions"])
    assert any("minimum over the blocks" in a for a in schema["assumptions"])
    # The conservative direction: the mixed prompt is never assumed to be cheaper or more
    # accurate than its blocks.
    assert plan.predicted_output == max(b.predicted_tokens.output for b in plan.blocks)
    assert plan.predicted_accuracy == min(b.accuracy_estimate for b in plan.blocks)
    assert plan.predicted_cost_per_correct == pytest.approx(
        plan.predicted_cost / plan.predicted_accuracy
    )


def test_a_plan_needs_a_table():
    model = a_model()
    with pytest.raises(TypeError):
        plan_blocks({"not": "a table"}, relative_regime(5.0), model, n_blocks=2, counter=FakeCounter())


def test_a_profile_predicts_its_own_tokens():
    prof = RepresentationProfile(
        name="csv",
        model="",
        input_slope=1.0,
        input_intercept=0.0,
        cached_slope=0.5,
        cached_intercept=0.0,
        output_estimate=7.0,
        output_quantile=0.9,
        accuracy=1.0,
    )
    tokens = prof.predict_tokens(100)
    assert tokens.input_uncached + tokens.input_cached == 100
    assert tokens.input_cached == 50
    assert tokens.output == 7
    pricing = Pricing(input_uncached=1.0, input_cached=0.1, output=5.0)
    assert prof.predict_cost(100, pricing) == pytest.approx((50 * 1.0 + 50 * 0.1 + 7 * 5.0) / 1e6)
