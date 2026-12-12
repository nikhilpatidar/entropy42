#!/usr/bin/env python
"""Output-budget calibration on the prompts that previously returned null content.

Rebuilds the exact prompts for the Phase IV null trials and calls the primary model at several
output budgets. Records finish_reason, usage, message shape, reasoning length and content
length so nulls can be classified rather than assumed to be infrastructure failures.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.datasets import bank_marketing, build
from entropy42.evaluators.comprehension import (
    Condition, assemble_prompt, encode_for_condition,
)
from entropy42.models.openai_compat import OpenAIClient
from entropy42.models.weighted import (
    Ledger, WeightedBudget, checkpoint_path, weight_of,
)
from entropy42.tokenizers import get_counter

OUT = Path(__file__).resolve().parents[1] / "results" / "live"
BUDGETS = [220, 512, 1024, 2048]
MODEL = "deepseek-v4.1-flash-1017"

CASES = [
    ("users_defaults", "offu_nolegend", "What is the plan of user 10?"),
    ("cat_lookup", "offu_nolegend", "What is the score of id 31?"),
    ("bank_marketing", "offu_nolegend", "How many rows have pdays = 999?"),
    ("event_log", "delta", "How many status runs"),
]


def build_ds(name: str):
    if name == "users_defaults":
        return build("users_defaults", n=60, n_exc=3)
    if name == "event_log":
        return build("event_log", n=60)
    if name == "cat_lookup":
        return build("cat_lookup", n=60)
    if name == "bank_marketing":
        return bank_marketing.load(n=30)
    raise KeyError(name)


def cond_for(name: str) -> Condition:
    return {"offu_nolegend": Condition("offu_nolegend", "offu", use_legend=False),
            "delta": Condition("delta", "delta")}[name]


def main() -> int:
    budget = WeightedBudget.from_file("configs/eval_budget_v5.json")
    ledger = Ledger(budget, ckpt=checkpoint_path("calib-tokens-v5"))
    client = OpenAIClient(model=MODEL, ledger=ledger)
    counter = get_counter("cl100k")
    rows = []
    for ds_name, cond_name, question in CASES:
        ds = build_ds(ds_name)
        q = next(q for q in ds.queries if question in q.q)
        enc = encode_for_condition(ds.doc, cond_for(cond_name), counter)
        prompt = assemble_prompt(enc.payload, "", q.q)
        est = counter.count(prompt)
        for max_tokens in BUDGETS:
            rec = {"dataset": ds_name, "condition": cond_name,
                   "question": q.q[:60], "max_tokens": max_tokens,
                   "local_tokens": est}
            try:
                r = client.complete(prompt, max_tokens=max_tokens)
                rec.update({
                    "ok": True, "content_chars": len(r.text),
                    "answer": r.text[-120:],
                    "finish": r.meta.get("finish_reason"),
                    "reasoning_chars": r.meta.get("reasoning_chars"),
                    "message_keys": r.meta.get("message_keys"),
                    "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens,
                    "latency_ms": round(r.latency_ms),
                })
            except Exception as exc:  # noqa: BLE001 - classification target
                rec.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]})
            rows.append(rec)
            print(json.dumps({k: rec.get(k) for k in ("max_tokens", "ok", "finish",
                                                  "content_chars", "reasoning_chars",
                                                  "output_tokens")}, default=str))
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"calib-tokens-{time.strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps({"rows": rows, "ledger": ledger.summary()}, indent=1))
    print("wrote", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())