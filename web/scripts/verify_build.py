#!/usr/bin/env python3
"""
Verification script for the Entropy42 website build.
Runs all checks and reports status.
"""
import json
import subprocess
import sys
from pathlib import Path


def check_build_exists():
    """Verify build output exists."""
    dist = Path("web/dist")
    if not dist.exists():
        return False, "web/dist/ does not exist"

    required = [
        dist / "index.html",
        dist / ".nojekyll",
    ]

    for path in required:
        if not path.exists():
            return False, f"{path} missing"

    assets = dist / "assets"
    if not assets.exists():
        return False, "assets/ directory missing"

    js_files = list(assets.glob("*.js"))
    css_files = list(assets.glob("*.css"))

    if not js_files:
        return False, "No JS files in build"
    if not css_files:
        return False, "No CSS files in build"

    return True, f"Build exists: {len(js_files)} JS, {len(css_files)} CSS files"

def check_benchmark_copied():
    """Verify benchmark.json was copied correctly."""
    source = Path("site/data/benchmark.json")
    dest = Path("web/public/data/benchmark.json")

    if not source.exists():
        return False, "Source benchmark.json missing"
    if not dest.exists():
        return False, "Destination benchmark.json missing"

    with open(source) as f:
        source_data = json.load(f)
    with open(dest) as f:
        dest_data = json.load(f)

    if source_data != dest_data:
        return False, "Benchmark data mismatch"

    return True, "Benchmark data copied and verified"

def check_tests_pass():
    """Run the pytest suite."""
    try:
        result = subprocess.run(
            [".venv/bin/python", "-m", "pytest", "tests/test_web_data.py", "-q"],
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            return True, "All pytest tests pass"
        else:
            return False, f"Tests failed: {result.stderr}"
    except Exception as e:
        return False, f"Could not run tests: {e}"

def check_source_files():
    """Verify all source files exist."""
    required_files = [
        "web/src/App.tsx",
        "web/src/main.tsx",
        "web/src/styles/index.css",
        "web/src/components/Layout.tsx",
        "web/src/pages/Home.tsx",
        "web/src/pages/Playground.tsx",
        "web/src/pages/Benchmarks.tsx",
        "web/src/pages/Docs.tsx",
        "web/src/lib/engine.ts",
        "web/src/lib/escape.ts",
        "web/src/lib/csvParser.ts",
    ]

    missing = [f for f in required_files if not Path(f).exists()]
    if missing:
        return False, f"Missing source files: {missing}"

    return True, f"All {len(required_files)} source files present"

def check_build_succeeds():
    """Try building the project."""
    try:
        result = subprocess.run(
            ["npm", "run", "build"],
            cwd="web",
            capture_output=True,
            text=True,
            timeout=60
        )
        if result.returncode == 0:
            # Extract build time
            for line in result.stdout.split('\n'):
                if 'built in' in line:
                    return True, f"Build succeeds: {line.strip()}"
            return True, "Build succeeds"
        else:
            return False, f"Build failed: {result.stderr}"
    except Exception as e:
        return False, f"Could not run build: {e}"

def main():
    print("Entropy42 Website Build Verification")
    print("=" * 50)

    checks = [
        ("Source files", check_source_files),
        ("Benchmark data", check_benchmark_copied),
        ("Build output", check_build_exists),
        ("Tests", check_tests_pass),
        ("Build command", check_build_succeeds),
    ]

    passed = 0
    failed = 0

    for name, check_fn in checks:
        try:
            success, message = check_fn()
            status = "✓" if success else "✗"
            print(f"{status} {name}: {message}")
            if success:
                passed += 1
            else:
                failed += 1
        except Exception as e:
            print(f"✗ {name}: Exception - {e}")
            failed += 1

    print("=" * 50)
    print(f"Passed: {passed}/{len(checks)}")

    if failed == 0:
        print("\n✓ All checks passed! Website build is ready for deployment.")
        return 0
    else:
        print(f"\n✗ {failed} check(s) failed. Review output above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
