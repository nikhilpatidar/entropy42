#!/usr/bin/env python
"""E3 v4: live comprehension experiment over the weighted-request relay.

    .venv/bin/python scripts/run_comprehension_v4.py --model deepseek-v4.1-flash-1017 \
        --budget configs/eval_budget_v4.json --rows 60 --bank-rows 30 [--resume] [--dry-run]

Guarantees:
* Refuses to start unless the budget file is user-confirmed and the projected weighted cost
  fits the effective cap (min(session cap, reported account quota - reserve)).
* Appends each completed trial to a checkpoint so an interrupted run resumes without paying
  twice; `--resume` loads those and skips them.
* Infrastructure failures are recorded per trial with an error and are never counted as
  answers; they still consume the attempt ledger.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.datasets import bank_marketing, build  # noqa: E402
from entropy42.evaluators.comprehension import (  # noqa: E402
    DEFAULT_CONDITIONS,
    encode_for_condition,
    paired_report,
    run_single,
    save,
    summarise,
)
from entropy42.models.openai_compat import OpenAIClient  # noqa: E402
from entropy42.models.weighted import (  # noqa: E402
    Ledger,
    QuotaExhausted,
    TrialStore,
    WeightedBudget,
    checkpoint_path,
    load_usage,
    weight_of,
)
from entropy42.tokenizers import get_counter  # noqa: E402


def datasets_for(rows: int, bank_rows: int) -> dict:
    ds = {
        "users_defaults": build("users_defaults", n=rows, n_exc=max(3, rows // 16)),
        "event_log": build("event_log", n=min(rows, 200)),
        "cat_lookup": build("cat_lookup", n=rows),
    }
    if bank_marketing.available():
        ds["bank_marketing"] = bank_marketing.load(n=bank_rows)
    return ds


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="deepseek-v4.1-flash-1017")
    ap.add_argument("--budget", default="configs/eval_budget_v4.json")
    ap.add_argument("--rows", type=int, default=60)
    ap.add_argument("--bank-rows", type=int, default=30)
    ap.add_argument("--max-tokens", type=int, default=160)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--conditions", default="")
    ap.add_argument("--datasets", default="")
    args = ap.parse_args()

    budget = WeightedBudget.from_file(args.budget)
    exp_id = f"e3-{args.model}-r{args.rows}-t{args.max_tokens}-s{args.seed}"
    ckpt = checkpoint_path(exp_id)
    usage = load_usage(exp_id) if args.resume else None
    ledger = Ledger(budget, usage=usage, ckpt=ckpt)
    client = OpenAIClient(model=args.model, ledger=ledger)
    counter = get_counter("cl100k")

    datasets = datasets_for(args.rows, args.bank_rows)
    if args.datasets:
        keep = {x.strip() for x in args.datasets.split(",") if x.strip()}
        datasets = {k: v for k, v in datasets.items() if k in keep}
    conds = DEFAULT_CONDITIONS
    if args.conditions:
        keep = {x.strip() for x in args.conditions.split(",") if x.strip()}
        conds = [c for c in DEFAULT_CONDITIONS if c.name in keep]

    plan = []
    for ds in datasets.values():
        for cond in conds:
            enc = encode_for_condition(ds.doc, cond, counter)
            for q in ds.queries:
                tid = f"{ds.name}|{cond.name}|{q.q}"
                plan.append((tid, ds, cond, enc, q))

    rng = random.Random(args.seed)
    rng.shuffle(plan)

    store = TrialStore(ckpt.with_suffix(".trials.jsonl"))
    done = store.load() if args.resume else {}
    todo = [p for p in plan if p[0] not in done]

    w = weight_of(args.model)
    projected = len(todo) * w
    print(f"model={args.model} weight={w}")
    print(f"trials: planned {len(plan)}, already done {len(done)}, to run {len(todo)}")
    print(f"weighted projection for today's remaining trials: {projected}; "
          f"effective cap {budget.effective_weighted_cap}; "
          f"ledger used {ledger.usage.weighted}/{ledger.usage.attempts} attempts")
    if projected > budget.effective_weighted_cap:
        print("refusing: projection exceeds the effective weighted cap", file=sys.stderr)
        return 2
    if args.dry_run:
        print("dry run: no calls made")
        return 0

    from entropy42.evaluators.comprehension import Trial

    started = time.time()
    for i, (tid, ds, cond, enc, q) in enumerate(todo, 1):
        try:
            trial = run_single(client, ds, cond, q, counter, enc, max_tokens=args.max_tokens)
        except QuotaExhausted as exc:
            print(f"stopping: {exc}", file=sys.stderr)
            break
        store.append({"trial_id": tid, **trial.__dict__})
        if i % 10 == 0:
            print(f"  {i}/{len(todo)}  weighted={ledger.usage.weighted} "
                  f"fail={ledger.usage.failures}")

    recs = list(store.load().values())
    trials = [Trial(**{k: v for k, v in r.items() if k in Trial.__dataclass_fields__})
              for r in recs]
    summary = summarise(trials)
    paired = paired_report(trials, baseline="csv")
    cfg = {"mode": "live", "model": args.model, "rows": args.rows,
           "bank_rows": args.bank_rows, "max_tokens": args.max_tokens, "seed": args.seed,
           "datasets": list(datasets), "conditions": [c.name for c in conds],
           "ledger": ledger.summary(), "elapsed_s": round(time.time() - started, 1)}
    path = save(trials, summary, paired, cfg, mode="live")
    print(f"\nwrote {path}")
    print(f"{'condition':<16}{'err':>5}{'n':>5}{'acc':>7}{'parse':>7}{'tok':>8}")
    for s in summary:
        acc = "n/a" if s["accuracy"] is None else f"{s['accuracy']:.3f}"
        print(f"{s['condition']:<16}{s['errors']:>5}{s['n_scored']:>5}{acc:>7}"
              f"{s['parse_failures']:>7}{s['mean_prompt_tokens']:>8.0f}")
    for p in paired:
        print(f"  {p['condition']:<16} vs csv n={p['n_pairs']:>3} "
              f"diff={p['accuracy_diff']:+.3f} p={p['mcnemar_p']}")
    print("ledger:", json.dumps(ledger.summary()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())