"""Pricing and token accounting for the offline selector.

These tests pin the economics contract: three separately priced token classes, no combined
token count anywhere in the objective, and a schema shape that matches the shared economics
contract used by the rest of the v0.2.1 research artifacts.
"""

from __future__ import annotations

import pytest

from entropy42.selector.pricing import (
    DEFAULT_CACHE_RATIO,
    Pricing,
    TokenCounts,
    relative_regime,
)


def test_cost_uses_the_three_classes_separately():
    pricing = relative_regime(5.0)
    assert pricing.input_uncached == 1.0
    assert pricing.input_cached == pytest.approx(DEFAULT_CACHE_RATIO)
    assert pricing.output == 5.0


def test_cached_input_is_cheaper_than_uncached_input():
    pricing = Pricing(input_uncached=3.0, input_cached=0.3, output=15.0)
    uncached = pricing.cost(TokenCounts(input_uncached=1_000_000))
    cached = pricing.cost(TokenCounts(input_cached=1_000_000))
    assert uncached == pytest.approx(3.0)
    assert cached == pytest.approx(0.3)
    assert cached < uncached


def test_output_is_priced_per_its_own_class():
    pricing = relative_regime(10.0)
    # 1M output tokens at ratio 10 and input price 1 -> 10.0
    assert pricing.cost(TokenCounts(output=1_000_000)) == pytest.approx(10.0)


def test_total_tokens_is_reporting_only():
    counts = TokenCounts(input_uncached=10, input_cached=5, output=3)
    assert counts.total_tokens == 18
    assert counts.to_schema() == {
        "input_uncached": 10,
        "input_cached": 5,
        "output": 3,
    }


def test_pricing_schema_shape():
    pricing = relative_regime(5.0, label="unit-test")
    schema = pricing.to_schema()
    assert set(schema) == {
        "observed",
        "source",
        "currency",
        "unit",
        "input_uncached",
        "input_cached",
        "output",
        "basis",
    }
    assert schema["unit"] == "per_million_tokens"
    # A relative vector is not a vendor quote: it carries its own currency and basis.
    assert schema["currency"] == "relative_units"
    assert schema["basis"]
    # No vendor price may be implied by a relative regime.
    assert "relative" in schema["source"]


def test_relative_regime_moves_the_output_price_only():
    cheap = relative_regime(1.0)
    dear = relative_regime(50.0)
    assert cheap.input_uncached == dear.input_uncached
    assert cheap.input_cached == dear.input_cached
    assert dear.output == 50 * cheap.output


def test_the_r5_regime_is_the_canonical_vector():
    """No second price vector: r=5 here must equal the project's canonical one."""
    from entropy42.evaluators.economics import RELATIVE_PRICING as canonical

    regime = relative_regime(canonical.output / canonical.input_uncached)
    assert regime.input_uncached == pytest.approx(canonical.input_uncached)
    assert regime.input_cached == pytest.approx(canonical.input_cached)
    assert regime.output == pytest.approx(canonical.output)
    assert regime.observed == canonical.observed
    assert regime.source == canonical.source
    assert regime.currency == canonical.currency
