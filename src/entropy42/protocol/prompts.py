"""Response policies: the instruction half of the comprehension prompt.

Every experiment in this project renders the same fixed template
(``entropy42.prompt.PROMPT_TEMPLATE``), which asks for brief reasoning and then a final
``ANSWER: <value>`` line. Output tokens dominate cost at realistic price ratios, and the
historical measurements never separated *visible answer length* from *billed reasoning
tokens*. This module freezes that question as a versioned set of response policies.

Rules
-----
* ``p0-historical`` is byte-identical to ``entropy42.prompt.PROMPT_TEMPLATE``. It is kept so
  the historical brief-reasoning measurement stays reproducible, and a test asserts the
  byte equality; if either copy drifts, the test fails.
* A policy changes only the *instruction*. The payload, the legend and the question are
  inserted at the same positions in every policy, so a policy contrast is not a prompt-size
  contrast.
* ``PROTOCOL_VERSION`` must be bumped whenever any template text changes, and the hash covers
  the texts, the version and the case file.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from entropy42.prompt import PROMPT_TEMPLATE

# Bump on any change to a template, the version string, or the hash inputs.
PROTOCOL_VERSION = "rp-v1"

# The historical frame, shared by every policy so the only difference is the instruction.
_HISTORICAL_FRAME = """You are given a dataset in a specific textual format.

<data>
{payload}
</data>
{legend_note}Answer this question using only the data above.

Question: {question}

"""

# --------------------------------------------------------------------------- policies
# p0 keeps the legacy template verbatim; it is not re-derived from _HISTORICAL_FRAME so the
# byte equality with entropy42.prompt is checked, not assumed.
P0_HISTORICAL = PROMPT_TEMPLATE

# p1 removes the reasoning request and keeps the answer grammar identical to p0's final line.
P1_ANSWER_ONLY = _HISTORICAL_FRAME + (
    "Reply with the final answer on a single line in exactly this form, and write nothing "
    "else:\nANSWER: <value>\n"
)

# p2 asks for one JSON object with a short reason and the same answer value.
P2_STRUCTURED = _HISTORICAL_FRAME + (
    "Reply with exactly one JSON object and nothing else. It must have exactly these keys, in "
    "this order:\n"
    '  "reason": one sentence of at most 25 words, naming the decisive row(s) or the '
    "computation;\n"
    '  "answer": the answer, as a string.\n'
    "No other keys, no commentary, no code fences.\n"
    'Example shape: {{"reason": "...", "answer": "..."}}\n'
)

# p3 is not a policy in this protocol; the documented reason lives in UNAVAILABLE below and
# tests/test_protocol.py asserts the gap cannot be filled with an invented parameter.

#: Why p3 is not a policy in this protocol.
P3_UNAVAILABLE_REASON = (
    "Not run. The only transport in this project is the OpenAI-compatible chat route "
    "(src/entropy42/models/openai_compat.py, POST /v1/chat/completions) and reports/RELAY_METADATA.md "
    "documents what that relay exposes: usage counters, prompt-cache counters, and an optional "
    "reasoning_content field on choices[0].message. It documents no request-side parameter that "
    "controls reasoning tokens - no reasoning_effort, no budget_tokens, no reasoning split in "
    "usage - and the relay's served model identity is itself unverified, so a guessed parameter "
    "could not be attributed to a known backend. The client body is exactly {model, messages, "
    "temperature, max_tokens|max_completion_tokens} and no other field is documented as "
    "accepted. Inventing a parameter would make p3 an unattributable arm. p3 is therefore marked "
    "unavailable, and the reasoning/output separation is measured observationally instead: the "
    "harness records reasoning_chars and finish_reason per trial, and the analysis reports billed "
    "output tokens minus visible answer tokens as the reasoning residual."
)


@dataclass(frozen=True)
class Policy:
    """One frozen response policy: its instruction text and whether it asks for reasoning."""

    policy_id: str
    text: str
    asks_reasoning: bool
    note: str = ""


def _policy_p0() -> Policy:
    return Policy(
        policy_id="p0-historical",
        text=P0_HISTORICAL,
        asks_reasoning=True,
        note="The historical brief-reasoning template, verbatim.",
    )


def _policy_p1() -> Policy:
    return Policy(
        policy_id="p1-answer-only",
        text=P1_ANSWER_ONLY,
        asks_reasoning=False,
        note="Answer line only; no reasoning requested. The reference policy.",
    )


def _policy_p2() -> Policy:
    return Policy(
        policy_id="p2-structured",
        text=P2_STRUCTURED,
        asks_reasoning=True,
        note="One JSON object with a bounded one-sentence reason and the answer value.",
    )


#: Registry in protocol order. p3 is deliberately absent: see UNAVAILABLE.
PROTOCOLS: dict[str, Policy] = {
    p.policy_id: p for p in (_policy_p0(), _policy_p1(), _policy_p2())
}

#: Policies this protocol runs, in the order the analysis reports them.
POLICY_IDS: tuple[str, ...] = tuple(PROTOCOLS)

#: Policy ids that are defined but not run, with the documented reason.
UNAVAILABLE: dict[str, str] = {"p3-reasoning-budget": P3_UNAVAILABLE_REASON}

#: The plain instruction text of a policy, with the frame removed (everything after the
#: question). Used by the analysis to report how much instruction text each policy adds.
INSTRUCTIONS: dict[str, str] = {
    pid: sp.text.split("Question: {question}\n\n", 1)[-1] for pid, sp in PROTOCOLS.items()
}


# --------------------------------------------------------------------------- assembly
def render(policy_id: str, payload: str, legend: str, question: str) -> str:
    """Render ``policy_id`` around the payload, its optional legend and the question.

    Identical contract to ``entropy42.prompt.assemble_prompt``; only the instruction differs.
    """
    sp = PROTOCOLS.get(policy_id)
    if sp is None:
        raise KeyError(f"unknown response policy {policy_id!r}; have {list(PROTOCOLS)}")
    legend_note = f"\nFormat explanation: {legend}\n" if legend else ""
    return sp.text.format(payload=payload, legend_note=legend_note, question=question)


#: Backwards-compatible alias used by the runners.
assemble = render


def instructions(policy_id: str) -> str:
    """The policy's instruction text, without the data frame or the question."""
    sp = PROTOCOLS.get(policy_id)
    if sp is None:
        raise KeyError(f"unknown response policy {policy_id!r}; have {list(PROTOCOLS)}")
    return INSTRUCTIONS[policy_id]


def asks_reasoning(policy_id: str) -> bool:
    """Whether this policy asks the model to reason (as opposed to answer directly)."""
    sp = PROTOCOLS.get(policy_id)
    if sp is None:
        raise KeyError(f"unknown response policy {policy_id!r}; have {list(PROTOCOLS)}")
    return sp.asks_reasoning


def policy_text(policy_id: str) -> str:
    """The full frozen template text of a policy, including the frame."""
    sp = PROTOCOLS.get(policy_id)
    if sp is None:
        raise KeyError(f"unknown response policy {policy_id!r}; have {list(PROTOCOLS)}")
    return sp.text


#: Convenience mapping for tools that want the raw texts in registry order.
POLICY_TEXTS: dict[str, str] = {pid: PROTOCOLS[pid].text for pid in PROTOCOLS}


# --------------------------------------------------------------------------- hashing
def protocol_hash_inputs(case_file: Any = None) -> dict[str, Any]:
    """The exact inputs the protocol hash covers, in a stable JSON-serialisable shape.

    ``case_file`` may be a path (hashed by content), a parsed object, or ``None`` when only the
    policy half of the protocol is being identified.
    """
    if case_file is None:
        case_digest = None
    elif isinstance(case_file, (str, Path)):
        case_digest = hashlib.sha256(Path(case_file).read_bytes()).hexdigest()
    else:
        case_digest = hashlib.sha256(
            json.dumps(case_file, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
    return {
        "version": PROTOCOL_VERSION,
        "policies": {pid: PROTOCOLS[pid].text for pid in PROTOCOLS},
        "unavailable": dict(UNAVAILABLE),
        "case_file_sha256": case_digest,
    }


def protocol_hash(case_file: Any = None) -> str:
    """Stable 12-hex-char identity of (policy version, policy texts, case file)."""
    blob = json.dumps(protocol_hash_inputs(case_file), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


#: Hash of the policy half alone (no case file). The suite builder writes the full hash.
PROTOCOL_HASH = protocol_hash()

#: Every public name, so ``from entropy42.protocol import *`` is explicit.
__all__ = [
    "INSTRUCTIONS",
    "P0_HISTORICAL",
    "P1_ANSWER_ONLY",
    "P2_STRUCTURED",
    "P3_UNAVAILABLE_REASON",
    "POLICY_IDS",
    "POLICY_TEXTS",
    "PROTOCOL_HASH",
    "PROTOCOL_VERSION",
    "PROTOCOLS",
    "UNAVAILABLE",
    "Policy",
    "asks_reasoning",
    "assemble",
    "instructions",
    "policy_text",
    "protocol_hash",
    "protocol_hash_inputs",
    "render",
]
