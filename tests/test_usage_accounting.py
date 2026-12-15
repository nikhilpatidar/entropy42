"""Tests for failed-attempt and retry usage accounting in the scoring path.

The rule under test: money is spent per *attempt*, not per trial. An attempt that
consumed tokens and then scored zero still belongs in the numerator of the cost per
correct answer, and a transport retry is a second bill that must be attributed separately
from the attempt that produced the answer.

Every fixture is synthetic -- a fake client that returns canned responses or raises a
canned exception. No model is called and nothing is spent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from entropy42.codecs.base import EncodeResult
from entropy42.datasets.synthetic import Dataset, Query
from entropy42.evaluators.comprehension import (
    Condition,
    Trial,
    paired_report,
    run_single,
    summarise,
)
from entropy42.evaluators.economics import Pricing

PRICING = Pricing(
    input_uncached=3.0,
    input_cached=0.3,
    output=15.0,
    observed="2026-12-15",
    source="unit test vector",
)


# ------------------------------------------------------------------ fixtures
@dataclass
class FakeResponse:
    text: str
    input_tokens: int
    output_tokens: int
    model: str = "fake-model"
    latency_ms: float = 1.0
    cached: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeLedger:
    usage: Any


@dataclass
class FakeClient:
    """A client that replays a scripted list of responses/exceptions."""

    name: str = "fake-model"
    script: list[Any] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    ledger: Any = None

    def complete(self, prompt: str, max_tokens: int = 64, temperature: float = 0.0) -> Any:
        self.calls.append(prompt)
        item = self.script[min(len(self.calls) - 1, len(self.script) - 1)]
        if isinstance(item, BaseException):
            raise item
        return item


class FakeCounter:
    def count(self, text: str) -> int:
        return len(text.split())


class UsageError(RuntimeError):
    """A provider error that carries the usage it burned."""

    def __init__(self, message: str, usage: dict[str, int] | None = None) -> None:
        super().__init__(message)
        self.usage = usage


DATASET = Dataset(
    name="synthetic-case",
    brief="synthetic",
    doc={"a": 1, "b": 2},
    queries=[Query(q="what is a?", answer="1", kind="exact")],
)
ENC = EncodeResult(payload="a,b\n1,2\n", legend="a,b: int")
COND = Condition(name="csv", codec="csv")


def _run(client: FakeClient, cond: Condition = COND) -> Trial:
    return run_single(client, DATASET, cond, DATASET.queries[0], FakeCounter(), ENC, max_tokens=160)


# ------------------------------------------------------------------ failed attempts
def test_a_failed_attempt_with_known_usage_is_priced():
    """The request reached the provider, so the failed attempt is a real bill."""
    client = FakeClient(script=[UsageError("provider error", {"input_tokens": 500, "output_tokens": 40})])
    trial = _run(client)
    assert trial.error
    assert trial.failed_attempts == 1
    assert trial.attempts == 1
    assert trial.failed_usage_known is True
    assert trial.failed_input_tokens == 500
    assert trial.failed_output_tokens == 40


def test_a_failed_attempt_without_usage_is_unknown_not_zero():
    """No usage means no number. It must never be recorded as zero tokens."""
    client = FakeClient(script=[RuntimeError("boom")])
    trial = _run(client)
    assert trial.failed_attempts == 1
    assert trial.failed_usage_known is False
    tokens = trial.token_classes()
    assert tokens.output is None
    assert tokens.input_uncached is None


def test_a_failed_attempt_still_counts_towards_the_cost_of_the_cell():
    """The failed attempt is in the numerator even though the cell scored it wrong."""
    client = FakeClient(script=[UsageError("provider error", {"input_tokens": 500, "output_tokens": 40})])
    trial = _run(client)
    record = trial.economics(PRICING)
    assert record["correct"] is False
    assert record["failed_attempts"] == 1
    assert record["attempts"] == 1
    # 500 uncached input + 40 output, priced per class.
    assert record["cost_usd"]["input_uncached"] == pytest.approx(500 * 3.0 / 1e6)
    assert record["cost_usd"]["output"] == pytest.approx(40 * 15.0 / 1e6)
    assert record["cost_per_correct_answer"] is None


def test_a_failed_attempt_without_usage_makes_the_cell_cost_unknown():
    client = FakeClient(script=[RuntimeError("boom")])
    record = _run(client).economics(PRICING)
    assert record["usage_complete"] is False
    assert record["attempts_without_usage"] == 1
    assert record["cost_usd"]["total"] is None
    assert record["cost_per_correct_answer"] is None


def test_a_pre_request_error_is_not_recorded_as_a_failed_attempt():
    """Nothing was sent, so nothing was billed: the error must propagate."""
    from entropy42.models.base import PreRequestError

    client = FakeClient(script=[PreRequestError("no credentials")])
    with pytest.raises(PreRequestError):
        _run(client)


# ------------------------------------------------------------------ tool follow-up
def test_the_tool_follow_up_usage_is_added_and_not_replaced():
    """Two calls, two bills. The second response must not overwrite the first's usage."""
    first = FakeResponse(
        text="CALL: decode\nI need the raw document.",
        input_tokens=1000,
        output_tokens=20,
        meta={"cached_input_tokens": 100},
    )
    second = FakeResponse(
        text="ANSWER: 1",
        input_tokens=3000,
        output_tokens=10,
        meta={"cached_input_tokens": 2500},
    )
    client = FakeClient(script=[first, second])
    trial = _run(client, Condition(name="csv_assisted", codec="csv", allow_tools=True))
    assert trial.tool_calls == 1
    assert trial.attempts == 2
    assert trial.input_tokens == 4000
    assert trial.output_tokens == 30
    assert trial.cached_input_tokens == 2600


def test_the_tool_follow_up_keeps_the_first_call_s_input_out_of_the_uncached_class():
    first = FakeResponse(text="CALL: decode", input_tokens=1000, output_tokens=20)
    second = FakeResponse(text="ANSWER: 1", input_tokens=3000, output_tokens=10)
    client = FakeClient(script=[first, second])
    trial = _run(client, Condition(name="csv_assisted", codec="csv", allow_tools=True))
    tokens = trial.token_classes()
    assert tokens.input_uncached == 4000
    assert tokens.output == 30


# ------------------------------------------------------------------ retries
def test_a_transport_retry_is_attributed_separately_from_the_scored_attempt():
    """The retry is a second bill; it is reported on its own line, not folded in."""

    class Usage:
        retries = 0

    class Ledger:
        usage = Usage()

    class RetryingClient(FakeClient):
        def complete(self, prompt: str, max_tokens: int = 64, temperature: float = 0.0) -> Any:
            self.ledger.usage.retries += 2  # two transport retries inside the adapter
            return super().complete(prompt, max_tokens=max_tokens, temperature=temperature)

    client = RetryingClient(script=[FakeResponse(text="ANSWER: 1", input_tokens=100, output_tokens=5)])
    client.ledger = Ledger()
    trial = _run(client)
    assert trial.retries == 2
    assert trial.attempts == 1
    record = trial.economics(PRICING)
    assert record["retries"] == 2
    assert record["attempts"] == 1


def test_a_retry_delta_is_measured_across_the_call_not_counted_from_zero():
    class Usage:
        retries = 5

    class Ledger:
        usage = Usage()

    client = FakeClient(script=[FakeResponse(text="ANSWER: 1", input_tokens=100, output_tokens=5)])
    client.ledger = Ledger()
    trial = _run(client)
    # The ledger already counted 5 retries before this call; the trial consumed none.
    assert trial.retries == 0


# ------------------------------------------------------------------ summarise
def _trial(**kw) -> Trial:
    base = dict(
        dataset="case-1",
        condition="csv",
        question="q1",
        expected="1",
        kind="exact",
        answer_text="ANSWER: 1",
        correct=True,
        parse_failure=False,
        prompt_tokens=100,
        input_tokens=1000,
        output_tokens=50,
        cached_input_tokens=0,
        latency_ms=1.0,
        model="m",
    )
    base.update(kw)
    return Trial(**base)


def test_the_summary_cost_per_correct_includes_the_failed_attempt():
    """One correct trial and one expensive failure: the failure stays in the numerator."""
    trials = [
        _trial(input_tokens=1000, output_tokens=50),
        _trial(
            correct=False,
            error="RuntimeError: boom",
            answer_text="",
            input_tokens=0,
            output_tokens=0,
            failed_attempts=1,
            failed_input_tokens=5000,
            failed_output_tokens=500,
        ),
    ]
    summary = summarise(trials, PRICING)
    assert len(summary) == 1
    row = summary[0]
    record = row["economics"]
    assert record["attempts"] == 2
    assert record["failed_attempts"] == 1
    assert record["correct"] == 1
    # The measured spend covers both the scored attempt and the failed one.
    assert record["cost_usd"]["input_uncached"] == pytest.approx(6000 * 3.0 / 1e6)
    assert record["cost_usd"]["output"] == pytest.approx(550 * 15.0 / 1e6)
    assert record["cost_per_correct_answer"] == pytest.approx(record["cost_usd"]["total"])


def test_the_summary_groups_by_model_and_condition():
    trials = [
        _trial(model="a", condition="csv"),
        _trial(model="a", condition="offu"),
        _trial(model="b", condition="csv"),
    ]
    summary = summarise(trials, PRICING)
    assert {(r["model"], r["condition"]) for r in summary} == {
        ("a", "csv"),
        ("a", "offu"),
        ("b", "csv"),
    }


def test_the_summary_counts_a_truncated_answer_as_an_end_to_end_failure():
    trials = [_trial(correct=True, truncated=True)]
    record = summarise(trials, PRICING)[0]["economics"]
    assert record["correct"] is False
    assert record["cost_per_correct_answer"] is None


def test_the_summary_exposes_the_economics_record_and_keeps_the_compatibility_field():
    trials = [_trial()]
    row = summarise(trials, PRICING)[0]
    assert row["economics"]["cost_per_correct_answer"] is not None
    assert row["cost_per_correct_prompt_tokens"] == 100.0


def test_the_default_pricing_is_the_relative_vector():
    row = summarise([_trial()])[0]
    assert row["economics"]["pricing"]["currency"] == "relative_units"
    assert row["economics"]["pricing"]["input_uncached"] == 1.0


def test_every_economics_record_carries_a_visible_basis_marker():
    """No cost figure ships without saying which basis produced it."""
    row = summarise([_trial()], PRICING)[0]
    basis = row["economics"]["basis"]
    assert "every-trial-priced" in basis
    assert "only basis that may be used to rank arms" in basis
    assert "never ranks" in basis


# ------------------------------------------------------------------ paired report
def test_the_paired_report_keeps_failed_trials_in_the_pairing():
    """A trial that errored counts as not correct; it must not vanish from the pair."""
    trials = [
        _trial(condition="csv", question="q1", correct=True),
        _trial(condition="csv", question="q2", correct=True),
        _trial(condition="csv", question="q3", correct=True),
        _trial(condition="offu", question="q1", correct=True),
        _trial(
            condition="offu",
            question="q2",
            correct=False,
            error="RuntimeError: boom",
            answer_text="",
        ),
        _trial(condition="offu", question="q3", correct=True),
    ]
    report = paired_report(trials, baseline="csv")
    assert len(report) == 1
    row = report[0]
    assert row["n_pairs"] == 3
    assert row["errors_a"] == 1
    assert row["accuracy_diff"] == pytest.approx(-1 / 3, abs=1e-4)
    assert row["n_completed_pairs"] == 2


def test_the_paired_report_reports_the_conditional_figure_separately():
    trials = [
        _trial(condition="csv", question="q1", correct=True),
        _trial(condition="csv", question="q2", correct=True),
        _trial(condition="csv", question="q3", correct=True),
        _trial(condition="offu", question="q1", correct=True),
        _trial(
            condition="offu",
            question="q2",
            correct=False,
            error="RuntimeError: boom",
            answer_text="",
        ),
        _trial(condition="offu", question="q3", correct=True),
    ]
    row = paired_report(trials, baseline="csv")[0]
    # End to end: the failure counts against the arm, so the arm is one third behind.
    assert row["accuracy_diff"] == pytest.approx(-1 / 3, abs=1e-4)
    # Conditional on both arms completing: the two surviving pairs are both correct.
    assert row["n_completed_pairs"] == 2
    assert row["accuracy_diff_conditional"] == pytest.approx(0.0, abs=1e-4)


def test_the_paired_report_leaves_the_conditional_figure_null_when_too_few_pairs_survive():
    trials = [
        _trial(condition="csv", question="q1", correct=True),
        _trial(condition="csv", question="q2", correct=True),
        _trial(condition="offu", question="q1", correct=True),
        _trial(
            condition="offu",
            question="q2",
            correct=False,
            error="RuntimeError: boom",
            answer_text="",
        ),
    ]
    row = paired_report(trials, baseline="csv")[0]
    assert row["n_completed_pairs"] == 1
    assert row["accuracy_diff_conditional"] is None
    assert row["diff_ci95_conditional"] is None


def test_the_paired_report_adjusts_the_p_values_for_multiplicity():
    trials = []
    for cond in ("offu", "cic"):
        for i in range(6):
            trials.append(_trial(condition="csv", question=f"q{i}", correct=True))
            trials.append(
                _trial(
                    condition=cond,
                    question=f"q{i}",
                    correct=(i % 3 == 0),
                )
            )
    report = paired_report(trials, baseline="csv")
    assert len(report) == 2
    for row in report:
        assert row["n_comparisons"] == 2
        assert row["mcnemar_p_holm"] is not None
        assert row["mcnemar_p_holm"] >= row["mcnemar_p"]


def test_the_paired_report_needs_at_least_two_pairs():
    trials = [
        _trial(condition="csv", question="q1"),
        _trial(condition="offu", question="q1"),
    ]
    assert paired_report(trials, baseline="csv") == []


def test_the_paired_report_reports_an_unknown_baseline_as_empty():
    assert paired_report([_trial(condition="offu")], baseline="csv") == []
