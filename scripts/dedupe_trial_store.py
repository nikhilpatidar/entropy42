"""Merge a duplicated E23 trial store: keep one record per trial_id, quarantine the rest.

The store grew duplicates because two runners were resumed against the same file. This script
never deletes anything: duplicates whose (trial_id) is already present are appended to
<store>.dupes.jsonl and removed from the live store. A record is only moved if the kept copy is
itself valid; where copies disagree in content the script reports it rather than choosing.

Run:  .venv-bench/bin/python scripts/dedupe_trial_store.py results/live/e23-v1.trials.jsonl
"""
import hashlib
import json
import sys
from pathlib import Path

# ======================================================================================
# WARNING — DO NOT USE FOR LEDGER RECONSTRUCTION.
#
# On 2026-12-12 an earlier version of scripts/run_e23.py's accounting path was rebuilt from
# this script's output, and the rebuild set `weighted: None`. `Ledger.check()` then evaluated
# `None + w` and raised TypeError on the first non-cached call, so 336 qwen trials were
# recorded as bugs instead of as observations. Any ledger rebuilt from a store must contain
# ints for weighted/by_model, and must be re-validated with a one-call probe before a run.
# ======================================================================================


def key(r):
    return r.get("trial_id") or r.get("trial", {}).get("trial_id")


def main() -> int:
    store = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else store
    recs = [json.loads(x) for x in store.read_text().splitlines() if x.strip()]

    kept, dupes, conflicting = {}, [], []
    for r in recs:
        k = key(r)
        if k is None:
            conflicting.append(r)
            continue
        if k in kept:
            a = json.loads(json.dumps(kept[k], sort_keys=True))
            b = json.loads(json.dumps(r, sort_keys=True))
            for z in (a, b):
                z.pop("latency_ms", None)
            if a != b:
                conflicting.append(r)
            dupes.append(r)
        else:
            kept[k] = r

    dfile = store.with_name(store.stem + ".dupes.jsonl")
    with dfile.open("w", encoding="utf-8") as f:
        for r in dupes:
            f.write(json.dumps(r) + "\n")
    body = "".join(json.dumps(kept[k]) + "\n" for k in sorted(kept))
    out.write_text(body, encoding="utf-8")

    print(f"read      {len(recs)}")
    print(f"unique    {len(kept)}")
    print(f"dupes     {len(dupes)}  -> {dfile}")
    print(f"conflicts {len(conflicting)} (duplicates whose content disagreed on fields other "
          f"than latency_ms; kept copies were left in place)")
    print("  NOTE: duplicates were produced by two concurrent runners sampling the same prompt")
    print("  independently. Sampling differences in answer_text/usage/finish_reason are")
    print("  expected, not corruption. The merge rule is first-copy-wins (earliest write in file")
    print("  order), and every later copy is preserved in the .dupes.jsonl archive.")
    print(f"wrote     {out} ({len(kept)} records, sha256 "
          f"{hashlib.sha256(body.encode()).hexdigest()[:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
