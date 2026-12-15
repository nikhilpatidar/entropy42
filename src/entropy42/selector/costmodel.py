"""The fitted cost model: how many tokens a representation will cost, and how likely it is right.

Three quantities are predicted for a candidate representation on a document:

``input tokens``
    The provider's prompt-token count is *not* the local ``cl100k`` count -- the served model
    has its own tokenizer, and the chat frame adds a constant. The model therefore calibrates
    provider input tokens against the local payload-token count with a per-representation
    affine fit ``input ~ slope * payload_tokens + intercept``. The intercept absorbs the
    instruction frame and the question, which are identical for every candidate.

``cached input tokens``
    Calibrated the same way. The relay reports cache hits in 512-token blocks, so the fit is
    noisy by construction; it is reported with its residual spread rather than hidden.

``output tokens``
    The part that is *not* predictable from the document. Measured output is dominated by how
    many rows the model has to walk to answer the question, and the interaction between a
    representation and the data family decides how much extra work a compressed form causes.
    The model therefore estimates output per representation from the *distribution* of output
    tokens seen for that representation while fitting, at a stated quantile, and says so.

The rule is deliberately inspectable: every number the decision uses is a fitted coefficient
or a measured statistic, and the decision returns them all.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from entropy42.selector.pricing import Pricing, TokenCounts
from entropy42.selector.records import TrialRecord

__all__ = [
    "CostModel",
    "RepresentationProfile",
    "choose_output_quantile",
    "fit_cost_model",
    "ols",
    "quantile",
]


def ols(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float]:
    """Ordinary least squares ``y ~ a*x + b``. Degenerate inputs return ``(1.0, 0.0)``."""
    n = len(xs)
    if n < 2:
        return (1.0, 0.0)
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    a = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0
    return a, my - a * mx


def quantile(values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile of ``values`` (``q`` in ``[0, 1]``)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if q <= 0:
        return float(ordered[0])
    if q >= 1:
        return float(ordered[-1])
    pos = q * (len(ordered) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo))


@dataclass(frozen=True)
class RepresentationProfile:
    """Everything the decision rule needs to know about one representation."""

    name: str
    model: str
    input_slope: float
    input_intercept: float
    cached_slope: float
    cached_intercept: float
    output_estimate: float
    output_quantile: float
    accuracy: float
    support: int = 0
    output_samples: int = 0
    notes: str = ""

    def predict_input(self, payload_tokens: int) -> int:
        return max(round(self.input_slope * payload_tokens + self.input_intercept), 0)

    def predict_cached(self, payload_tokens: int) -> int:
        return max(round(self.cached_slope * payload_tokens + self.cached_intercept), 0)

    def predict_tokens(self, payload_tokens: int) -> TokenCounts:
        """Predicted billed tokens for one request with this representation."""
        total = self.predict_input(payload_tokens)
        cached = min(self.predict_cached(payload_tokens), total)
        return TokenCounts(
            input_uncached=total - cached,
            input_cached=cached,
            output=max(round(self.output_estimate), 0),
        )

    def predict_cost(self, payload_tokens: int, pricing: Pricing) -> float:
        return pricing.cost(self.predict_tokens(payload_tokens))

    def predict_cost_per_correct(self, payload_tokens: int, pricing: Pricing) -> float:
        """Predicted cost of one *correct* answer.

        The denominator is the representation's estimated probability of being right, so a
        representation that is cheaper but less reliable is not automatically preferred.
        """
        return self.predict_cost(payload_tokens, pricing) / max(self.accuracy, 1e-9)


@dataclass(frozen=True)
class CostModel:
    """A fitted cost model: per-representation profiles plus the metadata of the fit."""

    profiles: dict[tuple[str, str], RepresentationProfile] = field(default_factory=dict)
    pooled: dict[str, RepresentationProfile] = field(default_factory=dict)
    candidate_set: str = "public"
    fitted_on: str = ""
    output_quantile: float = 0.9
    representation_order: tuple[str, ...] = ()

    def profile(self, name: str, model: str = "") -> RepresentationProfile | None:
        """The profile for ``name`` on ``model``, falling back to the pooled one."""
        if model:
            hit = self.profiles.get((name, model))
            if hit is not None:
                return hit
        return self.pooled.get(name)

    def predict_tokens(self, name: str, model: str, payload_tokens: int) -> TokenCounts | None:
        prof = self.profile(name, model)
        return None if prof is None else prof.predict_tokens(payload_tokens)

    def predict_cost(self, name: str, model: str, payload_tokens: int, pricing: Pricing) -> float:
        prof = self.profile(name, model)
        if prof is None:
            return math.inf
        return prof.predict_cost(payload_tokens, pricing)

    def predict_cost_per_correct(
        self, name: str, model: str, payload_tokens: int, pricing: Pricing
    ) -> float:
        prof = self.profile(name, model)
        if prof is None:
            return math.inf
        return prof.predict_cost_per_correct(payload_tokens, pricing)

    def to_schema(self) -> dict[str, Any]:
        """A JSON-serialisable snapshot of the fit, for the design document and the tests."""
        return {
            "candidate_set": self.candidate_set,
            "fitted_on": self.fitted_on,
            "output_quantile": self.output_quantile,
            "profiles": {
                f"{name}|{model}": {
                    "input_slope": p.input_slope,
                    "input_intercept": p.input_intercept,
                    "cached_slope": p.cached_slope,
                    "cached_intercept": p.cached_intercept,
                    "output_estimate": p.output_estimate,
                    "output_quantile": p.output_quantile,
                    "accuracy": p.accuracy,
                    "support": p.support,
                }
                for (name, model), p in sorted(self.profiles.items())
            },
        }


def _profile_from(
    records: Sequence[TrialRecord],
    name: str,
    model: str,
    output_quantile: float,
) -> RepresentationProfile | None:
    sub = [r for r in records if r.representation == name and (not model or r.model == model)]
    if not sub:
        return None
    inp = ols([r.payload_tokens for r in sub], [r.input_tokens for r in sub])
    cac = ols([r.payload_tokens for r in sub], [r.cached_input_tokens for r in sub])
    outs = [float(r.output_tokens) for r in sub]
    n_ok = sum(1 for r in sub if r.correct)
    # Laplace smoothing: a representation with a single record must not look perfect.
    accuracy = (n_ok + 1.0) / (len(sub) + 2.0)
    return RepresentationProfile(
        name=name,
        model=model,
        input_slope=inp[0],
        input_intercept=inp[1],
        cached_slope=cac[0],
        cached_intercept=cac[1],
        output_estimate=quantile(outs, output_quantile),
        output_quantile=output_quantile,
        accuracy=accuracy,
        support=len(sub),
        output_samples=len(outs),
    )


def fit_cost_model(
    records: Iterable[TrialRecord],
    *,
    candidate_set: str = "public",
    output_quantile: float = 0.9,
    fitted_on: str = "",
) -> CostModel:
    """Fit the cost model on ``records``.

    One profile per (representation, served model) plus a pooled profile per representation
    for callers that do not know which model will serve the request.
    """
    from entropy42.selector.candidates import candidate_names

    recs = list(records)
    names = candidate_names(candidate_set)
    profiles: dict[tuple[str, str], RepresentationProfile] = {}
    pooled: dict[str, RepresentationProfile] = {}
    for name in names:
        for model in sorted({r.model for r in recs}):
            prof = _profile_from(recs, name, model, output_quantile)
            if prof is not None:
                profiles[(name, model)] = prof
        prof = _profile_from(recs, name, "", output_quantile)
        if prof is not None:
            pooled[name] = prof
    return CostModel(
        profiles=profiles,
        pooled=pooled,
        candidate_set=candidate_set,
        fitted_on=fitted_on,
        output_quantile=output_quantile,
        representation_order=names,
    )


def choose_output_quantile(
    records: Iterable[TrialRecord],
    *,
    candidate_set: str = "public",
    quantiles: Sequence[float] = (0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 0.95, 1.0),
    price_ratios: Sequence[float] = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0),
) -> dict[str, Any]:
    """Pick the output quantile by leave-one-family-out CV **inside** the fitting records.

    The quantile is the only free knob of the cost model, and it trades the input side of the
    cost (known exactly) against the output side (known only as a distribution). A high
    quantile prices the output side conservatively, which is what stops the selector from
    betting on a compressed representation whose output inflation it cannot see.

    The selection never looks at a family outside ``records``; the outer evaluation calls it
    with the fitting families only.
    """
    from entropy42.selector.evaluation import evaluate_selector  # local import: avoids a cycle

    recs = list(records)
    families = sorted({r.family for r in recs})
    if len(families) < 2:
        return {"quantile": quantiles[0], "scores": {}, "note": "not enough families to select"}
    scores: dict[float, float] = {}
    for q in quantiles:
        total_cost = 0.0
        total_correct = 0
        for held in families:
            fit_on = [r for r in recs if r.family != held]
            hold_out = [r for r in recs if r.family == held]
            model = fit_cost_model(
                fit_on, candidate_set=candidate_set, output_quantile=q, fitted_on="inner"
            )
            out = evaluate_selector(
                model,
                hold_out,
                price_ratios=price_ratios,
                candidate_set=candidate_set,
                include_baselines=False,
            )
            for ratio in price_ratios:
                cell = out.arms["selector"][ratio]
                total_cost += cell.total_cost
                total_correct += cell.correct
        scores[q] = total_cost / total_correct if total_correct else math.inf
    best = min(scores, key=lambda q: (scores[q], q))
    return {"quantile": best, "scores": {str(q): v for q, v in scores.items()}}
