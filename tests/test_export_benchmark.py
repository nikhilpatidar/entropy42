"""The exported economics records must obey the shared v0.2.1 schema.

The site, the scorer and the offline reports all read the same records, so the rules that
make them comparable are checked here rather than trusted: a token class that is genuinely
unknown is ``null`` and never ``0``, ``derived.total_tokens`` is null whenever a class is,
``cost_usd`` is priced class by class, and the headline ``cost_per_correct_answer`` is the
every-trial-priced figure with the measured spend published beside it and never ranked.

The record itself is ``CellAccounting.to_record``'s, taken verbatim; what is checked here
is that the export kept it intact and that the site's own recomputation agrees with it.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE_DATA = ROOT / "site" / "data" / "benchmark.json"
TOKEN_CLASSES = ("input_uncached", "input_cached", "output")

#: The price vector the export publishes.
PRICING = {"input_uncached": 1.0, "input_cached": 0.1, "output": 5.0}


@pytest.fixture(scope="module")
def data() -> dict:
    return json.loads(SITE_DATA.read_text())


@pytest.fixture(scope="module")
def cells(data: dict) -> list[dict]:
    out = []
    for exp_key, exp in data["experiments"].items():
        for model, conds in exp["economics"]["cells"].items():
            for cond, record in conds.items():
                out.append({"experiment": exp_key, "model": model, "condition": cond,
                            "record": record})
    return out


def price_block(block: dict, record: dict, prices: dict) -> dict:
    """Price one token block - the calculation the browser performs.

    Mirrors the site's price panel: the three token classes are priced on their own rates,
    and a block whose usage is incomplete becomes an interval.
    """
    total_in = block["input_tokens_total"]
    cached = block["cached_input_tokens"]
    out_measured = block["output_tokens_measured"]
    out_cap = block["output_tokens_unrecorded_cap"]
    if cached is None:
        in_low = total_in * prices["input_cached"] / 1e6
        in_high = total_in * prices["input_uncached"] / 1e6
    else:
        in_low = in_high = (cached * prices["input_cached"]
                            + (total_in - cached) * prices["input_uncached"]) / 1e6
    out_low = out_measured * prices["output"] / 1e6
    out_high = (out_measured + out_cap) * prices["output"] / 1e6
    n_correct = record["n_correct"]
    if n_correct <= 0:
        return {"total_lower": None, "total_upper": None, "cpc": None,
                "cpc_lower": None, "cpc_upper": None}
    return {
        "total_lower": in_low + out_low,
        "total_upper": in_high + out_high,
        "cpc": (in_high + out_high) / n_correct,
        "cpc_lower": (in_low + out_low) / n_correct,
        "cpc_upper": (in_high + out_high) / n_correct,
    }


def price_cell(record: dict, prices: dict) -> dict:
    """The headline (every trial priced at its own request) plus the measured spend."""
    out = price_block(record["raw_usage"]["nominal"], record, prices)
    out["billed"] = price_block(record["raw_usage"]["billed"], record, prices)
    return out


def all_classes_known(record: dict) -> bool:
    return all(record["nominal"]["tokens"][c] is not None for c in TOKEN_CLASSES)


def test_price_model_keeps_the_web_contract(data: dict):
    """The React app reads these keys; dropping one would break the other site."""
    price_model = data["price_model"]
    for key in ("input", "cached_input_fraction", "output_ratios", "formula", "note"):
        assert key in price_model, key
    assert isinstance(price_model["output_ratios"], list)
    assert price_model["output_ratios"]
    assert "cached" in price_model["formula"]


def test_pricing_is_relative_and_never_a_vendor_quote(data: dict):
    """No dollar figure is claimed for a relay whose served identity is unverified."""
    pricing = data["price_model"]["pricing"]
    assert pricing["currency"] == "relative_units"
    assert pricing["unit"] == "per_million_tokens"
    assert pricing["observed"]
    assert pricing["source"]
    assert pricing["basis"]
    assert "$" not in json.dumps(data["price_model"])


def test_every_experiment_carries_economics(cells: list[dict]):
    assert cells, "no economics records were exported"


def test_record_has_the_shared_schema(cells: list[dict]):
    for cell in cells:
        r = cell["record"]
        for key in ("model", "pricing", "tokens", "derived", "cost_usd", "correct",
                    "attempts", "cost_per_correct_answer", "usage_complete",
                    "attempts_without_usage", "bounds", "basis", "null_causes",
                    "nominal", "billed", "billed_cost_per_correct_answer"):
            assert key in r, (cell, key)
        assert set(r["tokens"]) == set(TOKEN_CLASSES), cell
        assert set(r["cost_usd"]) == set(TOKEN_CLASSES) | {"total"}, cell
        assert set(r["derived"]) == {"total_tokens"}, cell
        assert r["model"] == cell["model"]
        assert r["label"] == cell["condition"]
        assert r["pricing"]["currency"] == "relative_units"


def test_the_two_bases_are_published_side_by_side(cells: list[dict]):
    """The headline ranks; the measured spend is published and never ranks."""
    for cell in cells:
        r = cell["record"]
        assert r["nominal"]["is_headline_basis"] is True, cell
        assert r["billed"]["is_measured_spend"] is True, cell
        assert r["nominal"]["cost_per_correct_answer"] == r["cost_per_correct_answer"], cell
        assert r["billed"]["cost_per_correct_answer"] == \
            r["billed_cost_per_correct_answer"], cell
        assert r["bounds"]["figure"] == "billed_cost_per_correct_answer", cell


def test_unknown_class_is_null_never_zero(cells: list[dict]):
    """A class that was never measured is null. Zero would be a claim, not a measurement."""
    for cell in cells:
        r = cell["record"]
        raw = r["raw_usage"]["nominal"]
        if raw["cached_input_tokens"] is None:
            assert r["tokens"]["input_cached"] is None, cell
            assert r["tokens"]["input_uncached"] is None, cell
            assert "Cached class not recorded" in r["null_causes"], cell
        else:
            assert r["tokens"]["input_cached"] == raw["cached_input_tokens"], cell
            assert r["tokens"]["input_uncached"] == (
                raw["input_tokens_total"] - raw["cached_input_tokens"]), cell
        if r["attempts_without_usage"]:
            assert r["tokens"]["output"] is None, cell
        else:
            assert r["tokens"]["output"] == raw["output_tokens_measured"], cell


def test_unknown_cache_split_keeps_the_known_input_total(cells: list[dict]):
    """An unknown cached class hides the split, not the volume.

    The provider reported the input tokens; only the cached/uncached split is missing.
    The record must keep the total and say the split is unknown, and it must never put
    that total into the separately priced uncached class.
    """
    saw_unknown = False
    for cell in cells:
        r = cell["record"]
        raw = r["raw_usage"]["nominal"]
        tot = r["input_tokens_total"]
        assert tot["nominal"] == raw["input_tokens_total"], cell
        if raw["cached_input_tokens"] is None:
            saw_unknown = True
            assert tot["split_known"] is False, cell
            assert tot["nominal"] is not None, cell
            assert r["tokens"]["input_uncached"] is None, cell
        else:
            assert tot["split_known"] is True, cell
    assert saw_unknown, "no cell with an unknown cache split; the test proves nothing"


def test_total_tokens_is_null_when_a_class_is_null(cells: list[dict]):
    for cell in cells:
        r = cell["record"]
        values = [r["tokens"][c] for c in TOKEN_CLASSES]
        if any(v is None for v in values):
            assert r["derived"]["total_tokens"] is None, cell
        else:
            assert r["derived"]["total_tokens"] == sum(values), cell


def test_cost_is_priced_class_by_class(cells: list[dict]):
    for cell in cells:
        r = cell["record"]
        pricing = r["pricing"]
        for name in TOKEN_CLASSES:
            count = r["tokens"][name]
            if count is None:
                assert r["cost_usd"][name] is None, cell
            else:
                expected = count * pricing[name] / 1e6
                assert r["cost_usd"][name] == pytest.approx(expected), cell
        if r["cost_usd"]["total"] is None:
            assert any(r["cost_usd"][c] is None for c in TOKEN_CLASSES), cell
        else:
            assert r["cost_usd"]["total"] == pytest.approx(
                sum(r["cost_usd"][c] for c in TOKEN_CLASSES)), cell


def test_cost_per_correct_answer_follows_the_schema(cells: list[dict]):
    for cell in cells:
        r = cell["record"]
        total = r["cost_usd"]["total"]
        if total is None or r["n_correct"] <= 0:
            assert r["cost_per_correct_answer"] is None, cell
        else:
            assert r["cost_per_correct_answer"] == pytest.approx(
                total / r["n_correct"]), cell


def test_null_cost_carries_mandatory_bounds(cells: list[dict]):
    """A cell with no headline still says how far off the truth could be."""
    for cell in cells:
        r = cell["record"]
        if r["cost_per_correct_answer"] is None:
            intervals = [
                r["bounds"]["cost_per_correct_answer"],
                r["nominal"]["bounds"]["cost_per_correct_answer"],
                r["billed"]["bounds"]["cost_per_correct_answer"],
            ]
            for bounds in intervals:
                assert bounds["lower"] is not None or r["n_correct"] == 0, (cell, bounds)
                if r["n_correct"] > 0:
                    assert bounds["lower"] <= bounds["upper"], (cell, bounds)
            assert r["bounds"].get("upper_end_assumption"), cell


def test_usage_complete_only_when_every_class_is_known(cells: list[dict]):
    """``usage_complete`` says every attempt reported its usage.

    It does not cover the cached-input class: a store can lack the provider's cache
    breakdown while every attempt that ran did report. A cell with a missing class is
    flagged through ``null_causes`` and priced as an interval.
    """
    for cell in cells:
        r = cell["record"]
        if r["usage_complete"]:
            assert r["attempts_without_usage"] == 0, cell
        if not all_classes_known(r):
            assert r["cost_per_correct_answer"] is None, cell
            assert r["null_causes"], cell


def test_estimates_are_labelled(cells: list[dict]):
    """Anything inferred carries ``estimated``: true next to it."""
    for cell in cells:
        r = cell["record"]
        if not r["usage_complete"] or not all_classes_known(r):
            assert r.get("estimated") is True, cell
        if r.get("estimated"):
            assert r.get("basis"), cell


def test_the_browser_recomputation_matches_the_export(cells: list[dict]):
    """The site prices a cell from ``raw_usage`` at the reader's prices.

    At the exported price vector that recomputation must reproduce the exported cost,
    cost per correct answer and bounds exactly - otherwise the explorer's numbers and
    the published data would disagree.
    """
    for cell in cells:
        r = cell["record"]
        priced = price_cell(r, PRICING)
        bounds = r["nominal"]["bounds"]["cost_per_correct_answer"]
        if r["n_correct"] > 0:
            assert priced["cpc_lower"] == pytest.approx(bounds["lower"]), cell
            assert priced["cpc_upper"] == pytest.approx(bounds["upper"]), cell
        if r["cost_per_correct_answer"] is not None:
            assert priced["cpc"] == pytest.approx(r["cost_per_correct_answer"]), cell


def test_recomputation_honours_other_prices(cells: list[dict]):
    """A reader's own price vector moves the numbers, and the ranking with them."""
    prices = {"input_uncached": 3.0, "input_cached": 0.3, "output": 15.0}
    for cell in cells:
        r = cell["record"]
        priced = price_cell(r, prices)
        if r["cost_per_correct_answer"] is not None:
            # The same token counts at three times the price cost three times as much.
            assert priced["cpc"] == pytest.approx(r["cost_per_correct_answer"] * 3.0), cell


def test_ranking_never_uses_total_tokens(data: dict):
    """The ranking metric is cost per correct answer; the combined count is reporting only."""
    ranking = data["schema"]["ranking"]
    assert "total_tokens" in ranking
    assert "never a sort key" in ranking
    assert data["schema"]["bases"]["headline"] == "cost_per_correct_answer"
    assert data["schema"]["bases"]["secondary"] == "billed_cost_per_correct_answer"


def test_export_is_deterministic(tmp_path: Path):
    """Two runs of the exporter must produce the same bytes."""
    outs = []
    for name in ("a.json", "b.json"):
        out = tmp_path / name
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "export_benchmark.py"),
             "--out", str(out), "--families-out", str(tmp_path / "fam.json")],
            check=True, capture_output=True, cwd=ROOT,
        )
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
