"""Pricing regimes and the cost formula used by the offline economics analysis.

The published records do **not** contain a price schedule: they contain token
counts.  Every dollar figure in ``reports/ECONOMICS_ANALYSIS.md`` therefore
names the regime it was computed under, and the regime is a repository artefact
with a date rather than a number recalled from memory.

Two regimes are carried:

``REPOSITORY_PRICING``
    The headline USD regime.  Its input and output prices are the ones the
    repository itself recorded in ``configs/eval_budget.json`` (an Opus-class
    relay assumption authorised on 2026-12-10).  The *cached* input price is
    not in that file: every analyser in the repository prices a cache hit at
    0.1x the uncached input price, so that ratio is applied here and the field
    is flagged ``estimated``.

``relative``
    The unit-price regime the repository's own analysers use (input = 1,
    cached = 0.1, output = r).  It carries no currency and exists so that the
    numbers here can be compared line for line with ``reports/OOD_V1.md`` and
    ``reports/E23_COST_TABLES.md``.  Its values are imported from
    ``entropy42.evaluators.economics`` (the canonical definition, shared
    economics schema rule 10) whenever that module is present in the tree; the
    local fallback carries the same numbers so the analysis still runs in a tree
    where the canonical module has not landed.

The ranking of representations is invariant to the price schedule as long as
the cached:uncached ratio and the output:uncached-input ratio are held fixed,
which is why the analysis reports a ratio sweep alongside the headline.

Cost formula (identical to ``scripts/analyse_ood.py`` and
``scripts/analyse_e24a.py``)::

    cost = (input_uncached * p_in + input_cached * p_cached + output * p_out) / 1e6
    cost_per_correct_answer = sum(cost over every billed attempt) / correct answers
"""

from __future__ import annotations

from dataclasses import dataclass, field

try:  # The canonical price vector lives in the scoring path (schema rule 10).
    from entropy42.evaluators.economics import RELATIVE_PRICING as CANONICAL_RELATIVE_PRICING
except ImportError:  # pragma: no cover - the canonical module has not landed in this tree
    CANONICAL_RELATIVE_PRICING = None

#: Output:uncached-input price ratios swept by the repository's analysers.
OUTPUT_RATIOS: tuple[int, ...] = (1, 2, 5, 10, 20, 50)

#: The cached-input price as a fraction of the uncached input price, as used by
#: every analyser in this repository (``PRICE_CACHED = 0.1``).
CACHED_FRACTION = 0.1

#: Date the headline price schedule was recorded in the repository.
PRICING_OBSERVED = "2026-12-10"

#: Where the headline price schedule is recorded.
PRICING_SOURCE = (
    "entropy42 configs/eval_budget.json (claude-opus-5-5 relay price assumption, "
    "authorised 2026-12-10)"
)

#: The relative vector as it stands in ``entropy42.evaluators.economics``.  These
#: are the values used when that module cannot be imported; they are mirrored
#: there and a test asserts that the two agree whenever the module is present.
_RELATIVE_FALLBACK = {
    "observed": "2026-12-13",
    "source": (
        "project relative price vector (input=1, cached input=0.1x input, output=5x input, "
        "per million tokens); ratios for comparison only, no vendor price is claimed"
    ),
    "currency": "relative_units",
    "unit": "per_million_tokens",
    "input_uncached": 1.0,
    "input_cached": 0.1,
    "output": 5.0,
}


@dataclass(frozen=True)
class Pricing:
    """A price schedule, in one unit, with the date it was observed."""

    observed: str
    source: str
    currency: str
    unit: str
    input_uncached: float
    input_cached: float
    output: float
    estimated_fields: tuple[str, ...] = field(default=())
    basis: str = ""

    def as_dict(self) -> dict[str, object]:
        """The ``pricing`` block of the shared economics schema."""
        return {
            "observed": self.observed,
            "source": self.source,
            "currency": self.currency,
            "unit": self.unit,
            "input_uncached": self.input_uncached,
            "input_cached": self.input_cached,
            "output": self.output,
            "basis": self.basis,
            "estimated_fields": list(self.estimated_fields),
        }

    def cost(self, uncached: int, cached: int, output: int) -> float:
        """Dollar cost of one request, from the three token classes."""
        return (
            uncached * self.input_uncached
            + cached * self.input_cached
            + output * self.output
        ) / 1e6


REPOSITORY_PRICING = Pricing(
    observed=PRICING_OBSERVED,
    source=PRICING_SOURCE,
    currency="USD",
    unit="per_million_tokens",
    input_uncached=15.0,
    input_cached=1.5,
    output=75.0,
    estimated_fields=("input_cached",),
    basis=(
        "Input and output prices are the Opus-class relay assumption recorded in "
        "configs/eval_budget.json (authorised 2026-12-10); the relay's real per-token "
        "prices are recorded nowhere in the repository, so the absolute dollars are a "
        "scale for a relay, not a quote. The cached-input price is the repository's "
        "0.1x ratio applied to the input price, not a published price, and is flagged "
        "estimated. The ranking of representations does not depend on the schedule."
    ),
)

#: The repository's unit-price regime, for comparison with the existing reports.
#: The values come from the canonical definition in
#: ``entropy42.evaluators.economics`` (schema rule 10); the fallback below only
#: applies in a tree where that module has not landed yet.
_RELATIVE_VECTOR = (
    {
        "observed": CANONICAL_RELATIVE_PRICING.observed,
        "source": CANONICAL_RELATIVE_PRICING.source,
        "currency": CANONICAL_RELATIVE_PRICING.currency,
        "unit": CANONICAL_RELATIVE_PRICING.unit,
        "input_uncached": CANONICAL_RELATIVE_PRICING.input_uncached,
        "input_cached": CANONICAL_RELATIVE_PRICING.input_cached,
        "output": CANONICAL_RELATIVE_PRICING.output,
    }
    if CANONICAL_RELATIVE_PRICING is not None
    else _RELATIVE_FALLBACK
)

#: Where the relative vector was read from: the canonical module, or the mirror.
RELATIVE_VECTOR_SOURCE = (
    "entropy42.evaluators.economics.RELATIVE_PRICING"
    if CANONICAL_RELATIVE_PRICING is not None
    else "local mirror of entropy42.evaluators.economics.RELATIVE_PRICING "
    "(canonical module absent from this tree)"
)

RELATIVE_PRICING = Pricing(
    observed=_RELATIVE_VECTOR["observed"],
    source=_RELATIVE_VECTOR["source"],
    currency=_RELATIVE_VECTOR["currency"],
    unit=_RELATIVE_VECTOR["unit"],
    input_uncached=_RELATIVE_VECTOR["input_uncached"],
    input_cached=_RELATIVE_VECTOR["input_cached"],
    output=_RELATIVE_VECTOR["output"],
    estimated_fields=(),
    basis="ratios only; input_uncached = 1.0 by definition",
)


def ratio_pricing(base: Pricing, output_ratio: int) -> Pricing:
    """``base`` with the output price moved to ``output_ratio`` x uncached input.

    This is the repository's sensitivity sweep expressed in the base currency:
    only the output:input ratio changes, so the schedule stays anchored to one
    recorded price.
    """
    return Pricing(
        observed=base.observed,
        source=base.source,
        currency=base.currency,
        unit=base.unit,
        input_uncached=base.input_uncached,
        input_cached=base.input_cached,
        output=base.input_uncached * output_ratio,
        estimated_fields=base.estimated_fields,
        basis=base.basis,
    )
