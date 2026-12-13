"""Reconstruct or repair a weighted-ledger checkpoint.

Two modes, in order of preference:

1. **Attempt log present** (``results/live/attempts/<exp>.attempts.jsonl``): rebuild the
   usage counters from the immutable attempt log. This is the only supported reconstruction:
   the log records every attempt before it is sent, including retries and duplicates.
2. **No attempt log** (all experiments before Phase IX): validate the checkpoint. If the only
   defect is a historical ``null`` weighted total, replace it with a documented *lower bound*
   (``attempts × 2``, the smallest weight any usable relay model carries) and flag it
   ``weighted_is_lower_bound: true``. The original value is moved to ``ledger_repairs`` so
   nothing is silently rewritten. A null is never turned into a plausible-looking exact value.

The observation store is never read or modified here; deduplication is an analysis concern.

Usage:
  .venv-bench/bin/python scripts/reconstruct_ledger.py --exp-id e23-v1
  .venv-bench/bin/python scripts/reconstruct_ledger.py --exp-id e23-v1 --write
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.models.weighted import (  # noqa: E402
    AttemptLog,
    LedgerIntegrityError,
    Usage,
    _validate_usage_dict,
    attempt_log_path,
    checkpoint_path,
)


def repair_history(usage: dict) -> tuple[dict, list[dict]]:
    """Replace invalid historical entries with flagged lower bounds. Returns (usage, repairs)."""
    repairs: list[dict] = []
    for i, h in enumerate(usage.get("history", []) or []):
        if not isinstance(h, dict):
            continue
        for k in ("attempts", "weighted"):
            if h.get(k) is None:
                if k == "attempts":
                    raise LedgerIntegrityError(
                        f"history[{i}].attempts is null and cannot be bounded")
                lb = int(h.get("attempts") or 0) * 2
                repairs.append({"field": f"history[{i}].weighted", "original": None,
                                "replacement": lb, "reason": "lower bound, attempts × 2"})
                h[k] = lb
                h["weighted_is_lower_bound"] = True
    return usage, repairs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp-id", required=True)
    ap.add_argument("--attempt-log", default="")
    ap.add_argument("--checkpoint", default="")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    ckpt = Path(args.checkpoint) if args.checkpoint else checkpoint_path(args.exp_id)
    alog = Path(args.attempt_log) if args.attempt_log else attempt_log_path(args.exp_id)
    data = json.loads(ckpt.read_text()) if ckpt.exists() else {"usage": {}, "budget": {}}

    if alog.exists() and alog.stat().st_size:
        u = AttemptLog(alog).reconstruct(day=data.get("usage", {}).get("day"))
        rebuilt = u.to_dict()
        print(f"reconstructed from {alog}")
        print(json.dumps(rebuilt, indent=1))
        out = {**data, "usage": rebuilt,
               "reconstruction": {"source": str(alog), "method": "attempt-log"}}
    else:
        usage = dict(data.get("usage", {}))
        print(f"no attempt log at {alog}; validating {ckpt}")
        try:
            _validate_usage_dict(usage)
            print("checkpoint is valid; nothing to do")
            return 0
        except LedgerIntegrityError as exc:
            print(f"invalid: {exc}")
        usage, repairs = repair_history(usage)
        _validate_usage_dict(usage)  # must be valid after the repair
        print(f"applied {len(repairs)} repair(s):")
        for r in repairs:
            print(f"  {r['field']}: {r['original']!r} -> {r['replacement']} ({r['reason']})")
        out = {**data, "usage": usage,
               "ledger_repairs": repairs + list(data.get("ledger_repairs", []))}

    if args.write:
        ckpt.parent.mkdir(parents=True, exist_ok=True)
        ckpt.write_text(json.dumps(out, indent=1))
        print(f"wrote {ckpt}")
    else:
        print("dry run; pass --write to persist")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
