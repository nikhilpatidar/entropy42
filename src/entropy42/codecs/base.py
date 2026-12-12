"""Core codec abstractions.

Design principles
-----------------
* A codec transforms *a document* (Python object or text) into a *self-contained
  representation*: a string that an LLM could read, together with the knowledge of
  whether the transform is lossless (``lossless=True``) and, if so, a decoder that
  reproduces the original *exactly* (as a canonical form; see ``canonicalize``).

* Every representation's cost is measured in **tokens** with a real tokenizer
  (``entropy42.tokenizers``). Codecs never report token savings themselves; the
  measurement layer owns that.

* The representation must carry its own dictionary / decoder description where one is
  needed. ``EncodeResult.payload`` is exactly what would be placed in the prompt.
  ``EncodeResult.legend`` is a separate, *human-readable* explanation that a user would
  place once per prompt when a codec needs one. When ``legend`` is non-empty the cost
  model must decide whether to amortise it (see ``CostModel``); we never hide it.

* ``fidelity`` states what information survives the transform:
    - ``LOSSY_EXACT_QA``    : exact answers to the task are preserved (e.g. only
                              formatting changed; values intact).
    - ``LOSSY_TASK``        : some values are dropped but task answers are intended to
                              survive (e.g. truncation); must be *proven* by evaluation.
    - ``VECTOR_APPROX``     : values are approximated.
  ``lossless=True`` implies deterministic byte-exact reconstruction modulo
  ``canonicalize`` (e.g. whitespace/ordering in JSON).
"""
from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Fidelity(str, Enum):
    LOSSLESS = "lossless"
    LOSSY_EXACT_QA = "lossy_exact_qa"
    LOSSY_TASK = "lossy_task"
    VECTOR_APPROX = "vector_approx"


@dataclass(frozen=True)
class EncodeResult:
    """Output of a codec.

    payload: text placed in the prompt (counted in tokens).
    legend:  optional per-prompt explanation, counted separately, amortisable.
    meta:    provenance (e.g. chosen strategy, exceptions count) for analysis; never
             required by the decoder.
    """

    payload: str
    legend: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


class Codec(ABC):
    """Base class for reversible / task-preserving encodings."""

    name: str = "base"
    fidelity: Fidelity = Fidelity.LOSSLESS

    @abstractmethod
    def encode(self, doc: Any) -> EncodeResult: ...

    @abstractmethod
    def decode(self, payload: str) -> Any:
        """Inverse of ``encode`` for self-contained codecs.

        Codecs that require a shared dictionary raise ``NotDecodable`` if their payload
        omits it; the harness then falls back to byte-level comparison.
        """

    # ---- utilities -------------------------------------------------------------
    def supports(self, doc: Any) -> bool:  # noqa: ARG002
        return True

    @staticmethod
    def canonicalize(doc: Any) -> Any:
        """Canonical form used when claiming exact reconstruction.

        JSON round-tripping through ``json.dumps``/``json.loads`` normalises key order
        (insertion order preserved) but not whitespace. Codecs that rewrite syntax
        compare against ``canonical_json``.
        """
        return doc


class NotDecodable(RuntimeError):
    pass


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=False, separators=(",", ":"))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]