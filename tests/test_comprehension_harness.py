"""Tests for scoring, budgets, and the E3 harness plumbing (mock client only)."""

from __future__ import annotations

import json

import pytest

from entropy42.datasets import users_defaults
from entropy42.evaluators.comprehension import (
    DEFAULT_CONDITIONS,
    Condition,
    assemble_prompt,
    build_codec,
    encode_for_condition,
    paired_report,
    run_condition,
    run_single,
    save,
    summarise,
)
from entropy42.evaluators.scoring import extract_answer, score
from entropy42.evaluators.stats import bootstrap_accuracy_diff, mcnemar, wilson_ci
from entropy42.models import Budget, BudgetExceeded, Ledger, MockClient
from entropy42.models.base import Response
from entropy42.tokenizers import get_counter


# ---------------------------------------------------------------- scoring
def test_extracts_last_answer_line():
    text = "thinking...\nANSWER: 3\nwait, recount\nANSWER: 4"
    assert extract_answer(text) == "4"


def test_missing_answer_line_is_parse_failure():
    s = score("numeric", "3", "I think it is three.")
    assert s.parse_failure and not s.correct


def test_numeric_scoring_tolerates_formatting():
    assert score("numeric", "1000", "ANSWER: 1,000").correct
    assert score("numeric", "3.5", "ANSWER: 3.50").correct
    assert not score("numeric", "3.5", "ANSWER: 3.6").correct


def test_numeric_scoring_rejects_text():
    s = score("numeric", "3", "ANSWER: about three")
    assert s.parse_failure


def test_set_scoring_is_order_insensitive():
    assert score("set", "3,7,9", "ANSWER: 9, 3, 7").correct
    assert score("set", "3,7,9", "ANSWER: 3,7").correct is False


def test_exact_scoring_normalises_case_and_period():
    assert score("exact", "admin.", "ANSWER: Admin").correct


# ---------------------------------------------------------------- budget
def _budget(**kw):
    base = dict(
        model="m",
        max_requests=10,
        max_input_tokens=1000,
        max_output_tokens=100,
        max_spend_usd=1.0,
        price_per_mtok_input=1.0,
        price_per_mtok_output=1.0,
        confirmed_by_user=True,
    )
    base.update(kw)
    return Budget(**base)


def test_budget_requires_confirmation():
    with pytest.raises(BudgetExceeded, match="confirmed_by_user"):
        _budget(confirmed_by_user=False)


@pytest.mark.parametrize(
    "field",
    [
        "max_requests",
        "max_input_tokens",
        "max_output_tokens",
        "max_spend_usd",
        "price_per_mtok_input",
        "price_per_mtok_output",
    ],
)
def test_budget_rejects_non_positive_caps(field):
    with pytest.raises(BudgetExceeded, match=field):
        _budget(**{field: 0})


def test_budget_file_rejects_unknown_fields(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(
        json.dumps(
            {
                "model": "m",
                "max_requests": 1,
                "max_input_tokens": 1,
                "max_output_tokens": 1,
                "max_spend_usd": 1,
                "price_per_mtok_input": 1,
                "price_per_mtok_output": 1,
                "confirmed_by_user": True,
                "extra": 1,
            }
        )
    )
    with pytest.raises(BudgetExceeded, match="unknown"):
        Budget.from_file(p)


def test_ledger_blocks_before_spending():
    led = Ledger(_budget())
    led.check(100, 10)
    led.record(Response("x", input_tokens=900, output_tokens=90, model="m", latency_ms=0))
    with pytest.raises(BudgetExceeded, match="input token cap"):
        led.check(200, 10)


def test_ledger_counts_attempts_not_successes():
    led = Ledger(_budget(max_requests=2, max_input_tokens=10_000_000, max_spend_usd=100))
    led.check(1, 1)
    led.record_failure()  # a failed attempt still consumes the request budget
    led.check(1, 1)
    with pytest.raises(BudgetExceeded, match="request cap"):
        led.check(1, 1)
    assert led.failures == 1
    assert led.summary()["requests_attempted"] == 2


def test_ledger_output_token_cap():
    led = Ledger(_budget(max_output_tokens=100, max_spend_usd=100))
    with pytest.raises(BudgetExceeded, match="output token cap"):
        led.check(1, 101)


# ---------------------------------------------------------------- cache isolation
def test_cache_key_isolates_model_prompt_tokens_and_temperature():
    from entropy42.models.base import cache_key

    base = cache_key("model-a", "prompt", 100, 0.0)
    assert base == cache_key("model-a", "prompt", 100, 0.0)
    assert base != cache_key("model-b", "prompt", 100, 0.0)
    assert base != cache_key("model-a", "prompt ", 100, 0.0)
    assert base != cache_key("model-a", "prompt", 101, 0.0)
    assert base != cache_key("model-a", "prompt", 100, 0.1)


def test_conditions_produce_distinct_prompts():
    ds = users_defaults(n=100, n_exc=3)
    counter = get_counter("cl100k")
    by_name = {}
    for cond in DEFAULT_CONDITIONS:
        enc = encode_for_condition(ds.doc, cond, counter)
        by_name[cond.name] = assemble_prompt(
            enc.payload, enc.legend if cond.use_legend else "", ds.queries[0].q
        )
    # The tool-assisted condition shares the CSV prompt by design: it changes the protocol,
    # not the data. Every other condition must differ on a table where defaulting pays.
    assert by_name["json_assisted"] == by_name["csv"]
    others = {k: v for k, v in by_name.items() if k != "json_assisted"}
    assert len(set(others.values())) == len(others)
    assert by_name["offu"] != by_name["offu_nolegend"]
    assert by_name["offu_v2"] != by_name["compact"]


def test_offu_v2_falls_back_to_compact_when_no_default_pays():
    """A legitimate duplicate: with all-unique values no defaulting pays, so V2 emits the
    compact table verbatim."""
    rows = [{"id": i, "name": f"unique-{i}", "value": i * 7} for i in range(1, 21)]
    counter = get_counter("cl100k")
    v2 = encode_for_condition(rows, Condition("offu_v2", "offu_v2"), counter)
    compact = encode_for_condition(rows, Condition("compact", "compact"), counter)
    assert v2.payload == compact.payload
    from entropy42.codecs.offu_v2 import OffuV2

    assert OffuV2(counter=counter).decode(v2.payload) == rows


# ---------------------------------------------------------------- leakage audit
def test_prompts_are_built_only_from_payload_legend_and_question():
    """The answer must not be injected by the harness. Payloads necessarily contain data that
    may coincide with an answer, so this checks structure, not substrings."""
    ds = users_defaults(n=30, n_exc=3)
    captured: list[str] = []

    class Capture:
        name = "capture"

        def complete(self, prompt, max_tokens=64, temperature=0.0):
            captured.append(prompt)
            return Response("ANSWER: 0", 1, 1, "capture", 0.0)

    counter = get_counter("cl100k")
    for cond in DEFAULT_CONDITIONS:
        enc = encode_for_condition(ds.doc, cond, counter)
        for q in ds.queries:
            expected = assemble_prompt(enc.payload, enc.legend if cond.use_legend else "", q.q)
            run_single(Capture(), ds, cond, q, counter, enc)
            assert captured[-1] == expected
    # No harness-added "ANSWER: <value>" template leaks the expected answer.
    for p, q in zip(captured, [q for _ in DEFAULT_CONDITIONS for q in ds.queries], strict=True):
        assert f"ANSWER: {q.answer}" not in p


def test_long_unique_answers_never_appear_in_prompts():
    from entropy42.datasets import build

    ds = build("incompressible", n=20)
    counter = get_counter("cl100k")
    long_q = [q for q in ds.queries if q.kind == "exact" and len(q.answer) > 8]
    assert long_q, "fixture should have a long unique answer"
    for cond in [Condition("json", "minjson"), Condition("csv", "csv")]:
        enc = encode_for_condition(ds.doc, cond, counter)
        for q in long_q:
            p = assemble_prompt(enc.payload, "", q.q)
            # The nonce is data, so it may appear in the payload; assert the *question* does
            # not carry it and that it appears only inside the <data> block.
            assert q.answer not in q.q
            head, _, tail = p.partition("</data>")
            assert q.answer not in tail


# ---------------------------------------------------------------- harness
def test_all_default_conditions_build():
    for c in DEFAULT_CONDITIONS:
        codec = build_codec(c.codec, get_counter("cl100k"))
        assert codec is not None


def test_decompress_condition_uses_minified_json():
    ds = users_defaults(n=5, n_exc=1)
    cond = Condition("bug", "offu", decompress_first=True)
    enc = encode_for_condition(ds.doc, cond, get_counter("cl100k"))
    assert enc.payload.startswith("[")


def test_prompt_includes_data_and_question():
    p = assemble_prompt("DATA", "LEGEND TEXT", "Q?")
    assert "DATA" in p and "Q?" in p and "LEGEND TEXT" in p
    assert "ANSWER:" in p


def test_run_condition_scores_mock_trials():
    ds = users_defaults(n=20, n_exc=2)
    rules = {f"Question: {q.q}": q.answer for q in ds.queries[:2]}
    client = MockClient(rules=rules)
    trials = run_condition(client, ds, Condition("csv", "csv"), get_counter("cl100k"))
    assert len(trials) == len(ds.queries)
    assert sum(t.correct for t in trials) == 2
    assert any(not t.correct for t in trials)
    assert all(t.prompt_tokens > 0 for t in trials)


def test_summary_and_paired_report_shapes():
    ds = users_defaults(n=20, n_exc=2)
    client = MockClient(rules={f"Question: {q.q}": q.answer for q in ds.queries})
    trials = []
    for c in [Condition("csv", "csv"), Condition("offu", "offu")]:
        trials += run_condition(client, ds, c, get_counter("cl100k"))
    summary = summarise(trials)
    assert {s["condition"] for s in summary} == {"csv", "offu"}
    paired = paired_report(trials, baseline="csv")
    assert paired and paired[0]["baseline"] == "csv"
    assert "mcnemar_p" in paired[0]


def test_truncated_answers_count_as_end_to_end_failures():
    """A response marked truncated must be excluded from conditional accuracy but counted as
    an end-to-end failure, never as a wrong answer."""
    ds = users_defaults(n=20, n_exc=2)
    counter = get_counter("cl100k")
    enc = encode_for_condition(ds.doc, Condition("csv", "csv"), counter)

    class Truncating:
        name = "trunc"

        def complete(self, prompt, max_tokens=64, temperature=0.0):
            return Response(
                "ANSWER: " + ds.queries[0].answer, 10, 5, "trunc", 0.0, meta={"truncated": True}
            )

    t = run_single(Truncating(), ds, Condition("csv", "csv"), ds.queries[0], counter, enc)
    assert t.correct, "the visible answer matched"
    assert t.truncated
    s = summarise([t])[0]
    assert s["truncated"] == 1
    assert s["n_scored"] == 0
    assert s["accuracy"] is None
    assert s["accuracy_all_trials"] == 0.0


def test_save_routes_mock_elsewhere(tmp_path, monkeypatch):
    import entropy42.evaluators.comprehension as comp

    monkeypatch.setattr(comp, "RESULTS", tmp_path)
    ds = users_defaults(n=10, n_exc=1)
    trials = run_condition(MockClient(), ds, Condition("csv", "csv"), get_counter("cl100k"))
    path = save(trials, summarise(trials), paired_report(trials), {}, mode="mock")
    assert path.parent.name == "mock"
    assert json.loads(path.read_text())["mode"] == "mock"


def test_live_mode_without_credentials_refuses(monkeypatch):
    for var in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    from entropy42.models.anthropic import AnthropicClient

    client = AnthropicClient(budget=_budget(max_requests=1))
    with pytest.raises(BudgetExceeded, match="credential"):
        client._headers()


def test_access_notice_is_never_cached_or_accepted(monkeypatch, tmp_path):
    """A 200 response whose body is a quota/expiry notice must raise, not become an answer."""
    import json as _json

    import entropy42.models.anthropic as adapter
    import entropy42.models.base as base_mod

    monkeypatch.setattr(base_mod, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(adapter, "cached_response", lambda k: None)
    stored = []
    monkeypatch.setattr(adapter, "store_response", lambda k, r: stored.append(r))
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "dummy")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")

    client = adapter.AnthropicClient(budget=_budget(max_requests=3))
    client._protocol = "openai"

    class FakeResp:
        def __init__(self, body):
            self._body = body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    notice = {
        "choices": [
            {
                "message": {"content": "Your subscription has expired.\nAPI key status: expired"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 5, "completion_tokens": 10},
    }
    monkeypatch.setattr(
        adapter.urllib.request, "urlopen", lambda *a, **k: FakeResp(_json.dumps(notice).encode())
    )
    with pytest.raises(RuntimeError, match="rejected"):
        client.complete("hello", max_tokens=8)
    assert stored == [], "an access notice must never be cached as a response"
    assert client.ledger.failures == 1
    assert client.ledger.requests == 1


# ---------------------------------------------------------------- stats
def test_wilson_stays_in_unit_interval():
    for k, n in [(0, 10), (10, 10), (5, 10), (0, 0)]:
        lo, hi = wilson_ci(k, n)
        assert 0.0 <= lo <= hi <= 1.0


def test_mcnemar_detects_asymmetric_discordance():
    a = [True] * 20 + [False] * 5
    b = [False] * 20 + [False] * 5
    m = mcnemar(a, b, "a", "b")
    assert m.a_only == 20 and m.b_only == 0
    assert m.p_value is not None and m.p_value < 0.01


def test_bootstrap_identical_inputs_give_zero_interval():
    a = [True, False, True]
    point, lo, hi = bootstrap_accuracy_diff(a, a, n_boot=200)
    assert point == lo == hi == 0.0
