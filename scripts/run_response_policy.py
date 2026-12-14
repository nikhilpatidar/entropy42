#!/usr/bin/env python
"""Run the response-policy evaluation.

    # plumbing check only; writes to results/mock/ and is NOT evaluation evidence
    .venv/bin/python scripts/run_response_policy.py --mode mock --exp-id rp-mock

    # live; refuses without an explicit --exp-id and a confirmed budget file
    .venv/bin/python scripts/run_response_policy.py --mode live --exp-id rp-v1 [--resume]

Safety mirrors scripts/run_e24_selector.py exactly:

* The trial store, attempt log, ledger and single-writer lock all come from
  ``entropy42.models.weighted``. No parallel accounting is invented.
* The run stops cleanly on ``QuotaExhausted`` / ``PreRequestError`` (a budget stop is not an
  observation), re-raised by the harness and caught here to break the loop.
* ``--mode live`` refuses to start without an explicit ``--exp-id``; ``--mode mock`` is the
  default and touches no network.
* ``cached_input_tokens`` is recorded per trial from the response meta.
* The plan is shuffled with a fixed seed so ordering and time-of-day do not align with a policy.
* ``--resume`` skips trials already in the store, so an interrupted run does not re-spend.

Each trial records: policy, representation, reasoning_chars, finish_reason and usage.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from entropy42.codecs.base import EncodeResult
from entropy42.models.base import PreRequestError
from entropy42.models.weighted import QuotaExhausted
from entropy42.protocol import (
    PROTOCOL_VERSION,
    protocol_hash,
)
from entropy42.tokenizers import get_counter

# The representations every policy is applied to identically (registry strict variants).
REPS = ("json", "csv", "offu_v2", "toon", "row_template", "group_defaults")
PROMPT_STYLE = "rp-v1"


def _stored_encode(case: dict, rep: str) -> EncodeResult:
    """The exact payload+legend the builder verified for this (case, representation).

    The case file already carries each representation's byte-exact payload, so the runner uses
    it directly instead of re-deriving a document. That guarantees the transmitted prompt is
    identical to the one the builder round-trip-verified, and removes any dependence on a
    decode/re-encode round-trip at run time.
    """
    p = case["payloads"][rep]
    return EncodeResult(payload=p["text"], legend=p["legend"])


def _trial_record(
    client, model, case, policy, rep, enc, counter, max_tokens
) -> dict:
    """Build the prompt for one (case, policy, representation) and record one trial.

    Kept inline rather than reusing comprehension.run_single so the policy template and the
    recorded fields (policy, representation, reasoning_chars) are explicit and this runner
    does not depend on the historical single-question path.
    """
    from entropy42.evaluators.scoring import score

    if policy == "historical":
        from entropy42.prompt import assemble_prompt

        prompt = assemble_prompt(enc.payload, enc.legend, case["question"])
    else:
        from entropy42.protocol import render

        prompt = render(policy, enc.payload, enc.legend, case["question"])
    prompt_tokens = counter.count(prompt)
    t0 = time.perf_counter()
    base = {
        "trial_id": f"{model}|{case['id']}|{policy}|{rep}",
        "model": model,
        "case": case["id"],
        "family": case["family"],
        "dataset": case.get("dataset") or case.get("provenance", {}).get("dataset", case["family"]),
        "provenance": (case.get("provenance") or {}).get("dataset", case["family"]),
        "policy": policy,
        "representation": rep,
        "question": case["question"],
        "expected": case["answer"],
        "kind": case["kind"],
        "category": f"{case['family']}|{case['kind']}",
        "train_family": rep in ("row_template", "group_defaults"),
    }
    try:
        resp = client.complete(prompt, max_tokens=max_tokens)
    except (QuotaExhausted, PreRequestError):
        raise
    except Exception as exc:  # an HTTP/schema failure is an observation, not a budget stop
        latency = round((time.perf_counter() - t0) * 1000, 2)
        return {
            **base,
            "answer_text": "",
            "correct": False,
            "parse_failure": True,
            "prompt_tokens": prompt_tokens,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_input_tokens": 0,
            "reasoning_chars": 0,
            "finish_reason": None,
            "truncated": False,
            "latency_ms": latency,
            "error": f"{type(exc).__name__}: {exc}",
            "meta": {"exception": type(exc).__name__},
        }
    latency = round((time.perf_counter() - t0) * 1000, 2)
    meta = dict(getattr(resp, "meta", {}) or {})
    s = score(case["kind"], case["answer"], resp.text)
    return {
        **base,
        "answer_text": resp.text[:4000],
        "correct": s.correct,
        "parse_failure": s.parse_failure,
        "prompt_tokens": prompt_tokens,
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
        "cached_input_tokens": int(meta.get("cached_input_tokens", 0) or 0),
        "reasoning_chars": int(meta.get("reasoning_chars", 0) or 0),
        "finish_reason": meta.get("finish_reason"),
        "truncated": bool(meta.get("truncated", False)),
        "latency_ms": latency,
        "error": "",
        "meta": meta,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "live"], default="mock")
    ap.add_argument("--cases", default=str(ROOT / "datasets" / "response_policy_cases.json"))
    ap.add_argument("--budget", default="configs/prepaid_research.json")
    ap.add_argument("--models", default="deepseek-v4.1-flash-1017,Anthropic")
    ap.add_argument("--policies", default="p1-answer-only")
    ap.add_argument("--reps", default=",".join(REPS))
    ap.add_argument("--prompt-style", default="response-policy", choices=["response-policy", "historical"],
                    help="response-policy uses the rp-v1 templates; historical uses entropy42.prompt")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--seed", type=int, default=3141)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--exp-id", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default="results/live")
    args = ap.parse_args()

    policies = tuple(p.strip() for p in args.policies.split(",") if p.strip())
    reps = tuple(r.strip() for r in args.reps.split(",") if r.strip())
    models = tuple(m.strip() for m in args.models.split(",") if m.strip())

    if args.mode == "live" and not args.exp_id:
        print("refusing: --mode live requires an explicit --exp-id", file=sys.stderr)
        return 2
    if not args.exp_id:
        args.exp_id = "rp-mock" if args.mode == "mock" else ""
    if not args.exp_id:
        print("refusing: an --exp-id is required", file=sys.stderr)
        return 2

    counter = get_counter("cl100k")
    cases = json.loads(Path(args.cases).read_text())
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        raise SystemExit("no cases")

    # The builder already round-trip-verified every stored payload. Here we only confirm the
    # stored payloads are present for every requested representation, so a typo in --reps fails
    # before any request rather than as a KeyError mid-run.
    # A representation a codec cannot encode (TOON refuses some real schemas) is simply absent
    # for that case: skip it for that case, never skip the case, and report the count.
    unavailable = collections.Counter()
    plan_cases = []
    for c in cases:
        have = [rep for rep in reps if rep in c["payloads"]]
        for rep in reps:
            if rep not in c["payloads"]:
                unavailable[rep] += 1
        plan_cases.append((c, have))
    if unavailable:
        print(f"representations unavailable on some cases: {dict(unavailable)}", file=sys.stderr)

    ledger = None
    store = None
    done: dict[str, dict] = {}
    clients: dict[str, object] = {}
    lock = None
    if args.mode == "live":
        from entropy42.models.openai_compat import OpenAIClient
        from entropy42.models.weighted import (
            AttemptLog,
            Ledger,
            SingleWriterLock,
            TrialStore,
            WeightedBudget,
            attempt_log_path,
            checkpoint_path,
            load_usage,
        )

        budget = WeightedBudget.from_file(str(ROOT / args.budget))
        usage = load_usage(args.exp_id) if args.resume else None
        ledger = Ledger(
            budget,
            usage=usage,
            ckpt=checkpoint_path(args.exp_id),
            attempt_log=AttemptLog(attempt_log_path(args.exp_id)),
            exp_id=args.exp_id,
        )
        store = TrialStore(ROOT / f"results/live/{args.exp_id}.trials.jsonl")
        done = store.load() if args.resume else {}
        for m in models:
            clients[m] = OpenAIClient(model=m, ledger=ledger)
        lock = SingleWriterLock(ROOT / f"results/live/checkpoints/{args.exp_id}.lock")
    else:
        from entropy42.models.mock import MockClient

        for m in models:
            clients[m] = MockClient(wrong_answer="0")

    # Plan: every (model, case, representation, policy). Shuffled with a fixed seed.
    plan = [(m, c, rep, pol) for m in models for c, have in plan_cases for rep in have
            for pol in policies]
    random.Random(args.seed).shuffle(plan)
    print(
        f"exp_id={args.exp_id} mode={args.mode} cases={len(cases)} policies={list(policies)} "
        f"reps={list(reps)} models={list(models)} plan={len(plan)} resume={args.resume} "
        f"done={len(done)}",
        flush=True,
    )

    try:
        if lock is not None:
            lock.acquire()
        mem: list[dict] = []
        n_new = 0
        for model, c, rep, pol in plan:
            tid = f"{model}|{c['id']}|{pol}|{rep}"
            if tid in done:
                continue
            enc = _stored_encode(c, rep)
            try:
                rec = _trial_record(
                    clients[model], model, c, pol, rep, enc, counter, args.max_tokens
                )
            except (QuotaExhausted, PreRequestError) as exc:
                print(f"stopping cleanly: {exc}", file=sys.stderr)
                break
            mem.append(rec)
            if store is not None:
                store.append(rec)
            n_new += 1
            if n_new % 20 == 0:
                print(f"  {n_new} trials", flush=True)

        recs = list(store.load().values()) if store is not None else mem
        # Mock runs default to results/mock (plumbing evidence is kept out of results/live),
        # but --out-dir is honoured when given so a test or user can redirect the artefact.
        if args.out_dir != "results/live":
            out_dir = Path(args.out_dir)
            if not out_dir.is_absolute():
                out_dir = ROOT / out_dir
        elif args.mode == "mock":
            out_dir = ROOT / "results/mock"
        else:
            out_dir = ROOT / args.out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{time.strftime('%Y%m%dT%H%M%S')}-{args.exp_id}.json"
        out.write_text(
            json.dumps(
                {
                    "mode": args.mode,
                    "config": {
                        "models": list(models),
                        "policies": list(policies),
                        "reps": list(reps),
                        "max_tokens": args.max_tokens,
                        "protocol_version": PROTOCOL_VERSION,
                        "protocol_hash": protocol_hash(cases),
                        "case_hash": protocol_hash(cases),
                        "shuffle_seed": args.seed,
                        "ledger": ledger.summary() if args.mode == "live" else None,
                    },
                    "trials": recs,
                },
                indent=1,
            ),
            encoding="utf-8",
        )
        print(f"wrote {out} ({len(recs)} trials)")
        if args.mode == "mock":
            print("MODE=MOCK: plumbing only; NOT response-policy evidence.", flush=True)
        return 0
    finally:
        if lock is not None:
            lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
