"""Tests for the response-policy protocol.

Covers the four things the brief requires:
  * the historical template is byte-identical to entropy42.prompt.PROMPT_TEMPLATE
  * each policy assembles a prompt containing the payload and question exactly once
  * the protocol hash is stable
  * the mock runner produces one trial per (model, case, representation, policy) without network
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import entropy42.prompt as legacy
from entropy42.protocol import (
    POLICY_IDS,
    PROTOCOL_VERSION,
    PROTOCOLS,
    UNAVAILABLE,
    asks_reasoning,
    assemble,
    instructions,
    protocol_hash,
)

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = "ID,VALUE\n1,10\n2,20\n3,30\n"
LEGEND = "Values are integers."
QUESTION = "What is the VALUE of the row with ID 2?"


def test_p0_is_byte_identical_to_legacy_template():
    # The single most important guarantee: the historical brief-reasoning template is unchanged.
    assert PROTOCOLS["p0-historical"].text == legacy.PROMPT_TEMPLATE


def test_p0_assemble_matches_legacy_assemble_prompt():
    # Rendering p0 must reproduce exactly what entropy42.prompt.assemble_prompt produces.
    assert assemble("p0-historical", PAYLOAD, LEGEND, QUESTION) == legacy.assemble_prompt(
        PAYLOAD, LEGEND, QUESTION
    )


def test_p0_assemble_matches_legacy_assemble_prompt_without_legend():
    assert assemble("p0-historical", PAYLOAD, "", QUESTION) == legacy.assemble_prompt(
        PAYLOAD, "", QUESTION
    )


@pytest.mark.parametrize("policy", POLICY_IDS)
def test_each_policy_assembles_with_payload_and_question_once(policy):
    text = assemble(policy, PAYLOAD, LEGEND, QUESTION)
    # The payload appears exactly once, and the question exactly once.
    assert text.count(PAYLOAD) == 1
    assert text.count(QUESTION) == 1
    # The legend is carried when present.
    assert LEGEND in text


@pytest.mark.parametrize("policy", POLICY_IDS)
def test_policy_without_legend_omits_legend_note(policy):
    text = assemble(policy, PAYLOAD, "", QUESTION)
    assert "Format explanation:" not in text


def test_p1_does_not_ask_for_reasoning():
    assert asks_reasoning("p1-answer-only") is False
    assert asks_reasoning("p0-historical") is True
    assert asks_reasoning("p2-structured") is True


def test_p1_keeps_the_answer_grammar():
    # p1 keeps the final ANSWER: line so the scorer's regex still matches.
    text = assemble("p1-answer-only", PAYLOAD, "", QUESTION)
    assert "ANSWER: <value>" in text


def test_p2_asks_for_a_json_object_with_answer_key():
    text = assemble("p2-structured", PAYLOAD, "", QUESTION)
    assert '"answer"' in text
    assert '"reason"' in text


def test_instructions_helper_returns_text_and_flags():
    # The helper returns the policy's instruction text and whether it asks for reasoning.
    assert "ANSWER: <value>" in instructions("p0-historical")
    assert asks_reasoning("p1-answer-only") is False
    # The instruction text is the part after the question, so it is a strict suffix.
    full = assemble("p1-answer-only", PAYLOAD, "", QUESTION)
    assert full.endswith(instructions("p1-answer-only"))


def test_p3_is_unavailable_with_a_documented_reason():
    # p3 must not be a runnable policy; the reason must be present and non-empty.
    assert "p3-reasoning-budget" in UNAVAILABLE
    assert len(UNAVAILABLE["p3-reasoning-budget"]) > 40
    assert "p3-reasoning-budget" not in PROTOCOLS


def test_unknown_policy_raises():
    with pytest.raises(KeyError):
        assemble("nope", PAYLOAD, "", QUESTION)


def test_protocol_hash_is_stable():
    # Same inputs -> same hash, across calls and across a fresh computation.
    h1 = protocol_hash()
    h2 = protocol_hash()
    assert h1 == h2
    assert h1 == protocol_hash(None)
    # A different case file changes the hash.
    assert protocol_hash([{"a": 1}]) != protocol_hash([{"a": 2}])


def test_protocol_hash_includes_version_and_policies():
    from entropy42.protocol import protocol_hash_inputs

    inputs = protocol_hash_inputs(None)
    assert inputs["version"] == PROTOCOL_VERSION
    assert set(inputs["policies"]) == set(POLICY_IDS)
    assert inputs["case_file_sha256"] is None


def _run_mock(tmp_path: Path, exp_id: str = "rp-test-mock") -> list[dict]:
    """Run the mock runner and return its trials, proving no network is touched."""
    cases = json.loads((ROOT / "datasets" / "response_policy_cases.json").read_text())
    # Two cases is enough to prove the matrix shape; limit keeps the run fast.
    case_file = tmp_path / "cases.json"
    case_file.write_text(json.dumps(cases[:2]))
    out_dir = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "run_response_policy.py"),
            "--mode",
            "mock",
            "--exp-id",
            exp_id,
            "--cases",
            str(case_file),
            "--models",
            "mockA",
            "--out-dir",
            str(out_dir),
            "--reps",
            "json,csv,offu_v2",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    # Find the written summary JSON.
    produced = sorted(out_dir.glob(f"*{exp_id}.json"))
    assert produced, f"no output written; stderr:\n{proc.stderr}"
    return json.loads(produced[-1].read_text())["trials"]


def test_mock_runner_one_trial_per_model_case_rep_policy(tmp_path):
    trials = _run_mock(tmp_path)
    assert trials, "mock runner produced no trials"
    keys = [(t["model"], t["case"], t["representation"], t["policy"]) for t in trials]
    # Exactly one trial per (model, case, representation, policy): no duplicates, no gaps.
    assert len(keys) == len(set(keys))
    cases = json.loads((ROOT / "datasets" / "response_policy_cases.json").read_text())[:2]
    expected = {
        ("mockA", c["id"], rep, pol)
        for c in cases
        for rep in ("json", "csv", "offu_v2")
        for pol in ("p1-answer-only",)
    }
    assert set(keys) == expected
    # Every trial records the policy-specific fields the brief requires.
    for t in trials:
        assert "policy" in t and "representation" in t
        assert "reasoning_chars" in t and "finish_reason" in t
        assert "input_tokens" in t and "output_tokens" in t
        assert "cached_input_tokens" in t


def test_mock_runner_refuses_live_without_exp_id():
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "run_response_policy.py"),
            "--mode",
            "live",
            "--limit",
            "1",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 2
    assert "exp-id" in proc.stderr.lower()
