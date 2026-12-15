"""Command-line interface for Entropy42.

Subcommands
-----------
``compress``    encode a dataset with an explicit format.
``decompress``  decode a payload back to JSON.
``optimize``    choose the cheapest exact-round-trip representation.
``compare``     show every stable candidate side by side.
``benchmark``   print the measured offline token comparison.

Input and output are files or ``-`` (stdin/stdout). Every command supports ``--json`` for
a machine-readable result. ``compress`` writes a one-line header
(``# entropy42 v<version> format=<fmt> tokenizer=<tok>``) before the payload so the output is
self-describing; ``decompress`` reads that header back (or honours ``-f``).

Exit codes: 0 on success, 2 on any Entropy42 error or usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from entropy42 import __version__
from entropy42.errors import Entropy42Error
from entropy42.optimize import compare, compress, decompress, optimize
from entropy42.registry import experimental_names, public_names

# Where the measured benchmark lives relative to an installed package or a source checkout.
# We look in a couple of known locations and never fabricate data when none is found.
_BENCHMARK_RELATIVE = Path("site") / "data" / "benchmark.json"

_EPILOG = """\
examples:
  entropy42 compress data.json -f offu_v2 -o data.e42
  entropy42 optimize data.json --question "How many rows are active?" --json
  entropy42 compare data.json
"""


def _read_input(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise Entropy42Error(f"cannot read {path!r}: {exc}") from exc


def _write_output(path: str, text: str) -> None:
    if path == "-":
        sys.stdout.write(text)
        return
    try:
        Path(path).write_text(text, encoding="utf-8")
    except OSError as exc:
        raise Entropy42Error(f"cannot write {path!r}: {exc}") from exc


def _load_json(text: str, source: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise Entropy42Error(f"{source} is not valid JSON: {exc}") from exc


# --------------------------------------------------------------------------- commands


def _cmd_compress(args: argparse.Namespace) -> int:
    data = _load_json(_read_input(args.input), args.input)
    result = compress(
        data,
        format=args.format,
        tokenizer=args.tokenizer,
        allow_experimental=args.experimental,
    )
    if args.json:
        _write_output(args.output or "-", json.dumps(result.to_dict(), indent=2) + "\n")
        return 0
    # The header carries the format on its own line; the payload follows it byte-for-byte.
    # A trailing newline is added for POSIX-friendly text files; `decompress` tolerates it.
    header = f"# entropy42 v{__version__} format={result.format} tokenizer={args.tokenizer}\n"
    _write_output(args.output or "-", header + result.payload + "\n")
    return 0


def _cmd_decompress(args: argparse.Namespace) -> int:
    raw = _read_input(args.input)
    fmt = args.format
    # A leading `# entropy42 ...` header is metadata, not payload: strip it whether or not
    # -f was given. An explicit -f always wins; the header's format= is only a fallback.
    first, sep, rest = raw.partition("\n")
    if first.startswith("# entropy42 "):
        header_fmt = None
        for field in first.lstrip("# ").split():
            if field.startswith("format="):
                header_fmt = field.split("=", 1)[1]
        raw = rest if sep else ""
        if fmt is None:
            fmt = header_fmt
        if fmt is None:
            raise Entropy42Error(
                "the header does not name a format: pass -f <format> to override it"
            )
    # No format and no header: let the SDK detect it, including v0.1.0 payloads.
    decoded = decompress(raw, format=fmt)
    text = json.dumps(decoded, ensure_ascii=False, indent=2) + "\n"
    _write_output(args.output or "-", text)
    return 0


def _cmd_optimize(args: argparse.Namespace) -> int:
    data = _load_json(_read_input(args.input), args.input)
    result = optimize(
        data,
        format="auto",
        tokenizer=args.tokenizer,
        question=args.question,
    )
    if args.json:
        _write_output(args.output or "-", json.dumps(result.to_dict(), indent=2) + "\n")
        return 0
    if args.output:
        header = f"# entropy42 v{__version__} format={result.format} tokenizer={args.tokenizer}\n"
        _write_output(args.output, header + result.payload + "\n")
    sys.stdout.write(
        f"selected {result.format}  "
        f"(prompt {result.input_tokens} tok vs JSON baseline {result.source_tokens} tok, "
        f"ratio {result.ratio:.2f}x){_estimate_note(result)}\n"
    )
    return 0


def _estimate_note(result) -> str:
    """Say so on the line itself when the counts are not a measurement.

    A surrogate count must never be read as a measured token count, and the human-readable
    line is the one most people actually read.
    """
    if getattr(result, "measured", True):
        return ""
    return (
        "  [ESTIMATED, NOT MEASURED: no tokenizer is installed; counts come from the "
        "~4-chars-per-token surrogate]"
    )


def _cmd_compare(args: argparse.Namespace) -> int:
    data = _load_json(_read_input(args.input), args.input)
    results = compare(data, tokenizer=args.tokenizer, question=args.question)
    if args.json:
        _write_output("-", json.dumps([r.to_dict() for r in results], indent=2) + "\n")
        return 0
    rows = []
    for r in results:
        rt = r.selection.get("exact_round_trip")
        rt_str = "yes" if rt else ("no" if rt is False else "n/a")
        rows.append((r.format, r.payload_tokens, r.input_tokens, f"{r.ratio:.3f}x", rt_str))
    _print_table(
        ["representation", "payload_tok", "prompt_tok", "ratio_vs_json", "roundtrip"],
        rows,
    )
    return 0


def _cmd_benchmark(args: argparse.Namespace) -> int:
    path = _find_benchmark()
    if path is None or not path.exists():
        msg = (
            "benchmark data not found (site/data/benchmark.json).\n"
            "It is generated by `scripts/export_benchmark.py` from the offline trial "
            "stores; run that script to populate it, then re-run this command."
        )
        if args.json:
            _write_output("-", json.dumps({"available": False, "message": msg}, indent=2) + "\n")
        else:
            sys.stderr.write(msg + "\n")
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    experiments = data.get("experiments", {})
    sel = experiments.get("E24-Selection")
    if sel is None:
        # Fall back to whatever experiments are present, printing titles only.
        if args.json:
            _write_output("-", json.dumps(data, indent=2) + "\n")
            return 0
        sys.stdout.write("Available experiments (no E24-Selection):\n")
        for key, exp in experiments.items():
            sys.stdout.write(f"  {key}: {exp.get('title', '')}\n")
        return 0

    if args.json:
        _write_output("-", json.dumps(sel, indent=2) + "\n")
        return 0

    sys.stdout.write(f"{sel.get('title', 'E24-Selection')}\n")
    note = sel.get("note", "")
    if note:
        sys.stdout.write(f"{note}\n\n")
    conditions = sel.get("conditions", [])
    models = sel.get("models", [])
    rows = []
    for model in models:
        summary = sel.get("summary", {}).get(model, {})
        for cond in conditions:
            v = summary.get(cond, {})
            rows.append(
                (
                    model,
                    cond,
                    v.get("n_trials", "?"),
                    v.get("e2e", "?"),
                    v.get("mean_input_tokens", "?"),
                )
            )
    _print_table(
        ["model", "representation", "n_trials", "end_to_end", "mean_input_tokens"],
        rows,
    )
    return 0


def _find_benchmark() -> Path | None:
    """Locate benchmark.json in a few known places (source checkout or installed site)."""
    from importlib.resources import files

    try:
        packaged = Path(str(files("entropy42.data") / "benchmark.json"))
    except (ModuleNotFoundError, TypeError):
        packaged = Path("/nonexistent")
    candidates = [
        packaged,
        Path.cwd() / _BENCHMARK_RELATIVE,
        Path(__file__).resolve().parents[2] / _BENCHMARK_RELATIVE,
        Path(__file__).resolve().parents[3] / _BENCHMARK_RELATIVE,
    ]
    for c in candidates:
        if c.exists():
            return c
    return candidates[0]


def _print_table(headers: list[str], rows: list[tuple[Any, ...]]) -> None:
    str_rows = [[str(c) for c in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in str_rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells: list[str]) -> str:
        return "  ".join(c.ljust(widths[i]) for i, c in enumerate(cells)).rstrip()

    sys.stdout.write(line(headers) + "\n")
    sys.stdout.write("  ".join("-" * w for w in widths) + "\n")
    for row in str_rows:
        sys.stdout.write(line(row) + "\n")


# --------------------------------------------------------------------------- parser


def _add_common(p: argparse.ArgumentParser, *, with_format: bool, with_output: bool) -> None:
    p.add_argument("--tokenizer", default="cl100k", help="tokenizer alias (default: cl100k)")
    p.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    if with_format:
        p.add_argument(
            "-f",
            "--format",
            default=None,
            help=(
                f"format name; stable: {', '.join(public_names())}. "
                f"Experimental (need --experimental): {', '.join(experimental_names())}"
            ),
        )
    if with_output:
        p.add_argument("-o", "--output", default=None, help="output file ('-' or omitted: stdout)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="entropy42",
        description=(
            "Entropy42: measure how lossless structured representations affect prompt cost. "
            "The optimizer minimises prompt tokens with an exact round-trip; it has no "
            "accuracy model."
        ),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"entropy42 {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_compress = sub.add_parser("compress", help="encode data with an explicit format")
    p_compress.add_argument("input", help="input JSON file or '-' for stdin")
    _add_common(p_compress, with_format=True, with_output=True)
    p_compress.add_argument(
        "--experimental",
        action="store_true",
        help="allow experimental research formats (cic, offu_v3, delta, dict, rle, compact)",
    )
    p_compress.set_defaults(func=_cmd_compress)

    p_decomp = sub.add_parser("decompress", help="decode a payload back to JSON")
    p_decomp.add_argument("input", help="payload file or '-' for stdin")
    _add_common(p_decomp, with_format=True, with_output=True)
    p_decomp.set_defaults(func=_cmd_decompress)

    p_opt = sub.add_parser("optimize", help="choose the cheapest exact-round-trip format")
    p_opt.add_argument("input", help="input JSON file or '-' for stdin")
    p_opt.add_argument("--tokenizer", default="cl100k", help="tokenizer alias (default: cl100k)")
    p_opt.add_argument(
        "--question",
        default=None,
        help="include a question so prompt tokens match a full research prompt",
    )
    p_opt.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    p_opt.add_argument("-o", "--output", default=None, help="write payload to a file")
    p_opt.set_defaults(func=_cmd_optimize)

    p_cmp = sub.add_parser("compare", help="show every stable candidate side by side")
    p_cmp.add_argument("input", help="input JSON file or '-' for stdin")
    p_cmp.add_argument("--tokenizer", default="cl100k", help="tokenizer alias (default: cl100k)")
    p_cmp.add_argument("--question", default=None, help="question for prompt token counts")
    p_cmp.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    p_cmp.set_defaults(func=_cmd_compare)

    p_bench = sub.add_parser("benchmark", help="print the measured offline token comparison")
    p_bench.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    p_bench.set_defaults(func=_cmd_benchmark)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Default compress format when -f is omitted.
    if args.command == "compress" and args.format is None:
        args.format = "csv"

    try:
        return int(args.func(args))
    except Entropy42Error as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
