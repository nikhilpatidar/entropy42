#!/usr/bin/env python3
"""Generate the browser tokeniser parity fixture.

The Playground counts tokens in the browser with ``js-tiktoken`` (a real port of the
cl100k_base BPE ranks, not a character heuristic). Every figure it shows must be the same
figure the Python SDK shows, so this script records what the *Python* ``tiktoken`` package
says about a fixed set of inputs and ``scripts/token_parity_check.cjs`` re-counts them with
the same modules the web worker loads.

Inputs cover payloads emitted by the real codecs, assembled prompts, Unicode, control
characters, whitespace runs and long strings -- the shapes most likely to expose a
regex or merge-table divergence between the two implementations.

Run with the repo virtualenv (``tiktoken`` must be importable):
    .venv/bin/python web/scripts/generate_token_parity_fixture.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from entropy42.codecs.tabular_codecs import MinifiedJSON  # noqa: E402
from entropy42.codecs.tabular_v2 import OffuV2Strict, TypedCSVv2  # noqa: E402
from entropy42.prompt import assemble_prompt  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402


def payload_inputs() -> list[tuple[str, str]]:
    """Real codec payloads: the exact strings the Playground would count."""
    tables = {
        "users": [
            {"id": 1, "name": "Alice", "status": "active", "score": 92.5},
            {"id": 2, "name": "Bob", "status": "inactive", "score": 67.3},
            {"id": 3, "name": "Carol", "status": "active", "score": 88.1},
        ],
        "events": [
            {"timestamp": 1704067200, "event": "login", "user": "alice", "success": True},
            {"timestamp": 1704067260, "event": "login", "user": "bob", "success": True},
            {"timestamp": 1704067320, "event": "logout", "user": "alice", "success": False},
        ],
        "repeated": [{"plan": "premium_enterprise_annual", "id": i} for i in range(12)],
        "unicode": [
            {"café": "Ünïcødé", "数据": "日本語", "emoji": "🎉 rocket"},
            {"café": "plain ascii", "数据": "中文", "emoji": "plain"},
        ],
        "escapes": [
            {"col|pipe": "a|b", 'q"uote': 'say "hi"', "back\\slash": "a\\b",
             "new\nline": "line1\nline2", "tab\tchar": "a\tb", "empty": "", "nullstr": "null"},
            {"col|pipe": "c|d", 'q"uote': "plain", "back\\slash": "z",
             "new\nline": "one", "tab\tchar": "b", "empty": "not empty", "nullstr": ""},
        ],
    }
    out: list[tuple[str, str]] = []
    for name, rows in tables.items():
        for fmt, codec in (
            ("csv", TypedCSVv2()),
            ("offu", OffuV2Strict(None)),
            ("json", MinifiedJSON()),
        ):
            try:
                encoded = codec.encode(rows)
            except Exception:
                continue
            out.append((f"payload:{name}:{fmt}", encoded.payload))
    return out


def build_inputs() -> list[tuple[str, str]]:
    inputs: list[tuple[str, str]] = []
    inputs.extend(payload_inputs())

    # Prompt shapes the UI can show.
    inputs.append(("prompt:payload+legend", "@e42csv v=2 cls=id=int|name=str\nid|name\n1|Alice\n"))
    inputs.append((
        "prompt:assembled",
        assemble_prompt("id,name\n1,Alice\n", "", "How many rows are there?"),
    ))
    inputs.append((
        "prompt:assembled-with-legend",
        assemble_prompt("R 1|1|Alice", "csv: typed columns", "What is the mean score?"),
    ))

    plain = [
        ("empty", ""),
        ("single-word", "hello"),
        ("two-words", "hello world"),
        ("punctuation", "a,b.c!d?e;f:g;h"),
        ("json-object", '{"id": 1, "name": "Alice", "score": 92.5}'),
        ("json-array", "[1, 2, 3, 5, 8, 13, 21, 34, 55, 89]"),
        ("csv-row", "id,name,status,score\n1,Alice,active,92.5\n"),
        ("whitespace-only", "   \t  \n  "),
        ("leading-space", " leading"),
        ("trailing-space", "trailing "),
        ("many-spaces", "a" + " " * 20 + "b"),
        ("newlines", "\n\n\n"),
        ("mixed-case", "TheQUICKBROWNFOXJUMPSOVERTHELAZYDOG"),
        ("camelCase", "computeTokensForPayloadExactly"),
        ("snake_case", "compute_tokens_for_payload_exactly"),
        ("numbers", "0123456789 9876543210 -42 +7"),
        ("floats", "0.1 3.14159 2.718281828 1e-7 6.02e23"),
        ("percent", "45.2% 0.023 ratio 100%"),
        ("pipe-delimited", "a|b|c|d|e"),
        ("url", "https://example.com/path?a=1&b=2#frag"),
        ("markdown", "## Heading\n\n- item one\n- item two\n"),
        ("code", "def f(x):\n    return x * 2\n"),
        ("control-chars", "a\x00b\x01c\x1fd"),
        ("bell-and-bs", "x\by\x07z\x0c"),
        ("del-char", "p\x7fq"),
        ("nul-heavy", "\x00" * 16),
        ("latin1-range", "café naïve résumé Ωå∆"),
        ("cjk", "日本語のテキスト입니다 한국어"),
        ("emoji", "🎉🚀🐍 unicode emoji sequence"),
        ("emoji-zwj", "👨‍👩‍👧‍👦 family zwj"),
        ("combining", "éclair café naı̈ve"),
        ("rtl", "مرحبا بالعالم שלום עולם"),
        ("surrogate-pair", "𝔘𝔫𝔦𝔠𝔬𝔡𝔢 𝔞𝔯𝔱"),
        ("box-drawing", "┌──┬──┐\n│  │  │\n├──┼──┤"),
        ("mixed-script", "Hello 世界 café שלום 🎉"),
        ("long-word", "supercalifragilisticexpialidocious" * 5),
        ("repeated-token", "the " * 200),
        ("long-number-run", "1234567890" * 40),
        ("long-mixed", ("key=value; " * 500)),
        ("long-utf8", "Ünïcødé 数据 " * 200),
        ("long-table-payload", TypedCSVv2().encode([
            {"name": f"user_{i:04d}", "score": round(i * 1.37, 2), "active": i % 2 == 0}
            for i in range(120)
        ]).payload),
        ("long-distinct-tokens", " ".join(f"tok{i:05d}" for i in range(700))),
        ("tabular-grid", "\n".join(f"r{i:04d}\tcol{i}\t{i * 3}" for i in range(120))),
        ("base64-ish", "QUJDREVGZ2hpamtsbW5vcHFyc3R1dnd4eXo=" * 20),
        ("hex-ish", "0123456789abcdef" * 30),
        ("quoted", 'He said "hello, world" and left.'),
        ("backslashes", "C:\\\\Program Files\\\\app\\\\bin\\\\"),
    ]
    inputs.extend(plain)
    return inputs


def main() -> None:
    counter = get_counter("cl100k")
    records = []
    for name, text in build_inputs():
        records.append({
            "name": name,
            "chars": len(text),
            "tokens": counter.count(text),
            # Stored so the Node harness re-counts exactly this text.
            "text": text,
        })

    out = {
        "meta": {
            "generated_by": "web/scripts/generate_token_parity_fixture.py",
            "encoding": "cl100k_base",
            "python_call": "tiktoken.get_encoding('cl100k_base').encode(text, disallowed_special=())",
            "js_call": "new Tiktoken(cl100k_base_ranks).encode(text, 'all', [])",
            "note": (
                "Every figure here comes from the Python tiktoken package. The Node harness "
                "re-counts the same strings with js-tiktoken, the module the web worker loads, "
                "and requires identical counts."
            ),
        },
        "records": records,
    }

    dest = Path(__file__).parent / "fixtures" / "token_parity.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {dest} ({len(records)} inputs)")
    for r in records:
        print(f"  {r['name']:28s} chars={r['chars']:>7d} tokens={r['tokens']}")


if __name__ == "__main__":
    main()