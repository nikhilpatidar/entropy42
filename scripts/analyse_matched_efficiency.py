"""Matched-case efficiency and CIC primitive failure analysis (E20 store).

1. Matched efficiency: for each pair of representations, restrict to cases where BOTH have an
   end-to-end success and compare provider-reported input, output and total tokens. This
   separates token cost from accuracy.
2. Primitive association: encode each case's table with CIC offline, record which modes were
   chosen per column, and compute the E2E failure rate by mode usage across cases.
"""
import collections
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_e20_suite import table_for  # noqa: E402
from entropy42.codecs.cic import CIC  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

store = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e20-main-v1.trials.jsonl")
recs = [json.loads(x) for x in store.read_text().splitlines() if x.strip()]
CONDS = ["json", "csv", "toon", "jton", "onto", "offu_v2", "cic"]
COUNTER = get_counter("cl100k")


def e2e(r):
    return bool(r["correct"]) and not r.get("error") and not r.get("truncated")


by = collections.defaultdict(dict)
for r in recs:
    by[(r["model"], r["case"])][r["condition"]] = r


def tokens(r):
    return r["input_tokens"], r["output_tokens"]


print("== tokens per E2E success (unmatched, all successes) ==")
for c in CONDS:
    sub = [r for r in recs if r["condition"] == c]
    succ = [r for r in sub if e2e(r)]
    if not succ:
        continue
    i = statistics.mean([tokens(r)[0] for r in succ])
    o = statistics.mean([tokens(r)[1] for r in succ])
    lat = statistics.mean([r["latency_ms"] for r in succ])
    print(f"  {c:8s} successes={len(succ):3d} input={i:8.0f} output={o:7.0f} "
          f"total={i + o:8.0f} latency_ms={lat:7.0f}")

print("\n== matched pairs (both succeed), provider tokens ==")
pairs = [("cic", "offu_v2"), ("cic", "csv"), ("cic", "json"), ("cic", "onto"),
         ("offu_v2", "json")]
for a, b in pairs:
    shared = [k for k, v in by.items() if a in v and b in v and e2e(v[a]) and e2e(v[b])]
    if not shared:
        print(f"  {a}-{b}: no shared successes")
        continue
    ia = statistics.mean([tokens(by[k][a])[0] for k in shared])
    ib = statistics.mean([tokens(by[k][b])[0] for k in shared])
    oa = statistics.mean([tokens(by[k][a])[1] for k in shared])
    ob = statistics.mean([tokens(by[k][b])[1] for k in shared])
    print(f"  {a:7s} vs {b:7s} n={len(shared):3d}  input {ia:8.0f} vs {ib:8.0f} "
          f"(x{ia / ib:.2f})  output {oa:7.0f} vs {ob:7.0f} (x{oa / ob:.2f})  "
          f"total {ia + oa:8.0f} vs {ib + ob:8.0f} (x{(ia + oa) / (ib + ob):.2f})")

print("\n== CIC primitive usage vs E2E failure (cases, all models) ==")
cases = {}
for c in json.loads(Path("datasets/e20_test.json").read_text()):
    cases[c["id"]] = c
mode_fail = collections.defaultdict(lambda: [0, 0])
mode_fail_cat = collections.defaultdict(lambda: [0, 0])
for (model, cid), conds in by.items():
    if "cic" not in conds or cid not in cases:
        continue
    case = cases[cid]
    doc = table_for(case["family"], case["params"])
    enc = CIC(counter=COUNTER).encode(doc)
    failed = not e2e(conds["cic"])
    for col, mode in enc.meta["modes"].items():
        mode_fail[mode][0] += failed
        mode_fail[mode][1] += 1
        mode_fail_cat[(mode, case["category"])][0] += failed
        mode_fail_cat[(mode, case["category"])][1] += 1
print("  mode      fails/cases  rate")
for mode, (f, n) in sorted(mode_fail.items(), key=lambda kv: -kv[1][1]):
    print(f"  {mode:9s} {f:4d}/{n:<5d}   {f / n:.2f}")
print("\n  mode x category (only cells with >=3 cases):")
for (mode, cat), (f, n) in sorted(mode_fail_cat.items()):
    if n >= 3 and f:
        print(f"  {mode:9s} {cat:22s} {f}/{n} = {f / n:.2f}")
