"""Analyze E22 controlled interventions: paired per-case implicit vs explicit differences.

For each intervention kind we have N cases × 2 variants × 2 models. The two variants differ
only in one column's encoding. Report paired:
  - E2E success rate (implicit vs explicit)
  - input, output, total tokens (matched on both non-errored, non-truncated)
  - latency
  - truncation counts
  - paired difference with bootstrap CI over cases
"""
import collections
import json
import random
import statistics
import sys
from pathlib import Path

recs = [json.loads(x) for x in Path(sys.argv[1] if len(sys.argv) > 1
                                  else "results/live/e22-v1.trials.jsonl").read_text().splitlines()]
recs = [r for r in recs if not (r.get("error") or "").startswith("Quota")]


def e2e(r):
    return r["correct"] and not r.get("error") and not r.get("truncated")


def known(r):
    return r.get("input_tokens", 0) > 0


def total(r):
    return r.get("input_tokens", 0) + r.get("output_tokens", 0)


by = collections.defaultdict(dict)
for r in recs:
    by[(r["model"], r["case"])][r["variant"]] = r

kinds = sorted({r["case"].split("-")[0] for r in recs})
print(f"cases: {len({c for (_, c) in by})}, models: {len({m for (m, _) in by})}, trials: {len(recs)}")
print(f"\n{'kind':11s} {'n':>4s} {'E2E impl':>9s} {'E2E expl':>9s} {'in impl':>8s} {'in expl':>8s} "
      f"{'out impl':>9s} {'out expl':>9s} {'tot impl':>9s} {'tot expl':>9s} {'trunc':>6s}")

def boot(vals, seed=11, n=3000):
    if len(vals) < 2:
        return None
    rng = random.Random(seed)
    b = [statistics.mean([vals[rng.randrange(len(vals))] for _ in vals]) for _ in range(n)]
    b.sort()
    return statistics.mean(vals), b[int(0.025 * len(b))], b[int(0.975 * len(b)) - 1]

for kind in kinds:
    keys = [k for k, v in by.items() if v.get("implicit", {}) and v["implicit"]["case"].split("-")[0] == kind]
    imp_ok = sum(e2e(by[k]["implicit"]) for k in keys if "implicit" in by[k])
    exp_ok = sum(e2e(by[k]["explicit"]) for k in keys if "explicit" in by[k])
    both = [k for k in keys if "implicit" in by[k] and "explicit" in by[k]
            and known(by[k]["implicit"]) and known(by[k]["explicit"])]
    ii = statistics.mean([by[k]["implicit"]["input_tokens"] for k in both]) if both else 0
    ei = statistics.mean([by[k]["explicit"]["input_tokens"] for k in both]) if both else 0
    io = statistics.mean([by[k]["implicit"]["output_tokens"] for k in both]) if both else 0
    eo = statistics.mean([by[k]["explicit"]["output_tokens"] for k in both]) if both else 0
    tr = sum(1 for k in keys if "implicit" in by[k] and by[k]["implicit"].get("truncated"))
    print(f"{kind:11s} {len(keys):4d} {imp_ok / len(keys):9.3f} {exp_ok / len(keys):9.3f} "
          f"{ii:8.0f} {ei:8.0f} {io:9.0f} {eo:9.0f} {ii + io:9.0f} {ei + eo:9.0f} {tr:6d}")

print("\nPaired accuracy difference (implicit - explicit), 95% bootstrap CI over cases:")
for kind in kinds:
    keys = [k for k, v in by.items() if "implicit" in v and "explicit" in v
            and v["implicit"]["case"].split("-")[0] == kind]
    d = [int(e2e(by[k]["implicit"])) - int(e2e(by[k]["explicit"])) for k in keys]
    ci = boot(d)
    if ci:
        print(f"  {kind:11s} diff={ci[0]:+.3f}  CI [{ci[1]:+.3f}, {ci[2]:+.3f}]  n={len(d)}")

print("\nPer-model E2E by kind:")
print(f"{'kind':11s}" + "".join(f"{m[:16]:>18s}" for m in sorted({r['model'] for r in recs})))
for kind in kinds:
    cells = []
    for m in sorted({r["model"] for r in recs}):
        ks = [k for k in by if k[0] == m and "implicit" in by[k] and "explicit" in by[k]
              and by[k]["implicit"]["case"].split("-")[0] == kind]
        if ks:
            i = sum(e2e(by[k]["implicit"]) for k in ks)
            e = sum(e2e(by[k]["explicit"]) for k in ks)
            cells.append(f"{i}/{e}/{len(ks)}")
        else:
            cells.append("-")
    print(f"{kind:11s}" + "".join(f"{c:>18s}" for c in cells))
