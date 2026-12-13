#!/usr/bin/env python
"""E3: run comprehension trials.

    # plumbing check only; results land in results/mock/ and are NOT comprehension evidence
    .venv/bin/python scripts/run_comprehension.py --mock

    # real run; requires an explicit, user-confirmed budget file and will refuse otherwise
    .venv/bin/python scripts/run_comprehension.py --budget configs/eval_budget.json

Safety: the live path constructs no client until a Budget validates, and the Budget refuses
unless `confirmed_by_user` is true and every cap is positive.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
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
from entropy42.models import Budget, BudgetExceeded, MockClient  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402


def make_datasets(limit_rows: int) -> dict:
    ds = {
        "users_defaults": build("users_defaults", n=limit_rows, n_exc=max(3, limit_rows // 16)),
        "event_log": build("event_log", n=min(limit_rows, 200)),
        "cat_lookup": build("cat_lookup", n=limit_rows),
    }
    if bank_marketing.available():
        ds["bank_marketing"] = bank_marketing.load(n=min(limit_rows, 300))
    return ds


def make_datasets(limit_rows: int, bank_rows: int) -> dict:
    ds = {
        "users_defaults": build("users_defaults", n=limit_rows,
                                n_exc=max(3, limit_rows // 16)),
        "event_log": build("event_log", n=min(limit_rows, 200)),
        "cat_lookup": build("cat_lookup", n=limit_rows),
    }
    if bank_marketing.available():
        ds["bank_marketing"] = bank_marketing.load(n=bank_rows)
    return ds


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="validate plumbing with a fake client")
    ap.add_argument("--budget", default="", help="path to a user-confirmed budget JSON")
    ap.add_argument("--rows", type=int, default=60)
    ap.add_argument("--bank-rows", type=int, default=30)
    ap.add_argument("--max-tokens", type=int, default=120)
    ap.add_argument("--datasets", default="")
    ap.add_argument("--seed", type=int, default=2026, help="shuffle seed for condition interleaving")
    args = ap.parse_args()

    datasets = make_datasets(args.rows, args.bank_rows)
    if args.datasets:
        keep = {d.strip() for d in args.datasets.split(",") if d.strip()}
        datasets = {k: v for k, v in datasets.items() if k in keep}
    counter = get_counter("cl100k")

    # Plan: every (dataset, condition, encoded payload) is prepared once; questions are then
    # shuffled across the whole plan so ordering and time-of-day effects do not align with
    # any format.
    plan = []
    for name, ds in datasets.items():
        for cond in DEFAULT_CONDITIONS:
            enc = encode_for_condition(ds.doc, cond, counter)
            plan.append((ds, cond, enc))

    preview = {
        f"{ds.name}|{cond.name}|{q.q[:40]}": counter.count(
            __import__("entropy42.evaluators.comprehension", fromlist=["assemble_prompt"])
            .assemble_prompt(enc.payload, enc.legend if cond.use_legend else "", q.q)
        )
        for ds, cond, enc in plan for q in ds.queries
    }
    total = sum(preview.values())
    print(f"planned trials: {len(preview)}, est prompt tokens: {total:,} (cl100k)")
    print(f"est spend at budget prices will be checked per call; max output {args.max_tokens}/call")

    if args.mock:
        rules = {}
        for name, ds in datasets.items():
            for q in ds.queries:
                rules.setdefault(f"Question: {q.q}", q.answer)
        client = MockClient(rules=rules)
        mode = "mock"
    elif args.budget:
        try:
            budget = Budget.from_file(args.budget)
        except BudgetExceeded as exc:
            print(f"refusing to run: {exc}", file=sys.stderr)
            return 2
        from entropy42.models.anthropic import AnthropicClient

        client = AnthropicClient(budget=budget)
        mode = "live"
        projected = (
            total * 1.3 / 1e6 * budget.price_per_mtok_input
            + len(preview) * args.max_tokens / 1e6 * budget.price_per_mtok_output
        )
        print(f"conservative projected spend for this matrix: ${projected:.2f} "
              f"(caps: ${budget.max_spend_usd}, {budget.max_input_tokens:,} input tokens, "
              f"{budget.max_requests} requests)")
        if projected > budget.max_spend_usd:
            print("refusing: projected spend exceeds the authorised cap; shrink the matrix.",
                  file=sys.stderr)
            return 2
    else:
        print("no client selected: pass --mock (plumbing) or --budget <file> (live). "
              "Nothing was run.")
        return 0

    tasks = [(ds, cond, enc, q) for ds, cond, enc in plan for q in ds.queries]
    rng = random.Random(args.seed)
    rng.shuffle(tasks)

    trials = []
    for i, (ds, cond, enc, q) in enumerate(tasks, 1):
        trials.append(run_single(client, ds, cond, q, counter, enc, max_tokens=args.max_tokens))
        if i % 20 == 0:
            print(f"  {i}/{len(tasks)} trials done")

    summary = summarise(trials)
    paired = paired_report(trials, baseline="csv")
    cfg = {"mode": mode, "rows": args.rows, "bank_rows": args.bank_rows,
           "max_tokens": args.max_tokens, "datasets": list(datasets),
           "conditions": [c.name for c in DEFAULT_CONDITIONS], "shuffle_seed": args.seed,
           "model": getattr(client, "name", "mock"),
           "budget_file": args.budget or None,
           "ledger": client.ledger.summary() if hasattr(client, "ledger") else None}
    path = save(trials, summary, paired, cfg, mode=mode)

    print(f"\nwrote {path}")
    if mode == "mock":
        print("MODE=MOCK: these numbers validate plumbing only and are NOT comprehension results.\n")
    print(f"{'condition':<16}{'err':>5}{'n':>5}{'acc':>7}{'parse':>7}{'tok':>9}{'out':>6}")
    for s in summary:
        acc = "n/a" if s["accuracy"] is None else f"{s['accuracy']:.3f}"
        print(f"{s['condition']:<16}{s['errors']:>5}{s['n_scored']:>5}{acc:>7}"
              f"{s['parse_failures']:>7}{s['mean_prompt_tokens']:>9.0f}{s['mean_output_tokens']:>6.0f}")
    if paired:
        print("\npaired vs csv (dataset+question matched):")
        for p in paired:
            print(f"  {p['condition']:<16} n={p['n_pairs']:>3} diff={p['accuracy_diff']:+.3f} "
                  f"CI95={p['diff_ci95']} p={p['mcnemar_p']}")
    if hasattr(client, "ledger"):
        print("\nledger:", json.dumps(client.ledger.summary()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())