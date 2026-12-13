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
PAGES = [
    "index.html",
    "playground.html",
    "benchmarks.html",
    "cost.html",
    "research.html",
    "docs.html",
]

# Every page that ships to GitHub Pages, including the error document.
ALL_PAGES = PAGES + ["404.html"]

# The pages the shared navigation links to. Derived from the nav module rather than
# hard-coded, so the two cannot drift apart silently.
EXPECTED_EXPERIMENTS = ("E20", "E21", "E22", "E23", "E24-A", "E24-B", "E24-Selection")


def nav_pages() -> list[str]:
    """The page targets listed in the shared navigation module."""
    text = (SITE / "assets" / "site.js").read_text(encoding="utf-8")
    return re.findall(r"href:\s*'([^']+)'", text)


@pytest.mark.parametrize("page", PAGES)
def test_page_exists_and_has_main(page):
    text = (SITE / page).read_text(encoding="utf-8")
    assert "<main" in text and "</main>" in text
    assert "Co-Authored-" + "By" not in text and "Generated " + "with" not in text


@pytest.mark.parametrize("page", ALL_PAGES)
def test_every_page_exists_and_has_main(page):
    """Every shipped page exists and carries a <main> landmark."""
    path = SITE / page
    assert path.exists(), f"missing page: {page}"
    text = path.read_text(encoding="utf-8")
    assert "<main" in text and "</main>" in text
    assert 'lang="en"' in text, f"{page} is missing a language declaration"
    assert "<title>" in text, f"{page} is missing a title"


def test_nav_targets_all_exist():
    """Every page the shared navigation links to is present on disk."""
    pages = nav_pages()
    assert pages, "the navigation module lists no pages"
    missing = [p for p in pages if not (SITE / p).exists()]
    assert not missing, f"nav targets missing from site/: {missing}"


def test_nav_covers_every_page():
    """The navigation reaches every content page, so none is orphaned."""
    pages = set(nav_pages())
    assert set(PAGES) <= pages, f"pages not reachable from the nav: {set(PAGES) - pages}"


@pytest.mark.parametrize("page", ALL_PAGES)
def test_internal_links_resolve(page):
    """Every relative link and asset reference points at a file that exists."""
    text = (SITE / page).read_text(encoding="utf-8")
    missing = []
    for href in re.findall(r'href="([^"#:]+)"', text):
        if href.startswith(("http://", "https://", "mailto:", "data:")):
            continue
        if not (SITE / href).exists():
            missing.append(f"{page} -> {href}")
    for src in re.findall(r'src="([^"#:]+)"', text):
        if src.startswith(("http://", "https://", "mailto:", "data:")):
            continue
        if not (SITE / src).exists():
            missing.append(f"{page} -> {src}")
    assert not missing, missing


def test_asset_references_resolve():
    """The shared JS and CSS modules referenced by the pages exist."""
    referenced = set()
    for page in ALL_PAGES:
        text = (SITE / page).read_text(encoding="utf-8")
        referenced.update(re.findall(r'(?:src|href)="((?:\./)?assets/[^"#]+)"', text))
    assert referenced, "no page references the shared assets"
    missing = [r for r in referenced if not (SITE / r.lstrip("./")).exists()]
    assert not missing, f"missing asset files: {missing}"


@pytest.mark.parametrize("page", ALL_PAGES)
def test_no_absolute_asset_paths(page):
    """Asset paths must be relative: the site is served from a sub-path."""
    text = (SITE / page).read_text(encoding="utf-8")
    assert not re.search(r'(src|href)="/[^/]', text), page


@pytest.mark.parametrize("page", ALL_PAGES)
def test_no_absolute_local_paths(page):
    """No absolute filesystem paths leak into the published pages."""
    text = (SITE / page).read_text(encoding="utf-8")
    assert "/" + "home/" not in text, page
    assert "/" + "Users/" not in text, page


def test_no_absolute_paths_in_assets():
    """The shared JS and CSS modules are free of absolute filesystem paths."""
    for path in (SITE / "assets").glob("*.js"):
        assert "/" + "home/" not in path.read_text(encoding="utf-8"), path.name
    for path in (SITE / "assets").glob("*.css"):
        assert "/" + "home/" not in path.read_text(encoding="utf-8"), path.name


def test_site_ships_robots_and_nojekyll():
    """GitHub Pages needs .nojekyll to serve the data and assets verbatim."""
    assert (SITE / ".nojekyll").exists()
    robots = (SITE / "robots.txt").read_text(encoding="utf-8")
    assert "User-agent:" in robots and "Allow:" in robots


def test_benchmark_data_shape():
    data = json.loads((SITE / "data" / "benchmark.json").read_text())
    assert set(data) >= {"experiments", "models", "price_model"}
    for key in EXPECTED_EXPERIMENTS:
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
        [
            sys.executable,
            str(ROOT / "scripts" / "export_benchmark.py"),
            "--out",
            str(out),
            "--families-out",
            str(ROOT / "results" / "public" / "_check_fam.json"),
        ],
        check=True,
        capture_output=True,
    )
    try:
        assert json.loads(out.read_text()) == json.loads(
            (SITE / "data" / "benchmark.json").read_text()
        )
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


def test_playground_parity_record_matches_package():
    """The browser's recorded payload must equal what the installed package produces."""
    rec = json.loads((SITE / "data" / "playground-parity.json").read_text())
    sys.path.insert(0, str(ROOT / "src"))
    from entropy42 import decompress, optimize

    result = optimize(rec["input"])
    assert result.format == rec["format"]
    assert result.payload == rec["payload"]
    assert decompress(result.payload, format=result.format) == rec["input"]
