"""Monetized cost analysis over E20/E21 artifacts.

Prices are normalized: input = 1 unit, output = r units (r in the requested grid). This is a
*relative* accounting, not a claim about any vendor's prices or about the prepaid
request-based subscription, which is not billed per token.

Reported per representation:
  total input/output tokens over all attempts, successes, accuracy, latency,
  cost per successful task, and matched joint-success cost against CIC.
Pareto frontier: (accuracy, cost-per-success) for each price ratio.
Missing usage on failed attempts is counted as missing, not zero; totals are lower bounds.
"""
import collections
import json
import statistics
import sys
from pathlib import Path

RATIOS = [1, 2, 3, 5, 10, 20, 50]
CONDS = ["json", "csv", "toon", "jton", "onto", "offu_v2", "cic", "xron", "ctxfold"]
CONDS = [c for c in CONDS if c not in ("xron", "ctxfold")]


def e2e(r):
    return bool(r["correct"]) and not r.get("error") and not r.get("truncated")


def load(store):
    return [json.loads(x) for x in Path(store).read_text().splitlines() if x.strip()]


def summarise(recs):
    out = {}
    for c in CONDS:
        sub = [r for r in recs if r["condition"] == c]
        if not sub:
            continue
        succ = [r for r in sub if e2e(r)]
        out[c] = {
            "n": len(sub),
            "successes": len(succ),
            "e2e": len(succ) / len(succ and sub or sub) if sub else None,
            "accuracy": len(succ) / len(sub) if sub else None,
            "input": sum(r.get("input_tokens", 0) for r in sub),
            "output": sum(r.get("output_tokens", 0) for r in sub),
            "missing_usage": sum(1 for r in sub if r.get("input_tokens", 0) == 0),
            "latency_mean": statistics.mean([r["latency_ms"] for r in sub]) if sub else None,
        }
    return out


def main():
    recs = load("results/live/e20-main-v1.trials.jsonl")
    s = summarise(recs)
    print("== E20 totals (all attempts) ==")
    print(f"{'cond':8s}{'n':>5s}{'succ':>6s}{'acc':>7s}{'input':>10s}{'output':>9s}{'miss':>5s}")
    for c, v in s.items():
        print(f"{c:8s}{v['n']:5d}{v['successes']:6d}{v['accuracy']:7.3f}"
              f"{v['input']:10d}{v['output']:9d}{v['missing_usage']:5d}")

    print("\n== cost per successful task (input=1, output=r) ==")
    hdr = "".join(f"{'r=' + str(r):>11s}" for r in RATIOS)
    print(f"{'cond':8s}{hdr}")
    for c, v in s.items():
        row = []
        for r in RATIOS:
            cost = (v["input"] + r * v["output"]) / v["successes"] if v["successes"] else float("nan")
            row.append(f"{cost:11.0f}")
        print(f"{c:8s}" + "".join(row))

    print("\n== Pareto frontier (accuracy vs cost), per ratio ==")
    for r in RATIOS:
        pts = []
        for c, v in s.items():
            if not v["successes"]:
                continue
            cost = (v["input"] + r * v["output"]) / v["successes"]
            pts.append((c, v["accuracy"], cost))
        front = [p for p in pts if not any((q[1] >= p[1] and q[2] <= p[2] and
                                            (q[1] > p[1] or q[2] < p[2])) for q in pts)]
        print(f"  r={r:<3d} " + ", ".join(f"{c}({a:.2f},{cost:.0f})" for c, a, cost in sorted(front)))

    # matched joint successes vs cic
    by = collections.defaultdict(dict)
    for r in recs:
        by[(r["model"], r["case"])][r["condition"]] = r
    print("\n== matched joint-success cost vs CIC (per pair, input=1, output=r) ==")
    for other in ("offu_v2", "csv", "json", "toon", "jton", "onto"):
        shared = [k for k, v in by.items() if "cic" in v and other in v
                  and e2e(v["cic"]) and e2e(v[other])]
        if len(shared) < 5:
            continue
        ci = statistics.mean([by[k]["cic"]["input_tokens"] for k in shared])
        co = statistics.mean([by[k]["cic"]["output_tokens"] for k in shared])
        oi = statistics.mean([by[k][other]["input_tokens"] for k in shared])
        oo = statistics.mean([by[k][other]["output_tokens"] for k in shared])
        line = [f"n={len(shared):3d} cic=({ci:6.0f},{co:5.0f}) {other}=({oi:6.0f},{oo:5.0f})"]
        for r in (1, 5, 20):
            cc = ci + r * co
            oc = oi + r * oo
            line.append(f"r={r}: {'cic' if cc < oc else other} by {abs(cc - oc) / max(cc, oc) * 100:5.1f}%")
        print("  " + "  ".join(line))

    # prompt-cache sensitivity: cached input typically 0.1x
    print("\n== prompt-cache sensitivity (cached input price 0.1x; output price 5x) ==")
    for c, v in s.items():
        if not v["successes"]:
            continue
        cold = (v["input"] + 5 * v["output"]) / v["successes"]
        warm = (0.1 * v["input"] + 5 * v["output"]) / v["successes"]
        print(f"  {c:8s} cold={cold:8.0f} warm={warm:8.0f} ratio={warm / cold:.2f}")

    Path("results/cost-e20.json").write_text(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
