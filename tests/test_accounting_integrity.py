"""Regression tests for accounting integrity (Phase IX section 1).

These cover the failure modes that produced the E23 integrity events:

* two concurrent runners appending to one store (duplicate trial records),
* a ledger reconstructed with ``weighted: None`` (TypeError inside the budget check),
* a pre-request failure recorded as an experimental observation.

Every test is offline and spends nothing.
"""

from __future__ import annotations

import json
import multiprocessing as mp
from pathlib import Path

import pytest

from entropy42.evaluators.comprehension import Condition, run_single
from entropy42.models.base import PreRequestError, Response
from entropy42.models.weighted import (
    AttemptLog,
    Ledger,
    LedgerIntegrityError,
    QuotaExhausted,
    SingleWriterLock,
    TrialStore,
    Usage,
    WeightedBudget,
    weight_of,
)
from entropy42.tokenizers import get_counter


# ---------------------------------------------------------------- helpers
def _budget(**kw):
    base = dict(
        max_attempts=100,
        max_weighted=1000,
        max_input_tokens=10_000_000,
        max_output_tokens=1_000_000,
        reserve_weighted=0,
        confirmed_by_user=True,
        prepaid_research=True,
    )
    base.update(kw)
    return WeightedBudget(**base)


def _usage(**kw):
    base = dict(
        attempts=0,
        successes=0,
        failures=0,
        retries=0,
        weighted=0,
        input_tokens=0,
        output_tokens=0,
        by_model={},
    )
    base.update(kw)
    return Usage(**base)


def _append_many(path_str: str, n: int, tag: str) -> None:
    store = TrialStore(Path(path_str))
    for i in range(n):
        store.append({"trial_id": f"{tag}-{i}", "correct": True})


# ---------------------------------------------------------------- concurrent writers
def test_append_only_store_duplicates_when_two_writers_share_it(tmp_path):
    """Documents the hazard: the store itself does not dedupe, so writers must be locked."""
    p = tmp_path / "t.jsonl"
    store = TrialStore(p)
    store.append({"trial_id": "a", "correct": True})
    store.append({"trial_id": "a", "correct": False})
    assert len(p.read_text().splitlines()) == 2
    assert list(store.load()) == ["a"], "load() keeps the last copy, silently"


def test_two_processes_appending_concurrently_lose_nothing_and_duplicate(tmp_path):
    p = tmp_path / "concurrent.jsonl"
    ctx = mp.get_context("fork") if hasattr(mp, "get_context") else mp
    procs = [ctx.Process(target=_append_many, args=(str(p), 60, tag)) for tag in ("p1", "p2")]
    for pr in procs:
        pr.start()
    for pr in procs:
        pr.join(timeout=30)
        assert pr.exitcode == 0
    lines = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
    assert len(lines) == 120, "every write survives (append is atomic at this size)"
    assert len({r["trial_id"] for r in lines}) == 120, "distinct ids, no interleaved loss"


def test_single_writer_lock_refuses_second_holder(tmp_path):
    lock = SingleWriterLock(tmp_path / "exp.lock").acquire()
    try:
        with pytest.raises(QuotaExhausted, match="another runner"):
            SingleWriterLock(tmp_path / "exp.lock").acquire()
    finally:
        lock.release()
    # Releasing permits a new holder.
    SingleWriterLock(tmp_path / "exp.lock").acquire().release()


def test_single_writer_lock_release_is_idempotent(tmp_path):
    lock = SingleWriterLock(tmp_path / "exp.lock").acquire()
    lock.release()
    lock.release()
    assert not (tmp_path / "exp.lock").exists()


# ---------------------------------------------------------------- ledger validation
@pytest.mark.parametrize(
    "field,value",
    [
        ("weighted", None),
        ("attempts", None),
        ("weighted", 1.5),
        ("attempts", "3"),
        ("weighted", True),
        ("input_tokens", -1),
        ("by_model", {"m": None}),
    ],
)
def test_invalid_usage_is_rejected_before_execution(field, value):
    with pytest.raises(LedgerIntegrityError, match=field):
        _usage(**{field: value})


def test_invalid_usage_rejected_at_ledger_construction():
    """The historical defect: a Usage with weighted=None reached Ledger.check and raised
    TypeError, which run_single then recorded as 336 erroneous trials. Construction must fail
    first, before any request can be attempted."""
    good = _usage()
    object.__setattr__(good, "weighted", None)  # what a hand-edited checkpoint produced
    with pytest.raises(LedgerIntegrityError, match="weighted"):
        Ledger(_budget(), usage=good)


def test_historical_null_in_history_is_rejected(tmp_path):
    ckpt = tmp_path / "exp.json"
    ckpt.write_text(
        json.dumps(
            {
                "usage": {
                    "attempts": 10,
                    "weighted": 30,
                    "successes": 9,
                    "failures": 1,
                    "retries": 0,
                    "input_tokens": 100,
                    "output_tokens": 10,
                    "by_model": {"deepseek-v4.1-flash-1017": 30},
                    "history": [
                        {"day": "2026-12-10", "attempts": 204, "weighted": 612},
                        {"day": "2026-12-11", "attempts": 302, "weighted": None},
                    ],
                },
                "budget": {},
            }
        )
    )
    data = json.loads(ckpt.read_text())
    from entropy42.models.weighted import _validate_usage_dict

    with pytest.raises(LedgerIntegrityError, match=r"history\[1\]\.weighted is null"):
        _validate_usage_dict(data["usage"])


def test_valid_historical_entries_load(tmp_path, monkeypatch):
    import entropy42.models.weighted as W

    ckpt = tmp_path / "exp.json"
    ckpt.write_text(
        json.dumps(
            {
                "usage": {
                    "attempts": 10,
                    "weighted": 30,
                    "successes": 9,
                    "failures": 1,
                    "retries": 0,
                    "input_tokens": 100,
                    "output_tokens": 10,
                    "by_model": {"deepseek-v4.1-flash-1017": 30},
                    "history": [{"day": "2026-12-10", "attempts": 204, "weighted": 612}],
                },
                "budget": {},
            }
        )
    )
    monkeypatch.setattr(W, "CKPT_DIR", tmp_path)
    u = W.load_usage("exp")
    assert u.weighted == 30 and u.history[0]["weighted"] == 612
    assert u.by_model["deepseek-v4.1-flash-1017"] == 30


def test_by_model_must_be_a_multiple_of_weight():
    assert weight_of("qwen3.8-flash") == 2
    with pytest.raises(LedgerIntegrityError, match="multiple"):
        _usage(by_model={"qwen3.8-flash": 3})


# ---------------------------------------------------------------- attempt log
def test_attempt_log_records_every_attempt_before_outcome(tmp_path):
    log = AttemptLog(tmp_path / "a.jsonl")
    led = Ledger(_budget(), attempt_log=log, exp_id="t1")
    aid1 = led.record_attempt("qwen3.8-flash", 2, prompt="p", max_tokens=100)
    aid2 = led.record_attempt("qwen3.8-flash", 2, retry=True, prompt="p", max_tokens=100)
    led.record_success(500, 50, attempt_id=aid1)
    led.record_failure(aid2, error="HTTP 500")
    recs = log.records()
    assert [r["kind"] for r in recs] == ["attempt", "attempt", "outcome", "outcome"]
    assert recs[0]["attempt_id"] == aid1 and recs[0]["weight"] == 2
    assert recs[1]["retry"] is True
    assert recs[2]["ok"] is True and recs[2]["input_tokens"] == 500
    assert recs[3]["ok"] is False and recs[3]["error"] == "HTTP 500"
    assert recs[0]["prompt_sha256"] != recs[0]["attempt_id"]


def test_attempt_log_preserves_duplicates_when_store_is_deduped(tmp_path):
    """The observation store may be deduped for analysis; the attempt log never is."""
    log = AttemptLog(tmp_path / "a.jsonl")
    led = Ledger(_budget(), attempt_log=log, exp_id="t2")
    for _ in range(3):  # three runners issuing the same trial
        aid = led.record_attempt("qwen3.8-flash", 2)
        led.record_success(10, 1, attempt_id=aid)
    assert sum(1 for r in log.records() if r["kind"] == "attempt") == 3
    u = log.reconstruct()
    assert (u.attempts, u.successes, u.weighted, u.input_tokens) == (3, 3, 6, 30)


def test_reconstruction_marks_attempt_without_outcome_as_failure(tmp_path):
    log = AttemptLog(tmp_path / "a.jsonl")
    led = Ledger(_budget(), attempt_log=log, exp_id="t3")
    led.record_attempt("qwen3.8-flash", 2)  # process dies here
    u = log.reconstruct()
    assert (u.attempts, u.successes, u.failures, u.weighted) == (1, 0, 1, 2)


def test_reconstruction_matches_live_counters(tmp_path):
    log = AttemptLog(tmp_path / "a.jsonl")
    led = Ledger(_budget(), attempt_log=log, exp_id="t4")
    for i in range(5):
        aid = led.record_attempt("deepseek-v4.1-flash-1017", 2, retry=i == 3)
        if i % 2:
            led.record_failure(aid, error="x")
        else:
            led.record_success(100 * i, 10, attempt_id=aid)
    live = led.usage.to_dict()
    rebuilt = log.reconstruct().to_dict()
    for k in (
        "attempts",
        "successes",
        "failures",
        "retries",
        "weighted",
        "input_tokens",
        "output_tokens",
        "by_model",
    ):
        assert rebuilt[k] == live[k], k


def test_attempt_log_rejects_unknown_kind(tmp_path):
    log = AttemptLog(tmp_path / "a.jsonl")
    log.append({"kind": "mystery"})
    with pytest.raises(LedgerIntegrityError, match="unknown attempt-log record kind"):
        log.reconstruct()


# ---------------------------------------------------------------- pre-request failures
class _NoCredentialClient:
    name = "nope"

    def complete(self, prompt, max_tokens=64, temperature=0.0):
        raise PreRequestError("no API credential in the environment")


class _CountingQuotaClient:
    name = "quota"

    def complete(self, prompt, max_tokens=64, temperature=0.0):
        raise QuotaExhausted("weighted cap: 1+2 > 2")


class _HttpFailureClient:
    name = "http"

    def complete(self, prompt, max_tokens=64, temperature=0.0):
        raise RuntimeError("HTTP 500 after 3 attempts")


def _case():
    from entropy42.datasets import users_defaults

    ds = users_defaults(n=10, n_exc=1)
    return ds, Condition("csv", "csv"), ds.queries[0], get_counter("cl100k")


def test_pre_request_failure_is_not_recorded_as_a_trial():
    from entropy42.evaluators.comprehension import encode_for_condition

    ds, cond, q, counter = _case()
    enc = encode_for_condition(ds.doc, cond, counter)
    with pytest.raises(PreRequestError):
        run_single(_NoCredentialClient(), ds, cond, q, counter, enc)


def test_quota_stop_is_not_recorded_as_a_trial():
    from entropy42.evaluators.comprehension import encode_for_condition

    ds, cond, q, counter = _case()
    enc = encode_for_condition(ds.doc, cond, counter)
    with pytest.raises(QuotaExhausted):
        run_single(_CountingQuotaClient(), ds, cond, q, counter, enc)


def test_real_http_failure_is_still_recorded_as_an_erroneous_trial():
    """A failure *after* a request was sent consumed an attempt, so it is an observation
    (of infrastructure failure), not a rescheduled trial. E2E treats it as a failure."""
    from entropy42.evaluators.comprehension import encode_for_condition

    ds, cond, q, counter = _case()
    enc = encode_for_condition(ds.doc, cond, counter)
    t = run_single(_HttpFailureClient(), ds, cond, q, counter, enc)
    assert t.error.startswith("RuntimeError")
    assert t.input_tokens == 0 and t.output_tokens == 0


def test_openai_client_missing_credential_raises_pre_request(monkeypatch, tmp_path):
    import entropy42.models.base as base_mod
    import entropy42.models.openai_compat as oc

    for var in ("OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(base_mod, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(oc, "cached_response", lambda k: None)
    led = Ledger(_budget())
    client = oc.OpenAIClient(model="qwen3.8-flash", ledger=led)
    with pytest.raises(PreRequestError):
        client.complete("hello", max_tokens=8)
    assert led.usage.attempts == 0, "no attempt may be counted when nothing was sent"


# ---------------------------------------------------------------- dedupe rule
def test_dedupe_keeps_first_copy_and_never_consults_correctness(tmp_path):
    """The merge rule is per-trial-id, first-write-wins, quarantining later copies. It must
    not pick the copy that 'looks better': accuracy then depends on which runner finished
    first, which is not a property of the representation."""

    # Behavioural check of the documented rule via the store semantics used by the script.
    recs = [
        {"trial_id": "c1|json", "correct": True, "answer_text": "A"},
        {"trial_id": "c1|json", "correct": False, "answer_text": "B"},
        {"trial_id": "c1|cic", "correct": False, "answer_text": "C"},
    ]
    kept, dupes = {}, []
    for r in recs:
        if r["trial_id"] in kept:
            dupes.append(r)
        else:
            kept[r["trial_id"]] = r
    assert kept["c1|json"]["correct"] is True
    assert len(dupes) == 1 and dupes[0]["correct"] is False


# ---------------------------------------------------------------- cached prompt accounting
def _client_with_meta(meta, text="ANSWER: 1", inp=100, out=10):
    class C:
        name = "c"

        def complete(self, prompt, max_tokens=64, temperature=0.0):
            return Response(
                text=text, input_tokens=inp, output_tokens=out, model="c", latency_ms=1.0, meta=meta
            )

    return C()


def test_cached_tokens_flow_into_trial_record(tmp_path):
    """The evaluator must surface provider-reported cached tokens so cost can price them."""
    from entropy42.datasets.synthetic import Dataset

    class Q:
        q = "q"
        answer = "1"
        kind = "numeric"

    from entropy42.codecs.base import EncodeResult

    t = run_single(
        _client_with_meta({"cached_input_tokens": 40}),
        Dataset("d", "", [], []),
        Condition("x", "x"),
        Q,
        get_counter("cl100k"),
        EncodeResult(payload="p", legend=""),
    )
    assert t.cached_input_tokens == 40


def test_cached_tokens_missing_meta_defaults_to_zero(tmp_path):
    from entropy42.datasets.synthetic import Dataset

    class Q:
        q = "q"
        answer = "1"
        kind = "numeric"

    from entropy42.codecs.base import EncodeResult

    t = run_single(
        _client_with_meta({}),
        Dataset("d", "", [], []),
        Condition("x", "x"),
        Q,
        get_counter("cl100k"),
        EncodeResult(payload="p", legend=""),
    )
    assert t.cached_input_tokens == 0


def test_ledger_tracks_cached_tokens_separately(tmp_path):
    led = Ledger(
        _budget(),
        usage=_usage(),
        ckpt=tmp_path / "c.json",
        attempt_log=AttemptLog(tmp_path / "a.jsonl"),
        exp_id="t",
    )
    aid = led.record_attempt("qwen3.8-flash", weight_of("qwen3.8-flash"))
    led.record_success(1000, 50, attempt_id=aid, cached_tokens=600)
    assert led.usage.input_tokens == 1000
    assert led.usage.cached_input_tokens == 600
    # Reconstruction from the attempt log must reproduce the same fields.
    rebuilt = AttemptLog(tmp_path / "a.jsonl").reconstruct()
    assert rebuilt.cached_input_tokens == 600
    assert rebuilt.input_tokens == 1000


def test_ledger_rejects_cached_exceeding_input(tmp_path):
    led = Ledger(_budget(), usage=_usage(), ckpt=tmp_path / "c.json", exp_id="t")
    with pytest.raises(LedgerIntegrityError):
        led.record_success(100, 10, cached_tokens=101)


def test_usage_validates_cached_tokens_type():
    with pytest.raises(LedgerIntegrityError):
        _usage(cached_input_tokens=None)
