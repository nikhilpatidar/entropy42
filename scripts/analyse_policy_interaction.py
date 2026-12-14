"""Representation x response-policy interaction on the E25 suite.

Joins the two completed arms (p1-answer-only: results/live/rp-v1.trials.jsonl,
p0-historical: results/live/rp-v1-p0.trials.jsonl) and reports, per model and
representation, both policies and the interaction: how the policy changes input, output,
accuracy, truncation, latency, cached input and cost per correct answer, and whether the
best representation changes with the policy. It never re-runs a trial.

Usage: .venv/bin/python scripts/analyse_policy_interaction.py
"""

from __future__ import annotations

import collections
import json
import math
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RATIOS = (1, 2, 5, 10, 20, 50)
POLICIES = ("p1-answer-only", "p0-historical")
REPS = ("json", "csv", "offu_v2", "toon", "row_template", "group_defaults")
TRAINED = {"row_template", "group_defaults"}
SEED, BOOT = 6161, 2000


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
    return [round(boot[int(0.025 * BOOT)], 4), round(boot[int(0.975 * BOOT) - 1], 4)]


def main() -> int:
    recs = []
    for p in ("results/live/rp-v1.trials.jsonl", "results/live/rp-v1-p0.trials.jsonl"):
        recs += [json.loads(x) for x in (ROOT / p).read_text().splitlines() if x.strip()]
    out = {"n_trials": len(recs), "models": {}}
    for m in sorted({r["model"] for r in recs}):
        rows = [r for r in recs if r["model"] == m]
        per = collections.defaultdict(dict)
        for r in rows:
            per[(r["representation"], r["policy"])][r["case"]] = r
        out["models"][m] = {}
        for rep in REPS:
            cell = {"trained_on_this_distribution": rep in TRAINED}
            for pol in POLICIES:
                sub = [r for r in rows if r["representation"] == rep and r["policy"] == pol]
                if not sub:
                    continue
                succ = sum(1 for r in sub if e2e(r))
                with_u = [r for r in sub if (r.get("input_tokens") or 0) > 0]
                cell[pol] = {
                    "n": len(sub),
                    "e2e": round(succ / len(sub), 4),
                    "e2e_ci": ci([e2e(per[(rep, pol)][c]) for c in per[(rep, pol)]]),
                    "truncations": sum(1 for r in sub if r.get("truncated")),
                    "errors": sum(1 for r in sub if r.get("error")),
                    "mean_input": round(statistics.mean(r["input_tokens"] for r in with_u), 1),
                    "mean_output": round(statistics.mean(r["output_tokens"] for r in with_u), 1),
                    "mean_cached": round(
                        statistics.mean(r.get("cached_input_tokens") or 0 for r in with_u), 1
                    ),
                    "mean_latency_ms": round(statistics.mean(r["latency_ms"] for r in sub), 1),
                    "cost_per_correct": {
                        str(x): (
                            round(math.fsum(cost(r, x) for r in sub) / succ, 6) if succ else None
                        )
                        for x in RATIOS
                    },
                }
            # interaction: p0 minus p1 on cases both answered, plus cost interaction
            both = [c for c in per[(rep, POLICIES[0])] if c in per[(rep, POLICIES[1])]]
            if both:
                d_out = [
                    per[(rep, POLICIES[1])][c]["output_tokens"]
                    - per[(rep, POLICIES[0])][c]["output_tokens"]
                    for c in both
                ]
                d_cost = [
                    cost(per[(rep, POLICIES[1])][c], 5) - cost(per[(rep, POLICIES[0])][c], 5)
                    for c in both
                ]
                acc = [
                    e2e(per[(rep, POLICIES[1])][c]) - e2e(per[(rep, POLICIES[0])][c]) for c in both
                ]
                cell["interaction_p0_minus_p1"] = {
                    "n_cases": len(both),
                    "delta_e2e": round(statistics.mean(acc), 4),
                    "delta_output": round(statistics.mean(d_out), 1),
                    "delta_output_ci": ci(d_out),
                    "delta_cost_r5": round(statistics.mean(d_cost), 6),
                    "delta_cost_r5_ci": ci(d_cost),
                }
            out["models"][m][rep] = cell
        # cost ranking under each policy
        for pol in POLICIES:
            ranked = sorted(
                (
                    (cell[pol]["cost_per_correct"]["5"], rep)
                    for rep, cell in out["models"][m].items()
                    if pol in cell and cell[pol]["cost_per_correct"]["5"] is not None
                )
            )
            out["models"][m][f"ranking_by_cost_r5_{pol}"] = [(rep, c) for c, rep in ranked]
    (ROOT / "results/rp-policy-interaction.json").write_text(json.dumps(out, indent=1))
    print(
        json.dumps(
            {m: v.get("ranking_by_cost_r5_p0-historical") for m, v in out["models"].items()},
            indent=1,
        )
    )
    print(
        json.dumps(
            {m: v.get("ranking_by_cost_r5_p1-answer-only") for m, v in out["models"].items()},
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
