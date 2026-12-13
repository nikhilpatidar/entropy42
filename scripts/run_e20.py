#!/usr/bin/env python
"""E20: live paired comprehension experiment (Phase VIII).

One independent table per case; seven representations; identical information; paired design.
Reads frozen case files produced by scripts/build_e20_suite.py.

    # pilot (development split, never used for conclusions)
    .venv-bench/bin/python scripts/run_e20.py --mode live --cases datasets/e20_dev.json \
        --models deepseek-v4.1-flash-1017,qwen3.8-flash --max-tokens 2048 \
        --exp-id e20-pilot --out-dir results/live

    # resume after interruption
    ... --resume

    # held-out main experiment
    .venv-bench/bin/python scripts/run_e20.py --mode live --cases datasets/e20_test.json \
        --models deepseek-v4.1-flash-1017,qwen3.8-flash --max-tokens 2048 \
        --exp-id e20-test --out-dir results/live --resume
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_e20_suite import table_for  # noqa: E402
from entropy42.evaluators.comprehension import (  # noqa: E402
    Condition,
    encode_for_condition,
    run_single,
    summarise,
)
from entropy42.models.mock import MockClient  # noqa: E402
from entropy42.models.weighted import load_usage  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402
from entropy42.datasets.synthetic import Dataset  # noqa: E402

REPS = ["json", "csv", "toon", "jton", "onto", "offu_v2", "cic"]
CODEC_OF = {"json": "minjson", "csv": "typed_csv"}
COND = {r: Condition(r, CODEC_OF.get(r, r)) for r in REPS}


def load_cases(path):
    cases = json.loads(Path(path).read_text())
    groups = {}
    for c in cases:
        key = (c["family"], json.dumps(c["params"], sort_keys=True))
        groups.setdefault(key, c["family"])
    tables = {k: table_for(fam, json.loads(k[1])) for k, fam in groups.items()}
    return cases, tables


def cluster_diff(trials, a, b):
    """Cluster-aware paired difference: resample cases, not questions."""
    by = {}
    for t, m in trials:
        by.setdefault(m["case"], {}).setdefault(t.condition, []).append(
            1 if (t.correct and not t.error and not t.truncated) else 0)
    cases = sorted(by)
    point_num = point_den = 0
    for c in cases:
        for x, y in zip(by[c].get(a, []), by[c].get(b, [])):
            point_num += x - y
            point_den += 1
    point = point_num / point_den if point_den else 0.0
    rng = random.Random(2028)
    diffs = []
    for _ in range(2000):
        sample = [cases[rng.randrange(len(cases))] for _ in cases]
        num = den = 0
        for c in sample:
            for x, y in zip(by[c].get(a, []), by[c].get(b, [])):
                num += x - y
                den += 1
        if den:
            diffs.append(num / den)
    diffs.sort()
    lo = diffs[int(0.025 * len(diffs))]
    hi = diffs[int(0.975 * len(diffs)) - 1]
    return {"a": a, "b": b, "n_cases": len(cases), "diff": round(point, 4),
            "ci95": [round(lo, 4), round(hi, 4)]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="live")
    ap.add_argument("--cases", default="datasets/e20_dev.json")
    ap.add_argument("--budget", default="configs/prepaid_research.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017,qwen3.8-flash")
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--seed", type=int, default=2028)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--exp-id", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default="results/live")
    args = ap.parse_args()

    counter = get_counter("cl100k")
    cases, tables = load_cases(args.cases)
    if args.limit:
        cases = cases[: args.limit]
    split = cases[0]["split"] if cases else "unknown"

    ledger = None
    store = None
    done = {}
    QuotaExhausted = RuntimeError
    clients = {}
    if args.mode == "live":
        from entropy42.models.openai_compat import OpenAIClient
        from entropy42.models.weighted import (Ledger, QuotaExhausted, TrialStore,
                                               WeightedBudget, checkpoint_path)

        budget = WeightedBudget.from_file(args.budget)
        if not budget.prepaid_research and budget.account_remaining_weighted is None:
            print("refusing: no prepaid authorization and no quota", file=sys.stderr)
            return 2
        exp_id = args.exp_id or f"e20-{split}-{time.strftime('%Y%m%d')}"
        usage = load_usage(exp_id) if args.resume else None
        ledger = Ledger(budget, usage=usage, ckpt=checkpoint_path(exp_id))
        store = TrialStore(Path(f"results/live/{exp_id}.trials.jsonl"))
        done = store.load() if args.resume else {}
        print(f"exp_id={exp_id} split={split} cases={len(cases)} "
              f"resume={'on' if args.resume else 'off'} done={len(done)} "
              f"attempts={ledger.usage.attempts}")
        for m in args.models.split(","):
            clients[m.strip()] = OpenAIClient(model=m.strip(), ledger=ledger)
    else:
        for m in args.models.split(","):
            clients[m.strip()] = MockClient(wrong_answer="0")

    # Encode every case under every representation (offline, free) and verify once.
    plan = []
    for c in cases:
        doc = tables[(c["family"], json.dumps(c["params"], sort_keys=True))]
        for rep in REPS:
            enc = encode_for_condition(doc, COND[rep], counter)
            plan.append((c, rep, Dataset(c["family"], "", doc, []), enc))
    rng = random.Random(args.seed)
    rng.shuffle(plan)

    trials_meta = []
    stopped = False
    n_new = 0
    for model_name, client in clients.items():
        if stopped:
            break
        for c, rep, ds_obj, enc in plan:
            tid = f"{model_name}|{c['id']}|{rep}"
            if tid in done:
                continue

            class Q:
                q = c["question"]
                answer = c["answer"]
                kind = c["kind"]

            try:
                t = run_single(client, ds_obj, COND[rep], Q, counter, enc,
                               max_tokens=args.max_tokens)
            except QuotaExhausted as exc:
                print(f"stopping cleanly: {exc}", file=sys.stderr)
                stopped = True
                break
            if store is not None:
                store.append({"trial_id": tid, "model": model_name, "case": c["id"],
                              "category": c["category"], "split": split, **t.__dict__})
            trials_meta.append((t, {"model": model_name, "case": c["id"],
                                    "category": c["category"]}))
            n_new += 1
            if n_new % 25 == 0:
                print(f"  {n_new} trials attempts={ledger.usage.attempts if ledger else 0} "
                      f"weighted={ledger.usage.weighted if ledger else 0} "
                      f"fail={ledger.usage.failures if ledger else 0}", flush=True)

    # Include previously completed trials when resuming.
    if store is not None:
        recs = list(store.load().values())
        from entropy42.evaluators.comprehension import Trial
        trials_meta = []
        for r in recs:
            fields = {k: v for k, v in r.items() if k in Trial.__dataclass_fields__}
            trials_meta.append((Trial(**fields), {"model": r["model"], "case": r["case"],
                                                  "category": r.get("category", "")}))

    trials = [t for t, _ in trials_meta]
    summary = summarise(trials)
    # Per-model summary
    per_model = {}
    for m in clients:
        sub = [t for t, meta in trials_meta if meta["model"] == m]
        per_model[m] = summarise(sub)
    # Cluster-aware primary comparisons
    comps = [cluster_diff(trials_meta, a, b) for a, b in
             (("cic", "onto"), ("cic", "csv"), ("cic", "json"), ("cic", "offu_v2"))]
    by_cat = {}
    for t, meta in trials_meta:
        by_cat.setdefault(meta["category"], {}).setdefault(t.condition, []).append(
            1 if (t.correct and not t.error and not t.truncated) else 0)
    cat_summary = {cat: {cond: {"n": len(v), "correct": sum(v)}
                         for cond, v in d.items()} for cat, d in by_cat.items()}

    Path(args.out_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    out = Path(args.out_dir) / f"{stamp}-e20-{split}.json"
    payload = {
        "mode": args.mode, "split": split, "created": stamp,
        "config": {"models": list(clients), "max_tokens": args.max_tokens,
                   "seed": args.seed, "cases": args.cases,
                   "protocol_hash": Path("datasets/e20_protocol_hash.txt").read_text().strip()
                   if Path("datasets/e20_protocol_hash.txt").exists() else None,
                   "ledger": ledger.summary() if ledger else None},
        "summary": summary, "per_model": per_model,
        "paired_cluster": comps, "category": cat_summary,
        "trials": [{"trial": t.__dict__, "meta": meta, "model": meta["model"],
                    "case": meta["case"], "category": meta["category"]}
                   for t, meta in trials_meta],
    }
    out.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"\nwrote {out}")
    print(f"{'cond':<8}{'err':>5}{'trunc':>6}{'n':>5}{'acc':>7}{'e2e':>6}{'parse':>7}{'tok':>8}")
    for s in summary:
        acc = "n/a" if s["accuracy"] is None else f"{s['accuracy']:.3f}"
        e2e = "n/a" if s["accuracy_all_trials"] is None else f"{s['accuracy_all_trials']:.3f}"
        print(f"{s['condition']:<8}{s['errors']:>5}{s.get('truncated', 0):>6}"
              f"{s['n_scored']:>5}{acc:>7}{e2e:>6}{s['parse_failures']:>7}"
              f"{s['mean_prompt_tokens']:>8.0f}")
    for comp in comps:
        print(f"  {comp['a']} - {comp['b']}: {comp['diff']:+.3f} "
              f"CI {comp['ci95']} over {comp['n_cases']} cases")
    if ledger:
        print("ledger:", json.dumps(ledger.summary()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())