"""Analyse a live E20 trial store (jsonl), including partial batches.

Reports, with cluster-aware (case-level) bootstrap CIs:
  * per-condition conditional accuracy and end-to-end success (truncation/errors = failure)
  * per-model and per-category breakdowns
  * tokens per end-to-end success, latency, provider input/output usage
  * provider-reported overhead vs local prompt tokens
No aggregation across models unless stated; models are reported separately.
"""
import collections
import json
import random
import statistics
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e20-main-v1.trials.jsonl")
recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
CONDS = ["json", "csv", "toon", "jton", "onto", "offu_v2", "cic"]


def e2e(r):
    return bool(r["correct"]) and not r.get("error") and not r.get("truncated")


def cluster_ci(rows, cond, n_boot=2000, seed=2028):
    by_case = collections.defaultdict(list)
    for r in rows:
        by_case[r["case"]].append(e2e(r) if r["condition"] == cond else None)
    cases = [c for c in by_case if any(v is not None for v in by_case[c])]
    vals = {c: [v for v in by_case[c] if v is not None] for c in cases}
    point = sum(sum(v) for v in vals.values()) / max(1, sum(len(v) for v in vals.values()))
    rng = random.Random(seed)
    boot = []
    for _ in range(n_boot):
        s = [cases[rng.randrange(len(cases))] for _ in cases]
        num = den = 0
        for c in s:
            num += sum(vals[c]); den += len(vals[c])
        if den:
            boot.append(num / den)
    boot.sort()
    return point, boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot)) - 1]


def paired(rows, a, b):
    by = collections.defaultdict(dict)
    for r in rows:
        if r["condition"] in (a, b):
            by[(r["model"], r["case"])].setdefault(r["condition"], []).append(e2e(r))
    keys = [k for k, v in by.items() if a in v and b in v]
    if len(keys) < 2:
        return float("nan"), float("nan"), float("nan"), len(keys)
    point = statistics.mean([statistics.mean(by[k][a]) - statistics.mean(by[k][b]) for k in keys])
    rng = random.Random(2028)
    boot = []
    for _ in range(2000):
        s = [keys[rng.randrange(len(keys))] for _ in keys]
        boot.append(statistics.mean([statistics.mean(by[k][a]) - statistics.mean(by[k][b])
                                     for k in s]))
    boot.sort()
    return point, boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot)) - 1], len(keys)


def main():
    print(f"trials: {len(recs)} from {path}")
    models = sorted({r["model"] for r in recs})
    for m in models:
        rows = [r for r in recs if r["model"] == m]
        print(f"\n== model {m} ({len(rows)} trials) ==")
        print(f"{'cond':<8}{'n':>5}{'e2e':>7}{'cond_acc':>9}{'err':>5}{'trunc':>6}"
              f"{'tok/e2e':>9}{'lat/e2e':>9}")
        for c in CONDS:
            sub = [r for r in rows if r["condition"] == c]
            if not sub:
                continue
            scored = [r for r in sub if not r.get("error") and not r.get("truncated")]
            corr = sum(1 for r in scored if r["correct"])
            succ = [r for r in sub if e2e(r)]
            point, lo, hi = cluster_ci(rows, c)
            tok = (statistics.mean([r["input_tokens"] + r["output_tokens"] for r in succ])
                   if succ else float("nan"))
            lat = statistics.mean([r["latency_ms"] for r in succ]) if succ else float("nan")
            print(f"{c:<8}{len(sub):>5}{point:>7.3f}"
                  f"{(corr / len(scored) if scored else float('nan')):>9.3f}"
                  f"{sum(1 for r in sub if r.get('error')):>5}"
                  f"{sum(1 for r in sub if r.get('truncated')):>6}"
                  f"{tok:>9.0f}{lat:>9.0f}")
            print(f"     95% CI on e2e: [{lo:.3f}, {hi:.3f}]")
        for a, b in (("cic", "csv"), ("cic", "onto"), ("cic", "json"), ("cic", "offu_v2")):
            p, lo, hi, n = paired(rows, a, b)
            print(f"  paired {a}-{b}: {p:+.3f}  CI [{lo:+.3f}, {hi:+.3f}]  cases={n}")

    # category table (all models)
    print("\n== per category, end-to-end (all models) ==")
    cats = sorted({r["category"] for r in recs})
    print(f"{'category':<22}" + "".join(f"{c:>8}" for c in CONDS))
    for cat in cats:
        cells = []
        for c in CONDS:
            sub = [r for r in recs if r["category"] == cat and r["condition"] == c]
            cells.append(f"{sum(e2e(r) for r in sub)}/{len(sub)}" if sub else "-")
        print(f"{cat:<22}" + "".join(f"{x:>8}" for x in cells))

    # efficiency summary
    print("\n== cost of one end-to-end success (all models) ==")
    for c in CONDS:
        sub = [r for r in recs if r["condition"] == c]
        succ = [r for r in sub if e2e(r)]
        if not sub:
            continue
        print(f"  {c:<8} attempts={len(sub):4d} successes={len(succ):3d} "
              f"prompt_tok_total={sum(r['input_tokens'] for r in sub):9d} "
              f"out_tok_total={sum(r['output_tokens'] for r in sub):8d} "
              f"tok/success={(sum(r['input_tokens'] + r['output_tokens'] for r in sub) / len(succ)) if succ else float('nan'):9.0f}")


if __name__ == "__main__":
    main()
