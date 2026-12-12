"""Analyse an E24-A trial store (row-alignment layout arms).

Per model: end-to-end success, conditional accuracy, tokens/success and every resource the
brief asks for — input tokens, output tokens, truncation, latency, and monetary cost per
correct answer — per alignment arm. Arms convey identical values, so differences are
attributable to layout. Models are never pooled.

Cost model (Phase IX brief, three terms, no double counting of cached input)::

    cost_per_correct = ((input - cached) * p_in + cached * p_cached + output * p_out) / correct

Usage:
  .venv/bin/python scripts/analyse_e24a.py [results/live/e24a-v1.trials.jsonl]
"""
from __future__ import annotations

import collections
import json
import random
import statistics
import sys
from pathlib import Path

ARMS = ["row_explicit", "col_lists", "col_anchor8", "row_blocks4", "defaults_rows",
        "structural"]
LABEL = dict(zip(ARMS, "ABCDEF"))
SEED = 2028

# Relative prices for the headline table: input = 1 unit / Mtok, output = 5 units / Mtok,
# cached input = 0.1x input. These are the sensitivity points Phase IX already reports.
PRICE_IN, PRICE_OUT, PRICE_CACHED = 1.0, 5.0, 0.1


def e2e(r: dict) -> bool:
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def boot_ci(vals_by_case: dict, n_boot: int = 2000) -> tuple[float, float, float]:
    cases = list(vals_by_case)
    if not cases:
        return float("nan"), float("nan"), float("nan")
    point = statistics.mean(statistics.mean(vals_by_case[c]) for c in cases)
    rng = random.Random(SEED)
    boot = []
    for _ in range(n_boot):
        s = [cases[rng.randrange(len(cases))] for _ in cases]
        boot.append(statistics.mean(statistics.mean(vals_by_case[c]) for c in s))
    boot.sort()
    return point, boot[int(0.025 * n_boot)], boot[int(0.975 * n_boot) - 1]


def cost(r: dict) -> float:
    inp = r.get("input_tokens") or 0
    out = r.get("output_tokens") or 0
    cached = r.get("cached_input_tokens") or 0
    cached = min(cached, inp)
    return ((inp - cached) * PRICE_IN + cached * PRICE_CACHED + out * PRICE_OUT) / 1e6


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e24a-v1.trials.jsonl")
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    models = sorted({r["model"] for r in recs})
    print(f"trials: {len(recs)} from {path}")
    print(f"prices: input={PRICE_IN} output={PRICE_OUT} cached={PRICE_CACHED} "
          f"(units per Mtok, relative)")

    for m in models:
        rows = [r for r in recs if r["model"] == m]
        print(f"\n== model {m}  ({len(rows)} trials, "
              f"{len({r['case'] for r in rows})} cases) ==")
        print(f"{'arm':<14}{'n':>4}{'e2e':>7}{'95% CI':>17}{'cond':>7}{'trunc':>7}"
              f"{'err':>4}{'in_tok':>9}{'out_tok':>8}{'lat_ms':>8}{'$/correct':>12}")
        for c in ARMS:
            sub = [r for r in rows if r["condition"] == c]
            if not sub:
                continue
            scored = [r for r in sub if not r.get("error") and not r.get("truncated")]
            corr = sum(1 for r in scored if r.get("correct"))
            by_case = collections.defaultdict(list)
            for r in sub:
                by_case[r["case"]].append(e2e(r))
            p, lo, hi = boot_ci(by_case)
            succ = sum(1 for r in sub if e2e(r))
            cpc = sum(cost(r) for r in sub) / succ if succ else float("nan")
            print(f"{LABEL[c] + ':' + c:<14}{len(sub):>4}{p:>7.3f}{f'[{lo:.3f},{hi:.3f}]':>17}"
                  f"{(corr / len(scored) if scored else float('nan')):>7.3f}"
                  f"{sum(1 for r in sub if r.get('truncated')):>7}"
                  f"{sum(1 for r in sub if r.get('error')):>4}"
                  f"{statistics.mean([r.get('input_tokens') or 0 for r in sub]):>9.0f}"
                  f"{statistics.mean([r.get('output_tokens') or 0 for r in sub]):>8.0f}"
                  f"{statistics.mean([r.get('latency_ms') or 0 for r in sub]):>8.0f}"
                  f"{cpc:>12.3f}")

        print("  paired e2e vs row_explicit (case-clustered bootstrap):")
        by = collections.defaultdict(dict)
        for r in rows:
            by[r["case"]].setdefault(r["condition"], []).append(e2e(r))
        for c in ARMS[1:]:
            keys = [k for k, v in by.items() if c in v and "row_explicit" in v]
            diffs = {k: [statistics.mean(by[k][c]) - statistics.mean(by[k]["row_explicit"])]
                     for k in keys}
            p, lo, hi = boot_ci(diffs)
            print(f"    {LABEL[c]}−A          {p:+.3f}  [{lo:+.3f}, {hi:+.3f}]  cases={len(keys)}")

        print("  tokens per success (matched joint success vs row_explicit):")
        rec_by = collections.defaultdict(dict)
        for r in rows:
            rec_by[(r["case"], r["condition"])] = r
        for c in ARMS[1:]:
            joint = [k for k in by
                     if e2e(rec_by.get((k, "row_explicit"), {}))
                     and e2e(rec_by.get((k, c), {}))]
            if len(joint) < 2:
                print(f"    {LABEL[c]}−A           n<2 joint successes")
                continue

            def toks(cond, f):
                return statistics.mean(f(rec_by[(k, cond)]) for k in joint)
            di = toks(c, lambda r: r["input_tokens"]) - toks("row_explicit", lambda r: r["input_tokens"])
            do = toks(c, lambda r: r["output_tokens"]) - toks("row_explicit", lambda r: r["output_tokens"])
            dc = toks(c, cost) - toks("row_explicit", cost)
            print(f"    {LABEL[c]}−A           n={len(joint):2d}  in {di:+8.0f}  "
                  f"out {do:+7.0f}  $/correct {dc:+.4f}")

    print("\n== per family, e2e successes / cases (per model) ==")
    fams = sorted({r["family"] for r in recs})
    for m in models:
        print(f"-- {m}")
        print(f"{'family':<16}" + "".join(f"{LABEL[c]:>8}" for c in ARMS))
        for fam in fams:
            cells = []
            for c in ARMS:
                sub = [r for r in recs if r["model"] == m and r["family"] == fam
                       and r["condition"] == c]
                cells.append(f"{sum(e2e(r) for r in sub)}/{len(sub)}" if sub else "-")
            print(f"{fam:<16}" + "".join(f"{x:>8}" for x in cells))

    print("\n== accounting ==")
    miss_in = sum(1 for r in recs if not r.get("input_tokens"))
    miss_out = sum(1 for r in recs if not r.get("output_tokens"))
    print(f"  trials={len(recs)} missing_input_usage={miss_in} missing_output_usage={miss_out}")
    cached = sum(r.get("cached_input_tokens") or 0 for r in recs)
    print(f"  provider-reported cached prompt tokens={cached} "
          f"({cached / max(1, sum(r.get('input_tokens') or 0 for r in recs)):.1%} of input)")
    print(f"  total input={sum(r.get('input_tokens') or 0 for r in recs)} "
          f"output={sum(r.get('output_tokens') or 0 for r in recs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
