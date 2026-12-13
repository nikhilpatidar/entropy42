#!/usr/bin/env python
"""E21: live scaling experiment (sizes x exception densities x representations).

Uses the frozen specs in datasets/e21_scaling_specs.json. Representations: the four that
matter after E20 — json (minified), csv (typed), the strongest external (onto), and cic
(plus toon as a second external for robustness). Prompt budget guard: a case whose complete
prompt exceeds CONTEXT_LIMIT tokens is *not* sent; it is recorded as context_excluded and
reported separately (never compared as if it were a failure).

Run:
  .venv-bench/bin/python scripts/run_e21.py --models deepseek-v4.1-flash-1017 \
      --exp-id e21-v1 --max-cases 12 [--resume]

Each trial is appended to results/live/<exp-id>.trials.jsonl; the ledger persists in
results/live/checkpoints/<exp-id>.json, so an interrupted batch resumes exactly.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_e21_suite import make_users, question_for  # noqa: E402
from entropy42.datasets.synthetic import Dataset  # noqa: E402
from entropy42.evaluators.comprehension import (  # noqa: E402
    PROMPT_TEMPLATE,
    Condition,
    encode_for_condition,
    run_single,
)
from entropy42.models.weighted import load_usage  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

REPS = ["json", "csv", "toon", "onto", "cic"]
CODEC_OF = {"json": "minjson", "csv": "typed_csv"}
COND = {r: Condition(r, CODEC_OF.get(r, r)) for r in REPS}
CONTEXT_LIMIT = 100_000  # tokens; above this the prompt is not sent (recorded separately)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="live")
    ap.add_argument("--budget", default="configs/prepaid_research.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--seed", type=int, default=2031)
    ap.add_argument("--max-cases", type=int, default=0)
    ap.add_argument("--exp-id", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default="results/live")
    args = ap.parse_args()

    counter = get_counter("cl100k")
    specs = json.loads(Path("datasets/e21_scaling_run.json").read_text())
    if args.max_cases:
        specs = specs[: args.max_cases]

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
            print("refusing: no prepaid authorization", file=sys.stderr)
            return 2
        exp_id = args.exp_id or f"e21-{time.strftime('%Y%m%d')}"
        usage = load_usage(exp_id) if args.resume else None
        ledger = Ledger(budget, usage=usage, ckpt=checkpoint_path(exp_id))
        store = TrialStore(Path(f"results/live/{exp_id}.trials.jsonl"))
        done = store.load() if args.resume else {}
        print(f"exp_id={exp_id} specs={len(specs)} resume={args.resume} done={len(done)}")
        for m in args.models.split(","):
            clients[m.strip()] = OpenAIClient(model=m.strip(), ledger=ledger)
    else:
        from entropy42.models.mock import MockClient
        for m in args.models.split(","):
            clients[m.strip()] = MockClient(wrong_answer="0")

    plan = []
    excluded = []
    for spec in specs:
        doc = make_users(spec["n"], spec["n_exc"], spec["seed"])
        q, ans_fn = question_for(spec)
        answer = ans_fn(doc)
        ds = Dataset("users", "", doc, [])
        for rep in REPS:
            enc = encode_for_condition(doc, COND[rep], counter)
            prompt = PROMPT_TEMPLATE.format(
                payload=enc.payload,
                legend_note=(f"\nFormat explanation: {enc.legend}\n" if enc.legend else ""),
                question=q)
            pt = counter.count(prompt)
            if pt > CONTEXT_LIMIT:
                excluded.append({"spec": spec["id"], "rep": rep, "prompt_tokens": pt})
                continue
            plan.append((spec, ds, q, answer, rep, enc, pt))
    rng = random.Random(args.seed)
    rng.shuffle(plan)
    print(f"planned={len(plan)} context_excluded={len(excluded)}")
    if excluded:
        Path("results/e21-context-excluded.json").write_text(json.dumps(excluded, indent=1))

    trials = []
    stopped = False
    for model, client in clients.items():
        if stopped:
            break
        for spec, ds, q, answer, rep, enc, pt in plan:
            tid = f"{model}|{spec['id']}|{rep}"
            if tid in done:
                continue

            from types import SimpleNamespace
            Q = SimpleNamespace(q=q, answer=answer, kind="numeric")

            try:
                t = run_single(client, ds, COND[rep], Q, counter, enc,
                               max_tokens=args.max_tokens)
            except QuotaExhausted as exc:
                print(f"stopping cleanly: {exc}", file=sys.stderr)
                stopped = True
                break
            if store is not None:
                store.append({"trial_id": tid, "model": model, "spec": spec["id"],
                              "n": spec["n"], "density": spec["density"],
                              "n_exc": spec["n_exc"], "flavour": spec["flavour"],
                              "prompt_tokens": pt, **t.__dict__})
            trials.append((t, {"model": model, "spec": spec}))
            if len(trials) % 20 == 0:
                print(f"  {len(trials)} trials attempts={ledger.usage.attempts if ledger else 0} "
                      f"fail={ledger.usage.failures if ledger else 0}", flush=True)

    if store is not None:
        from entropy42.evaluators.comprehension import Trial
        trials = []
        for r in store.load().values():
            f = {k: v for k, v in r.items() if k in Trial.__dataclass_fields__}
            trials.append((Trial(**f), {"model": r["model"], "spec": r}))
    Path(args.out_dir).mkdir(parents=True, exist_ok=True)
    out = Path(args.out_dir) / f"{time.strftime('%Y%m%dT%H%M%S')}-e21.json"
    out.write_text(json.dumps({
        "config": {"models": list(clients), "max_tokens": args.max_tokens,
                   "reps": REPS, "context_limit": CONTEXT_LIMIT,
                   "ledger": ledger.summary() if ledger else None},
        "trials": [{"trial": t.__dict__, "model": m["model"],
                    "spec": {k: v for k, v in m["spec"].items()
                             if k in ("id", "n", "density", "n_exc", "flavour")}}
                   for t, m in trials],
    }, indent=1), encoding="utf-8")
    print(f"wrote {out} ({len(trials)} trials)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
