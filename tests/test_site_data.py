"""The website is reproducible from the published artifacts.

Guards the two failure modes that broke the site during the release: pages that link to a
missing file, and data that drifts from the trial stores it claims to summarise.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = ["index.html", "playground.html", "benchmarks.html", "cost.html", "research.html",
         "docs.html"]


@pytest.mark.parametrize("page", PAGES)
def test_page_exists_and_has_main(page):
    text = (SITE / page).read_text(encoding="utf-8")
    assert "<main" in text and "</main>" in text
    assert "Co-Authored-By" not in text and "Generated with" not in text


def test_internal_links_resolve():
    missing = []
    for page in PAGES:
        text = (SITE / page).read_text(encoding="utf-8")
        for href in re.findall(r'href="([^"#:]+)"', text):
            if href.startswith(("http://", "https://", "mailto:", "data:")):
                continue
            if not (SITE / href).exists():
                missing.append(f"{page} -> {href}")
    assert not missing, missing


def test_no_absolute_asset_paths():
    for page in PAGES:
        text = (SITE / page).read_text(encoding="utf-8")
        assert not re.search(r'(src|href)="/[^/]', text), page


def test_benchmark_data_shape():
    data = json.loads((SITE / "data" / "benchmark.json").read_text())
    assert set(data) >= {"experiments", "models", "price_model"}
    for key in ("E20", "E23", "E24-A", "E24-B", "E24-Selection"):
        assert key in data["experiments"], key
        exp = data["experiments"][key]
        assert exp["n_trials"] > 0
        assert exp["summary"]
    # price model documents the three-term formula
    assert "cached" in data["price_model"]["formula"]


def test_benchmark_data_matches_public_stores():
    """Rerun the exporter and compare: the committed site data must not drift."""
    out = ROOT / "results" / "public" / "_check_benchmark.json"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "export_benchmark.py"),
         "--out", str(out), "--families-out", str(ROOT / "results" / "public" / "_check_fam.json")],
        check=True, capture_output=True)
    try:
        assert json.loads(out.read_text()) == json.loads(
            (SITE / "data" / "benchmark.json").read_text())
    finally:
        out.unlink(missing_ok=True)
        (ROOT / "results" / "public" / "_check_fam.json").unlink(missing_ok=True)


def test_trial_counts_match_public_stores():
    data = json.loads((SITE / "data" / "benchmark.json").read_text())
    for key, exp in data["experiments"].items():
        store = ROOT / exp["store"]
        assert store.exists(), f"{key} store missing: {store}"
        n = sum(1 for line in store.read_text().splitlines() if line.strip())
        assert n == exp["n_trials"], (key, n, exp["n_trials"])
