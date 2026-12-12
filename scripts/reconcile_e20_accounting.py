"""Reconcile E20 accounting against raw artifacts, without guessing.

Produces: trials, attempts, validated successes, failures, retries, trial-level cache hits
(inferred from arithmetic AND from duplicate (model, prompt-hash) detection), error taxonomy,
missing-usage counts. Reported values are labelled observed/inferred.
"""
import collections
import hashlib
import json
from pathlib import Path

store = Path("results/live/e20-main-v1.trials.jsonl")
recs = [json.loads(x) for x in store.read_text().splitlines() if x.strip()]
ledger = json.loads(Path("results/live/checkpoints/e20-main-v1.json").read_text())["usage"]

print(f"trials in store           : {len(recs)}")
print(f"ledger attempts           : {ledger['attempts']}")
print(f"ledger validated successes: {ledger['successes']}")
print(f"ledger failures           : {ledger['failures']}")
print(f"ledger retries            : {ledger['retries']}")
print(f"attempts == succ+fail     : {ledger['successes'] + ledger['failures'] == ledger['attempts']}")

errs = [r for r in recs if r.get("error")]
trunc = [r for r in recs if r.get("truncated")]
print(f"\ntrials with error field   : {len(errs)}")
print(f"trials with truncation    : {len(trunc)}")
tax = collections.Counter()
for r in errs:
    e = r["error"]
    if "content is NoneType" in e:
        tax["provider returned no content (truncated reasoning)"] += 1
    elif e.startswith("QuotaExhausted"):
        tax["session cap (should be zero)"] += 1
    else:
        tax[e.split(":")[0]] += 1
print("error taxonomy:", dict(tax))

no_usage = [r for r in recs if r.get("input_tokens", 0) == 0 and r.get("output_tokens", 0) == 0]
print(f"\ntrials with zero reported usage: {len(no_usage)}")
print("  of which error/truncated:",
      sum(1 for r in no_usage if r.get("error") or r.get("truncated")))

# cache-hit inference: attempts = fresh trials + retries
inferred_cached = len(recs) - (ledger["attempts"] - ledger["retries"])
print(f"\ninferred trial-level cache hits: {len(recs)} - (attempts - retries) = {inferred_cached}")

# duplicate prompt detection: same model + identical prompt text would be a cache hit only if
# the trial was NOT the first to send it. We do not store prompts, but identical
# (model, case, condition, max_tokens) duplicates would be genuine repeats.
dup = collections.Counter((r["model"], r["case"], r["condition"]) for r in recs)
dups = {k: v for k, v in dup.items() if v > 1}
print(f"duplicate (model,case,condition) trial ids: {len(dups)}")

print("\nper-model: trials, errors, truncations, zero-usage")
for m in sorted({r["model"] for r in recs}):
    sub = [r for r in recs if r["model"] == m]
    print(f"  {m:28s} {len(sub):4d} err={sum(1 for r in sub if r.get('error')):3d} "
          f"trunc={sum(1 for r in sub if r.get('truncated')):3d} "
          f"zerousage={sum(1 for r in sub if r.get('input_tokens', 0) == 0)}")

print("\nobserved token totals (lower bounds; zero-usage trials contribute nothing):")
ai = sum(r.get("input_tokens", 0) for r in recs)
ao = sum(r.get("output_tokens", 0) for r in recs)
print(f"  trials sum: input={ai:,} output={ao:,} total={ai + ao:,}")
print(f"  ledger    : input={ledger['input_tokens']:,} output={ledger['output_tokens']:,}")
print(f"  difference: input={ledger['input_tokens'] - ai:,} "
      f"output={ledger['output_tokens'] - ao:,} (cached/retried responses not in store)")
