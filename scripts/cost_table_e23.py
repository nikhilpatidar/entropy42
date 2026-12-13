"""Economic cost table for E23 (per representation), from the surviving trial store.

Implements the Phase IX cost model exactly::

    cost_per_correct = ((total_input - cached_input) * p_in
                        + cached_input * p_cached
                        + output * p_out) / correct_tasks

Cached input is never double counted. The E23 store records no provider prompt-cache
breakdown, so `cached_input` is zero for every cell and the two "warm" columns are a
sensitivity bound (they price *all* input at the cache rate), not a measured cache hit rate —
the store cannot distinguish cached from uncached input. 119 duplicated calls and any retried
requests were billed by the provider but are not on disk; every token total here is therefore
a **lower bound** on the true bill.

Usage:
  .venv/bin/python scripts/cost_table_e23.py [results/live/e23-v1.trials.jsonl]
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

REPS = ["json", "csv", "toon", "offu_v2", "cic", "cic_explicit", "semantic"]
# Relative prices per million tokens: input = 1, output = 5; the warm column prices cached
# input at 0.1x. Ratios, not vendor prices.
P_IN, P_OUT, P_CACHED = 1.0, 5.0, 0.1


def e2e(r: dict) -> bool:
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def cost(inp: int, out: int, cached: int, p_out: float, p_cached: float) -> float:
    return ((inp - cached) * P_IN + cached * p_cached + out * p_out) / 1e6


def table(recs: list[dict], label: str) -> list[dict]:
    rows = []
    for c in REPS:
        sub = [r for r in recs if r["condition"] == c]
        if not sub:
            continue
        succ = [r for r in sub if e2e(r)]
        inp = sum(r.get("input_tokens") or 0 for r in sub)
        out = sum(r.get("output_tokens") or 0 for r in sub)
        cached = 0  # not reported by the relay; see module docstring
        k = len(succ)
        rows.append({
            "scope": label, "condition": c, "n": len(sub), "correct": k,
            "e2e": k / len(sub),
            "input_tokens": inp, "output_tokens": out, "cached_input_tokens": cached,
            "missing_usage": sum(1 for r in sub if not r.get("input_tokens")),
            "truncated": sum(1 for r in sub if r.get("truncated")),
            "errors": sum(1 for r in sub if r.get("error")),
            "mean_latency_ms": statistics.mean(r.get("latency_ms") or 0 for r in sub),
            "input_per_correct": inp / k if k else None,
            "output_per_correct": out / k if k else None,
            "cost_per_correct_cold": cost(inp, out, cached, P_OUT, P_CACHED) / k if k else None,
            "cost_per_correct_warm": cost(inp, out, inp, P_OUT, P_CACHED) / k if k else None,
        })
    return rows


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e23-v1.trials.jsonl")
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    out = table(recs, "pooled")
    for m in sorted({r["model"] for r in recs}):
        out += table([r for r in recs if r["model"] == m], m)
    Path("results/e23-cost-table.json").write_text(json.dumps(out, indent=1), encoding="utf-8")

    for scope in ["pooled"] + sorted({r["model"] for r in recs}):
        print(f"\n== {scope} ==")
        print(f"{'rep':<13}{'n':>4}{'corr':>6}{'e2e':>7}{'in_tok':>10}{'out_tok':>9}"
              f"{'in/correct':>12}{'out/correct':>12}{'$/correct':>11}{'warm':>9}{'lat_ms':>9}")
        for r in out:
            if r["scope"] != scope:
                continue
            print(f"{r['condition']:<13}{r['n']:>4}{r['correct']:>6}{r['e2e']:>7.3f}"
                  f"{r['input_tokens']:>10,}{r['output_tokens']:>9,}"
                  f"{r['input_per_correct'] or 0:>12,.0f}{r['output_per_correct'] or 0:>12,.0f}"
                  f"{r['cost_per_correct_cold'] or 0:>11.4f}"
                  f"{r['cost_per_correct_warm'] or 0:>9.4f}{r['mean_latency_ms']:>9,.0f}")
    print("\nwrote results/e23-cost-table.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
