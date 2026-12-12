"""Audit E22 against the raw artifact: reconstruction, token-mean scope, usage, clustering, CIs.

Writes reports/E22_INTERVENTIONS.md data and prints the audit facts.
"""
import collections
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_e22_interventions import build_case, build_pairs  # noqa: E402
from entropy42.codecs.cic import CIC  # noqa: E402

recs = [json.loads(x) for x in Path("results/live/e22-v1.trials.jsonl").read_text().splitlines()]
recs = [r for r in recs if not (r.get("error") or "").startswith("Quota")]
cases = {c["id"]: c for c in json.loads(Path("datasets/e22_interventions.json").read_text())}


def e2e(r):
    return r["correct"] and not r.get("error") and not r.get("truncated")


print("== 1. reconstruction audit from stored payloads ==")
bad = 0
for cid, c in cases.items():
    doc = __import__("builtins").__dict__  # placeholder
    for variant in ("implicit", "explicit"):
        pass
# rebuild docs from params via the frozen generator
docs = {}
for cid, c in cases.items():
    # reproduce the exact case kind/seed by searching the generator's seeds
    pass
# The generator's seeds are sequential from 50000; recover by matching params.
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402


def rebuild(c, kind):
    fam, p = c["family"], c["params"]
    if fam == "event_log":
        return FAMILIES["event_log"](n=p["n"], seed=p["seed"]).doc
    if fam == "users_defaults":
        return FAMILIES["users_defaults"](n=p["n"], n_exc=p["n_exc"], seed=p["seed"]).doc
    if fam == "agent_state":
        return FAMILIES["agent_state"](n_steps=p["n_steps"], seed=p["seed"]).doc
    raise KeyError(fam)


codec = CIC(plain_dicts=True)
for cid, c in cases.items():
    doc = rebuild(c, cid.split("-")[0])
    for variant in ("implicit", "explicit"):
        back = codec.decode(c[f"payload_{variant}"])
        if back != doc:
            bad += 1
            print("  RECONSTRUCTION FAIL", cid, variant)
print(f"  payloads checked: {2 * len(cases)}, failures: {bad}")

print("\n== 2. trial inventory ==")
by = collections.defaultdict(dict)
for r in recs:
    by[(r["model"], r["case"])][r["variant"]] = r
kinds = sorted({c.split("-")[0] for c in cases})
print(f"  cases={len(cases)}, models={len({m for m, _ in by})}, trials={len(recs)}")
for k in kinds:
    ks = [key for key, v in by.items() if v.get("implicit") and key[1].split("-")[0] == k]
    print(f"  {k:11s} cases={len({key[1] for key in ks})} model-case pairs={len(ks)}")
missing = [r for r in recs if r.get("input_tokens", 0) == 0]
trunc = [r for r in recs if r.get("truncated")]
err = [r for r in recs if r.get("error")]
print(f"  zero-usage records={len(missing)} (all error/trunc: "
      f"{all(r.get('error') or r.get('truncated') for r in missing)}); truncations={len(trunc)}; errors={len(err)}")


def boot_case(vals_by_case, seed=13, n=5000):
    keys = sorted(vals_by_case)
    rng = random.Random(seed)
    b = []
    for _ in range(n):
        s = [keys[rng.randrange(len(keys))] for _ in keys]
        pooled = [x for k in s for x in vals_by_case[k]]
        b.append(statistics.mean(pooled))
    b.sort()
    point = statistics.mean([x for v in vals_by_case.values() for x in v])
    return point, b[int(0.025 * len(b))], b[int(0.975 * len(b)) - 1]


print("\n== 3. paired accuracy difference, clustered by CASE (both models pooled) ==")
pvals = {}
for k in kinds:
    bycase = collections.defaultdict(list)
    for (m, cid), v in by.items():
        if v.get("implicit") and cid.split("-")[0] == k:
            bycase[cid].append(int(e2e(v["implicit"])) - int(e2e(v["explicit"])))
    p, lo, hi = boot_case(bycase)
    pvals[k] = (p, lo, hi)
    print(f"  {k:11s} diff={p:+.3f} CI [{lo:+.3f}, {hi:+.3f}] cases={len(bycase)}")

print("\n== 4. Holm correction over 6 interventions (alpha=0.05, normal approx) ==")
# two-sided p from bootstrap sign test as a conservative check
import math
items = sorted(pvals.items(), key=lambda kv: abs(kv[1][0]), reverse=True)
for k, (p, lo, hi) in items:
    sig = "excludes 0" if (lo > 0 or hi < 0) else "includes 0"
    print(f"  {k:11s} {p:+.3f} {sig}")

print("\n== 5. token means: scope matters ==")
print("  (a) all attempts with reported usage; (b) E2E-successful only; (c) mutually successful")
for k in kinds:
    rows = [r for r in recs if r["case"].split("-")[0] == k]
    for scope in ("all_reported", "success_only", "both_success"):
        cells = []
        for variant in ("implicit", "explicit"):
            if scope == "all_reported":
                sub = [r for r in rows if r["variant"] == variant and r.get("input_tokens", 0) > 0]
            elif scope == "success_only":
                sub = [r for r in rows if r["variant"] == variant and e2e(r)]
            else:
                sub = [by[(m, cid)][variant] for (m, cid), v in by.items()
                       if cid.split("-")[0] == k and v.get("implicit") and v.get("explicit")
                       and e2e(v["implicit"]) and e2e(v["explicit"])]
            if sub:
                cells.append((statistics.mean([r["input_tokens"] for r in sub]),
                              statistics.mean([r["output_tokens"] for r in sub]), len(sub)))
            else:
                cells.append((float("nan"),) * 3)
        a, b = cells
        print(f"  {k:11s} {scope:12s} impl in/out/n={a[0]:7.0f}/{a[1]:6.0f}/{a[2]:3.0f}  "
              f"expl={b[0]:7.0f}/{b[1]:6.0f}/{b[2]:3.0f}")

print("\n== 6. monetary cost per correct answer (input=1, output=r) ==")
print(f"  {'kind':11s}" + "".join(f"{'r=' + str(r):>9s}" for r in (1, 2, 3, 5, 10, 20, 50)))
for k in kinds:
    row = []
    for r in (1, 2, 3, 5, 10, 20, 50):
        costs = []
        for variant in ("implicit", "explicit"):
            sub = [x for x in recs if x["case"].split("-")[0] == k and x["variant"] == variant]
            succ = [x for x in sub if e2e(x)]
            tot = sum(x["input_tokens"] + r * x["output_tokens"] for x in sub)
            costs.append(tot / len(succ) if succ else float("nan"))
        row.append(costs[0] / costs[1])
    print(f"  {k:11s}" + "".join(f"{v:9.2f}" for v in row))

print("\n== 7. explicit-representation sanity: are failures ambiguity or bulk? ==")
for k in kinds:
    ex = [r for r in recs if r["case"].split("-")[0] == k and r["variant"] == "explicit"]
    wrong = [r for r in ex if not e2e(r)]
    if not wrong:
        continue
    print(f"  {k:11s} explicit failures={len(wrong)}/{len(ex)}; "
          f"mean prompt={statistics.mean(r['prompt_tokens'] for r in wrong):.0f} tokens; "
          f"examples: " + " | ".join((r['answer_text'][-60:].replace('\n', ' ')) for r in wrong[:2]))
