"""
Tests for the web data and build artifacts.
Verifies that benchmark.json is correctly copied to web/public/data/,
that the build output exists with relative asset URLs, and that the
TypeScript codec engine matches Python-generated payloads (parity fixture).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


def test_benchmark_json_exists():
    """The source benchmark.json must exist."""
    source = Path(__file__).parent.parent / "site" / "data" / "benchmark.json"
    assert source.exists(), f"benchmark.json not found at {source}"


def test_benchmark_json_valid():
    """benchmark.json must be valid JSON with expected structure."""
    source = Path(__file__).parent.parent / "site" / "data" / "benchmark.json"
    with open(source) as f:
        data = json.load(f)

    assert "price_model" in data
    assert "models" in data
    assert "experiments" in data
    assert len(data["experiments"]) > 0


def test_web_benchmark_copied():
    """The web/public/data/benchmark.json must match site/data/benchmark.json."""
    source = Path(__file__).parent.parent / "site" / "data" / "benchmark.json"
    dest = Path(__file__).parent.parent / "web" / "public" / "data" / "benchmark.json"

    assert dest.exists(), f"Web benchmark.json not found at {dest}"

    with open(source) as f:
        source_data = json.load(f)
    with open(dest) as f:
        dest_data = json.load(f)

    assert source_data == dest_data, "Web benchmark.json does not match source"


def test_build_dist_exists():
    """The web/dist/ directory must exist after build."""
    dist = Path(__file__).parent.parent / "web" / "dist"
    assert dist.exists(), f"Build output not found at {dist}"


def test_build_index_exists():
    """web/dist/index.html must exist."""
    index = Path(__file__).parent.parent / "web" / "dist" / "index.html"
    assert index.exists(), f"index.html not found at {index}"


def test_build_assets_exist():
    """Build assets directory must contain JS and CSS files."""
    assets = Path(__file__).parent.parent / "web" / "dist" / "assets"
    assert assets.exists(), f"Assets directory not found at {assets}"

    js_files = list(assets.glob("*.js"))
    css_files = list(assets.glob("*.css"))

    assert len(js_files) > 0, "No JavaScript files found in build output"
    assert len(css_files) > 0, "No CSS files found in build output"


def test_nojekyll_exists():
    """GitHub Pages requires .nojekyll to disable Jekyll processing."""
    nojekyll = Path(__file__).parent.parent / "web" / "dist" / ".nojekyll"
    assert nojekyll.exists(), f".nojekyll not found at {nojekyll}"


def test_experiment_structure():
    """Each experiment must have the expected fields."""
    source = Path(__file__).parent.parent / "site" / "data" / "benchmark.json"
    with open(source) as f:
        data = json.load(f)

    for exp_name, exp in data["experiments"].items():
        assert "title" in exp, f"Experiment {exp_name} missing title"
        assert "n_trials" in exp, f"Experiment {exp_name} missing n_trials"
        assert "models" in exp, f"Experiment {exp_name} missing models"
        assert "summary" in exp, f"Experiment {exp_name} missing summary"

        # Check that summary has at least one model
        assert len(exp["models"]) > 0, f"Experiment {exp_name} has no models"
        assert len(exp["summary"]) > 0, f"Experiment {exp_name} has no summary data"


def test_price_model_structure():
    """The price model must have the expected structure."""
    source = Path(__file__).parent.parent / "site" / "data" / "benchmark.json"
    with open(source) as f:
        data = json.load(f)

    price_model = data["price_model"]
    assert "input" in price_model
    assert "cached_input_fraction" in price_model
    assert "output_ratios" in price_model
    assert "formula" in price_model
    assert "note" in price_model

    assert isinstance(price_model["output_ratios"], list)
    assert len(price_model["output_ratios"]) > 0


def test_engine_parity_fixture_exists():
    """The Python-generated engine parity fixture must exist and be coherent."""
    fixture = Path(__file__).parent.parent / "web" / "scripts" / "fixtures" / "engine_parity.json"
    assert fixture.exists(), (
        "engine parity fixture missing; run web/scripts/generate_parity_fixture.py"
    )
    data = json.loads(fixture.read_text(encoding="utf-8"))

    assert len(data["samples"]) >= 10
    for sample in data["samples"]:
        assert "formats" in sample
        for fmt, record in sample["formats"].items():
            assert "payload" in record or "encode_error" in record, f"{sample['name']}/{fmt}"
            if "payload" in record:
                assert "round_trip_ok" in record


def test_dist_asset_urls_are_relative():
    """GitHub Pages assets must be referenced with relative URLs."""
    index = Path(__file__).parent.parent / "web" / "dist" / "index.html"
    html = index.read_text(encoding="utf-8")
    assert "/entropy42/assets/" not in html, (
        "dist/index.html contains absolute /entropy42/ asset URLs"
    )
    assert 'src="./assets/' in html or "assets/" in html


def _build_parity_modules():
    """Compile web/src/lib to CommonJS so the Node harnesses can require it."""
    web = Path(__file__).parent.parent / "web"
    if shutil.which("node") is None:
        pytest.skip("node is not available")
    tsc = web / "node_modules" / ".bin" / "tsc"
    if not tsc.exists():
        pytest.skip("web/node_modules is not installed")

    subprocess.run(
        [str(tsc), "-p", "scripts/tsconfig.parity.json"],
        cwd=web,
        check=True,
        capture_output=True,
        timeout=120,
    )
    build_dir = web / ".parity-build"
    (build_dir / "package.json").write_text('{"type":"commonjs"}', encoding="utf-8")
    return web


def test_engine_parity_with_python():
    """The TypeScript engine must reproduce Python payloads byte for byte.

    Compiles web/src/lib to CommonJS and runs scripts/parity_check.cjs, which
    re-encodes every fixture sample with the TypeScript engine and compares
    payloads, round-trip verdicts and auto-selection against the Python output.
    """
    web = _build_parity_modules()

    result = subprocess.run(
        ["node", "scripts/parity_check.cjs"],
        cwd=web,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, f"parity harness failed:\n{result.stdout}\n{result.stderr}"
    assert "0 failed" in result.stdout


def test_csv_parser_cases():
    """The quote-aware CSV reader must handle the awkward shapes, not guess.

    Runs scripts/csv_parser_check.cjs against the compiled parser: quoted fields
    holding the delimiter, escaped quotes, embedded newlines, CRLF, empty fields,
    a trailing newline, a byte-order mark, and ragged rows that must be reported.
    """
    web = _build_parity_modules()

    result = subprocess.run(
        ["node", "scripts/csv_parser_check.cjs"],
        cwd=web,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, f"csv harness failed:\n{result.stdout}\n{result.stderr}"
    assert "0 failed" in result.stdout


def test_token_parity_fixture_exists():
    """The Python-generated token parity fixture must exist and be coherent."""
    fixture = Path(__file__).parent.parent / "web" / "scripts" / "fixtures" / "token_parity.json"
    assert fixture.exists(), (
        "token parity fixture missing; run web/scripts/generate_token_parity_fixture.py"
    )
    data = json.loads(fixture.read_text(encoding="utf-8"))

    assert data["meta"]["encoding"] == "cl100k_base"
    # More than the 40 inputs the tokeniser was required to be checked against.
    assert len(data["records"]) >= 40
    for record in data["records"]:
        assert {"name", "chars", "tokens", "text"} <= set(record), record["name"]
        assert record["chars"] == len(record["text"]), record["name"]
        assert isinstance(record["tokens"], int) and record["tokens"] >= 0, record["name"]


def test_token_parity_with_python():
    """The browser tokeniser must count exactly what Python's tiktoken counts.

    Runs scripts/token_parity_check.cjs, which re-counts every fixture string with
    js-tiktoken -- the module the web worker loads -- and requires the counts to be
    identical. A count that cannot be produced is a failure, never an estimate.
    """
    web = Path(__file__).parent.parent / "web"
    if shutil.which("node") is None:
        pytest.skip("node is not available")
    if not (web / "node_modules" / "js-tiktoken").exists():
        pytest.skip("web/node_modules (js-tiktoken) is not installed")

    result = subprocess.run(
        ["node", "scripts/token_parity_check.cjs"],
        cwd=web,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, f"token parity harness failed:\n{result.stdout}\n{result.stderr}"
    assert "0 failed" in result.stdout


def test_no_estimate_in_token_panel():
    """The token panel must never fall back to a character-count estimate.

    The old placeholder divided the character count by four. Whatever the tokeniser
    cannot produce is labelled unavailable instead, so the string must be gone.
    """
    src = Path(__file__).parent.parent / "web" / "src"
    hits = [
        str(p)
        for p in src.rglob("*.ts*")
        if "/4" in p.read_text(encoding="utf-8") and "token" in p.read_text(encoding="utf-8").lower()
    ]
    assert not hits, f"possible character-count token estimate in {hits}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
