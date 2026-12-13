#!/usr/bin/env python
"""Analyse the out-of-distribution (OOD) evaluation. Offline; reads a trial store path.

    .venv/bin/python scripts/analyse_ood.py results/live/ood-v1.trials.jsonl

For every model and every representation, reports the **paired end-to-end accuracy difference
against typed CSV** (`csv`), paired by case, with a case-clustered bootstrap confidence interval,
and the pre-registered **non-inferiority conclusion** against typed CSV at a 2-percentage-point
margin. Also reports input tokens, output tokens, latency, cost per correct answer at output/
input price ratios 1, 2, 5, 10, 20, 50, and cost against TOON.

`row_template` and `group_defaults` are **development arms** (candidate codecs, not in the public
registry); the report says so explicitly wherever they appear.

End-to-end success is ``correct and not error and not truncated``. The non-inferiority verdict is
labelled *superior*, *non-inferior*, *inferior* or *under-powered*: a sample the pre-registration
says is too small to certify non-inferiority at 80% power is never reported as non-inferior just
because its confidence interval happens to exclude the margin. Cost model and bootstrap match
scripts/analyse_response_policy.py so numbers are comparable.
"""
from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path

PRICE_IN, PRICE_CACHED = 1.0, 0.1
RATIOS = (1, 2, 5, 10, 20, 50)
REFERENCE = "csv"  # typed CSV is the non-inferiority reference
MARGIN = 0.02  # 2 percentage points
DEV_ARMS = ("row_template", "group_defaults")
SEED, BOOT = 3142, 2000
# Pre-registered requirement below which the suite cannot certify non-inferiority (see
# datasets/ood/GENERATING.md). The formula gives ~1546 paired cases; the optimistic simulation
# ~400. We use the conservative threshold to gate the "under-powered" label.
POWER_THRESHOLD = 1546


def e2e(r: dict) -> bool:
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def cost(r: dict, r_out: float) -> float:
    inp = r.get("input_tokens") or 0
    out = r.get("output_tokens") or 0
    cached = min(r.get("cached_input_tokens") or 0, inp)
    return ((inp - cached) * PRICE_IN + cached * PRICE_CACHED + out * r_out) / 1e6


def mean(xs):
    return statistics.mean(xs) if xs else float("nan")


def boot_case_clustered(per_case: dict[str, float]) -> tuple[float, float, float]:
    """Case-clustered bootstrap of the mean per-case paired difference."""
    keys = list(per_case)
    if not keys:
        return (float("nan"),) * 3
    point = statistics.mean(per_case[k] for k in keys)
    rng = random.Random(SEED)
    boot = sorted(
        statistics.mean(per_case[rng.choice(keys)] for _ in keys) for _ in range(BOOT)
    )
    return point, boot[int(0.025 * BOOT)], boot[int(0.975 * BOOT) - 1]


def paired_diff(idx: dict, rep: str, model_rows: list[dict]) -> dict[str, float]:
    """Per-case (e2e[rep] - e2e[csv]) for cases present under both arms."""
    out: dict[str, float] = {}
    cases = {r["case"] for r in model_rows if r["representation"] == rep}
    ref_cases = {r["case"] for r in model_rows if r["representation"] == REFERENCE}
    by_case = {(r["case"], r["representation"]): r for r in model_rows}
    for c in sorted(cases & ref_cases):
        a = by_case[(c, rep)]
        b = by_case[(c, REFERENCE)]
        out[c] = int(e2e(a)) - int(e2e(b))
    return out


def verdict(point: float, lo: float, n_pairs: int, rep: str) -> str:
    """Pre-registered non-inferiority / superiority conclusion against typed CSV."""
    if n_pairs < 2:
        return "insufficient data"
    if n_pairs < POWER_THRESHOLD:
        # The sample is below the pre-registered requirement; the CI cannot certify the margin.
        if lo > 0:
            return "superior (but sample under-powered for the margin)"
        return f"under-powered (n={n_pairs} < {POWER_THRESHOLD}; cannot certify {MARGIN:.0%} margin)"
    # adequately powered: use the lower confidence bound against the margin
    if lo >= -MARGIN and lo > 0:
        return "superior"
    if lo >= -MARGIN:
        return "non-inferior"
    if lo < -MARGIN and point < 0:
        return "inferior"
    return "non-inferior"


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/ood-v1.trials.jsonl")
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    if not recs:
        raise SystemExit("no trials in store")
    models = sorted({r["model"] for r in recs})
    reps = sorted({r["representation"] for r in recs})
    print(f"trials: {len(recs)} from {path}")
    print(f"models: {models}  representations: {reps}")
    print(f"reference (non-inferiority target): {REFERENCE}; margin {MARGIN:.0%}; "
          f"power threshold n={POWER_THRESHOLD}")

    for m in models:
        rows = [r for r in recs if r["model"] == m]
        print(f"\n===== {m}  ({len(rows)} trials) =====")
        print(f"{'repr':<16}{'dev?':<5}{'n':>4}{'e2e':>7}{'Δe2e':>8}{'CI95':>18}"
              f"{'in':>7}{'out':>7}{'lat':>8}  verdict")
        for rep in reps:
            sub = [r for r in rows if r["representation"] == rep]
            if not sub:
                continue
            succ = sum(1 for r in sub if e2e(r))
            tin = mean([r.get("input_tokens") or 0 for r in sub])
            tout = mean([r.get("output_tokens") or 0 for r in sub])
            lat = mean([r.get("latency_ms") or 0 for r in sub])
            dev = "yes" if rep in DEV_ARMS else ""
            if rep == REFERENCE:
                print(f"{rep:<16}{dev:<5}{len(sub):>4}{succ / len(sub):>7.3f}"
                      f"{'--':>8}{'(reference)':>18}{tin:>7.0f}{tout:>7.0f}{lat:>8.0f}  --")
                continue
            d = paired_diff(None, rep, rows)
            if not d:
                continue
            point, lo, hi = boot_case_clustered(d)
            v = verdict(point, lo, len(d), rep)
            print(f"{rep:<16}{dev:<5}{len(sub):>4}{succ / len(sub):>7.3f}"
                  f"{point:>+8.3f}   [{lo:+.3f},{hi:+.3f}]{tin:>7.0f}{tout:>7.0f}{lat:>8.0f}"
                  f"  {v}")

        # -------------------------------------------------------------- cost per correct
        print("\n  cost per correct at output/input price ratio r (input = 1, cached = 0.1)")
        print(f"    {'repr':<16}{'dev?':<5}" + "".join(f"{'r=' + str(x):>10}" for x in RATIOS))
        for rep in reps:
            sub = [r for r in rows if r["representation"] == rep]
            succ = sum(1 for r in sub if e2e(r))
            if not sub or not succ:
                continue
            dev = "yes" if rep in DEV_ARMS else ""
            print(f"    {rep:<16}{dev:<5}" + "".join(
                f"{(sum(cost(r, x) for r in sub) / succ):>10.4f}" for x in RATIOS))

        # -------------------------------------------------------------- cost vs TOON
        toon = [r for r in rows if r["representation"] == "toon"]
        if toon:
            toon_correct = sum(1 for r in toon if e2e(r))
            print("\n  cost vs TOON (reference cost denominator):")
            for rep in reps:
                if rep == "toon":
                    continue
                sub = [r for r in rows if r["representation"] == rep]
                succ = sum(1 for r in sub if e2e(r))
                if not succ:
                    continue
                cp = sum(cost(r, 5) for r in sub) / succ
                tp = (sum(cost(r, 5) for r in toon) / toon_correct) if toon_correct else float("nan")
                ratio = cp / tp if tp == tp and tp else float("nan")
                print(f"    {rep:<16} $/corr(r=5)={cp:.4f}  vs TOON {tp:.4f}  "
                      f"ratio {ratio:.2f}x")

    print("\n== notes ==")
    print("  row_template and group_defaults are DEVELOPMENT arms (candidates, not in the "
          "registry).")
    print("  A representation absent from a model's rows (e.g. toon on mixed-type cases) is "
          "simply not reported for that model.")
    print("  Non-inferiority is certified only when the case count meets the pre-registered "
          f"threshold (n >= {POWER_THRESHOLD}); smaller samples are labelled under-powered.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
