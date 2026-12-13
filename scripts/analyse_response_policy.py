#!/usr/bin/env python
"""Analyse the response-policy evaluation. Offline; reads a trial store path.

    .venv/bin/python scripts/analyse_response_policy.py results/live/rp-v1.trials.jsonl

What it reports, per model, at equal representation:

  * end-to-end success and conditional accuracy for every response policy
  * input tokens, output tokens (billed), visible answer tokens, and the reasoning residual
    (billed output minus visible answer), reported separately - the historical runs never
    separated them
  * truncation rate and parse-failure rate per policy
  * mean latency
  * cost per correct task at output/input price ratios 1, 2, 5, 10, 20, 50 (input = 1, cached
    input = 0.1, output = r; per-trial cached input deducted before cold input is priced)
  * paired contrasts of every policy against p1-answer-only, case-clustered bootstrap, at the
    same representation, so a policy contrast is never confounded with a representation choice
  * the visible-answer-length vs billed-token split, per policy, so "answer-only is cheaper"
    can be checked against "answer-only is just shorter to read"

It never claims accuracy equivalence from a ceiling: when a policy is perfect on every case the
report says so explicitly and refuses to call it non-inferior.

Cost model and bootstrap match scripts/analyse_e24_selector.py so numbers are comparable.
"""
from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path

PRICE_IN, PRICE_CACHED = 1.0, 0.1
RATIOS = (1, 2, 5, 10, 20, 50)
REFERENCE = "p1-answer-only"
SEED, BOOT = 3142, 2000
REPS = ("json", "csv", "offu_v2")
POLICIES = ("p0-historical", "p1-answer-only", "p2-structured")


def e2e(r: dict) -> bool:
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def visible_answer_tokens(r: dict) -> int:
    """Approximate the visible answer length in tokens.

    The store keeps ``answer_text`` (capped at 4000 chars) but not the provider's tokenizer. We
    count the characters after the last ``ANSWER:`` (or, for p2, inside the ``answer`` field)
    and divide by a 4-chars-per-token proxy, which is the same convention the project uses for
    quick estimates. This is a *visible* length, not a billed count: the reasoning residual is
    billed output minus this, and the report labels it as approximate.
    """
    text = r.get("answer_text") or ""
    vis = ""
    low = text.lower()
    idx = low.rfind("answer:")
    if idx >= 0:
        vis = text[idx + len("answer:") :].strip()
    elif '"answer"' in low:
        # p2 JSON: take the value of the "answer" key.
        seg = text.split('"answer"', 1)[1]
        if ":" in seg:
            vis = seg.split(":", 1)[1].split("}", 1)[0].strip().strip('"').strip()
    if not vis:
        return 0
    return max(1, round(len(vis) / 4))


def cost(r: dict, r_out: float) -> float:
    inp = r.get("input_tokens") or 0
    out = r.get("output_tokens") or 0
    cached = min(r.get("cached_input_tokens") or 0, inp)
    return ((inp - cached) * PRICE_IN + cached * PRICE_CACHED + out * r_out) / 1e6


def boot_ci(vals_by_key: dict) -> tuple[float, float, float]:
    keys = list(vals_by_key)
    if not keys:
        return (float("nan"),) * 3
    point = statistics.mean(statistics.mean(vals_by_key[k]) for k in keys)
    rng = random.Random(SEED)
    boot = sorted(
        statistics.mean(statistics.mean(vals_by_key[rng.choice(keys)]) for _ in keys)
        for _ in range(BOOT)
    )
    return point, boot[int(0.025 * BOOT)], boot[int(0.975 * BOOT) - 1]


def mean(xs):
    return statistics.mean(xs) if xs else float("nan")


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/rp-v1.trials.jsonl")
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    models = sorted({r["model"] for r in recs})
    reps = sorted({r["representation"] for r in recs})
    print(f"trials: {len(recs)} from {path}")
    print(f"models: {models}  representations: {reps}")

    for m in models:
        rows = [r for r in recs if r["model"] == m]
        # Index by (representation, case, policy) so contrasts are matched at equal representation.
        idx: dict[tuple[str, str, str], dict] = {}
        for r in rows:
            idx[(r["representation"], r["case"], r["policy"])] = r

        print(f"\n===== {m}  ({len(rows)} trials) =====")
        print(f"{'repr':<9}{'policy':<16}{'n':>4}{'e2e':>7}{'cond':>7}{'in':>8}{'out':>8}"
              f"{'vis':>7}{'resid':>8}{'trunc':>7}{'parse':>7}{'lat':>8}")
        for rep in reps:
            for pol in POLICIES:
                sub = [r for r in rows if r["representation"] == rep and r["policy"] == pol]
                if not sub:
                    continue
                scored = [r for r in sub if not r.get("error") and not r.get("truncated")]
                corr = sum(1 for r in scored if r.get("correct"))
                succ = sum(1 for r in sub if e2e(r))
                tin = mean([r.get("input_tokens") or 0 for r in sub])
                tout = mean([r.get("output_tokens") or 0 for r in sub])
                vis = mean([visible_answer_tokens(r) for r in sub])
                resid = tout - vis
                trunc = sum(1 for r in sub if r.get("truncated"))
                parse = sum(1 for r in scored if r.get("parse_failure"))
                lat = mean([r.get("latency_ms") or 0 for r in sub])
                print(f"{rep:<9}{pol:<16}{len(sub):>4}"
                      f"{(succ / len(sub)) if sub else float('nan'):>7.3f}"
                      f"{(corr / len(scored) if scored else float('nan')):>7.3f}"
                      f"{tin:>8.0f}{tout:>8.0f}{vis:>7.0f}{resid:>8.0f}"
                      f"{trunc:>7}{parse:>7}{lat:>8.0f}")

        # ------------------------------------------------------------------ paired contrasts
        print(f"\n  paired vs {REFERENCE} (case-clustered bootstrap, equal representation):")
        for rep in reps:
            for pol in POLICIES:
                if pol == REFERENCE:
                    continue
                keys = [
                    (r["case"],)
                    for r in rows
                    if r["representation"] == rep
                    and r["policy"] == pol
                    and (rep, r["case"], REFERENCE) in idx
                ]
                case_keys = sorted({k[0] for k in keys})
                if len(case_keys) < 2:
                    continue
                d_acc = {}
                d_cost = {}
                for ck in case_keys:
                    a = idx[(rep, ck, pol)]
                    b = idx[(rep, ck, REFERENCE)]
                    d_acc[ck] = [int(e2e(a)) - int(e2e(b))]
                    if e2e(a) and e2e(b):
                        d_cost[ck] = [cost(a, 5) - cost(b, 5)]
                pa, loa, hia = boot_ci(d_acc)
                line = (f"    {rep:<9}{pol:<16} n={len(case_keys):>2}  "
                        f"Δe2e {pa:+.3f} [{loa:+.3f},{hia:+.3f}]")
                if d_cost:
                    pc, loc, hic = boot_ci(d_cost)
                    wins = sum(1 for ck in d_cost if d_cost[ck][0] < 0)
                    line += (f"  Δ$/corr(r=5) {pc:+.5f} [{loc:+.5f},{hic:+.5f}] "
                             f"cheaper {wins}/{len(d_cost)}")
                print(line)

        # ------------------------------------------------------------------ cost per correct
        print("\n  cost per correct at output/input price ratio r (input = 1, cached = 0.1)")
        print(f"    {'repr':<9}{'policy':<16}" + "".join(f"{'r=' + str(x):>10}" for x in RATIOS))
        for rep in reps:
            for pol in POLICIES:
                sub = [r for r in rows if r["representation"] == rep and r["policy"] == pol]
                succ = sum(1 for r in sub if e2e(r))
                if not sub or not succ:
                    continue
                print(f"    {rep:<9}{pol:<16}" + "".join(
                    f"{(sum(cost(r, x) for r in sub) / succ):>10.4f}" for x in RATIOS))

        # ------------------------------------------------------------------ ceiling warning
        print("\n  ceiling check (no equivalence claimed from perfect scores):")
        for rep in reps:
            perfect = [
                pol
                for pol in POLICIES
                if all(
                    e2e(idx[(rep, r["case"], pol)])
                    for r in rows
                    if r["representation"] == rep and r["policy"] == pol
                )
            ]
            if perfect:
                print(f"    {rep}: {perfect} are perfect on every case -> a ceiling, "
                      f"NOT evidence of equal accuracy at larger tables")

    # ------------------------------------------------------------------ accounting
    print("\n== accounting ==")
    tin = sum(r.get("input_tokens") or 0 for r in recs)
    tout = sum(r.get("output_tokens") or 0 for r in recs)
    cached = sum(r.get("cached_input_tokens") or 0 for r in recs)
    miss = sum(1 for r in recs if not r.get("input_tokens"))
    trunc = sum(1 for r in recs if r.get("truncated"))
    err = sum(1 for r in recs if r.get("error"))
    print(f"  trials={len(recs)} missing_usage={miss} truncations={trunc} errors={err}")
    print(f"  billed input={tin:,} output={tout:,} cached={cached:,} "
          f"({cached / max(1, tin):.1%} of input; 0 per trial is an absent report)")
    vis_total = sum(visible_answer_tokens(r) for r in recs)
    print(f"  visible-answer tokens (approx)={vis_total:,}; reasoning residual (billed - visible)"
          f"={tout - vis_total:,} -- billed output minus an approximate visible length")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
