"""Remove runner-written QuotaExhausted placeholder records from a trial store.

Those records are not observations: they were written when a session cap (not the provider)
stopped the run. They are archived to <store>.quota-placeholders.jsonl and removed so the
resume logic re-schedules the trials.
"""
import json
import sys
from pathlib import Path

store = Path(sys.argv[1])
lines = store.read_text().splitlines()
keep, dropped = [], []
for line in lines:
    if not line.strip():
        continue
    rec = json.loads(line)
    if (rec.get("error") or "").startswith("QuotaExhausted"):
        dropped.append(line)
    else:
        keep.append(line)
archive = store.with_suffix(".quota-placeholders.jsonl")
with archive.open("a") as fh:
    for line in dropped:
        fh.write(line + "\n")
tmp = store.with_suffix(".tmp")
tmp.write_text("\n".join(keep) + "\n")
tmp.replace(store)
print(f"kept {len(keep)}, archived {len(dropped)} placeholders to {archive}")