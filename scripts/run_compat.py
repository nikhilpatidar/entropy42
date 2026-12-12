#!/usr/bin/env python
"""Minimal compatibility probe for the models selected for the initial study.

One short call per model. Records acceptance, schema validity, usage reporting, truncation and
latency. Writes results/live/compat-<stamp>.json. Never retries a model twice.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.models.openai_compat import OpenAIClient  # noqa: E402
from entropy42.models.weighted import (  # noqa: E402
    Ledger,
    QuotaExhausted,
    WeightedBudget,
    checkpoint_path,
    weight_of,
)

MODELS = ["deepseek-v4.1-flash-1017", "claude-sonnet-5-5", "qwen3.8-flash",
          "glm-5.3-flash", "MiniMax-M3.1-Flash"]
OUT = Path(__file__).resolve().parents[1] / "results" / "live"


def main() -> int:
    budget = WeightedBudget.from_file("configs/eval_budget_v4.json")
    ledger = Ledger(budget, ckpt=checkpoint_path("compat-v4"))
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for model in MODELS:
        row = {"model": model, "weight": weight_of(model), "ok": False}
        client = OpenAIClient(model=model, ledger=ledger)
        t0 = time.perf_counter()
        try:
            r = client.complete("Reply with exactly: OK", max_tokens=16)
            row.update({
                "ok": True,
                "text": r.text[:80],
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "finish": r.meta.get("finish_reason"),
                "usage_reported": r.meta.get("usage_reported"),
                "latency_ms": round(r.latency_ms),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000),
            })
        except QuotaExhausted as exc:
            row["error"] = f"quota: {exc}"
            rows.append(row)
            break
        except Exception as exc:  # noqa: BLE001 - recorded per model
            row["error"] = f"{type(exc).__name__}: {exc}"[:300]
            row["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))
    path = OUT / f"compat-{time.strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps({"rows": rows, "ledger": ledger.summary()}, indent=1))
    print("wrote", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())