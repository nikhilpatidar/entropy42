"""Tests for the offline re-accounting of recorded stores.

The recorded stores are the raw material of the published cost tables, and they are
imperfect in three specific ways: a trial that failed after the provider answered still
cost money but its row says ``input_tokens: 0``; a retried attempt is a second bill; and
a trial served from the response cache repeats an earlier row's usage without being
billed for it.

These tests build synthetic stores with exactly those defects and check that the
re-accounting separates measured spend from nominal spend, reports an unknown class as
null rather than zero, and states the bounds instead of inventing the missing usage.

No recorded store is read or written by these tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from entropy42.evaluators.economics import Pricing
from entropy42.experiments.accounting import (
    NULL_CAUSE_LABELS,
    STORES_WITHOUT_CACHE_BREAKDOWN,
    account_store,
    arm_of,
    failed_attempts_of,
    is_end_to_end_success,
    request_signature,
)

PRICING = Pricing(
    input_uncached=3.0,
    input_cached=0.3,
    output=15.0,
    observed="2026-12-15",
    source="unit test vector",
)


def _trial(**kw):
    row = {
        "trial_id": "model|case-1|csv",
        "model": "model",
        "dataset": "ds",
        "condition": "csv",
        "correct": True,
        "parse_failure": False,
        "prompt_tokens": 100,
        "cached_input_tokens": 0,
        "input_tokens": 1000,
        "output_tokens": 50,
        "truncated": False,
        "error": "",
    }
    row.update(kw)
    return row


def _attempt(aid: str, *, retry: bool = False, max_tokens: int = 4096):
    return {
        "kind": "attempt",
        "attempt_id": aid,
        "model": "model",
        "retry": retry,
        "max_tokens": max_tokens,
    }


def _outcome(aid: str, *, ok: bool = True, inp: int = 0, out: int = 0, cached: int = 0):
    return {
        "kind": "outcome",
        "attempt_id": aid,
        "ok": ok,
        "input_tokens": inp,
        "output_tokens": out,
        "cached_input_tokens": cached,
        "error": None if ok else "boom",
    }


def _write(tmp_path: Path, name: str, rows: list[dict]) -> Path:
    path = tmp_path / name
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


# ------------------------------------------------------------------ helpers
def test_the_end_to_end_success_needs_no_truncation_and_no_error():
    assert is_end_to_end_success(_trial())
    assert not is_end_to_end_success(_trial(truncated=True))
    assert not is_end_to_end_success(_trial(error="boom"))
    assert not is_end_to_end_success(_trial(correct=False))


def test_the_arm_is_the_last_field_of_the_trial_id():
    assert arm_of(_trial(trial_id="model|case-1|offu")) == "offu"
    assert arm_of(_trial(trial_id="model|case-1|offu", policy="rp-v1")) == "rp-v1|offu"


def test_the_failed_attempt_count_comes_from_the_error_text():
    assert failed_attempts_of(_trial(error="RuntimeError: call failed after 3 attempts")) == 3
    assert failed_attempts_of(_trial(error="ValueError: schema")) == 1


def test_the_request_signature_identifies_the_same_request():
    a = _trial()
    b = _trial()
    assert request_signature(a) == request_signature(b)
    assert request_signature(_trial(input_tokens=999)) != request_signature(a)


# ------------------------------------------------------------------ the re-accounting
def test_the_billed_tokens_come_from_the_attempt_log_not_the_store(tmp_path):
    """The store repeats the usage of a cached row; the log says what was really billed."""
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv", input_tokens=1000, output_tokens=50),
            # A second row for the same request: the response cache served it.
            _trial(trial_id="model|c2|csv", input_tokens=1000, output_tokens=50),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    assert acc.trials == 2
    assert acc.cache_hit_trials == 1
    assert acc.billed_input_tokens == 1000
    assert acc.billed_output_tokens == 50
    # The measured spend excludes the cached row ...
    assert acc.store_input_tokens == 1000
    # ... while the store's raw totals repeat it. The difference is the published
    # overstatement.
    assert acc.store_nominal_input_tokens == 2000
    assert acc.store_nominal_output_tokens == 100


def test_a_cache_hit_row_is_excluded_from_the_cell_totals(tmp_path):
    """A cell's cost must not include the nominal usage of a cached row."""
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv", input_tokens=1000, output_tokens=50),
            _trial(trial_id="model|c2|csv", input_tokens=1000, output_tokens=50),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    cell = acc.cells[0]
    assert cell.input_tokens == 1000
    assert cell.output_tokens == 50
    record = cell.to_record(PRICING)
    assert record["billed"]["cost_usd"]["total"] == pytest.approx(
        (1000 * 3.0 + 50 * 15.0) / 1e6
    )


def test_the_record_carries_both_cost_bases(tmp_path):
    """The billed figure and the every-trial-priced figure are both in the record."""
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv", input_tokens=1000, output_tokens=50),
            _trial(trial_id="model|c2|csv", input_tokens=1000, output_tokens=50),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    record = acc.cells[0].to_record(PRICING)
    # Every trial priced: two trials, each charged at its own request. This is the headline.
    nominal = record["nominal"]
    assert record["cost_usd"]["total"] == pytest.approx((2000 * 3.0 + 100 * 15.0) / 1e6)
    assert record["cost_per_correct_answer"] == pytest.approx(record["cost_usd"]["total"] / 2)
    assert record["cost_per_correct_answer"] == pytest.approx(nominal["cost_per_correct_answer"])
    assert nominal["is_headline_basis"] is True
    assert "response cache" in nominal["basis"]
    # Billed: one request was made. It sits beside the headline, not in place of it.
    assert record["billed"]["cost_usd"]["total"] == pytest.approx(
        (1000 * 3.0 + 50 * 15.0) / 1e6
    )
    assert record["billed_cost_per_correct_answer"] == pytest.approx(
        record["billed"]["cost_per_correct_answer"]
    )
    assert record["billed"]["is_measured_spend"] is True
    assert "must not be used for ranking" in record["billed"]["basis"]


def test_the_headline_is_the_every_trial_priced_figure_not_the_billed_one(tmp_path):
    """Precedence: the rankable figure is the every-trial-priced one, never the billed one."""
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv", input_tokens=1000, output_tokens=50),
            _trial(trial_id="model|c2|csv", input_tokens=1000, output_tokens=50),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    record = acc.cells[0].to_record(PRICING)
    headline = record["cost_per_correct_answer"]
    billed = record["billed_cost_per_correct_answer"]
    assert headline > billed
    # The basis note names both figures and says which one ranks.
    assert "cost_per_correct_answer" in record["basis"]
    assert "billed_cost_per_correct_answer" in record["basis"]
    assert "must not be used to rank" in record["basis"]
    # The bounds interval is explicitly the billed one, so it cannot be misread as bounding
    # the headline.
    assert record["bounds"]["figure"] == "billed_cost_per_correct_answer"
    assert "billed" in record["bounds"]["basis"]
    assert record["bounds"]["cost_usd"]["lower"] <= record["billed"]["cost_usd"]["total"]


def test_a_cache_hit_lowers_the_billed_cost_but_not_the_nominal_one(tmp_path):
    """A cached repeat must not be free in the every-trial-priced basis."""
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv", input_tokens=1000, output_tokens=50),
            _trial(trial_id="model|c2|csv", input_tokens=1000, output_tokens=50),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    record = acc.cells[0].to_record(PRICING)
    assert record["billed_cost_per_correct_answer"] < record["cost_per_correct_answer"]


def test_a_cached_row_is_not_counted_as_a_second_bill(tmp_path):
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv", input_tokens=1000, output_tokens=50),
            _trial(trial_id="model|c2|csv", input_tokens=1000, output_tokens=50),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    assert acc.cache_hit_input_tokens == 1000
    assert acc.cache_hit_output_tokens == 50


def test_a_failed_trial_is_an_attempt_without_usage(tmp_path):
    """The provider answered, then the trial failed: the row says 0 tokens, the bill is not 0."""
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv"),
            _trial(
                trial_id="model|c2|csv",
                correct=False,
                error="RuntimeError: call failed after 2 attempts",
                input_tokens=0,
                output_tokens=0,
            ),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    cell = next(c for c in acc.cells if c.arm == "csv")
    assert cell.n_error == 1
    assert cell.attempts_without_usage == 2
    # The strict token classes cannot be known: the failed attempts' usage is missing.
    tokens = cell.token_classes(strict=True)
    assert tokens.output is None
    assert cell.token_classes(strict=False).output == 50


def test_the_bounds_spread_over_the_discarded_usage(tmp_path):
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv"),
            _trial(
                trial_id="model|c2|csv",
                correct=False,
                error="RuntimeError: call failed after 1 attempts",
                input_tokens=0,
                output_tokens=0,
            ),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1", max_tokens=4096), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    cell = next(c for c in acc.cells if c.arm == "csv")
    low, high = cell.cost_bounds(PRICING)
    assert low < high
    # The upper end is the length cap the harness requested: 4096 output tokens at $15/M.
    assert high == pytest.approx(
        (1000 * 3.0 + 50 * 15.0 + 4096 * 15.0) / 1e6
    )


def test_the_record_labels_the_upper_end_as_an_assumption(tmp_path):
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv"),
            _trial(
                trial_id="model|c2|csv",
                correct=False,
                error="RuntimeError: call failed after 1 attempts",
                input_tokens=0,
                output_tokens=0,
            ),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    record = acc.cells[0].to_record(PRICING)
    bounds = record["bounds"]
    assert bounds["cost_usd"]["lower"] < bounds["cost_usd"]["upper"]
    assert "assumption" in bounds["upper_end_assumption"]
    assert "not a provider bill" in bounds["upper_end_assumption"]
    assert record["usage_complete"] is False
    assert record["attempts_without_usage"] == 1


def test_a_store_without_an_attempt_log_reports_the_bill_as_unknown(tmp_path):
    """Without a log the bill cannot be reconstructed from disk; zero would be a lie."""
    trials = _write(tmp_path, "synthetic.trials.jsonl", [_trial()])
    acc = account_store(trials)
    summary = acc.summary()
    assert summary["has_attempt_log"] is False
    assert summary["billed_input_tokens"] is None
    assert summary["attempts_billed"] is None
    assert summary["store_input_tokens"] == 1000


def test_the_cached_class_is_unknown_in_a_store_without_a_breakdown(tmp_path):
    trials = _write(
        tmp_path,
        "e20-main-v1.trials.jsonl",
        [_trial()],
    )
    acc = account_store(trials)
    assert acc.store_cached_known is False
    cell = acc.cells[0]
    assert cell.cached_input_tokens is None
    assert cell.input_uncached is None
    tokens = cell.token_classes(strict=True)
    assert tokens.input_cached is None
    assert tokens.input_uncached is None
    record = cell.to_record(PRICING)
    assert record["tokens"]["input_cached"] is None
    assert record["cost_usd"]["total"] is None


def test_the_stores_without_a_breakdown_are_the_pre_cache_ones():
    assert STORES_WITHOUT_CACHE_BREAKDOWN == ("e20", "e21", "e22", "e23")


def test_a_store_with_a_breakdown_reports_the_cached_class(tmp_path):
    trials = _write(
        tmp_path,
        "e24sel-v1.trials.jsonl",
        [_trial(cached_input_tokens=400)],
    )
    acc = account_store(trials)
    cell = acc.cells[0]
    assert cell.cached_input_tokens == 400
    assert cell.input_uncached == 600


def test_a_retry_is_counted_as_its_own_attempt(tmp_path):
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [_trial(trial_id="model|c1|csv")],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [
            _attempt("a1", retry=True),
            _outcome("a1", ok=False),
            _attempt("a2"),
            _outcome("a2", inp=1000, out=50),
        ],
    )
    acc = account_store(trials, attempts)
    assert acc.attempts == 2
    assert acc.retries == 1
    assert acc.ok_attempts == 1
    assert acc.failed_attempts == 1
    assert acc.billed_input_tokens == 1000


def test_an_attempt_with_no_outcome_is_reported_as_crashed(tmp_path):
    trials = _write(tmp_path, "synthetic.trials.jsonl", [_trial()])
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _attempt("a2"), _outcome("a1", inp=10, out=1)],
    )
    acc = account_store(trials, attempts)
    assert acc.crashed_attempts == 1
    assert acc.unattributed_attempts == 1
    assert any(c.model == "(unattributed)" for c in acc.cells)


def test_a_partial_attempt_log_leaves_the_uncovered_rows_visible(tmp_path):
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [
            _trial(trial_id="model|c1|csv", input_tokens=1000, output_tokens=50),
            # A different request, so it is not a cached repeat of the first row.
            _trial(trial_id="model|c2|csv", input_tokens=2000, output_tokens=60),
        ],
    )
    attempts = _write(
        tmp_path,
        "synthetic.attempts.jsonl",
        [_attempt("a1"), _outcome("a1", inp=1000, out=50)],
    )
    acc = account_store(trials, attempts)
    assert acc.cache_hit_trials == 0
    assert acc.unlogged_trials == 1


def test_the_record_conforms_to_the_shared_schema(tmp_path):
    trials = _write(tmp_path, "synthetic.trials.jsonl", [_trial()])
    acc = account_store(trials)
    record = acc.cells[0].to_record(PRICING)
    assert set(record) >= {
        "model",
        "pricing",
        "tokens",
        "derived",
        "cost_usd",
        "correct",
        "attempts",
        "cost_per_correct_answer",
        "retries",
        "failed_attempts",
        "attempts_without_usage",
        "usage_complete",
        "basis",
        "billed",
        "billed_cost_per_correct_answer",
        "nominal",
        "null_cause",
        "null_causes",
    }
    assert record["pricing"]["source"] == PRICING.source
    assert record["derived"]["total_tokens"] == 1050
    assert record["cost_usd"]["total"] == pytest.approx((1000 * 3.0 + 50 * 15.0) / 1e6)
    # No store row was a cache repeat here, so both bases coincide and the record has no
    # undisclosed precedence between them.
    assert record["billed"]["cost_usd"]["total"] == pytest.approx(record["cost_usd"]["total"])
    assert record["null_cause"] is None
    assert record["null_causes"] == []


def test_a_null_cell_names_why_it_is_null(tmp_path):
    """A cell with no cost carries a labelled cause, not a blank."""
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [_trial(trial_id="model|c1|csv", correct=False, error="boom", input_tokens=0, output_tokens=0)],
    )
    acc = account_store(trials)
    record = acc.cells[0].to_record(PRICING)
    assert record["cost_per_correct_answer"] is None
    assert record["null_cause"] == "no_correct_answer"
    # A cell can fail for more than one reason; the primary cause is the one that makes the
    # figure undefined, and the rest still render.
    assert record["null_causes"] == [
        NULL_CAUSE_LABELS["no_correct_answer"],
        NULL_CAUSE_LABELS["usage_discarded"],
    ]


def test_an_e20_style_cell_reports_the_absent_cached_class(tmp_path):
    """The store predates the cache breakdown, so the cached class is unknown, not zero."""
    trials = _write(tmp_path, "e20-main-v1.trials.jsonl", [_trial()])
    acc = account_store(trials)
    cell = acc.cells[0]
    assert cell.cached_input_tokens is None
    assert cell.null_cause == "cached_class_absent"
    record = cell.to_record(PRICING)
    assert record["cost_per_correct_answer"] is None
    assert record["null_causes"] == [NULL_CAUSE_LABELS["cached_class_absent"]]
    # The bound still says how wide the unknown is.
    assert record["bounds"]["cost_per_correct_answer"]["upper"] > record["bounds"]["cost_per_correct_answer"]["lower"]


def test_a_failed_trial_is_not_a_correct_answer(tmp_path):
    trials = _write(
        tmp_path,
        "synthetic.trials.jsonl",
        [_trial(trial_id="model|c1|csv", correct=False, error="boom", input_tokens=0, output_tokens=0)],
    )
    acc = account_store(trials)
    cell = acc.cells[0]
    assert cell.n_correct == 0
    assert cell.cost_per_correct_bounds(PRICING) == (None, None)
