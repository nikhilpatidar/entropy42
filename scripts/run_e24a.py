#!/usr/bin/env python
"""Run E24-A (row-alignment layout experiment) live.

16 independent cases x 6 alignment arms x 2 models = 192 scheduled trials.

  .venv/bin/python scripts/run_e24a.py --exp-id e24a-v1 [--resume]
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import align_arms as A  # noqa: E402
from entropy42.codecs.base import EncodeResult  # noqa: E402
from entropy42.datasets.synthetic import Dataset  # noqa: E402
from entropy42.evaluators.comprehension import Condition, run_single  # noqa: E402
from entropy42.models.base import PreRequestError  # noqa: E402
from entropy42.models.weighted import QuotaExhausted  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="live")
    ap.add_argument("--cases", default=str(ROOT / "datasets" / "e24a_cases.json"))
    ap.add_argument("--budget", default="configs/prepaid_research.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017,qwen3.8-flash")
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--seed", type=int, default=2411)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--exp-id", default="e24a-v1")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default="results/live")
    args = ap.parse_args()

    counter = get_counter("cl100k")
    cases = json.loads(Path(args.cases).read_text())
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        raise SystemExit("no cases")

    store = None
    done: dict[str, dict] = {}
    clients: dict[str, object] = {}
    if args.mode == "live":
        from entropy42.models.openai_compat import OpenAIClient
        from entropy42.models.weighted import (AttemptLog, Ledger, QuotaExhausted,
                                               SingleWriterLock, TrialStore, WeightedBudget,
                                               attempt_log_path, checkpoint_path, load_usage)
        budget = WeightedBudget.from_file(str(ROOT / args.budget))
        usage = load_usage(args.exp_id) if args.resume else None
        ledger = Ledger(budget, usage=usage, ckpt=checkpoint_path(args.exp_id),
                        attempt_log=AttemptLog(attempt_log_path(args.exp_id)),
                        exp_id=args.exp_id)
        store = TrialStore(ROOT / f"results/live/{args.exp_id}.trials.jsonl")
        done = store.load() if args.resume else {}
        for m in args.models.split(","):
            clients[m.strip()] = OpenAIClient(model=m.strip(), ledger=ledger)
        lock = SingleWriterLock(ROOT / f"results/live/checkpoints/{args.exp_id}.lock")
    else:
        from entropy42.models.mock import MockClient
        for m in args.models.split(","):
            clients[m.strip()] = MockClient(wrong_answer="0")
        lock = None

    plan = [(m, c, arm) for m in clients for c in cases for arm in A.ARMS]
    random.Random(args.seed).shuffle(plan)
    print(f"exp_id={args.exp_id} cases={len(cases)} arms={len(A.ARMS)} "
          f"plan={len(plan)} resume={args.resume} done={len(done)}")

    try:
        if lock is not None:
            lock.acquire()
        mem: list[dict] = []
        n_new = 0
        for model, c, arm in plan:
            tid = f"{model}|{c['id']}|{arm}"
            if tid in done:
                continue
            p = c["payloads"][arm]
            enc = EncodeResult(payload=p["text"], legend=p["legend"])

            class Q:
                q = c["question"]
                answer = c["answer"]
                kind = c["kind"]

            ds = Dataset(c["family"], "", [], [])
            try:
                t = run_single(clients[model], ds, Condition(arm, arm), Q, counter, enc,
                               max_tokens=args.max_tokens)
            except (QuotaExhausted, PreRequestError) as exc:
                print(f"stopping cleanly: {exc}", file=sys.stderr)
                break
            rec = {**t.__dict__, "trial_id": tid, "model": model, "case": c["id"],
                   "family": c["family"], "category": f"{c['family']}|{c['kind']}",
                   "condition": arm, "arm_label": "ABCDEF"[A.ARMS.index(arm)],
                   "payload_tokens": c["prompt_tokens"][arm]}
            mem.append(rec)
            if store is not None:
                store.append(rec)
            n_new += 1
            if n_new % 20 == 0:
                print(f"  {n_new} trials", flush=True)

        recs = list(store.load().values()) if store is not None else mem
        Path(args.out_dir).mkdir(parents=True, exist_ok=True)
        out = ROOT / args.out_dir / f"{time.strftime('%Y%m%dT%H%M%S')}-{args.exp_id}.json"
        out.write_text(json.dumps({
            "config": {"mode": args.mode, "models": list(clients),
                       "max_tokens": args.max_tokens, "arms": list(A.ARMS),
                       "hash": (ROOT / "datasets/e24a_protocol_hash.txt").read_text().strip(),
                       "ledger": ledger.summary() if args.mode == "live" else None},
            "trials": recs}, indent=1), encoding="utf-8")
        print(f"wrote {out} ({len(recs)} trials)")
        return 0
    finally:
        if lock is not None:
            lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
