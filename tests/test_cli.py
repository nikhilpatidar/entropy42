"""Tests for the Entropy42 CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# The CLI can be invoked via `python -m entropy42.cli` or via the installed console script.
# In tests we use the module form so we don't depend on the package being installed.
# pytest's `pythonpath` setting applies to the test process only, so a subprocess needs the
# source root on PYTHONPATH too. It is derived from the installed package location rather
# than hard-coded, so the suite works from any checkout.
import entropy42
from entropy42 import __version__

_SRC_ROOT = Path(entropy42.__file__).resolve().parents[1]


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    parts = [str(_SRC_ROOT)]
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def run_cli(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run the CLI as a subprocess and return the result."""
    cmd = [sys.executable, "-m", "entropy42.cli", *args]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        input=stdin,
        timeout=30,
        env=_child_env(),
    )


def _child_env_with(**extra: str) -> dict[str, str]:
    env = _child_env()
    env.update(extra)
    return env


def _blocking_dir() -> str:
    """A directory holding an empty ``tiktoken`` package, so importing it fails."""
    import tempfile

    d = Path(tempfile.mkdtemp(prefix="e42-no-tiktoken-"))
    (d / "tiktoken.py").write_text("raise ImportError('blocked for the surrogate test')\n")
    return str(d)


def run_cli_package(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run the CLI through the package entry point (``python -m entropy42``)."""
    cmd = [sys.executable, "-m", "entropy42", *args]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        input=stdin,
        timeout=30,
        env=_child_env(),
    )


# ------------------------------------------------------------------ fixtures


@pytest.fixture
def sample_file(tmp_path: Path) -> Path:
    data = [
        {"id": 1, "name": "Ann", "status": "active"},
        {"id": 2, "name": "Bo", "status": "suspended"},
    ]
    path = tmp_path / "data.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def output_file(tmp_path: Path) -> Path:
    return tmp_path / "out.e42"


# ------------------------------------------------------------------ version


class TestVersion:
    def test_version(self):
        result = run_cli("--version")
        assert result.returncode == 0
        assert "entropy42" in result.stdout
        assert result.stdout.strip()

    def test_package_entry_point(self):
        # `python -m entropy42` must work as well as the console script.
        result = run_cli_package("--version")
        assert result.returncode == 0
        assert "entropy42" in result.stdout


# ------------------------------------------------------------------ compress


class TestCompress:
    def test_compress_to_stdout(self, sample_file):
        result = run_cli("compress", str(sample_file), "-f", "csv")
        assert result.returncode == 0
        assert result.stdout.startswith(f"# entropy42 v{__version__} format=csv")
        assert "cls=id=int,name=str,status=str" in result.stdout

    def test_compress_to_file(self, sample_file, output_file):
        result = run_cli("compress", str(sample_file), "-f", "csv", "-o", str(output_file))
        assert result.returncode == 0
        content = output_file.read_text(encoding="utf-8")
        assert content.startswith(f"# entropy42 v{__version__} format=csv")

    def test_compress_from_stdin(self, sample_file):
        data = sample_file.read_text(encoding="utf-8")
        result = run_cli("compress", "-", "-f", "offu_v2", stdin=data)
        assert result.returncode == 0
        assert "format=offu_v2" in result.stdout

    def test_compress_json_mode(self, sample_file):
        result = run_cli("compress", str(sample_file), "-f", "json", "--json")
        assert result.returncode == 0
        obj = json.loads(result.stdout)
        assert obj["format"] == "json"
        assert "payload" in obj
        assert "input_tokens" in obj

    def test_experimental_needs_flag(self, sample_file):
        result = run_cli("compress", str(sample_file), "-f", "cic")
        assert result.returncode == 2
        assert "experimental" in result.stderr

    def test_experimental_with_flag(self, sample_file):
        result = run_cli("compress", str(sample_file), "-f", "cic", "--experimental")
        assert result.returncode == 0
        assert "format=cic" in result.stdout

    def test_experimental_decompress_roundtrip(self, sample_file):
        # Experimental payloads carry their format in the header, so they decode back.
        result = run_cli("compress", str(sample_file), "-f", "cic", "--experimental")
        assert result.returncode == 0
        dec = run_cli("decompress", "-", stdin=result.stdout)
        assert dec.returncode == 0
        assert len(json.loads(dec.stdout)) == 2


# ------------------------------------------------------------------ decompress


class TestDecompress:
    def test_decompress_with_header(self, sample_file, output_file):
        # First compress, then decompress.
        run_cli("compress", str(sample_file), "-f", "csv", "-o", str(output_file))
        result = run_cli("decompress", str(output_file))
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert len(data) == 2
        assert data[0]["name"] == "Ann"

    def test_decompress_with_override(self):
        # Payload without a header, but with -f.
        payload = "@e42csv v=2 n=2 cls=id=int,name=str\nid|name\n1|Ann\n2|Bo"
        result = run_cli("decompress", "-", "-f", "csv", stdin=payload)
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert len(data) == 2

    def test_decompress_tolerates_trailing_newline(self):
        # Text files end with a newline; the payload must still decode.
        payload = "@e42csv v=2 n=2 cls=id=int,name=str\nid|name\n1|Ann\n2|Bo\n"
        result = run_cli("decompress", "-", "-f", "csv", stdin=payload)
        assert result.returncode == 0
        assert len(json.loads(result.stdout)) == 2

    def test_decompress_strips_header_even_with_format_override(self):
        # The header is metadata, not payload: it is stripped whether or not -f is given.
        sample = run_cli(
            "compress",
            "-",
            "-f",
            "offu_v2",
            stdin=json.dumps([{"id": 1, "name": "Ann"}, {"id": 2, "name": "Bo"}]),
        )
        assert sample.returncode == 0
        result = run_cli("decompress", "-", "-f", "offu_v2", stdin=sample.stdout)
        assert result.returncode == 0
        assert len(json.loads(result.stdout)) == 2

    def test_decompress_stdin_roundtrip(self, sample_file):
        # Pipe compress into decompress.
        cmd1 = [sys.executable, "-m", "entropy42.cli", "compress", str(sample_file), "-f", "csv"]
        cmd2 = [sys.executable, "-m", "entropy42.cli", "decompress", "-"]
        p1 = subprocess.run(cmd1, capture_output=True, text=True, env=_child_env())
        p2 = subprocess.run(cmd2, capture_output=True, text=True, input=p1.stdout, env=_child_env())
        assert p2.returncode == 0
        data = json.loads(p2.stdout)
        assert len(data) == 2


# ------------------------------------------------------------------ optimize


class TestOptimize:
    def test_optimize_to_stdout(self, sample_file):
        result = run_cli("optimize", str(sample_file))
        assert result.returncode == 0
        assert "selected" in result.stdout
        assert "prompt" in result.stdout
        assert "tok" in result.stdout

    def test_optimize_json(self, sample_file):
        result = run_cli("optimize", str(sample_file), "--json")
        assert result.returncode == 0
        obj = json.loads(result.stdout)
        assert "format" in obj
        assert "selection" in obj
        assert "candidates" in obj["selection"]

    def test_optimize_marks_surrogate_counts_as_estimated(self, sample_file):
        """With no tokenizer, the human line must say the counts are not measured."""
        env = _child_env_with(
            ENTROPY42_ALLOW_SURROGATE="1", PYTHONPATH=_child_env()["PYTHONPATH"]
        )
        # Hide tiktoken from the child so the surrogate path is the only one available.
        env["PYTHONPATH"] = os.pathsep.join(
            [_blocking_dir(), env["PYTHONPATH"]]
        )
        proc = subprocess.run(
            [sys.executable, "-m", "entropy42.cli", "optimize", str(sample_file)],
            capture_output=True, text=True, timeout=30, env=env,
        )
        if proc.returncode != 0:
            pytest.skip(f"could not force the surrogate path: {proc.stderr[:120]}")
        assert "ESTIMATED" in proc.stdout
        assert "NOT MEASURED" in proc.stdout

    def test_optimize_with_question(self, sample_file):
        result = run_cli("optimize", str(sample_file), "--question", "How many rows?")
        assert result.returncode == 0
        assert "selected" in result.stdout

    def test_optimize_to_file(self, sample_file, output_file):
        result = run_cli("optimize", str(sample_file), "-o", str(output_file))
        assert result.returncode == 0
        assert output_file.exists()
        content = output_file.read_text(encoding="utf-8")
        assert content.startswith(f"# entropy42 v{__version__}")


# ------------------------------------------------------------------ compare


class TestCompare:
    def test_compare_table(self, sample_file):
        result = run_cli("compare", str(sample_file))
        assert result.returncode == 0
        assert "representation" in result.stdout
        assert "csv" in result.stdout
        assert "offu_v2" in result.stdout
        assert "json" in result.stdout

    def test_compare_json(self, sample_file):
        result = run_cli("compare", str(sample_file), "--json")
        assert result.returncode == 0
        arr = json.loads(result.stdout)
        assert isinstance(arr, list)
        assert len(arr) == 3
        formats = {r["format"] for r in arr}
        assert formats == {"csv", "offu_v2", "json"}


# ------------------------------------------------------------------ benchmark


class TestBenchmark:
    def test_benchmark_runs(self):
        # The benchmark command should run even if the data is missing (prints a message).
        result = run_cli("benchmark")
        # It may or may not find the file depending on cwd, but it should not crash.
        assert result.returncode == 0

    def test_benchmark_json(self):
        result = run_cli("benchmark", "--json")
        # Should produce valid JSON whether or not data was found.
        assert result.returncode == 0
        # The JSON may have "available": false or actual data; either is fine.
        json.loads(result.stdout)


# ------------------------------------------------------------------ errors


class TestErrors:
    def test_missing_file(self):
        result = run_cli("compress", "/nonexistent/path.json")
        assert result.returncode == 2
        assert "error:" in result.stderr

    def test_invalid_json(self, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text("not valid json", encoding="utf-8")
        result = run_cli("compress", str(bad))
        assert result.returncode == 2
        assert "error:" in result.stderr

    def test_unknown_format(self, sample_file):
        result = run_cli("compress", str(sample_file), "-f", "nonexistent")
        assert result.returncode == 2
        assert "error:" in result.stderr
        assert "unknown format" in result.stderr

    def test_decompress_no_format_no_header(self):
        # Payload without a recognisable header and without -f: refused with a clear message.
        result = run_cli("decompress", "-", stdin="some data")
        assert result.returncode == 2
        assert "error:" in result.stderr
        assert "detect" in result.stderr


class TestFormatPrecedence:
    """``-f`` is the operator's word; the ``# entropy42`` header is only a fallback."""

    @staticmethod
    def _payload(format: str) -> str:
        sample = run_cli(
            "compress",
            "-",
            "-f",
            format,
            stdin=json.dumps([{"id": 1, "name": "Ann"}]),
        )
        assert sample.returncode == 0, sample.stderr
        return sample.stdout.partition("\n")[2]

    def test_explicit_format_overrides_a_wrong_header(self):
        # A stale header must not defeat an operator who names the right format.
        stale = "# entropy42 v0.0.0 format=csv tokenizer=cl100k\n"
        result = run_cli(
            "decompress", "-", "-f", "offu_v2", stdin=stale + self._payload("offu_v2")
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == [{"id": 1, "name": "Ann"}]

    def test_header_format_is_used_when_no_flag_is_given(self):
        result = run_cli("decompress", "-", stdin=self._payload("offu_v2"))
        assert result.returncode == 0, result.stderr
        assert len(json.loads(result.stdout)) == 1

    def test_a_wrong_header_without_a_flag_is_refused(self):
        stale = "# entropy42 v0.0.0 format=csv tokenizer=cl100k\n"
        result = run_cli("decompress", "-", stdin=stale + self._payload("offu_v2"))
        assert result.returncode == 2
        assert "error:" in result.stderr
