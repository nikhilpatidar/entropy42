"""The response-policy protocol: versioned instruction templates and their helpers.

Public surface::

    from entropy42.protocol import PROTOCOLS, PROTOCOL_VERSION, assemble, instructions

``assemble(policy, payload, legend, question)`` renders a policy around a representation.
``entropy42.prompt.assemble_prompt`` is the historical p0 path and is unchanged; the two are
byte-identical for p0 (asserted in tests/test_protocol.py).
"""

from entropy42.protocol.prompts import (
    INSTRUCTIONS,
    P0_HISTORICAL,
    P1_ANSWER_ONLY,
    P2_STRUCTURED,
    P3_UNAVAILABLE_REASON,
    POLICY_IDS,
    POLICY_TEXTS,
    PROTOCOL_HASH,
    PROTOCOL_VERSION,
    PROTOCOLS,
    UNAVAILABLE,
    Policy,
    asks_reasoning,
    assemble,
    instructions,
    policy_text,
    protocol_hash,
    protocol_hash_inputs,
    render,
)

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
