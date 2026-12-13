#!/usr/bin/env python
"""Provider input-token overhead calibration.

Sends prompts of increasing size and compares provider-reported input tokens with the local
tiktoken estimate. A linear fit gives fixed and variable overhead. Measures reported usage only;
makes no claims about hidden provider prompts.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.models.openai_compat import OpenAIClient
from entropy42.models.weighted import Ledger, WeightedBudget, checkpoint_path
from entropy42.tokenizers import get_counter

OUT = Path(__file__).resolve().parents[1] / "results" / "live"
SIZES = [10, 200, 1000, 4000, 8000, 16000]
FILLER = "alpha beta gamma delta epsilon zeta eta theta "  # repeated words


def prompt_of(n_chars: int) -> str:
    body = (FILLER * (n_chars // len(FILLER) + 2))[:n_chars]
    return "Reply with exactly: OK\n\n" + body


def main() -> int:
    budget = WeightedBudget.from_file("configs/eval_budget_v5.json")
    ledger = Ledger(budget, ckpt=checkpoint_path("calib-overhead-v5"))
    counter = get_counter("cl100k")
    rows = []
    for model in ("deepseek-v4.1-flash-1017", "qwen3.8-flash"):
        client = OpenAIClient(model=model, ledger=ledger)
        for n in SIZES:
            p = prompt_of(n)
            local = counter.count(p)
            try:
                r = client.complete(p, max_tokens=8)
                rows.append({"model": model, "chars": n, "local_tokens": local,
                             "provider_input": r.input_tokens,
                             "overhead": r.input_tokens - local,
                             "ratio": round(r.input_tokens / max(local, 1), 3)})
            except Exception as exc:  # noqa: BLE001
                rows.append({"model": model, "chars": n, "local_tokens": local,
                             "error": f"{type(exc).__name__}: {exc}"[:150]})
            print(json.dumps(rows[-1]))
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"calib-overhead-{time.strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps({"rows": rows, "ledger": ledger.summary()}, indent=1))
    print("wrote", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())