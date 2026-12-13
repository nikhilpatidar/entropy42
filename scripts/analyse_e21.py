"""Analyse the E21 scaling results (JSON produced by run_e21.py, or its trial store)."""
import collections
import json
import statistics
import sys
from pathlib import Path

p = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if p and p.suffix == ".jsonl":
    recs = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
    rows = [{"trial": r, "model": r["model"],
             "spec": {k: r[k] for k in ("n", "density", "n_exc", "flavour", "spec")}}
            for r in recs]
else:
    data = json.loads(Path(sys.argv[1]).read_text()) if p else None
    rows = data["trials"]

CONDS = ["json", "csv", "toon", "onto", "cic"]


def e2e(t):
    return bool(t["correct"]) and not t.get("error") and not t.get("truncated")


print(f"{len(rows)} trials")
by = collections.defaultdict(list)
for r in rows:
    by[(r["spec"]["n"], r["spec"]["flavour"], r["trial"]["condition"])].append(r["trial"])

print(f"\n{'n':>6} {'flavour':<12} {'cond':<7} {'n':>4} {'e2e':>6} {'prompt':>8} {'tok/succ':>9}")
for key in sorted(by, key=lambda k: (k[2], k[0], k[1])):
    ts = by[key]
    succ = [t for t in ts if e2e(t)]
    tok = (statistics.mean([t["input_tokens"] + t["output_tokens"] for t in succ])
           if succ else float("nan"))
    print(f"{key[0]:>6} {key[1]:<12} {key[2]:<7} {len(ts):>4} "
          f"{len(succ) / len(ts):>6.2f} {statistics.mean([t['prompt_tokens'] for t in ts]):>8.0f} "
          f"{tok:>9.0f}")

print("\nDensity effect (favourable, all sizes pooled, e2e rate):")
dens = sorted({r["spec"]["density"] for r in rows})
for d in dens:
    cells = []
    for c in CONDS:
        sub = [r["trial"] for r in rows
               if r["spec"]["flavour"] == "favourable" and r["spec"]["density"] == d
               and r["trial"]["condition"] == c]
        cells.append(f"{c}={sum(e2e(t) for t in sub)}/{len(sub)}" if sub else "")
    print(f"  d={d:<6} " + " ".join(cells))
