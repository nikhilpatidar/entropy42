"""Analyse the E24 selector evaluation.

Answers: does `selector` (frozen in scripts/select_rep.py from E24-A/E24-B) match always-CSV
on accuracy while beating it on monetary cost per correct answer at output/input price
ratios 1, 2, 5, 10, 20, 50? It reports, per model:

  * e2e / conditional accuracy for selector, csv, offu_v2, json
  * input and output tokens separately, and per correct answer
  * cost per correct at every ratio
  * paired contrasts (accuracy and per-case cost) vs csv
  * the per-case choice the frozen rule made, and the post-hoc per-case cheapest
    successful arm (an oracle upper bound, NOT deployable, since it uses this run's
    outcomes)

Cost model as in E24-B; per-trial cached input is deducted before pricing cold input.

Usage:
  .venv/bin/python scripts/analyse_e24_selector.py [results/live/e24sel-v1.trials.jsonl]
"""
from __future__ import annotations

import collections
import json
import random
import statistics
import sys
from pathlib import Path

PRICE_IN, PRICE_CACHED = 1.0, 0.1
RATIOS = (1, 2, 5, 10, 20, 50)
ARMS = ("selector", "csv", "offu_v2", "json")
SEED, BOOT = 2415, 2000


def e2e(r: dict) -> bool:
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def cost(r: dict, r_out: float) -> float:
    inp = r.get("input_tokens") or 0
    out = r.get("output_tokens") or 0
    cached = min(r.get("cached_input_tokens") or 0, inp)
    return ((inp - cached) * PRICE_IN + cached * PRICE_CACHED + out * r_out) / 1e6


def boot_ci(vals_by_case: dict) -> tuple[float, float, float]:
    cases = list(vals_by_case)
    if not cases:
        return (float("nan"),) * 3
    point = statistics.mean(statistics.mean(vals_by_case[c]) for c in cases)
    rng = random.Random(SEED)
    boot = sorted(statistics.mean(statistics.mean(vals_by_case[rng.choice(cases)])
                                  for _ in cases) for _ in range(BOOT))
    return point, boot[int(0.025 * BOOT)], boot[int(0.975 * BOOT) - 1]


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e24sel-v1.trials.jsonl")
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    cases = {c["id"]: c for c in json.loads(
        (Path(__file__).resolve().parents[1] / "datasets/e24_selector_cases.json").read_text())}
    models = sorted({r["model"] for r in recs})
    print(f"trials: {len(recs)} from {path}")

    for m in models:
        rows = [r for r in recs if r["model"] == m]
        by_case: dict[str, dict[str, dict]] = collections.defaultdict(dict)
        for r in rows:
            by_case[r["case"]][r["condition"]] = r
        print(f"\n===== {m}  ({len(rows)} trials, {len(by_case)} cases) =====")
        print(f"{'repr':<10}{'n':>4}{'e2e':>7}{'cond':>7}{'in_tok':>9}{'out_tok':>9}"
              f"{'in/corr':>9}{'out/corr':>9}{'$/corr r=5':>12}{'lat_ms':>9}")
        for a in ARMS:
            sub = [r for r in rows if r["condition"] == a]
            if not sub:
                continue
            scored = [r for r in sub if not r.get("error") and not r.get("truncated")]
            corr = sum(1 for r in scored if r.get("correct"))
            succ = sum(1 for r in sub if e2e(r))
            tin = sum(r.get("input_tokens") or 0 for r in sub)
            tout = sum(r.get("output_tokens") or 0 for r in sub)
            print(f"{a:<10}{len(sub):>4}{succ / len(sub):>7.3f}"
                  f"{(corr / len(scored) if scored else float('nan')):>7.3f}"
                  f"{statistics.mean([r.get('input_tokens') or 0 for r in sub]):>9.0f}"
                  f"{statistics.mean([r.get('output_tokens') or 0 for r in sub]):>9.0f}"
                  f"{(tin / succ if succ else float('nan')):>9.0f}"
                  f"{(tout / succ if succ else float('nan')):>9.0f}"
                  f"{(sum(cost(r, 5) for r in sub) / succ if succ else float('nan')):>12.4f}"
                  f"{statistics.mean([r.get('latency_ms') or 0 for r in sub]):>9.0f}")

        print("\n  paired vs csv (case-clustered bootstrap):")
        for a in ("selector", "offu_v2", "json"):
            keys = [k for k in by_case if a in by_case[k] and "csv" in by_case[k]]
            if len(keys) < 2:
                continue
            d_acc = {k: [statistics.mean([e2e(x) for x in (by_case[k][a],)])
                         - statistics.mean([e2e(x) for x in (by_case[k]["csv"],)])]
                     for k in keys}
            pa, loa, hia = boot_ci(d_acc)
            joint = [k for k in keys if e2e(by_case[k][a]) and e2e(by_case[k]["csv"])]
            if len(joint) >= 2:
                d_cost = {k: [cost(by_case[k][a], 5) - cost(by_case[k]["csv"], 5)] for k in joint}
                pc, loc, hic = boot_ci(d_cost)
                wins = sum(1 for k in joint if cost(by_case[k][a], 5) < cost(by_case[k]["csv"], 5))
                print(f"    {a:<9} Δe2e {pa:+.3f} [{loa:+.3f},{hia:+.3f}]  "
                      f"Δ$/correct {pc:+.4f} [{loc:+.4f},{hic:+.4f}]  "
                      f"cheaper {wins}/{len(joint)}")
            else:
                print(f"    {a:<9} Δe2e {pa:+.3f} [{loa:+.3f},{hia:+.3f}]  (no joint successes)")

        print("\n  per case: choice, e2e per arm, cost per case at r=5")
        print(f"    {'case':<8}{'chose':<9}{'sel':>5}{'csv':>5}{'offu':>5}{'json':>5}"
              f"{'sel$':>9}{'csv$':>9}{'offu$':>9}{'json$':>9}")
        sel_wins = oracle = 0
        for k in sorted(by_case):
            v = by_case[k]
            chosen = cases[k]["payloads"]["selector"]["chosen"]
            cells = [e2e(v[a]) if a in v else None for a in ARMS]
            costs = [cost(v[a], 5) if a in v else float("nan") for a in ARMS]
            ok = [(a, c) for a, c, s in zip(ARMS, costs, cells) if s]
            if ok:
                oracle += min(c for _, c in ok)
            if "selector" in v and "csv" in v and e2e(v["selector"]) and e2e(v["csv"]):
                sel_wins += cost(v["selector"], 5) < cost(v["csv"], 5)
            print(f"    {k:<8}{chosen:<9}"
                  + "".join(f"{('1' if s else '0') if s is not None else '-':>5}" for s in cells)
                  + "".join(f"{c:>9.4f}" for c in costs))

        print("\n  cost per correct at output/input price ratio r")
        print(f"    {'repr':<10}" + "".join(f"{'r=' + str(x):>10}" for x in RATIOS))
        for a in ARMS:
            sub = [r for r in rows if r["condition"] == a]
            succ = sum(1 for r in sub if e2e(r))
            if not sub or not succ:
                continue
            print(f"    {a:<10}" + "".join(f"{sum(cost(r, x) for r in sub) / succ:>10.4f}"
                                           for x in RATIOS))
        print(f"  selector cheaper-or-equal than csv on {sel_wins}/{len(by_case)} cases (r=5)")
        n_ok = sum(1 for k in by_case if any(e2e(v) for v in by_case[k].values()))
        print(f"  post-hoc oracle (cheapest successful arm per case, NOT deployable): "
              f"total r=5 cost {oracle:.4f} over {n_ok} cases; "
              f"selector total {sum(cost(by_case[k]['selector'], 5) for k in by_case if 'selector' in by_case[k] and e2e(by_case[k]['selector'])):.4f}")

    # ------------------------------------------------------------------ expenditure
    # Two different quantities, reported separately (per the brief):
    #   * experimental expenditure: what the provider actually billed this run, summed over
    #     every HTTP attempt in the attempt log (including retries and failures);
    #   * nominal deployment cost: the per-table cost a production caller would pay if it
    #     issued exactly one request per table with the chosen representation. Byte-identical
    #     cached responses stay at their nominal inference cost in this comparison, because
    #     the algorithm would have paid for them.
    # Attempt log lives under results/live/attempts/<exp>.attempts.jsonl (not beside the
    # trials file), so resolve it from the experiment id in the filename.
    att_path = path.parent / "attempts" / path.name.replace(".trials.jsonl", ".attempts.jsonl")
    attempts = []
    if att_path.exists():
        att = [json.loads(x) for x in att_path.read_text().splitlines() if x.strip()]
        attempts = [r for r in att if r.get("kind") == "outcome"]
    print("\n== expenditure: billed attempts vs nominal deployment ==")
    if attempts:
        def att_cost(r, r_out):
            inp = r.get("input_tokens") or 0
            out = r.get("output_tokens") or 0
            cached = min(r.get("cached_input_tokens") or 0, inp)
            return ((inp - cached) * PRICE_IN + cached * PRICE_CACHED + out * r_out) / 1e6
        print(f"  HTTP attempts billed this run: {len(attempts)}; "
              + " ".join(f"r={x}:{sum(att_cost(r, x) for r in attempts):.4f}"
                         for x in (1, 5, 50)))
        # per model via attempt_id join (outcomes carry no model field)
        att_all = [json.loads(x) for x in att_path.read_text().splitlines() if x.strip()]
        model_of = {r["attempt_id"]: r["model"] for r in att_all if r.get("kind") == "attempt"}
        per_model = collections.defaultdict(list)
        for r in attempts:
            per_model[model_of.get(r["attempt_id"], "unknown")].append(r)
        for m, sub in sorted(per_model.items()):
            print(f"  {m}: {len(sub)} billed attempts "
                  + " ".join(f"r={x}:{sum(att_cost(r, x) for r in sub):.4f}"
                             for x in (1, 5, 50)))
        print("  These are actual billed attempts only: trials served from a byte-identical "
              "cached response made no HTTP attempt and therefore contribute nothing here.")
    # Nominal deployment: one request per table at the chosen representation's cost.
    for m in models:
        rows = [r for r in recs if r["model"] == m]
        by = collections.defaultdict(dict)
        for r in rows:
            by[r["case"]][r["condition"]] = r
        for x in (1, 5, 50):
            nominal = 0.0
            csvin = 0.0
            n = 0
            for k, v in by.items():
                chosen = cases[k]["payloads"]["selector"]["chosen"]
                if chosen not in v or "csv" not in v:
                    continue
                nominal += cost(v[chosen], x)
                csvin += cost(v["csv"], x)
                n += 1
            billed = nominal  # a byte-identical cache hit is the same request
            print(f"  {m} r={x}: selector nominal {nominal * 1e6:,.0f} vs always-csv "
                  f"{csvin * 1e6:,.0f} token-units over {n} tables "
                  f"({nominal / csvin - 1:+.1%})")

    # ------------------------------------------------------------------ vs JSON and CSV
    # Every final representation's separate input and output consumption, relative to both
    # minified JSON and typed CSV, on the cases where both are e2e.
    print("\n== separate input/output consumption vs JSON and typed CSV ==")
    for m in models:
        rows = [r for r in recs if r["model"] == m]
        by = collections.defaultdict(dict)
        for r in rows:
            by[r["case"]][r["condition"]] = r
        print(f"  -- {m}")
        print(f"     {'repr':<10}{'n':>4}{'Δin vs json':>13}{'Δout vs json':>14}"
              f"{'Δin vs csv':>12}{'Δout vs csv':>13}")
        for a in ARMS:
            if a == "csv":
                continue  # CSV is the reference; its row is all zeros
            cells = [f"     {a:<10}"]
            ns = []
            for ref in ("json", "csv"):
                keys = [k for k in by if a in by[k] and ref in by[k]
                        and e2e(by[k][a]) and e2e(by[k][ref])]
                ns.append(len(keys))
                if len(keys) < 2:
                    cells.append(f"{'—':>13}{'—':>14}")
                    continue
                di = statistics.mean(by[k][a]["input_tokens"] or 0 for k in keys) - \
                    statistics.mean(by[k][ref]["input_tokens"] or 0 for k in keys)
                do = statistics.mean(by[k][a]["output_tokens"] or 0 for k in keys) - \
                    statistics.mean(by[k][ref]["output_tokens"] or 0 for k in keys)
                cells.append(f"{di:>+13.0f}{do:>+14.0f}")
            print(f"     {a:<10}{max(ns):>4}" + "".join(cells[1:]))

    print("\n== accounting ==")
    tin = sum(r.get("input_tokens") or 0 for r in recs)
    tout = sum(r.get("output_tokens") or 0 for r in recs)
    cached = sum(r.get("cached_input_tokens") or 0 for r in recs)
    miss = sum(1 for r in recs if not r.get("input_tokens"))
    print(f"  trials={len(recs)} missing_usage={miss} input={tin:,} output={tout:,}")
    print(f"  reported cached input={cached:,} ({cached / max(1, tin):.1%} of input); "
          f"0 per trial is an absent report, not evidence of no caching")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
