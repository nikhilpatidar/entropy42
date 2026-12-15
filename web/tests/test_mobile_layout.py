"""Pytest entry point for the mobile layout checks.

`scripts/browser_test.py` is the evidence run: it drives headless Chrome over the
DevTools Protocol, writes the screenshots and the tally in web/screenshots/, and exits
non-zero on the first failing assertion.

This module runs the same checks inside pytest, for a developer who wants a red or a
green line without reading the JSON. It needs a built site (`cd web && npm run build`),
Chrome, and the `websocket-client` package; it skips itself when any of those are
missing, so it never breaks a checkout that cannot run a browser.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1]
RUNNER = WEB / "scripts" / "browser_test.py"


@pytest.mark.skipif(not RUNNER.exists(), reason="the browser runner is not in this tree")
def test_mobile_layout():
    """Every viewport, every page: the layout rules hold and the UI still works."""
    if not (WEB / "dist" / "index.html").exists():
        pytest.skip("web/dist is missing; run `cd web && npm run build` first")
    try:
        import websocket  # noqa: F401
    except ImportError:
        pytest.skip("the websocket-client package is not installed")

    result = subprocess.run(
        [sys.executable, str(RUNNER)],
        cwd=str(WEB),
        capture_output=True,
        text=True,
    )
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    assert result.returncode == 0, "the browser layout checks failed"
