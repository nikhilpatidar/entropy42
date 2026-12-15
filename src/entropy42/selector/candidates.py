"""The codecs the offline selector may choose between, and how it proves they are lossless.

The selector never emits a representation it has not round-tripped: every candidate is
encoded, decoded again and compared to the source document with
``entropy42.exact.strict_equal``. A candidate that refuses the document, or that decodes to
something else, is marked ineligible with a reason instead of being silently dropped.

Candidate sets
--------------
``public``
    ``csv`` (typed CSV v2), ``offu_v2`` (OFFU V2) and ``json`` (minified JSON) -- the three
    stable formats in ``entropy42.registry``.
``extended``
    the public three plus the two development arms ``row_template`` and ``group_defaults``
    from ``entropy42.codecs.candidates``.

``toon`` is deliberately absent from both sets: it is an optional external dependency and it
is unavailable for 42 of the 120 cases in the OOD corpus, so a selector that could pick it
could not be scored on the full held-out set. It is reported as a reference arm instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from entropy42.codecs.base import Codec, EncodeResult
from entropy42.exact import strict_equal

__all__ = [
    "CANDIDATE_SETS",
    "EncodedRepresentation",
    "EXTENDED_CANDIDATES",
    "PUBLIC_CANDIDATES",
    "build_candidate",
    "encode_candidate",
    "candidate_names",
]

#: The stable public formats.
PUBLIC_CANDIDATES: tuple[str, ...] = ("csv", "offu_v2", "json")

#: The public formats plus the two development arms.
EXTENDED_CANDIDATES: tuple[str, ...] = PUBLIC_CANDIDATES + ("row_template", "group_defaults")

#: Named candidate sets. The order inside a set is the deterministic tie-break order.
CANDIDATE_SETS: dict[str, tuple[str, ...]] = {
    "public": PUBLIC_CANDIDATES,
    "extended": EXTENDED_CANDIDATES,
}


def candidate_names(candidate_set: str = "public") -> tuple[str, ...]:
    """The ordered candidate names of ``candidate_set``."""
    try:
        return CANDIDATE_SETS[candidate_set]
    except KeyError:
        raise ValueError(
            f"unknown candidate set {candidate_set!r}; have {sorted(CANDIDATE_SETS)}"
        ) from None


def build_candidate(name: str, counter: Any = None) -> Codec:
    """Construct the codec for one candidate name.

    The two development arms live in ``entropy42.codecs.candidates``; they are imported lazily
    so a deployment that only wants the public formats does not pay for them.
    """
    if name == "csv":
        from entropy42.codecs.tabular_v2 import TypedCSVv2

        return TypedCSVv2()
    if name == "offu_v2":
        from entropy42.codecs.tabular_v2 import OffuV2Strict

        return OffuV2Strict(counter=counter)
    if name == "json":
        from entropy42.codecs.tabular_codecs import MinifiedJSON

        return MinifiedJSON()
    if name == "row_template":
        from entropy42.codecs.candidates import RowTemplate

        return RowTemplate(counter)
    if name == "group_defaults":
        from entropy42.codecs.candidates import GroupDefaults

        return GroupDefaults(counter)
    raise ValueError(f"unknown candidate {name!r}; have {sorted(CANDIDATE_SETS)}")


@dataclass(frozen=True)
class EncodedRepresentation:
    """One candidate encoded for one document.

    ``round_trips`` is the result of decoding the payload again and comparing it to the
    source document. A representation whose payload does not reproduce the document is
    never selected.
    """

    name: str
    payload: str
    legend: str
    round_trips: bool
    error: str = ""
    meta: dict[str, Any] | None = None

    @property
    def eligible(self) -> bool:
        return self.round_trips


def encode_candidate(name: str, doc: Any, counter: Any = None) -> EncodedRepresentation:
    """Encode ``doc`` with one candidate and verify the round trip.

    Never raises for a codec that refuses a document: the refusal is returned as an
    ineligible candidate with the reason attached.
    """
    try:
        codec = build_candidate(name, counter)
        enc: EncodeResult = codec.encode(doc)
    except Exception as exc:  # a codec that refuses this document is a normal outcome
        return EncodedRepresentation(name, "", "", False, f"encode failed: {exc!r}")
    try:
        back = codec.decode(enc.payload)
    except Exception as exc:
        return EncodedRepresentation(
            name, enc.payload, enc.legend, False, f"decode failed: {exc!r}", enc.meta
        )
    if not strict_equal(back, doc):
        return EncodedRepresentation(
            name, enc.payload, enc.legend, False, "round trip is not exact", enc.meta
        )
    return EncodedRepresentation(name, enc.payload, enc.legend, True, "", enc.meta)
