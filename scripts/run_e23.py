#!/usr/bin/env python
"""Run E23 (frozen replication) live.

  .venv-bench/bin/python scripts/run_e23.py --models deepseek-v4.1-flash-1017,qwen3.8-flash \
      --exp-id e23-v1 --out-dir results/live [--resume]
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs.base import EncodeResult  # noqa: E402
from entropy42.datasets.synthetic import Dataset  # noqa: E402
from entropy42.evaluators.comprehension import Condition, run_single  # noqa: E402
from entropy42.models.weighted import load_usage  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

REPS = ["json", "csv", "toon", "offu_v2", "cic", "cic_explicit", "semantic"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="live")
    ap.add_argument("--cases", default="datasets/e23_cases.json")
    ap.add_argument("--budget", default="configs/prepaid_research.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017,qwen3.8-flash")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--seed", type=int, default=2041)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--exp-id", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default="results/live")
    args = ap.parse_args()

    counter = get_counter("cl100k")
    cases = json.loads(Path(args.cases).read_text())
    if args.limit:
        cases = cases[: args.limit]
    ledger = None
    store = None
    done = {}
    QuotaExhausted = RuntimeError
    clients = {}
    if args.mode == "live":
        from entropy42.models.openai_compat import OpenAIClient
        from entropy42.models.weighted import (AttemptLog, Ledger, QuotaExhausted,
                                               SingleWriterLock, TrialStore, WeightedBudget,
                                               attempt_log_path, checkpoint_path)
        budget = WeightedBudget.from_file(args.budget)
        exp_id = args.exp_id or f"e23-{time.strftime('%Y%m%d')}"
        usage = load_usage(exp_id) if args.resume else None
        ledger = Ledger(budget, usage=usage, ckpt=checkpoint_path(exp_id),
                        attempt_log=AttemptLog(attempt_log_path(exp_id)), exp_id=exp_id)
        store = TrialStore(Path(f"results/live/{exp_id}.trials.jsonl"))
        done = store.load() if args.resume else {}
        print(f"exp_id={exp_id} cases={len(cases)} resume={args.resume} done={len(done)}")
        for m in args.models.split(","):
            clients[m.strip()] = OpenAIClient(model=m.strip(), ledger=ledger)
    else:
        from entropy42.models.mock import MockClient
        for m in args.models.split(","):
            clients[m.strip()] = MockClient(wrong_answer="0")

    plan = [(c, rep) for c in cases for rep in REPS]
    rng = random.Random(args.seed)
    rng.shuffle(plan)

    # Single-writer guard. Append-only stores do not dedupe, so two runners against the same
    # store silently produce duplicate (and, in E23, conflicting) trials. Refuse to start.
    lock = (SingleWriterLock(Path(f"results/live/checkpoints/{args.exp_id or 'e23'}.lock"))
            if args.mode == "live" else None)

    try:
        if lock is not None:
            try:
                lock.acquire()
            except QuotaExhausted as exc:
                print(str(exc), file=sys.stderr)
                return 3
        stopped = False
        n_new = 0
        mem = []
        for model, client in clients.items():
            if stopped:
                break
            for c, rep in plan:
                tid = f"{model}|{c['id']}|{rep}"
                if tid in done:
                    continue

                class Q:
                    q = c["question"]
                    answer = c["answer"]
                    kind = c["kind"]

                p = c["payloads"][rep]
                enc = EncodeResult(payload=p["text"], legend=p["legend"])
                ds = Dataset(c["family"], "", [], [])
                try:
                    t = run_single(client, ds, Condition(rep, rep), Q, counter, enc,
                                   max_tokens=args.max_tokens)
                except QuotaExhausted as exc:
                    print(f"stopping cleanly: {exc}", file=sys.stderr)
                    stopped = True
                    break
                rec = {**t.__dict__, "trial_id": tid, "model": model, "case": c["id"],
                       "category": c["category"], "family": c["family"],
                       "condition": rep, "prompt_tokens": counter.count(p["text"])}
                mem.append(rec)
                if store is not None:
                    store.append(rec)
                n_new += 1
                if n_new % 20 == 0:
                    print(f"  {n_new} trials attempts={ledger.usage.attempts if ledger else 0}",
                          flush=True)

        recs = list(store.load().values()) if store is not None else mem
        Path(args.out_dir).mkdir(parents=True, exist_ok=True)
        out = Path(args.out_dir) / f"{time.strftime('%Y%m%dT%H%M%S')}-e23.json"
        out.write_text(json.dumps({"config": {"models": list(clients), "max_tokens": args.max_tokens,
                                              "reps": REPS, "hash": Path("datasets/e23_protocol_hash.txt").read_text().strip(),
                                              "ledger": ledger.summary() if ledger else None},
                                   "trials": recs}, indent=1), encoding="utf-8")
        print(f"wrote {out} ({len(recs)} trials)")
        return 0
    finally:
        if lock is not None:
            lock.release()


if __name__ == "__main__":
    raise SystemExit(main())