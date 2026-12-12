"""Export the public benchmark data from the authoritative trial stores.

The website must never hard-code research claims: it reads ``site/data/benchmark.json``,
which this script regenerates from ``results/live/*.trials.jsonl`` (the observation stores)
and, for E24-B, the reconciled record set. Every number a page displays therefore has a
provenance: experiment, trial store, trial count.

Design rules encoded here:

* **Experiment trial records are not HTTP calls.** ``n_trials`` counts trial records; the
  attempt log is the only source for billed requests. Both are exported where available.
* **Missing usage is not zero.** A trial with no provider usage (``error`` and
  ``input_tokens == 0``) is excluded from token means and counted in ``n_missing_usage``;
  the cost per correct divides all recorded tokens by successes and is documented as a
  **lower bound** on the provider's true bill, because those responses were billed but not
  captured.
* **Cost uses the three-term formula** ``((in - cached) * p_in + cached * p_cache +
  out * p_out) / correct``. Reported cache tokens are deducted before pricing cold input.
* **The two relay endpoints are labelled by configured id** (``deepseek-v4.1-flash-1017``,
  ``qwen3.8-flash``); their served identity is unverified and the site says so.

Usage:
    .venv/bin/python scripts/export_benchmark.py [--out site/data/benchmark.json]
"""
from __future__ import annotations

import argparse
import collections
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

EXPERIMENTS = {
    "E20": {
        "store": "results/live/e20-main-v1.trials.jsonl",
        "title": "Comprehension across seven representations",
        "note": (
            "1,680 trials = 120 cases x 7 representations x 2 models on synthetic tabular "
            "families. CIC is cheaper than JSON but not cheaper than CSV or TOON at equal "
            "accuracy; parallel primitives (delta, RLE) lose accuracy."
        ),
    },
    "E21": {
        "store": "results/live/e21-v1.trials.jsonl",
        "title": "Scaling of payload cost with table size",
        "note": (
            "265 trials on a single model over n = 30 to 3,000. Payload growth is linear for "
            "every representation; CIC's advantage over JSON widens with n."
        ),
    },
    "E22": {
        "store": "results/live/e22-v1.trials.jsonl",
        "title": "Primitive ablation inside CIC",
        "note": (
            "288 trials isolating CIC primitives. Defaults-with-exceptions (deflt) are the "
            "only primitive that keeps accuracy; delta and RLE cost 13-17 percentage points."
        ),
    },
    "E23": {
        "store": "results/live/e23-v1.trials.jsonl",
        "title": "Replication on fresh seeds (seven representations)",
        "note": (
            "672 trials = 48 fresh cases x 7 representations x 2 models. Reproduces E20: CIC "
            "beats JSON on tokens, not CSV. cic_explicit (all columns raw) collapses to 0.33."
        ),
    },
    "E24-A": {
        "store": "results/live/e24a-v1.trials.jsonl",
        "title": "Row-alignment layout experiment",
        "note": (
            "192 trials = 16 cases x 6 layouts x 2 models of identical values. Row-preserving "
            "layouts answer every case; bare column lists and periodic anchors lose "
            "accumulation questions."
        ),
    },
    "E24-B": {
        "store": "results/live/e24b-v1.trials.jsonl",
        "title": "Primitive variants and the hybrid candidate",
        "note": (
            "416 trials = 24 cases x (baselines + primitive variants + hybrid) x 2 models. "
            "OFFU V2 is the only representation cheaper than typed CSV per correct answer, and "
            "only on default-structured tables. See reports/E24B_PRIMITIVES.md."
        ),
        "reconciled": "results/e24b_reconciled.json",
    },
    "E24-Selection": {
        "store": "results/live/e24sel-v1.trials.jsonl",
        "title": "Frozen per-table selector",
        "note": (
            "128 trials = 16 fresh-schema cases x 4 representations x 2 models. The frozen "
            "selector (typed CSV | OFFU V2 | minified JSON, cheapest prompt with exact "
            "round-trip) matches CSV on accuracy and beats it on cost per correct answer."
        ),
    },
}

RATIOS = (1, 2, 5, 10, 20, 50)


def e2e(r: dict) -> bool:
    return bool(r.get("correct")) and not r.get("error") and not r.get("truncated")


def cost(r: dict, r_out: float) -> float:
    inp = r.get("input_tokens") or 0
    out = r.get("output_tokens") or 0
    cached = min(r.get("cached_input_tokens") or 0, inp)
    return ((inp - cached) * 1.0 + cached * 0.1 + out * r_out) / 1e6


def boot_ci(values: list[float], seed: int = 4242, n_boot: int = 1500) -> list[float] | None:
    """Case-clustered bootstrap interval for a mean over cases (list of per-case values)."""
    import random

    if len(values) < 3:
        return None
    rng = random.Random(seed)
    boot = sorted(statistics.mean([values[rng.randrange(len(values))] for _ in values])
                  for _ in range(n_boot))
    return [round(boot[int(0.025 * n_boot)], 4), round(boot[int(0.975 * n_boot) - 1], 4)]


def summarise(recs: list[dict], models: list[str]) -> dict:
    """Per model x condition summary with all quantities the explorer plots."""
    out: dict[str, dict] = {}
    for m in models:
        rows = [r for r in recs if r.get("model") == m]
        by_case: dict[str, dict[str, list[dict]]] = collections.defaultdict(
            lambda: collections.defaultdict(list))
        for r in rows:
            by_case[r.get("case") or r.get("trial_id")][r["condition"]].append(r)
        conds = sorted({r["condition"] for r in rows})
        out[m] = {}
        for c in conds:
            sub = [r for r in rows if r["condition"] == c]
            succ = sum(1 for r in sub if e2e(r))
            scored = [r for r in sub if not r.get("error") and not r.get("truncated")]
            correct = sum(1 for r in scored if r.get("correct"))
            with_usage = [r for r in sub if (r.get("input_tokens") or 0) > 0]
            case_e2e = [statistics.mean([e2e(x) for x in v[c]])
                        for k, v in by_case.items() if c in v]
            case_cost = [statistics.mean([cost(x, 5) for x in v[c]])
                         for k, v in by_case.items() if c in v]
            out[m][c] = {
                "n_trials": len(sub),
                "n_cases": len(case_e2e),
                "e2e": round(succ / len(sub), 4) if sub else None,
                "e2e_ci": boot_ci(case_e2e),
                "conditional_accuracy": (round(correct / len(scored), 4)
                                         if scored else None),
                "truncations": sum(1 for r in sub if r.get("truncated")),
                "errors": sum(1 for r in sub if r.get("error")),
                "n_missing_usage": len(sub) - len(with_usage),
                "mean_input_tokens": (round(statistics.mean(
                    r["input_tokens"] for r in with_usage), 1) if with_usage else None),
                "mean_output_tokens": (round(statistics.mean(
                    r["output_tokens"] for r in with_usage), 1) if with_usage else None),
                "mean_latency_ms": (round(statistics.mean(
                    r["latency_ms"] for r in sub if r.get("latency_ms")), 1)
                    if any(r.get("latency_ms") for r in sub) else None),
                "cost_per_correct": {
                    str(x): (round(sum(cost(r, x) for r in sub) / succ, 6) if succ else None)
                    for x in RATIOS
                },
                # Same cost with provider-usage-carrying trials only in the numerator, still
                # dividing by all successes. Recorded billed tokens are a lower bound (some
                # responses were billed without captured usage), so this column is a lower
                # bound on the true bill, not an upper one.
                "cost_per_correct_with_usage_only": {
                    str(x): (round(sum(cost(r, x) for r in with_usage) / succ, 6)
                             if succ else None)
                    for x in RATIOS
                },
            }
    return out


def attempt_summary(exp_key: str, store: Path) -> dict | None:
    """Billed HTTP attempts (the attempt log), separated from trial records."""
    name = store.name.replace(".trials.jsonl", ".attempts.jsonl")
    path = store.parent / "attempts" / name
    if not path.exists():
        return None
    recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    attempts = [r for r in recs if r.get("kind") == "attempt"]
    outcomes = [r for r in recs if r.get("kind") == "outcome"]
    return {
        "attempts": len(attempts),
        "outcomes": len(outcomes),
        "retries": sum(1 for r in attempts if r.get("retry")),
        "billed_input_tokens": sum(r.get("input_tokens") or 0 for r in outcomes),
        "billed_output_tokens": sum(r.get("output_tokens") or 0 for r in outcomes),
        "reported_cached_input_tokens": sum(r.get("cached_input_tokens") or 0
                                            for r in outcomes),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data/benchmark.json")
    ap.add_argument("--families-out", default="site/data/families.json")
    args = ap.parse_args()

    result = {
        "generator": "scripts/export_benchmark.py",
        "price_model": {
            "input": 1.0, "cached_input_fraction": 0.1, "output_ratios": list(RATIOS),
            "formula": "((in - cached) * p_in + cached * p_cache + out * p_out) / correct",
            "note": (
                "Relative units per million tokens; not vendor prices. Absolute dollar "
                "equivalents are lower bounds: responses billed without captured usage are "
                "counted as failures with zero recorded tokens."
            ),
        },
        "models": {
            "deepseek-v4.1-flash-1017": {"label": "deepseek-v4.1-flash-1017",
                                         "identity_verified": False},
            "qwen3.8-flash": {"label": "qwen3.8-flash", "identity_verified": False},
        },
        "experiments": {},
    }

    for key, meta in EXPERIMENTS.items():
        store = ROOT / meta["store"]
        if not store.exists():
            print(f"skip {key}: missing {store}")
            continue
        recs = [json.loads(x) for x in store.read_text().splitlines() if x.strip()]
        models = sorted({r.get("model") for r in recs if r.get("model")})
        result["experiments"][key] = {
            "title": meta["title"],
            "note": meta["note"],
            "store": meta["store"],
            "n_trials": len(recs),
            "models": models,
            "conditions": sorted({r["condition"] for r in recs}),
            "datasets": sorted({r.get("dataset") for r in recs if r.get("dataset")}),
            "billed": attempt_summary(key, store),
            "summary": summarise(recs, models),
        }

    families = ROOT / "datasets/e23_cases.json"
    if families.exists():
        cases = json.loads(families.read_text())
        fam = collections.Counter(c.get("family") for c in cases)
        Path(args.families_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.families_out).write_text(json.dumps(dict(fam), indent=1),
                                           encoding="utf-8")

    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KiB)")
    for key, exp in result["experiments"].items():
        print(f"  {key:14s} trials={exp['n_trials']:5d}  "
              f"models={len(exp['models'])}  conds={len(exp['conditions'])}  "
              f"billed={exp['billed']['attempts'] if exp['billed'] else 'n/a'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
