"""Analyse the 0.2 comprehension run (candidates + TOON against the baselines).

Reads a response-policy trial store. Reports, per model:
  * e2e accuracy (correct AND not truncated AND not errored) with a case-clustered CI;
  * conditional accuracy, truncations, errors, missing usage;
  * mean input and output tokens, per-correct tokens, latency;
  * cost per correct answer at output/input ratios 1,2,5,10,20,50;
  * paired contrasts against json, typed csv and OFFU V2 at equal policy.

Training arms (row_template, group_defaults) are flagged: their encoders were developed on
the same synthetic fixtures, so any win is "trained on this distribution", not a held-out
result. The HTML report labels them accordingly.

Usage: .venv/bin/python scripts/analyse_comprehension.py [results/live/rp-v1.trials.jsonl]
"""

from __future__ import annotations

import collections
import json
import math
import random
import statistics
import sys
from pathlib import Path

RATIOS = (1, 2, 5, 10, 20, 50)
TRAINED = {"row_template", "group_defaults"}
SEED, BOOT = 5150, 2000


def e2e(r):
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def cost(r, x):
    i = r.get("input_tokens") or 0
    o = r.get("output_tokens") or 0
    c = min(r.get("cached_input_tokens") or 0, i)
    return ((i - c) * 1.0 + c * 0.1 + o * x) / 1e6


def ci(vals):
    vals = list(vals)
    if len(vals) < 3:
        return None
    rng = random.Random(SEED)
    boot = sorted(
        statistics.mean([vals[rng.randrange(len(vals))] for _ in vals]) for _ in range(BOOT)
    )
    return [round(boot[int(0.025 * BOOT)], 4), round(boot[int(0.975 * BOOT)], 4)]


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/rp-v1.trials.jsonl")
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    result = {"store": str(path), "n_trials": len(recs), "models": {}}
    for m in sorted({r["model"] for r in recs}):
        rows = [r for r in recs if r["model"] == m]
        reps = sorted({r["representation"] for r in rows})
        by_case = collections.defaultdict(dict)
        for r in rows:
            by_case[(r["case"], r["policy"])][r["representation"]] = r
        out = {"representations": {}}
        for rep in reps:
            sub = [r for r in rows if r["representation"] == rep]
            succ = sum(1 for r in sub if e2e(r))
            with_u = [r for r in sub if (r.get("input_tokens") or 0) > 0]
            case_e2e = [e2e(b[rep]) for b in by_case.values() if rep in b]
            ent = {
                "trained_on_this_distribution": rep in TRAINED,
                "n": len(sub),
                "e2e": round(succ / len(sub), 4) if sub else None,
                "e2e_ci": ci(case_e2e),
                "truncations": sum(1 for r in sub if r.get("truncated")),
                "errors": sum(1 for r in sub if r.get("error")),
                "missing_usage": len(sub) - len(with_u),
                "mean_input": (
                    round(statistics.mean(r["input_tokens"] for r in with_u), 1) if with_u else None
                ),
                "mean_output": (
                    round(statistics.mean(r["output_tokens"] for r in with_u), 1)
                    if with_u
                    else None
                ),
                "mean_latency_ms": round(statistics.mean(r["latency_ms"] for r in sub), 1),
                "cost_per_correct": {
                    str(x): (round(math.fsum(cost(r, x) for r in sub) / succ, 6) if succ else None)
                    for x in RATIOS
                },
            }
            out["representations"][rep] = ent
        # paired accuracy contrast and per-case cost delta vs each baseline
        out["paired"] = {}
        for ref in ("json", "csv", "offu_v2"):
            for rep in reps:
                if rep == ref:
                    continue
                keys = [k for k, b in by_case.items() if rep in b and ref in b]
                if len(keys) < 3:
                    continue
                d_e2e = [e2e(by_case[k][rep]) - e2e(by_case[k][ref]) for k in keys]
                d_cost = [cost(by_case[k][rep], 5) - cost(by_case[k][ref], 5) for k in keys]
                out["paired"][f"{rep}-{ref}"] = {
                    "n_cases": len(keys),
                    "delta_e2e": round(statistics.mean(d_e2e), 4),
                    "delta_e2e_ci": ci(d_e2e),
                    "delta_cost_r5": round(statistics.mean(d_cost), 6),
                    "delta_cost_r5_ci": ci(d_cost),
                    "cheaper_cases": sum(1 for x in d_cost if x < 0),
                }
        result["models"][m] = out
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
