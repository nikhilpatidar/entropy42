"""Tests for the record layer of the offline analysis.

The published records are the input to every number in
``reports/OOD_ANALYSIS.md`` and ``reports/ECONOMICS_ANALYSIS.md``.  These
tests pin the shape of those records so that a future edit cannot quietly
change what the analysis believes it read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from analysis.records import (
    EXPERIMENTS,
    EXPERIMENTS_BY_NAME,
    UNATTRIBUTED,
    attribute_attempts,
    billing_reconciliation,
    build_prompt_index,
    load_attempt_log,
    load_trials,
)

#: What each published store holds, as published.  If a store changes, the
#: analysis tables change with it and this file must change too.
EXPECTED_TRIALS = {
    "e20-main-v1": 1680,
    "e21-v1": 265,
    "e22-v1": 288,
    "e23-v1": 672,
    "e24a-v1": 192,
    "e24b-v1": 416,
    "e24sel-v1": 128,
    "ood-v1": 1356,
    "rp-v1": 288,
    "rp-v1-p0": 288,
    "rp-rrt": 192,
}

#: Experiments whose store totals and attempt-log totals agree exactly.
RECONCILED = ("e24a-v1", "e24b-v1", "ood-v1", "rp-v1", "rp-v1-p0")


def test_every_published_store_loads_with_the_published_trial_count() -> None:
    for spec in EXPERIMENTS:
        trials = load_trials(spec)
        assert len(trials) == EXPECTED_TRIALS[spec.name], spec.name
        assert trials, spec.name
        for trial in trials:
            assert trial.model
            assert trial.representation
            assert trial.case


def test_the_repository_has_exactly_the_published_experiments() -> None:
    assert set(EXPERIMENTS_BY_NAME) == set(EXPECTED_TRIALS)
    published = {
        path.name.replace(".trials.jsonl", "")
        for path in (ROOT / "results" / "public" / "trial_stores").glob("*.trials.jsonl")
    }
    assert published == set(EXPECTED_TRIALS)


def test_cache_breakdown_is_present_only_where_the_store_records_it() -> None:
    """Four stores carry no prompt-cache breakdown; the split there is unknown."""
    without = {"e20-main-v1", "e21-v1", "e22-v1", "e23-v1"}
    for spec in EXPERIMENTS:
        trials = load_trials(spec)
        if spec.name in without:
            assert all(t.cached_input_tokens is None for t in trials), spec.name
        else:
            assert all(t.cached_input_tokens is not None for t in trials), spec.name


def test_a_missing_cache_breakdown_is_never_read_as_zero() -> None:
    trials = load_trials(EXPERIMENTS_BY_NAME["e23-v1"])
    assert all(t.cached_input_tokens is None for t in trials)
    assert any(t.cached_input_tokens == 0 for t in load_trials(EXPERIMENTS_BY_NAME["e24a-v1"]))


def test_trials_without_usage_are_the_errored_ones() -> None:
    for spec in EXPERIMENTS:
        for trial in load_trials(spec):
            if not trial.usage_reported:
                assert trial.error, (spec.name, trial.trial_id)
                assert trial.input_tokens == 0
                assert trial.output_tokens == 0


def test_attempt_logs_reconcile_with_the_trial_store_where_they_exist() -> None:
    for name in RECONCILED:
        spec = EXPERIMENTS_BY_NAME[name]
        billing = billing_reconciliation(spec, load_trials(spec))
        assert billing.log_available, name
        assert billing.reconciled, (name, billing.delta)


def test_the_two_replayed_stores_exceed_their_billing_record() -> None:
    """e24sel and rp-rrt replay earlier responses from the local response cache."""
    for name in ("e24sel-v1", "rp-rrt"):
        spec = EXPERIMENTS_BY_NAME[name]
        billing = billing_reconciliation(spec, load_trials(spec))
        assert billing.log_available, name
        assert not billing.reconciled, name
        assert billing.delta["input_tokens"] > 0, name
        assert billing.delta["output_tokens"] > 0, name


def test_the_four_stores_without_an_attempt_log_say_so() -> None:
    for name in ("e20-main-v1", "e21-v1", "e22-v1", "e23-v1"):
        spec = EXPERIMENTS_BY_NAME[name]
        billing = billing_reconciliation(spec, load_trials(spec))
        assert not billing.log_available, name
        assert billing.attempts is None, name


def test_a_prompt_can_be_rebuilt_and_matched_to_its_attempt() -> None:
    """The prompt index is what lets a billed attempt be charged to a representation."""
    for name in ("ood-v1", "rp-v1", "rp-v1-p0", "e24a-v1", "e24sel-v1"):
        spec = EXPERIMENTS_BY_NAME[name]
        index = build_prompt_index(spec)
        assert index, name
        log = load_attempt_log(ROOT / spec.attempts)
        assert log is not None, name
        matched = sum(1 for a in log.attempts if a["prompt_sha256"] in index)
        assert matched == len(log.attempts), (name, matched, len(log.attempts))


def test_attempts_are_attributed_to_the_right_representation() -> None:
    spec = EXPERIMENTS_BY_NAME["ood-v1"]
    index = build_prompt_index(spec)
    log = load_attempt_log(ROOT / spec.attempts)
    attribution = attribute_attempts(spec, index, log, load_trials(spec))
    assert attribution is not None
    assert (UNATTRIBUTED, UNATTRIBUTED) not in attribution
    deepseek = {k[1]: v for k, v in attribution.items() if k[0].startswith("deepseek")}
    # Every representation has one attempt per case, plus the retries the
    # client made inside a single call.
    assert deepseek["csv"].attempts == 120
    assert deepseek["csv"].failed_attempts == 0
    assert deepseek["offu_v2"].attempts == 124
    assert deepseek["offu_v2"].failed_attempts == 7
    assert deepseek["toon"].attempts == 81


def test_the_billed_usage_matches_the_trial_store_for_the_reconciled_runs() -> None:
    for name in RECONCILED:
        spec = EXPERIMENTS_BY_NAME[name]
        index = build_prompt_index(spec)
        log = load_attempt_log(ROOT / spec.attempts)
        trials = load_trials(spec)
        attribution = attribute_attempts(spec, index, log, trials)
        assert attribution is not None, name
        billed_in = sum(v.input_tokens for v in attribution.values())
        billed_out = sum(v.output_tokens for v in attribution.values())
        billing = billing_reconciliation(spec, trials)
        assert billed_in == billing.store_totals["input_tokens"], name
        assert billed_out == billing.store_totals["output_tokens"], name


def test_e24b_recovers_the_eight_no_legend_offu_v2_attempts() -> None:
    """Eight OFFU V2 trials ran without their legend; their prompt is not rebuildable."""
    spec = EXPERIMENTS_BY_NAME["e24b-v1"]
    index = build_prompt_index(spec)
    log = load_attempt_log(ROOT / spec.attempts)
    trials = load_trials(spec)
    # Eight of the 421 billed attempts have no rebuildable prompt.
    unmatched = [a for a in log.attempts if a["prompt_sha256"] not in index]
    assert len(unmatched) == 8
    attribution = attribute_attempts(spec, index, log, trials)
    assert attribution is not None
    unattributed = sum(v.attempts for k, v in attribution.items() if k[1] == UNATTRIBUTED)
    assert unattributed == 0
    # All eight are charged to the OFFU V2 arm, which brings that arm back to
    # one attempt per store trial.
    for model in ("deepseek-v4.1-flash-1017", "qwen3.8-flash"):
        assert attribution[(model, "offu_v2")].attempts == 24
    billing = billing_reconciliation(spec, trials)
    billed_in = sum(v.input_tokens for v in attribution.values())
    billed_out = sum(v.output_tokens for v in attribution.values())
    assert billed_in == billing.store_totals["input_tokens"]
    assert billed_out == billing.store_totals["output_tokens"]


def test_e22_arms_come_from_the_trial_id_suffix() -> None:
    trials = load_trials(EXPERIMENTS_BY_NAME["e22-v1"])
    assert {t.representation for t in trials} == {"explicit", "implicit"}


def test_every_store_is_a_valid_json_lines_file() -> None:
    for spec in EXPERIMENTS:
        path = ROOT / spec.store
        assert path.exists(), spec.store
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    json.loads(line)
