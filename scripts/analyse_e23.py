"""Analyse an E23 trial store: end-to-end success per representation, per category, and
tokens per success. Reports models separately; never pools them.

Comparisons are paired on (model, case), bootstrapped over cases (case-cluster CI), the same
method as E20. Truncations and errors are E2E failures and are never counted as wrong answers;
conditional accuracy is reported alongside and is computed only over scored trials.

Usage:
  .venv-bench/bin/python scripts/analyse_e23.py results/live/e23-v1.trials.jsonl
"""
import collections
import json
import random
import statistics
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e23-v1.trials.jsonl")
recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
REPS = ["json", "csv", "toon", "offu_v2", "cic", "cic_explicit", "semantic"]
CONTROLS = ("cic", "cic_explicit", "semantic")
BASELINES = ("json", "csv", "toon", "offu_v2")
SEED = 2028


def e2e(r):
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def boot_ci(vals_by_case, n_boot=2000):
    """Cluster bootstrap over cases for the mean of per-case values."""
    cases = list(vals_by_case)
    if not cases:
        return float("nan"), float("nan"), float("nan")
    point = statistics.mean([statistics.mean(vals_by_case[c]) for c in cases])
    rng = random.Random(SEED)
    boot = []
    for _ in range(n_boot):
        s = [cases[rng.randrange(len(cases))] for _ in cases]
        boot.append(statistics.mean([statistics.mean(vals_by_case[c]) for c in s]))
    boot.sort()
    return point, boot[int(0.025 * n_boot)], boot[int(0.975 * n_boot) - 1]


def paired(rows, a, b):
    by = collections.defaultdict(dict)
    for r in rows:
        if r["condition"] in (a, b):
            by[r["case"]].setdefault(r["condition"], []).append(e2e(r))
    keys = [k for k, v in by.items() if a in v and b in v]
    if len(keys) < 2:
        return float("nan"), float("nan"), float("nan"), len(keys)
    vals = {k: [statistics.mean(by[k][a]) - statistics.mean(by[k][b])] for k in keys}
    p, lo, hi = boot_ci(vals)
    return p, lo, hi, len(keys)


def main():
    print(f"trials: {len(recs)} from {path}")
    models = sorted({r["model"] for r in recs})
    for m in models:
        rows = [r for r in recs if r["model"] == m]
        print(f"\n== model {m}  ({len(rows)} trials, "
              f"{len({r['case'] for r in rows})} cases) ==")
        print(f"{'rep':<14}{'n':>5}{'e2e':>7}{'95% CI':>18}{'cond':>7}{'trunc':>7}{'err':>5}"
              f"{'tok/succ':>10}")
        for c in REPS:
            sub = [r for r in rows if r["condition"] == c]
            if not sub:
                continue
            scored = [r for r in sub if not r.get("error") and not r.get("truncated")]
            corr = sum(1 for r in scored if r.get("correct"))
            by_case = collections.defaultdict(list)
            for r in sub:
                by_case[r["case"]].append(e2e(r))
            p, lo, hi = boot_ci(by_case)
            succ = [r for r in sub if e2e(r)]
            tok = (sum(r["input_tokens"] + r["output_tokens"] for r in sub) / len(succ)
                   if succ else float("nan"))
            print(f"{c:<14}{len(sub):>5}{p:>7.3f}{f'[{lo:.3f},{hi:.3f}]':>18}"
                  f"{(corr / len(scored) if scored else float('nan')):>7.3f}"
                  f"{sum(1 for r in sub if r.get('truncated')):>7}"
                  f"{sum(1 for r in sub if r.get('error')):>5}{tok:>10.0f}")
        print("  paired vs json (case-clustered bootstrap):")
        for c in CONTROLS:
            p, lo, hi, n = paired(rows, c, "json")
            print(f"    {c:<13} {p:+.3f}  [{lo:+.3f}, {hi:+.3f}]  cases={n}")
        print("  paired semantic vs offu_v2 / cic / json:")
        for b in ("offu_v2", "cic", "json"):
            p, lo, hi, n = paired(rows, "semantic", b)
            print(f"    semantic−{b:<10} {p:+.3f}  [{lo:+.3f}, {hi:+.3f}]  cases={n}")

    print("\n== per category, end-to-end (per model) ==")
    cats = sorted({r["category"] for r in recs})
    for m in models:
        print(f"-- {m}")
        print(f"{'category':<18}" + "".join(f"{c[:9]:>10}" for c in REPS))
        for cat in cats:
            cells = []
            for c in REPS:
                sub = [r for r in recs if r["model"] == m and r["category"] == cat
                       and r["condition"] == c]
                cells.append(f"{sum(e2e(r) for r in sub)}/{len(sub)}" if sub else "-")
            print(f"{cat:<18}" + "".join(f"{x:>10}" for x in cells))


if __name__ == "__main__":
    main()
