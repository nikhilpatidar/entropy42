"""Prepare the publishable research artifacts.

The full laboratory stays in the working tree. This script builds ``results/public/``, which
is what the repository tracks:

* the authoritative trial stores (``*.trials.jsonl``) for E20, E21, E22, E23, E24-A, E24-B
  and the selector evaluation, by default **compacted** to prompt/usage/outcome fields with
  the free-text answer removed (answers can exceed 3,000 characters each and add megabytes
  for no analytical purpose);
* the three attempt logs (E24-A, E24-B, the selector) — these are the billing records;
* the reconciled E24-B record set;
* the experiment protocol hashes;
* nothing else: no API response cache, no debug dumps, no checkpoints (they re-state budget
  configuration), no ad-hoc run dumps, no mock results, no archives.

``--full`` copies the trial stores verbatim instead of compacting them. Either way the file
name, row count and every usage field are preserved.

Usage:
    .venv/bin/python scripts/sanitize_artifacts.py [--full]
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "public"

STORES = [
    "e20-main-v1", "e21-v1", "e22-v1", "e23-v1", "e24a-v1", "e24b-v1", "e24sel-v1",
    # response-policy comparison and the frozen-codec out-of-distribution evaluation
    "rp-v1", "rp-v1-p0", "rp-rrt", "ood-v1",
]
ATTEMPTS = ["e24a-v1", "e24b-v1", "e24sel-v1", "rp-v1", "rp-v1-p0", "rp-rrt", "ood-v1"]

# Fields kept when compacting a trial record. Everything needed to recompute every number in
# the reports; the free-text model answer and the schema-error dump are not.
KEEP = (
    "trial_id", "model", "case", "family", "category", "dataset", "condition", "arm_label",
    "target", "kind", "expected", "correct", "parse_failure", "usage_reported", "prompt_tokens",
    "cached_input_tokens", "input_tokens", "output_tokens", "latency_ms", "tool_calls",
    "truncated", "error", "payload_tokens", "reporting_regime",
    # response-policy and frozen-codec runs record these instead of a pre-joined condition
    "policy", "representation", "train_family", "reasoning_chars", "provenance",
)


def main() -> int:
    full = "--full" in sys.argv
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "trial_stores").mkdir(parents=True)
    (OUT / "attempt_logs").mkdir(parents=True)

    n_rows = 0
    for name in STORES:
        src = ROOT / "results" / "live" / f"{name}.trials.jsonl"
        if not src.exists():
            print(f"missing {src}")
            continue
        dst = OUT / "trial_stores" / f"{name}.trials.jsonl"
        if full:
            shutil.copy2(src, dst)
        else:
            with src.open() as fh, dst.open("w", encoding="utf-8") as out:
                for line in fh:
                    if not line.strip():
                        continue
                    rec = json.loads(line)
                    meta = rec.get("meta") or {}
                    if meta.get("usage_reported") is not None:
                        rec["usage_reported"] = meta["usage_reported"]
                    rec.pop("answer_text", None)
                    rec.pop("question", None)
                    rec.pop("meta", None)
                    kept = {k: rec[k] for k in KEEP if k in rec}
                    out.write(json.dumps(kept, ensure_ascii=False) + "\n")
        n_rows += sum(1 for _ in dst.open())
        print(f"  {name}: {sum(1 for _ in dst.open()):5d} rows  {dst.stat().st_size/1024:8.0f} KiB")

    for name in ATTEMPTS:
        src = ROOT / "results" / "live" / "attempts" / f"{name}.attempts.jsonl"
        if src.exists():
            shutil.copy2(src, OUT / "attempt_logs" / src.name)
            print(f"  attempt log {name}: {src.stat().st_size/1024:.0f} KiB")

    rec = ROOT / "results" / "e24b_reconciled.json"
    if rec.exists():
        data = json.loads(rec.read_text())
        slim = {
            "question_drift": data["question_drift"],
            "prompt_variants": data["prompt_variants"],
            "recording_regimes": data["recording_regimes"],
            "cache_hits": data["cache_hits"],
            "payload_token_mismatch": data["payload_token_mismatch"],
            "trials": [
                {k: t[k] for k in ("trial_id", "prompt_variant", "reporting_regime",
                                   "prompt_tokens_recon") if k in t}
                for t in data["trials"]
            ],
        }
        (OUT / "e24b_reconciled.json").write_text(json.dumps(slim, indent=1), encoding="utf-8")

    for h in sorted((ROOT / "datasets").glob("*_protocol_hash.txt")):
        (OUT / "protocol_hashes").mkdir(exist_ok=True)
        shutil.copy2(h, OUT / "protocol_hashes" / h.name)
    (OUT / "protocol_hashes").mkdir(exist_ok=True)
    for extra in ("e24_selector_protocol_hash.txt",):
        src = ROOT / "datasets" / extra
        if src.exists():
            shutil.copy2(src, OUT / "protocol_hashes" / src.name)

    (OUT / "README.md").write_text(
        "# Published research artifacts\n\n"
        "Regenerated by `scripts/sanitize_artifacts.py` from the laboratory trial stores. "
        "Trial stores are compacted: every usage, outcome and design field is kept, the "
        "free-text model answer is removed. Attempt logs are the billing records and are "
        "copied verbatim. No API cache, checkpoints, debug dumps or mock results are "
        "included.\n", encoding="utf-8")
    print(f"\nwrote {OUT}: {n_rows} trial rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
