"""Pricing regimes and per-class token accounting for the offline selector.

The cost model follows the shared economics schema used across the v0.2.1 research
artifacts (``agent-briefs/shared-economics-schema.md``):

* input, cached input and output tokens are counted **separately** and priced separately;
* a cost is always ``tokens * price / 1e6`` per class, never a single blended rate;
* ``cost_per_correct_answer`` divides the total cost of *all* attempts by the number of
  correct answers, so a failed attempt that burned tokens is still charged.

Nothing here ranks representations by a combined token count. ``TokenCounts.total_tokens``
exists for reporting only and is never used as an objective.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# The project's canonical price vector is the single source of truth (shared economics
# schema rule 10); this module only sweeps ratios away from it and never restates it.
from entropy42.evaluators.economics import RELATIVE_PRICING as _CANONICAL

__all__ = [
    "Pricing",
    "TokenCounts",
    "relative_regime",
    "DEFAULT_CACHE_RATIO",
]

#: Cached input is priced at this fraction of uncached input in the relative regimes.
DEFAULT_CACHE_RATIO = 0.1


@dataclass(frozen=True)
class TokenCounts:
    """Tokens of one request, split by billing class.

    ``input_uncached`` and ``input_cached`` are disjoint: the cached part is the subset of
    the prompt the provider served from its cache, and it is billed at ``input_cached``.
    """

    input_uncached: int = 0
    input_cached: int = 0
    output: int = 0

    @property
    def total_tokens(self) -> int:
        """Sum of the three classes. REPORTING ONLY -- never an optimisation objective."""
        return self.input_uncached + self.input_cached + self.output

    def to_schema(self) -> dict[str, Any]:
        """The ``tokens`` block of the shared economics schema."""
        return {
            "input_uncached": self.input_uncached,
            "input_cached": self.input_cached,
            "output": self.output,
        }


@dataclass(frozen=True)
class Pricing:
    """Per-million-token prices for the three billing classes.

    Prices are *relative* unless a caller supplies real ones: the default regimes set
    ``input_uncached = 1`` so a price ratio can be swept without claiming a vendor price.
    A relative vector carries ``currency="relative_units"`` and a ``basis`` string, exactly
    as the shared economics schema requires; a ``USD`` currency is only used when a reader
    supplied a real price.
    """

    input_uncached: float
    input_cached: float
    output: float
    observed: str = ""
    source: str = ""
    currency: str = "USD"
    unit: str = "per_million_tokens"
    basis: str = ""
    label: str = ""

    def cost(self, tokens: TokenCounts) -> float:
        """Cost of one request in ``currency`` (USD by default)."""
        return (
            tokens.input_uncached * self.input_uncached
            + tokens.input_cached * self.input_cached
            + tokens.output * self.output
        ) / 1e6

    def to_schema(self) -> dict[str, Any]:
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
        }


def relative_regime(
    output_ratio: float,
    *,
    cache_ratio: float | None = None,
    label: str = "",
) -> Pricing:
    """A relative regime derived from the canonical project price vector.

    The vector itself is not restated here: ``entropy42.evaluators.economics.RELATIVE_PRICING``
    is the single source of truth, and this function only moves the output:uncached-input
    ratio (and, optionally, the cached:uncached ratio) away from it. ``output_ratio`` is the
    economically meaningful knob (output tokens are usually far more expensive per token than
    input ones). No vendor price is claimed by these relative numbers.
    """
    base = _CANONICAL.input_uncached
    cache = (
        _CANONICAL.input_cached / base if cache_ratio is None else float(cache_ratio)
    )
    return Pricing(
        input_uncached=float(base),
        input_cached=float(base) * cache,
        output=float(base) * float(output_ratio),
        observed=_CANONICAL.observed,
        source=_CANONICAL.source,
        currency=_CANONICAL.currency,
        unit=_CANONICAL.unit,
        basis="ratios only; input_uncached = 1.0 by definition",
        label=label or f"relative:r={output_ratio:g},cache={cache:g}",
    )
