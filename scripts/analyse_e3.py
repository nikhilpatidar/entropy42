#!/usr/bin/env python
"""Analyse an E3 result file at the individual-question level.

    .venv/bin/python scripts/analyse_e3.py results/live/<file>.json [--show-errors]

Prints, per dataset and condition: accuracy over scored trials, parse failures, and for every
question a compact matrix of which conditions answered it correctly. Identifies:
* questions where some formats succeed and others fail (disagreements — the informative cases)
* questions no format got right (likely model limitation or bad ground truth)
* questions every format got right (no discriminative power)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--show-errors", action="store_true")
    ap.add_argument("--show-answers", action="store_true")
    args = ap.parse_args()
    data = json.loads(Path(args.path).read_text())
    trials = data["trials"]

    conds = sorted({t["condition"] for t in trials})
    datasets = sorted({t["dataset"] for t in trials})
    print(f"model: {data['config'].get('model')}  trials: {len(trials)}")
    print(f"ledger: {json.dumps(data['config'].get('ledger', {}))[:300]}\n")

    # condition x dataset accuracy
    print(f"{'condition':<16}" + "".join(f"{d[:14]:>15}" for d in datasets) + f"{'all':>8}")
    for c in conds:
        cells = []
        tot_ok = tot_n = 0
        for d in datasets:
            ts = [t for t in trials if t["condition"] == c and t["dataset"] == d and not t["error"]]
            ok = sum(1 for t in ts if t["correct"])
            tot_ok += ok
            tot_n += len(ts)
            cells.append(f"{ok}/{len(ts)}")
        acc = f"{tot_ok / tot_n:.3f}" if tot_n else "n/a"
        print(f"{c:<16}" + "".join(f"{x:>15}" for x in cells) + f"{acc:>8}")

    errs = [t for t in trials if t["error"]]
    print(f"\ninfrastructure errors: {len(errs)}")
    if args.show_errors:
        for t in errs[:20]:
            print(f"  {t['dataset']:<14}{t['condition']:<12}{t['error'][:100]}")

    # per-question matrices
    print("\n=== disagreements (some conditions right, some wrong) ===")
    by_q: dict[tuple[str, str], dict[str, bool | None]] = defaultdict(dict)
    for t in trials:
        by_q[(t["dataset"], t["question"])][t["condition"]] = (
            None if t["error"] else t["correct"])
    shown = 0
    for (ds, q), m in sorted(by_q.items()):
        vals = [v for v in m.values() if v is not None]
        if len(vals) < 2 or all(vals) or not any(vals):
            continue
        shown += 1
        print(f"\n[{ds}] {q}")
        print(f"  expected: {next(t['expected'] for t in trials if t['dataset']==ds and t['question']==q)}")
        for c in conds:
            if c not in m:
                continue
            mark = "n/a" if m[c] is None else ("OK " if m[c] else "WRONG")
            print(f"    {c:<16}{mark}")
        if args.show_answers:
            for t in trials:
                if t["dataset"] == ds and t["question"] == q and not t["correct"]:
                    print(f"      {t['condition']}: {t['answer_text'][:160]!r}")
    print(f"\n{shown} disagreeing questions")

    unan_wrong = [(k, m) for k, m in by_q.items()
                  if (v := [x for x in m.values() if x is not None]) and not any(v)]
    print(f"questions no format answered: {len(unan_wrong)}")
    for (ds, q), _ in unan_wrong[:10]:
        print(f"  [{ds}] {q}")

    unan_right = [k for k, m in by_q.items()
                  if (v := [x for x in m.values() if x is not None]) and all(v)]
    print(f"questions all formats answered: {len(unan_right)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())