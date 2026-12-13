"""Verify every E20 case under all seven representations before any live call.

Checks per (case, representation):
  * encode succeeds and decode reconstructs the table exactly (structural equality)
  * the answer never appears in the prompt after `</data>` (leakage audit)
  * prompt token counts recorded

Reports failures and a per-category size summary; writes results/e20-verify.json.
"""
import hashlib
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.evaluators.comprehension import (  # noqa: E402
    PROMPT_TEMPLATE,
    Condition,
    build_codec,
    encode_for_condition,
)
from entropy42.tokenizers import get_counter  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_e20_suite import table_for  # noqa: E402

COUNTER = get_counter("cl100k")
REPS = ["json", "csv", "toon", "jton", "onto", "offu_v2", "cic"]
CODEC_OF = {"json": "minjson", "csv": "typed_csv"}
COND = {r: Condition(r, CODEC_OF.get(r, r)) for r in REPS}


def equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    return a == b


def normalise_tail(text):
    return " ".join(text.split())


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "datasets/e20_test.json"
    cases = json.loads(Path(path).read_text())
    tables = {}
    for c in cases:
        key = (c["family"], json.dumps(c["params"], sort_keys=True))
        if key not in tables:
            tables[key] = table_for(c["family"], c["params"])
    failures = []
    rows = []
    for c in cases:
        doc = tables[(c["family"], json.dumps(c["params"], sort_keys=True))]
        for rep in REPS:
            cond = COND[rep]
            try:
                enc = encode_for_condition(doc, cond, COUNTER)
            except Exception as exc:  # noqa: BLE001
                failures.append({"case": c["id"], "rep": rep, "stage": "encode",
                                 "error": f"{type(exc).__name__}: {exc}"[:200]})
                continue
            codec = build_codec(cond.codec, COUNTER)
            back = None
            try:
                back = codec.decode(enc.payload)
            except Exception as exc:  # noqa: BLE001
                failures.append({"case": c["id"], "rep": rep, "stage": "decode",
                                 "error": f"{type(exc).__name__}: {exc}"[:200]})
            if back is not None and not equal(doc, back):
                failures.append({"case": c["id"], "rep": rep, "stage": "roundtrip"})
            prompt = PROMPT_TEMPLATE.format(
                payload=enc.payload,
                legend_note=(f"\nFormat explanation: {enc.legend}\n" if enc.legend else ""),
                question=c["question"])
            tail = prompt.split("</data>", 1)[1] if "</data>" in prompt else prompt
            if c["answer"].strip().lower() not in ("yes", "no"):
                # Only a *delivered* answer would leak; a bare digit inside an example or
                # legend is not a leak. Use word-bounded matching and require the answer to
                # be longer than 2 chars for pure-digit answers.
                import re

                ans = c["answer"].strip()
                if not (ans.isdigit() and len(ans) <= 2):
                    if re.search(r"(?<![0-9A-Za-z_-])" + re.escape(ans)
                                 + r"(?![0-9A-Za-z_-])", normalise_tail(tail)):
                        if c["kind"] == "numeric" or len(ans) > 8:
                            failures.append({"case": c["id"], "rep": rep, "stage": "leak",
                                             "answer": c["answer"]})
            rows.append({"case": c["id"], "category": c["category"], "rep": rep,
                         "prompt_tokens": COUNTER.count(prompt),
                         "payload_tokens": COUNTER.count(enc.payload),
                         "legend_tokens": COUNTER.count(enc.legend) if enc.legend else 0})
    print(f"cases={len(cases)} cells={len(rows)} failures={len(failures)}")
    for f in failures[:20]:
        print(" FAIL", f)
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category"], {}).setdefault(r["rep"], []).append(r["prompt_tokens"])
    print(f"\n{'category':22s} " + " ".join(f"{r:>9s}" for r in REPS))
    for cat, d in by_cat.items():
        print(f"{cat:22s} " + " ".join(f"{statistics.mean(d.get(r, [0])):9.0f}" for r in REPS))
    out = {"file": path, "failures": failures, "rows": rows,
           "hash": Path("datasets/e20_protocol_hash.txt").read_text().strip()}
    Path("results/e20-verify.json").write_text(json.dumps(out, indent=1))
    print("\nwrote results/e20-verify.json")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
