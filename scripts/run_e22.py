#!/usr/bin/env python
"""Run E22 controlled primitive interventions live.

Each case has two payloads identical except one column's encoding. Both are sent under the same
legend, question and max_tokens, in randomized order, to the same models.

  .venv-bench/bin/python scripts/run_e22.py --models deepseek-v4.1-flash-1017,qwen3.8-flash \
      --exp-id e22-v1 --out-dir results/live [--resume]
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs.base import EncodeResult  # noqa: E402
from entropy42.codecs.cic import CIC_LEGEND  # noqa: E402
from entropy42.datasets.synthetic import Dataset  # noqa: E402
from entropy42.evaluators.comprehension import Condition, run_single  # noqa: E402
from entropy42.models.weighted import load_usage  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="live")
    ap.add_argument("--cases", default="datasets/e22_interventions.json")
    ap.add_argument("--budget", default="configs/prepaid_research.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017,qwen3.8-flash")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--seed", type=int, default=2033)
    ap.add_argument("--exp-id", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default="results/live")
    args = ap.parse_args()

    counter = get_counter("cl100k")
    cases = json.loads(Path(args.cases).read_text())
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
        exp_id = args.exp_id or f"e22-{time.strftime('%Y%m%d')}"
        usage = load_usage(exp_id) if args.resume else None
        ledger = Ledger(budget, usage=usage, ckpt=checkpoint_path(exp_id))
        store = TrialStore(Path(f"results/live/{exp_id}.trials.jsonl"))
        done = store.load() if args.resume else {}
        print(f"exp_id={exp_id} cases={len(cases)} resume={args.resume} done={len(done)}")
        for m in args.models.split(","):
            clients[m.strip()] = OpenAIClient(model=m.strip(), ledger=ledger)
    else:
        from entropy42.models.mock import MockClient
        for m in args.models.split(","):
            clients[m.strip()] = MockClient(wrong_answer="0")

    plan = []
    for c in cases:
        # the table itself is needed only as provenance; the payload is precomputed
        for variant in ("implicit", "explicit"):
            plan.append((c, variant))
    rng = random.Random(args.seed)
    rng.shuffle(plan)

    stopped = False
    n_new = 0
    mem = []
    for model, client in clients.items():
        if stopped:
            break
        for c, variant in plan:
            tid = f"{model}|{c['id']}|{variant}"
            if tid in done:
                continue

            class Q:
                q = c["question"]
                answer = c["answer"]
                kind = c["qkind"]

            payload = c[f"payload_{variant}"]
            enc = EncodeResult(payload=payload, legend=CIC_LEGEND)
            ds = Dataset(c["family"], "", [], [])
            try:
                t = run_single(client, ds, Condition("cic", "cic"), Q, counter, enc,
                               max_tokens=args.max_tokens)
            except QuotaExhausted as exc:
                print(f"stopping cleanly: {exc}", file=sys.stderr)
                stopped = True
                break
            if store is not None:
                store.append({**t.__dict__, "trial_id": tid, "model": model, "case": c["id"],
                              "kind": c["kind"], "variant": variant, "mode": c["mode"],
                              "prompt_tokens": counter.count(payload)})
            mem.append({"trial_id": tid, "model": model, "case": c["id"], "kind": c["kind"],
                        "variant": variant, "mode": c["mode"],
                        "prompt_tokens": counter.count(payload), **t.__dict__})
            n_new += 1
            if n_new % 20 == 0:
                print(f"  {n_new} trials attempts={ledger.usage.attempts if ledger else 0}",
                      flush=True)

    recs = list(store.load().values()) if store is not None else mem
    Path(args.out_dir).mkdir(parents=True, exist_ok=True)
    out = Path(args.out_dir) / f"{time.strftime('%Y%m%dT%H%M%S')}-e22.json"
    out.write_text(json.dumps({"config": {"models": list(clients), "max_tokens": args.max_tokens,
                                          "ledger": ledger.summary() if ledger else None},
                               "trials": recs}, indent=1), encoding="utf-8")
    print(f"wrote {out} ({len(recs)} trials)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
