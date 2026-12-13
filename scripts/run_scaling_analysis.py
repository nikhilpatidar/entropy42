"""E19 (offline part): does representation structure make counting cheaper as tables grow?

Datasets: users_defaults at n = 30, 100, 300, 1000 with exceptions at ~2% (at least 3).
For each size and representation we record:
  payload_tokens            total prompt cost of the table
  exception_tokens          tokens spent on the column(s) that carry the deviation
  relevant_share            exception_tokens / payload_tokens
  rows_to_scan              rows a naive reader must inspect to confirm a count
  answer_derivable          count == n - |exceptions| for the queried column

The *theoretical* advantage is that a counting answer can be computed from the header
(n) plus the exception list, without inspecting every row. Whether models exploit it is a
live-comprehension question and remains untested (see CHECKPOINT).
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import onto  # noqa: E402
import toon_format  # noqa: E402

from entropy42.codecs import MinifiedJSON, TypedCSV  # noqa: E402
from entropy42.codecs.cic import CIC  # noqa: E402
from entropy42.codecs.offu_v2 import OffuV2  # noqa: E402
from entropy42.datasets.synthetic import users_defaults  # noqa: E402
from entropy42.evaluators.comprehension import PROMPT_TEMPLATE  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

COUNTER = get_counter("cl100k")
RESULTS = Path(__file__).resolve().parents[1] / "results"
SIZES = [30, 100, 300, 1000]


def reps():
    return {
        "minjson": lambda d: MinifiedJSON().encode(d).payload,
        "csv": lambda d: TypedCSV().encode(d).payload,
        "toon": lambda d: toon_format.dumps(d),
        "onto": lambda d: onto.dumps(d, entity_name="T"),
        "offu_v2": lambda d: OffuV2(counter=COUNTER).encode(d).payload,
        "cic": lambda d: CIC(counter=COUNTER).encode(d).payload,
    }


def cic_exception_tokens(doc):
    cic = CIC(counter=COUNTER)
    r = cic.encode(doc)
    modes = r.meta["modes"]
    lines = r.payload.split("\n")
    head = COUNTER.count(lines[0])
    exc = 0
    for line in lines[1:]:
        col = line.split(":", 1)[0]
        m = modes.get(col)
        if m in ("deflt", "dict", "rle", "const"):
            exc += COUNTER.count(line)
    return head + exc, r.meta["tokens"], r.payload


def main():
    out = {"sizes": SIZES, "rows": []}
    for n in SIZES:
        n_exc = max(3, round(n * 0.02))
        ds = users_defaults(n=n, n_exc=n_exc, seed=1000 + n)
        doc = ds.doc
        suspended = [r for r in doc if r["status"] == "suspended"]
        unverified = [r for r in doc if not r["verified"]]
        # answers derivable without scanning: n - exceptions for a boolean/modal column
        derivable = {
            "suspended": len(suspended) == n_exc,
            "unverified": len(unverified),
        }
        for name, enc in reps().items():
            payload = enc(doc)
            row = {
                "n": n, "n_exc": n_exc, "rep": name,
                "payload_tokens": COUNTER.count(payload),
                "prompt_tokens": COUNTER.count(PROMPT_TEMPLATE.format(
                    payload=payload, legend_note="", question="Q")),
                "payload_chars": len(payload),
                "rows_to_scan": n,
                "count_suspended": len(suspended),
                "count_unverified": len(unverified),
            }
            if name == "cic":
                rel, _, _ = cic_exception_tokens(doc)
                row["relevant_tokens"] = rel
                row["relevant_share"] = round(rel / row["payload_tokens"], 4)
            if name == "offu_v2":
                # count tokens of DEFAULT/X lines, the analogue of the exception section
                lines = payload.split("\n")
                rel = sum(COUNTER.count(x) for x in lines
                          if x.startswith("DEFAULT") or x.startswith("X "))
                row["relevant_tokens"] = rel
                row["relevant_share"] = round(rel / row["payload_tokens"], 4)
            out["rows"].append(row)
            print(f"n={n:4d} {name:8s} payload={row['payload_tokens']:7d} "
                  f"prompt={row['prompt_tokens']:7d} share={row.get('relevant_share', '-')}")
        out.setdefault("facts", {})[str(n)] = derivable
    h = hashlib.sha256(json.dumps(out["sizes"]).encode()).hexdigest()[:12]
    path = RESULTS / f"scaling-offline-{h}.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("wrote", path)
    print("\nDerivability (count == exceptions for a modal column):", out["facts"])
    print("\nGrowth: CIC vs CSV vs minjson payload tokens")
    print(f"{'n':>5} {'cic':>8} {'csv':>8} {'minjson':>8} {'cic/csv':>8}")
    by = {(r["n"], r["rep"]): r for r in out["rows"]}
    for n in SIZES:
        c = by[(n, "cic")]["payload_tokens"]
        s = by[(n, "csv")]["payload_tokens"]
        j = by[(n, "minjson")]["payload_tokens"]
        print(f"{n:>5} {c:>8} {s:>8} {j:>8} {c / s:>8.3f}")


if __name__ == "__main__":
    main()
