"""Classify failure mechanisms in the live E20 trial store.

For every wrong/errored/truncated trial we infer a mechanism from the response text and the
question, then compare the same case under other representations to separate shared task
errors from representation-specific disadvantage.

Classification is heuristic and stated as such; raw replies remain in the trial store.
"""
import collections
import json
import re
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e20-main-v1.trials.jsonl")
recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
by_case = collections.defaultdict(dict)
for r in recs:
    by_case[(r["model"], r["case"])].setdefault(r["condition"], []).append(r)


def ok(r):
    return r["correct"] and not r.get("error") and not r.get("truncated")


def classify(r):
    if r.get("error"):
        return "infrastructure_error(truncated_reasoning)"
    if r.get("truncated"):
        return "truncation"
    if r.get("parse_failure"):
        return "parse_failure"
    cat = r["category"]
    txt = r["answer_text"]
    if cat == "counting":
        return "count_error(RLE/count-value association or scan)"
    if cat == "delta_reconstruction":
        return "delta/sequence reconstruction"
    if cat == "aggregation":
        return "aggregation arithmetic"
    if cat == "cross_column":
        return "cross-column reference"
    if cat in ("default_exception", "exception_intersection"):
        return "exception-set reasoning"
    if cat == "arithmetic_sequence":
        return "sequence semantics"
    if cat == "exact_retrieval":
        return "positional/dictionary lookup"
    if cat == "negative_condition":
        return "negation/filter"
    return "other"


def main():
    tally = collections.Counter()
    for r in recs:
        if r["condition"] == "cic" and not ok(r):
            tally[classify(r)] += 1
    print("CIC failure mechanisms (this store):")
    for k, v in tally.most_common():
        print(f"  {v:3d}  {k}")
    print("\nCIC failures with the same case's outcome in other formats (E2E):")
    for (model, case), conds in sorted(by_case.items()):
        c = conds.get("cic", [])
        if not c or all(ok(x) for x in c):
            continue
        if not any(not ok(x) for x in c):
            continue
        others = {k: ("ok" if any(ok(x) for x in v) else "fail") for k, v in conds.items()
                  if k != "cic"}
        r = c[0]
        print(f"  {model[:17]:17s} {case:8s} {r['category']:22s} "
              f"cic={classify(r):38s} others={others}")
    print("\nShared vs CIC-specific (E2E failures by category, all models):")
    cats = sorted({r["category"] for r in recs})
    for cat in cats:
        row = {}
        for cond in ("json", "csv", "toon", "jton", "onto", "offu_v2", "cic"):
            sub = [r for r in recs if r["category"] == cat and r["condition"] == cond]
            row[cond] = f"{sum(1 for r in sub if not ok(r))}/{len(sub)}" if sub else "-"
        print(f"  {cat:22s} " + " ".join(f"{k}:{v}" for k, v in row.items()))


if __name__ == "__main__":
    main()
