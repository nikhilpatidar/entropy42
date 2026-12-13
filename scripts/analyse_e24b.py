"""Analyse an E24-B trial store (primitive variants + hybrid OFFU, CSV primary competitor).

E24-B asks whether any compressed representation beats typed CSV on monetary cost per correct
answer *without* losing accuracy, and if so whether it also reduces input and output tokens
separately. Every case is one table under several representations of identical values:

  json, csv, offu_v2, explicit   common baselines, on every case
  baseline                       the primitive CIC chose for the target column, in the row-
                                 aligned hybrid carrier
  <variant>                      one alternative primitive for the same column (dict: inv,
                                 runs, refs; seq: formula, anchor; delta: offsets, for8,
                                 resid)
  hybrid                         the hybrid OFFU candidate (cheapest supported primitive per
                                 column, never delta/rle)

Cost model (Phase IX brief), no double counting of cached input::

    cost_per_correct = ((input - cached) * p_in + cached * p_cached + output * p_out) / correct

Input and output savings are reported *separately*, both by design (the prompt tokens
run_single actually built for the representation, payload plus legend) and by provider billing
(input_tokens / output_tokens), and the cost is tabulated at output/input price ratios r in
{1, 2, 5, 10, 20, 50}.

Cache caveat: the relay reports cache metadata for only some requests. A per-trial
`cached_input_tokens` of 0 is *not* evidence that no caching occurred — it is the absence of a
provider report. The economic table is labelled accordingly; the cold (r=5) column is an upper
bound on the true cost wherever caching happened unreported.

Usage:
  .venv/bin/python scripts/analyse_e24b.py [results/live/e24b-v1.trials.jsonl]
"""
from __future__ import annotations

import collections
import json
import random
import statistics
import sys
from pathlib import Path

PRICE_IN = 1.0
PRICE_CACHED = 0.1  # fraction of input price
RATIOS = (1, 2, 5, 10, 20, 50)
BASELINES = ("json", "csv", "offu_v2", "explicit")
SEED = 2413
BOOT = 2000


def e2e(r: dict) -> bool:
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def boot_ci(vals_by_case: dict, n_boot: int = BOOT) -> tuple[float, float, float]:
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


def cost(r: dict, r_out: float) -> float:
    inp = r.get("input_tokens") or 0
    out = r.get("output_tokens") or 0
    cached = min(r.get("cached_input_tokens") or 0, inp)
    return ((inp - cached) * PRICE_IN + cached * PRICE_CACHED + out * r_out) / 1e6


def arm_label(cond: str, all_conds: list[str]) -> str:
    """Short labels independent of arm order (conditions differ per family)."""
    return {"json": "json", "csv": "csv", "offu_v2": "offu_v2", "explicit": "explicit",
            "baseline": "baseline", "hybrid": "hybrid"}.get(cond, cond)


def table(rows: list[dict], conds: list[str], r_out: float) -> None:
    print(f"{'repr':<10}{'n':>4}{'e2e':>7}{'95% CI':>17}{'cond':>7}{'trunc':>7}"
          f"{'err':>4}{'in_tok':>9}{'out_tok':>9}{'in/corr':>9}{'out/corr':>9}"
          f"{'$/corr':>10}{'lat_ms':>9}")
    for c in conds:
        sub = [r for r in rows if r["condition"] == c]
        if not sub:
            continue
        scored = [r for r in sub if not r.get("error") and not r.get("truncated")]
        corr = sum(1 for r in scored if r.get("correct"))
        succ = sum(1 for r in sub if e2e(r))
        by_case = collections.defaultdict(list)
        for r in sub:
            by_case[r["case"]].append(e2e(r))
        p, lo, hi = boot_ci(by_case)
        tin = sum(r.get("input_tokens") or 0 for r in sub)
        tout = sum(r.get("output_tokens") or 0 for r in sub)
        cpc = sum(cost(r, r_out) for r in sub) / succ if succ else float("nan")
        print(f"{arm_label(c, conds):<10}{len(sub):>4}{p:>7.3f}{f'[{lo:.3f},{hi:.3f}]':>17}"
              f"{(corr / len(scored) if scored else float('nan')):>7.3f}"
              f"{sum(1 for r in sub if r.get('truncated')):>7}"
              f"{sum(1 for r in sub if r.get('error')):>4}"
              f"{statistics.mean([r.get('input_tokens') or 0 for r in sub]):>9.0f}"
              f"{statistics.mean([r.get('output_tokens') or 0 for r in sub]):>9.0f}"
              f"{(tin / succ if succ else float('nan')):>9.0f}"
              f"{(tout / succ if succ else float('nan')):>9.0f}"
              f"{cpc:>10.3f}"
              f"{statistics.mean([r.get('latency_ms') or 0 for r in sub]):>9.0f}")


def paired(rows: list[dict], conds: list[str], ref: str) -> None:
    """Paired e2e contrast and matched token deltas of every condition vs `ref`."""
    by: dict[str, dict[str, list]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        by[r["case"]][r["condition"]].append(r)
    ref_case = {k: v[ref][0] for k, v in by.items() if ref in v}
    print(f"  paired vs {ref} (case-clustered bootstrap; tokens on joint-e2e cases):")
    for c in conds:
        if c == ref:
            continue
        keys = [k for k in by if c in by[k] and ref in by[k]]
        if len(keys) < 2:
            continue
        diffs = {k: [statistics.mean([e2e(x) for x in by[k][c]])
                     - statistics.mean([e2e(x) for x in by[k][ref]])] for k in keys}
        p, lo, hi = boot_ci(diffs)
        joint = [k for k in keys if e2e(by[k][c][0]) and e2e(ref_case[k])]
        if len(joint) >= 2:
            def mean_of(cond, field):
                return statistics.mean(by[k][cond][0].get(field) or 0 for k in joint)
            di = mean_of(c, "input_tokens") - mean_of(ref, "input_tokens")
            do = mean_of(c, "output_tokens") - mean_of(ref, "output_tokens")
            dp = mean_of(c, "payload_tokens") - mean_of(ref, "payload_tokens")
            tok = (f"n={len(joint):2d}  in {di:+7.0f}  out {do:+7.0f}  "
                   f"payload {dp:+7.0f}")
        else:
            tok = f"n={len(joint):2d} joint successes (tokens not interpretable)"
        print(f"    {arm_label(c, conds):<9}{p:+.3f}  [{lo:+.3f}, {hi:+.3f}]  cases={len(keys):2d}"
              f"  {tok}")


def savings(rows: list[dict], conds: list[str]) -> None:
    """Design (prompt) and billed savings vs csv, matched on cases where both succeed."""
    by: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    for r in rows:
        by[r["case"]][r["condition"]] = r
    print("  design/billed savings vs csv (matched cases where both are e2e):")
    print(f"    {'repr':<10}{'cases':>6}{'prompt':>10}{'input':>10}{'output':>10}"
          f"{'tot_tok':>10}{'cost r=5':>11}")
    for c in conds:
        if c == "csv":
            continue
        keys = [k for k in by if c in by[k] and "csv" in by[k]
                and e2e(by[k][c]) and e2e(by[k]["csv"])]
        if not keys:
            print(f"    {arm_label(c, conds):<10}{0:>6}  (no joint successes)")
            continue
        def mean_of(cond, field):
            return statistics.mean(by[k][cond].get(field) or 0 for k in keys)
        dp = mean_of(c, "payload_tokens") - mean_of("csv", "payload_tokens")
        di = mean_of(c, "input_tokens") - mean_of("csv", "input_tokens")
        do = mean_of(c, "output_tokens") - mean_of("csv", "output_tokens")
        dt = (mean_of(c, "input_tokens") + mean_of(c, "output_tokens")
              - mean_of("csv", "input_tokens") - mean_of("csv", "output_tokens"))
        dc = (statistics.mean(cost(by[k][c], 5) for k in keys)
              - statistics.mean(cost(by[k]["csv"], 5) for k in keys))
        print(f"    {arm_label(c, conds):<10}{len(keys):>6}{dp:>+10.0f}{di:>+10.0f}"
              f"{do:>+10.0f}{dt:>+10.0f}{dc:>+11.4f}")


def cost_ci(rows: list[dict], cond: str, ref: str, r_out: float) -> None:
    """Paired per-case cost difference vs ref, clustered bootstrap over cases."""
    by: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    for r in rows:
        by[r["case"]][r["condition"]] = r
    ks = [k for k in by if cond in by[k] and ref in by[k]
          and e2e(by[k][cond]) and e2e(by[k][ref])]
    if len(ks) < 2:
        print(f"    {arm_label(cond, [cond]):<9} n<2 joint successes")
        return
    d = [cost(by[k][cond], r_out) - cost(by[k][ref], r_out) for k in ks]
    rng = random.Random(SEED)
    boot = sorted(statistics.mean([d[rng.randrange(len(d))] for _ in d]) for _ in range(BOOT))
    wins = sum(1 for x in d if x < 0)
    print(f"    {arm_label(cond, [cond]):<9} n={len(ks):2d}  Δ$/correct "
          f"{statistics.mean(d):+.4f}  [{boot[int(0.025 * BOOT)]:+.4f},"
          f"{boot[int(0.975 * BOOT) - 1]:+.4f}]  cheaper on {wins}/{len(d)} cases")


def family_table(rows: list[dict], conds: list[str], r_out: float) -> None:
    fams = sorted({r["family"] for r in rows})
    print(f"{'family':<8}{'repr':<10}{'e2e':>7}{'mean_in':>9}{'mean_out':>9}"
          f"{'in/corr':>9}{'out/corr':>9}{'$/corr':>10}")
    for fam in fams:
        sub = [r for r in rows if r["family"] == fam]
        for c in conds:
            cells = [r for r in sub if r["condition"] == c]
            if not cells:
                continue
            succ = sum(1 for r in cells if e2e(r))
            tin = sum(r.get("input_tokens") or 0 for r in cells)
            tout = sum(r.get("output_tokens") or 0 for r in cells)
            print(f"{fam:<8}{arm_label(c, conds):<10}{succ:>3}/{len(cells):<3}"
                  f"{statistics.mean([r.get('input_tokens') or 0 for r in cells]):>9.0f}"
                  f"{statistics.mean([r.get('output_tokens') or 0 for r in cells]):>9.0f}"
                  f"{(tin / succ if succ else float('nan')):>9.0f}"
                  f"{(tout / succ if succ else float('nan')):>9.0f}"
                  f"{(sum(cost(r, r_out) for r in cells) / succ if succ else float('nan')):>10.4f}")
        print()


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e24b-v1.trials.jsonl")
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    # Reconcile the recorded prompt tokens against the reconstructed transmitted prompt
    # (scripts/reconcile_e24b.py). The store is never modified; the authoritative design
    # cost is prompt_tokens_recon. For the 106 pre-fix trials the recorded payload_tokens
    # omits the fixed instruction suffix (59-64 tokens), so we overlay the reconciled value.
    recon_path = Path(__file__).resolve().parents[1] / "results" / "e24b_reconciled.json"
    recon = {}
    if recon_path.exists():
        recon = {t["trial_id"]: t for t in json.loads(recon_path.read_text())["trials"]}
    for r in recs:
        t = recon.get(r["trial_id"])
        if t and t.get("prompt_tokens_recon") is not None:
            r["payload_tokens"] = t["prompt_tokens_recon"]
            r["reporting_regime"] = t.get("reporting_regime")
    models = sorted({r["model"] for r in recs})
    conds = [c for c in ("json", "csv", "offu_v2", "explicit", "baseline", "dict", "inv",
                         "runs", "refs", "seq", "formula", "anchor", "delta", "offsets",
                         "for8", "resid", "hybrid") if any(r["condition"] == c for r in recs)]
    print(f"trials: {len(recs)} from {path}")
    print(f"conditions: {conds}")
    print("prices: input=1, cached=%.1f*input, output=r*input (units per Mtok, relative)"
          % PRICE_CACHED)

    for m in models:
        rows = [r for r in recs if r["model"] == m]
        print(f"\n===== model {m}  ({len(rows)} trials, {len({r['case'] for r in rows})} cases)"
              f" — headline at r=5 ======")
        table(rows, conds, 5)
        print()
        paired(rows, conds, "csv")
        print()
        paired(rows, conds, "baseline")
        print()
        paired(rows, conds, "explicit")
        print()
        savings(rows, conds)

    for m in models:
        rows = [r for r in recs if r["model"] == m]
        print(f"\n== per family, {m} — cost per correct at r=5 (n=8 per cell) ==")
        family_table(rows, conds, 5)

    for m in models:
        rows = [r for r in recs if r["model"] == m]
        for r_out in (5, 50):
            print(f"\n== paired cost per correct vs csv, {m}, r={r_out} ==")
            for c in conds:
                if c != "csv":
                    cost_ci(rows, c, "csv", r_out)

    print("\n== cost per correct answer at output/input price ratio r ==")
    print("  (relay cache metadata: see caveat — 0 reported is not evidence of no caching)")
    print(f"  {'model':<26}{'repr':<10}" + "".join(f"{'r=' + str(r):>10}" for r in RATIOS))
    for m in models:
        rows = [r for r in recs if r["model"] == m]
        for c in conds:
            sub = [r for r in rows if r["condition"] == c]
            succ = sum(1 for r in sub if e2e(r))
            if not sub or not succ:
                continue
            cells = "".join(f"{sum(cost(r, x) for r in sub) / succ:>10.4f}" for x in RATIOS)
            print(f"  {m:<26}{arm_label(c, conds):<10}{cells}")

    print("\n== per family, e2e successes / cases (per model) ==")
    fams = sorted({r["family"] for r in recs})
    for m in models:
        print(f"-- {m}")
        print(f"{'family':<18}" + "".join(f"{arm_label(c, conds):>9}" for c in conds))
        for fam in fams:
            cells = []
            for c in conds:
                sub = [r for r in recs if r["model"] == m and r["family"] == fam
                       and r["condition"] == c]
                cells.append(f"{sum(e2e(r) for r in sub)}/{len(sub)}" if sub else "-")
            print(f"{fam:<18}" + "".join(f"{x:>9}" for x in cells))

    print("\n== accounting ==")
    tin = sum(r.get("input_tokens") or 0 for r in recs)
    tout = sum(r.get("output_tokens") or 0 for r in recs)
    cached = sum(r.get("cached_input_tokens") or 0 for r in recs)
    reported = sum(1 for r in recs if (r.get("cached_input_tokens") or 0) > 0)
    miss_in = sum(1 for r in recs if not r.get("input_tokens"))
    miss_out = sum(1 for r in recs if not r.get("output_tokens"))
    print(f"  trials={len(recs)} missing_input_usage={miss_in} missing_output_usage={miss_out}")
    print(f"  provider input tokens={tin:,} output tokens={tout:,}")
    print(f"  provider-reported cached input tokens={cached:,} "
          f"({cached / max(1, tin):.1%} of input) in {reported}/{len(recs)} trials")
    print("  CAVEAT: a per-trial cached count of 0 is the absence of a provider report, not "
          "evidence that no caching occurred; costs are therefore labelled cold-priced upper "
          "bounds wherever caching happened unreported.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
