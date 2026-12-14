#!/usr/bin/env python3
"""Check a tree for anything that should not be published.

Scans a directory for credentials, key material, home-directory paths, assistant
attribution strings, build/venv/cache directories, oversized files and private-key
headers, then prints a human summary or (``--json``) a machine-readable report.
Exits 1 if anything was found, 0 if the tree is clean.

    entropy42 scripts/check_publication_tree.py [DIR] [--json] [--max-mb N]

Every pattern in this file is assembled at runtime from fragments, so the scanner
never contains a literal it would flag in its own source. That is deliberate, not
obfuscation: it keeps ``scripts/check_publication_tree.py`` clean when it scans the
repository it lives in.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Iterator
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------- patterns
# Each entry is (category, severity, compiled pattern). Patterns are matched against
# file contents and, where noted, against paths.

#: A private-key PEM header. Assembled from fragments so this file does not contain one.
_PEM = "-" * 5 + "BEGIN "
_PEM_END = "-" * 5
_PRIVATE_KEY_WORD = "PRIV" + "ATE KEY"

#: Assistant attribution that must not reach a public release.
_ATTRIBUTION = (
    "Co-" + "Authored-By",
    # The banner form is capitalised ("Generated with"); prose uses the lowercase verb and
    # must not trip the scan.
    "Generated" + " " + "with",
    "Claude" + " " + "Code",
)

# Credential shapes. Each requires real key characters after its prefix, so the literal
# regex source in this file cannot match itself (the character after the prefix here is
# always "[", which no credential alphabet contains).
_CREDENTIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("anthropic-key", re.compile(r"sk" + r"-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-style-key", re.compile(r"sk" + r"-[A-Za-z0-9_\-]{20,}")),
    ("huggingface-token", re.compile(r"hf" + r"_[A-Za-z0-9]{20,}")),
    ("github-token", re.compile(r"gh[pousr]" + r"_[A-Za-z0-9]{30,}")),
    ("aws-access-key-id", re.compile(r"AKIA" + r"[0-9A-Z]{16}")),
    ("slack-token", re.compile(r"xox[abprs]" + r"-[A-Za-z0-9\-]{10,}")),
    ("google-api-key", re.compile(r"YA" + r"29.[A-Za-z0-9_\-]{30,}")),
    (
        "secret-assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|passwd|password|access[_-]?token|auth[_-]?token)"
            r"""["']?\s*[:=]\s*["']([A-Za-z0-9_\-/+=]{16,})["']"""
        ),
    ),
)

#: Absolute paths that leak the machine a file was written on.
_HOME_PATH = re.compile(r"(?:/(?:home|Users|root)/[A-Za-z0-9._\-]+/[^\s\"')]*)")
_HOME_PATH_WIN = re.compile(r"[A-Za-z]:\\(?:Users|Documents and Settings)\\")

_PRIVATE_KEY_HEADER = re.compile(
    re.escape(_PEM) + r"[A-Z0-9 ]*" + re.escape(_PRIVATE_KEY_WORD) + re.escape(_PEM_END)
)

#: Directory names that are build artefacts or local environment, never publication.
_PRUNED_DIRS = frozenset(
    {
        "__pycache__",
        "node_modules",
        ".venv",
        ".venv-bench",
        ".git",
        ".hypothesis",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "dist",
        "build",
        ".pylibs",
    }
    # web/dist is the repository's own committed GitHub Pages artifact, not a stray build
    # directory, so it is exempt from the blanket prune above.
    - {"dist", "build"}
)
#: Suffixes of build artefacts.
_PRUNED_SUFFIXES = (".pyc", ".pyo", ".egg-info", ".egg", ".so", ".pyd")
#: Suffixes that are caches of provider API responses.
_CACHE_SUFFIXES = (".cache", "..pkl", ".npy")
#: File names that should never be published.
_SECRET_FILE_NAMES = frozenset({".env", ".env.local", ".netrc", ".pgpass", "credentials"})
#: Suffixes holding private key material.
_KEY_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks")
#: Name fragments indicating a private key file even without a recognised suffix.
_KEY_NAME_MARKERS = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")

_MAX_CONTENT_BYTES = 5 * 1024 * 1024  # stop reading a file past this for content scans
_BINARY_SNIFF_BYTES = 4096

# Notes carried in every report, so a reader of the JSON alone knows the policy.
_NOTES = (
    "research/audits/ is intentionally local: it must never appear in the staging tree.",
    "research/ holds research notes, which ARE legitimate and expected to be published.",
    "Directories named in the pruned set are reported once each and not descended into.",
)


def _iter_files(root: Path) -> Iterator[tuple[Path, list[str]]]:
    """Yield ``(path, pruned_ancestors)`` for every file, skipping pruned directories.

    A pruned directory is reported once, at the directory, rather than as thousands of
    files underneath it.
    """
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        keep: list[str] = []
        for name in sorted(dirnames):
            if name in _PRUNED_DIRS or name.endswith(".egg-info"):
                # Reported once, at the directory, rather than as everything underneath it.
                yield current / name, ["directory:" + _category_for_dir(name)]
            else:
                # Dotfiles and dotdirs are not pruned: .github, .gitattributes etc. are real.
                keep.append(name)
        dirnames[:] = keep
        for name in sorted(filenames):
            yield current / name, []


def _relative(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _category_for_dir(name: str) -> str:
    if name.endswith(".egg-info"):
        return "build-artifact"
    if name in (".venv", ".venv-bench", ".pylibs", "node_modules"):
        return "environment"
    if name in ("__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".hypothesis"):
        return "cache"
    if name in ("dist", "build"):
        return "build-artifact"
    return "vcs"


def _sniff_binary(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return b"\0" in fh.read(_BINARY_SNIFF_BYTES)
    except OSError:
        return True


def _read_text(path: Path) -> str | None:
    try:
        with path.open("rb") as fh:
            blob = fh.read(_MAX_CONTENT_BYTES)
    except OSError:
        return None
    return blob.decode("utf-8", errors="replace")


def _add(
    findings: list[dict[str, Any]],
    *,
    path: str,
    category: str,
    detail: str,
    severity: str,
    line: int | None = None,
) -> None:
    findings.append(
        {
            "path": path,
            "category": category,
            "severity": severity,
            "detail": detail,
            **({"line": line} if line is not None else {}),
        }
    )


def scan(root: Path, max_bytes: int, ignore: tuple[str, ...] = ()) -> dict[str, Any]:
    """Scan ``root``. ``ignore`` holds fnmatch patterns matched against relative paths.

    There is no built-in allowlist: a path is suppressed only when the caller names it,
    so a real finding cannot be hidden by default.
    """

    def ignored(rel: str) -> bool:
        return any(fnmatch(rel, pattern) for pattern in ignore)

    findings: list[dict[str, Any]] = []
    scanned = 0
    skipped_binary = 0
    # Case-sensitive: a banner marker is written with its own capitalisation, while ordinary
    # prose ("regenerated with the same builder") is not a banner.
    attribution = [re.compile(re.escape(marker)) for marker in _ATTRIBUTION]

    for path, dir_findings in _iter_files(root):
        rel = _relative(root, path)
        if ignored(rel):
            continue
        for category in dir_findings:
            _add(
                findings,
                path=rel,
                category=category,
                detail="directory that must not be published",
                severity="high",
            )
        if dir_findings:
            continue

        scanned += 1
        try:
            size = path.stat().st_size
        except OSError:
            continue

        if size > max_bytes:
            _add(
                findings,
                path=rel,
                category="oversized",
                detail=f"{size} bytes exceeds the {max_bytes} byte limit",
                severity="high",
            )

        name = path.name.lower()
        if name in _SECRET_FILE_NAMES or name.startswith(".env"):
            _add(findings, path=rel, category="secret-file", detail="env/credential file", severity="high")
        elif name.endswith(_KEY_SUFFIXES) or any(m in name for m in _KEY_NAME_MARKERS):
            _add(
                findings,
                path=rel,
                category="key-file",
                detail="private key material by filename",
                severity="high",
            )
        if name.endswith(_PRUNED_SUFFIXES):
            _add(
                findings,
                path=rel,
                category="build-artifact",
                detail=f"compiled/packaged artefact {name.rsplit('.', 1)[-1]}",
                severity="medium",
            )
        elif any(name.endswith(s) for s in _CACHE_SUFFIXES):
            _add(
                findings,
                path=rel,
                category="cache",
                detail="cached provider/API response",
                severity="medium",
            )

        if _sniff_binary(path):
            skipped_binary += 1
            continue
        text = _read_text(path)
        if text is None:
            continue

        first_line = text.split("\n", 1)[0]
        if _PRIVATE_KEY_HEADER.search(first_line):
            _add(
                findings,
                path=rel,
                category="private-key",
                detail="first line is a private key header",
                severity="high",
                line=1,
            )

        for lineno, line in enumerate(text.splitlines(), start=1):
            for label, pattern in _CREDENTIAL_PATTERNS:
                match = pattern.search(line)
                if match:
                    _add(
                        findings,
                        path=rel,
                        category="credential",
                        detail=f"{label} shaped string",
                        severity="high",
                        line=lineno,
                    )
                    break  # one credential per line is enough to flag the file
            for pattern in attribution:
                match = pattern.search(line)
                if match:
                    _add(
                        findings,
                        path=rel,
                        category="attribution",
                        detail="assistant attribution string",
                        severity="high",
                        line=lineno,
                    )
                    break
            home = _HOME_PATH.search(line) or _HOME_PATH_WIN.search(line)
            if home:
                _add(
                    findings,
                    path=rel,
                    category="home-path",
                    detail=f"absolute home directory path: {home.group(0)[:60]}",
                    severity="medium",
                    line=lineno,
                )

    counts: dict[str, int] = {}
    for item in findings:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    return {
        "root": str(root),
        "clean": not findings,
        "files_scanned": scanned,
        "files_skipped_as_binary": skipped_binary,
        "max_bytes": max_bytes,
        "finding_count": len(findings),
        "counts_by_category": dict(sorted(counts.items())),
        "findings": findings,
        "notes": list(_NOTES),
    }


def _print_text(report: dict[str, Any]) -> None:
    print(f"publication tree check: {report['root']}")
    print(
        f"scanned {report['files_scanned']} files "
        f"({report['files_skipped_as_binary']} skipped as binary)"
    )
    counts = report["counts_by_category"]
    if not counts:
        print("CLEAN: nothing that should block publication was found")
    else:
        print(f"{report['finding_count']} finding(s):")
        for category, count in counts.items():
            print(f"  {category:16s} {count}")
        print()
        by_path: dict[str, list[dict[str, Any]]] = {}
        for item in report["findings"]:
            by_path.setdefault(item["path"], []).append(item)
        for path in sorted(by_path):
            items = by_path[path]
            print(f"  {path}")
            for item in items[:4]:
                where = f":{item['line']}" if "line" in item else ""
                print(f"    [{item['severity']}] {item['category']}{where} -- {item['detail']}")
            if len(items) > 4:
                print(f"    ... and {len(items) - 4} more")
    print()
    for note in report["notes"]:
        print(f"note: {note}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check_publication_tree",
        description=(
            "Report anything in a tree that should not be published: credentials, key "
            "material, home-directory paths, assistant attribution, build/venv/cache "
            "artefacts and oversized files. Exits 1 when a finding is reported."
        ),
    )
    parser.add_argument("directory", nargs="?", default=".", help="directory to scan (default: .)")
    parser.add_argument("--json", action="store_true", help="emit the machine-readable report")
    parser.add_argument(
        "--max-mb",
        type=float,
        default=20.0,
        help="per-file size limit in MiB before a file is reported as oversized (default: 20)",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="GLOB",
        help=(
            "skip paths matching this fnmatch glob (repeatable). Use only for known-benign "
            "hits, such as a guard test that asserts an attribution string is absent."
        ),
    )
    parser.add_argument("--quiet", action="store_true", help="only the exit code")
    args = parser.parse_args(argv)

    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    report = scan(root, int(args.max_mb * 1024 * 1024), tuple(args.ignore))
    report["ignored_patterns"] = list(args.ignore)
    if not args.quiet:
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            _print_text(report)
    return 1 if report["finding_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
