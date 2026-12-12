#!/usr/bin/env python
"""Run E24-B (primitive variants + hybrid) live.

24 independent cases x (baseline + variants + explicit + json + csv + offu_v2 + hybrid) x 2 models.
Every trial is one billed request on an identical question; the only difference is the payload.

  .venv/bin/python scripts/run_e24b.py --exp-id e24b-v1 [--resume]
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

from entropy42.codecs.base import EncodeResult  # noqa: E402
from entropy42.datasets.synthetic import Dataset  # noqa: E402
from entropy42.evaluators.comprehension import Condition, run_single  # noqa: E402
from entropy42.models.base import PreRequestError  # noqa: E402
from entropy42.models.weighted import QuotaExhausted  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

BASE = ("json", "csv", "offu_v2", "explicit")


def arms_of(case: dict) -> tuple[str, ...]:
    """Deterministic condition list per case: the four baselines, then the primitive arms."""
    extra = ["baseline", *[v for v in case["variants"] if v in case["payloads"]], "hybrid"]
    return BASE + tuple(a for a in extra if a in case["payloads"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="live")
    ap.add_argument("--cases", default=str(ROOT / "datasets" / "e24b_cases.json"))
    ap.add_argument("--budget", default="configs/prepaid_research.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017,qwen3.8-flash")
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--seed", type=int, default=2412)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--exp-id", default="e24b-v1")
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
        from entropy42.models.weighted import (AttemptLog, Ledger, SingleWriterLock, TrialStore,
                                               WeightedBudget, attempt_log_path,
                                               checkpoint_path, load_usage)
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

    plan = [(m, c, a) for m in clients for c in cases for a in arms_of(c)]
    random.Random(args.seed).shuffle(plan)
    print(f"exp_id={args.exp_id} cases={len(cases)} plan={len(plan)} "
          f"resume={args.resume} done={len(done)}", flush=True)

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
            # `prompt_tokens` is the prompt run_single actually built (payload + legend, and
            # the fixed instruction) for this exact request, so it is the design token count
            # for every arm; no arm is priced without the text the model was given.
            rec = {**t.__dict__, "trial_id": tid, "model": model, "case": c["id"],
                   "family": c["family"], "dataset": c["dataset"],
                   "category": f"{c['family']}|{c['kind']}",
                   "condition": arm, "target": c["target"],
                   "payload_tokens": t.prompt_tokens}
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
                       "max_tokens": args.max_tokens,
                       "arms": {c["id"]: list(arms_of(c)) for c in cases},
                       "hash": (ROOT / "datasets/e24b_protocol_hash.txt").read_text().strip(),
                       "ledger": ledger.summary() if args.mode == "live" else None},
            "trials": recs}, indent=1), encoding="utf-8")
        print(f"wrote {out} ({len(recs)} trials)")
        return 0
    finally:
        if lock is not None:
            lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
