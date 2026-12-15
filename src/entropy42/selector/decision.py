"""The decision rule: choose a representation by predicted monetary cost per correct answer.

The rule is deterministic, offline and inspectable. Given a document and a pricing regime it

1. encodes the document with every candidate representation and keeps only the ones that
   reproduce the document exactly;
2. counts the payload tokens of each (this is the *exact*, locally measurable part of the
   input side -- no model is called);
3. predicts the provider's input tokens, cached input tokens and output tokens from the
   fitted :class:`~entropy42.selector.costmodel.CostModel`;
4. prices each candidate with the three separate prices and divides by the candidate's
   estimated probability of being answered correctly, giving a predicted **cost per correct
   answer**;
5. takes the cheapest eligible candidate. Ties are broken by the candidate set's fixed
   order, so the same inputs always give the same answer.

The rule never consults the question, the answer, or any outcome of the evaluation suite --
only the document, the fitted coefficients and the prices. Every number it used is returned in
the :class:`Decision`, so the choice can be re-derived by hand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from entropy42.selector.candidates import candidate_names, encode_candidate
from entropy42.selector.costmodel import CostModel
from entropy42.selector.pricing import Pricing, TokenCounts

__all__ = [
    "CandidateDecision",
    "Decision",
    "decide",
    "decide_with_token_counts",
    "payload_token_count",
    "select_representation",
]


def payload_token_count(payload: str, legend: str, counter: Any) -> int:
    """Local token count of ``payload`` plus its legend (the convention used when fitting)."""
    text = payload + (("\n" + legend) if legend else "")
    return counter.count(text)


@dataclass(frozen=True)
class CandidateDecision:
    """What the rule computed for one candidate representation."""

    name: str
    eligible: bool
    reason: str
    payload_tokens: int
    predicted_tokens: TokenCounts
    predicted_cost: float
    predicted_cost_per_correct: float
    accuracy_estimate: float

    def to_schema(self) -> dict[str, Any]:
        return {
            "representation": self.name,
            "eligible": self.eligible,
            "reason": self.reason,
            "payload_tokens": self.payload_tokens,
            "predicted_tokens": self.predicted_tokens.to_schema(),
            "predicted_cost_usd": self.predicted_cost,
            "predicted_cost_per_correct_answer": self.predicted_cost_per_correct,
            "estimated": True,
            "accuracy_estimate": self.accuracy_estimate,
        }


@dataclass(frozen=True)
class Decision:
    """The chosen representation and the full audit trail that produced it."""

    chosen: str
    candidates: tuple[CandidateDecision, ...]
    pricing: Pricing
    model_label: str = ""
    candidate_set: str = "public"

    @property
    def winner(self) -> CandidateDecision | None:
        for cand in self.candidates:
            if cand.name == self.chosen:
                return cand
        return None

    def rationale(self) -> str:
        """One human-readable line per candidate, cheapest last."""
        lines = [f"pricing: {self.pricing.label or self.pricing.source}"]
        for cand in sorted(self.candidates, key=lambda c: (not c.eligible, c.predicted_cost_per_correct)):
            mark = "*" if cand.name == self.chosen else " "
            if not cand.eligible:
                lines.append(f"{mark} {cand.name:16} ineligible: {cand.reason}")
            else:
                lines.append(
                    f"{mark} {cand.name:16} payload={cand.payload_tokens:7} "
                    f"in={cand.predicted_tokens.input_uncached + cand.predicted_tokens.input_cached:7} "
                    f"cached={cand.predicted_tokens.input_cached:6} "
                    f"out~{cand.predicted_tokens.output:6} "
                    f"cost/correct={cand.predicted_cost_per_correct:.8f}"
                )
        return "\n".join(lines)

    def to_schema(self) -> dict[str, Any]:
        """An economics-schema-shaped record of the decision."""
        win = self.winner
        return {
            "pricing": self.pricing.to_schema(),
            "chosen": self.chosen,
            "candidate_set": self.candidate_set,
            "model": self.model_label,
            "candidates": [c.to_schema() for c in self.candidates],
            "predicted_cost_usd": None if win is None else win.predicted_cost,
            "predicted_cost_per_correct_answer": (
                None if win is None else win.predicted_cost_per_correct
            ),
            "estimated": True,
        }


def decide(
    payloads: dict[str, tuple[str, str]],
    pricing: Pricing,
    model: CostModel,
    *,
    candidate_set: str | None = None,
    model_name: str = "",
    counter: Any,
) -> Decision:
    """Apply the decision rule to already-encoded candidates.

    ``payloads`` maps a representation name to ``(payload, legend)``. It exists so the
    evaluation can price the exact payloads that were sent, and so the rule can be tested
    without re-encoding anything.
    """
    counts = {
        name: payload_token_count(payload, legend, counter)
        for name, (payload, legend) in payloads.items()
    }
    return decide_with_token_counts(
        counts,
        pricing,
        model,
        candidate_set=candidate_set,
        model_name=model_name,
    )


def decide_with_token_counts(
    payload_tokens: dict[str, int],
    pricing: Pricing,
    model: CostModel,
    *,
    candidate_set: str | None = None,
    model_name: str = "",
) -> Decision:
    """Apply the decision rule to payloads whose token counts are already known.

    This is the form the evaluation uses: the records carry the exact local token count of
    every payload that was actually sent, so no payload is re-encoded and no token is
    re-counted differently than it was measured.
    """
    names = candidate_names(candidate_set or model.candidate_set)
    candidates: list[CandidateDecision] = []
    for name in names:
        if name not in payload_tokens:
            continue
        n_payload = payload_tokens[name]
        prof = model.profile(name, model_name)
        if prof is None:
            candidates.append(
                CandidateDecision(
                    name=name,
                    eligible=False,
                    reason="no fitted profile for this representation",
                    payload_tokens=n_payload,
                    predicted_tokens=TokenCounts(),
                    predicted_cost=math.inf,
                    predicted_cost_per_correct=math.inf,
                    accuracy_estimate=0.0,
                )
            )
            continue
        tokens = prof.predict_tokens(n_payload)
        cost = pricing.cost(tokens)
        candidates.append(
            CandidateDecision(
                name=name,
                eligible=True,
                reason="",
                payload_tokens=n_payload,
                predicted_tokens=tokens,
                predicted_cost=cost,
                predicted_cost_per_correct=cost / max(prof.accuracy, 1e-9),
                accuracy_estimate=prof.accuracy,
            )
        )
    eligible = [c for c in candidates if c.eligible]
    if not eligible:
        raise ValueError("no eligible candidate representation: every codec refused the document")
    # Strict less-than keeps the first candidate in the set's order on a tie.
    best = eligible[0]
    for cand in eligible[1:]:
        if cand.predicted_cost_per_correct < best.predicted_cost_per_correct:
            best = cand
    return Decision(
        chosen=best.name,
        candidates=tuple(candidates),
        pricing=pricing,
        model_label=model_name,
        candidate_set=candidate_set or model.candidate_set,
    )


def select_representation(
    doc: Any,
    pricing: Pricing,
    model: CostModel,
    *,
    candidate_set: str | None = None,
    model_name: str = "",
    counter: Any = None,
) -> Decision:
    """Choose a representation for ``doc`` under ``pricing``.

    The document is encoded once per candidate and every payload is round-trip verified
    before it is priced, so the selector can never choose a lossy representation.
    """
    if counter is None:
        from entropy42.tokenizers import get_counter

        counter = get_counter("cl100k")
    names = candidate_names(candidate_set or model.candidate_set)
    payloads: dict[str, tuple[str, str]] = {}
    rejected: dict[str, str] = {}
    for name in names:
        enc = encode_candidate(name, doc, counter)
        if enc.eligible:
            payloads[name] = (enc.payload, enc.legend)
        else:
            rejected[name] = enc.error
    if not payloads:
        raise ValueError(f"no candidate could encode the document: {rejected}")
    decision = decide(
        payloads,
        pricing,
        model,
        candidate_set=candidate_set,
        model_name=model_name,
        counter=counter,
    )
    if rejected:
        candidates = tuple(
            cand
            if cand.name not in rejected
            else CandidateDecision(
                name=cand.name,
                eligible=False,
                reason=rejected[cand.name],
                payload_tokens=0,
                predicted_tokens=TokenCounts(),
                predicted_cost=math.inf,
                predicted_cost_per_correct=math.inf,
                accuracy_estimate=0.0,
            )
            for cand in decision.candidates
        )
        decision = Decision(
            chosen=decision.chosen,
            candidates=candidates,
            pricing=decision.pricing,
            model_label=decision.model_label,
            candidate_set=decision.candidate_set,
        )
    return decision
