#!/usr/bin/env python
"""E18: paired CIC comprehension experiment (40 cases x 4 formats x 2 models).

Offline plumbing run (mock) and the live runner share this script:

    # plumbing / scoring / prompt validation, no network:
    .venv-bench/bin/python scripts/run_comprehension_v5.py --mode mock

    # live (requires a budget file whose confirmed_by_user is true AND a *current*
    # account_remaining_weighted value; refuses otherwise):
    .venv-bench/bin/python scripts/run_comprehension_v5.py --mode live \
        --budget configs/eval_budget_e18.json

Guarantees
----------
* 40 cases loaded from datasets/e18_cases.json; ground truth computed there from rows.
* Conditions: json (minified), csv (typed CSV), toon (strongest external on tables), cic.
* Execution order shuffled with a fixed seed; model params identical across conditions.
* Every attempt is recorded, including failures, with provider-reported usage when present.
* Truncation (empty/validated-out content) is an end-to-end failure, not a wrong answer.
* No retry of wrong answers; the HTTP client only retries infrastructure failures.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.datasets import build  # noqa: E402
from entropy42.evaluators.comprehension import (  # noqa: E402
    Condition,
    encode_for_condition,
    paired_report,
    run_single,
    save,
    summarise,
)
from entropy42.models.mock import MockClient  # noqa: E402
from entropy42.models.weighted import load_usage  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

DATASET_BUILDERS = {
    "users_defaults": lambda: build("users_defaults", n=1000, n_exc=16),
    "event_log": lambda: build("event_log", n=400),
    "cat_lookup": lambda: build("cat_lookup", n=300),
    "numeric_grid": lambda: build("numeric_grid", n=250),
    "agent_state": lambda: build("agent_state", n_steps=60),
}

CONDITIONS = [
    Condition("json", "minjson"),
    Condition("csv", "csv"),
    Condition("toon", "toon"),
    Condition("cic", "cic"),
]


def load_suite(path: str = "datasets/e18_cases.json") -> list[dict]:
    cases = json.loads(Path(path).read_text())
    if len(cases) != 40:
        raise SystemExit(f"expected 40 cases, found {len(cases)}")
    return cases


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="mock")
    ap.add_argument("--budget", default="configs/eval_budget_e18.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017,qwen3.8-flash")
    ap.add_argument("--max-tokens", type=int, default=512)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--limit", type=int, default=0, help="pilot: keep first N cases")
    ap.add_argument("--cases", default="", help="path to a case file (default E18 suite)")
    ap.add_argument("--exp-id", default="", help="checkpoint id for resume")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default="results/mock")
    args = ap.parse_args()

    counter = get_counter("cl100k")
    datasets = {k: f() for k, f in DATASET_BUILDERS.items()}
    cases = load_suite(args.cases) if args.cases else load_suite()
    if args.limit:
        cases = cases[: args.limit]

    clients = {}
    ledger = None
    done = {}
    store = None
    n_done = 0
    if args.mode == "live":
        from entropy42.models.openai_compat import OpenAIClient
        from entropy42.models.weighted import (Ledger, QuotaExhausted, TrialStore,
                                               WeightedBudget, checkpoint_path)

        budget = WeightedBudget.from_file(args.budget)
        if not budget.prepaid_research and budget.account_remaining_weighted is None:
            print("refusing: budget has no current account_remaining_weighted", file=sys.stderr)
            return 2
        exp_id = args.exp_id or f"e18-{time.strftime('%Y%m%d')}"
        usage = load_usage(exp_id) if args.resume else None
        ledger = Ledger(budget, usage=usage, ckpt=checkpoint_path(exp_id))
        store = TrialStore(Path(f"results/live/{exp_id}.trials.jsonl"))
        done = store.load() if args.resume else {}
        print(f"exp_id={exp_id} resume={'on' if args.resume else 'off'} "
              f"already_done={len(done)} attempts={ledger.usage.attempts}")
        for m in args.models.split(","):
            clients[m.strip()] = OpenAIClient(model=m.strip(), ledger=ledger)
    else:
        QuotaExhausted = RuntimeError  # mock mode: never raised
        rules = {c["question"]: c["answer"] for c in cases[:3]}
        for m in args.models.split(","):
            clients[m.strip()] = MockClient(rules=rules, wrong_answer="0")

    # Build the full plan, then shuffle so conditions and datasets interleave.
    plan = []
    for ds_name, ds in datasets.items():
        ds_cases = [c for c in cases if c["dataset"] == ds_name]
        for cond in CONDITIONS:
            enc = encode_for_condition(ds.doc, cond, counter)
            for c in ds_cases:
                class Q:
                    q = c["question"]
                    answer = c["answer"]
                    kind = c["kind"]
                plan.append((ds_name, ds, cond, enc, Q, c["id"]))
    rng = random.Random(args.seed)
    rng.shuffle(plan)

    trials = []
    meta = []
    stopped = False
    for model_name, client in clients.items():
        if stopped:
            break
        for ds_name, ds, cond, enc, q, case_id in plan:
            tid = f"{model_name}|{ds_name}|{cond.name}|{case_id}"
            if tid in done:
                continue
            try:
                t = run_single(client, ds, cond, q, counter, enc, max_tokens=args.max_tokens)
            except QuotaExhausted as exc:
                print(f"stopping cleanly: {exc}", file=sys.stderr)
                stopped = True
                break
            trials.append(t)
            meta.append({"case": case_id, "model": model_name})
            if store is not None:
                store.append({"trial_id": tid, "model": model_name, "case": case_id,
                              **t.__dict__})
            n_done += 1
            if n_done % 20 == 0:
                print(f"  {n_done} trials  attempts={ledger.usage.attempts if ledger else 0} "
                      f"weighted={ledger.usage.weighted if ledger else 0} "
                      f"fail={ledger.usage.failures if ledger else 0}")
    summary = summarise(trials)
    paired = paired_report(trials, baseline="csv")
    cfg = {"mode": args.mode, "models": list(clients), "max_tokens": args.max_tokens,
           "seed": args.seed, "limit": args.limit,
           "conditions": [c.name for c in CONDITIONS],
           "ledger": ledger.summary() if ledger else None}
    # The comprehension.save() has no field for model identity; store it alongside.
    Path(args.out_dir).mkdir(parents=True, exist_ok=True)
    out = Path(args.out_dir) / f"{time.strftime('%Y%m%dT%H%M%S')}-e18.json"
    out.write_text(json.dumps({
        "mode": args.mode, "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "config": cfg, "summary": summary, "paired": paired,
        "trials": [t.__dict__ for t in trials], "trial_meta": meta,
    }, indent=1), encoding="utf-8")
    print(f"wrote {out}")
    print(f"{'cond':<8}{'err':>5}{'trunc':>6}{'n':>5}{'acc':>7}{'parse':>7}{'tok':>8}")
    for s in summary:
        acc = "n/a" if s["accuracy"] is None else f"{s['accuracy']:.3f}"
        print(f"{s['condition']:<8}{s['errors']:>5}{s.get('truncated', 0):>6}"
              f"{s['n_scored']:>5}{acc:>7}{s['parse_failures']:>7}"
              f"{s['mean_prompt_tokens']:>8.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
