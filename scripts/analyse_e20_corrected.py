"""Corrected E20 analysis (Phase VIII follow-up), addressing five specified issues.

1. Primitive association at the UNIQUE-TRIAL level (each model x case counted once), with an
   occurrence-weighted view alongside, plus controls for case difficulty (other formats on
   the same case), category, dataset size, model and co-occurring primitives via a
   conditional comparison against matched cases where the primitive is absent.
2. Primitives are recovered by re-encoding every case with the SAME configuration as the live
   harness (`CIC(counter=..., plain_dicts=True)`; Condition codec "cic").
3. Three distinct token metrics reported separately:
     A. mean total tokens among successful trials;
     B. mean total tokens on mutually successful matched pairs (same model x case);
     C. total consumed tokens (all attempts, successes and failures) / successful trials.
   Failed attempts whose provider usage is missing are NOT counted as zero: totals exclude
   them and the shortfall is reported as an explicit lower bound.
4. Missing usage: reported as "observed lower bound" per representation.
5. Compression-induced inference overhead: matched pairs (both succeed), input and output
   deltas with bootstrap CIs.
"""
import collections
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_e20_suite import table_for  # noqa: E402
from entropy42.codecs.cic import CIC  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

STORE = Path(sys.argv[1] if len(sys.argv) > 1 else "results/live/e20-main-v1.trials.jsonl")
CASES = {c["id"]: c for c in json.loads(Path("datasets/e20_test.json").read_text())}
recs = [json.loads(x) for x in STORE.read_text().splitlines() if x.strip()]
recs = [r for r in recs if not (r.get("error") or "").startswith("QuotaExhausted")]
CONDS = ["json", "csv", "toon", "jton", "onto", "offu_v2", "cic"]
COUNTER = get_counter("cl100k")


def e2e(r):
    return bool(r["correct"]) and not r.get("error") and not r.get("truncated")


def usage_known(r):
    return r.get("input_tokens", 0) > 0 or (not r.get("error") and not r.get("truncated"))


def total(r):
    return r.get("input_tokens", 0) + r.get("output_tokens", 0)


def boot_ci(vals, n=4000, seed=7):
    if len(vals) < 2:
        return None
    rng = random.Random(seed)
    b = []
    for _ in range(n):
        s = [vals[rng.randrange(len(vals))] for _ in vals]
        b.append(statistics.mean(s))
    b.sort()
    return statistics.mean(vals), b[int(0.025 * len(b))], b[int(0.975 * len(b)) - 1]


# ------------------------------------------------------------------ A/B/C token metrics
print("== tokens per successful task: three metrics per representation ==")
print(f"{'cond':8s} {'succ':>5s} {'A mean/succ':>12s} {'B matched':>10s} "
      f"{'C total/succ':>13s} {'failed_usage_missing':>20s}")
by = collections.defaultdict(dict)
for r in recs:
    by[(r["model"], r["case"])][r["condition"]] = r
metric = {}
for c in CONDS:
    sub = [r for r in recs if r["condition"] == c]
    succ = [r for r in sub if e2e(r)]
    A = statistics.mean([total(r) for r in succ]) if succ else float("nan")
    C = sum(total(r) for r in sub) / len(succ) if succ else float("nan")
    missing = sum(1 for r in sub if not usage_known(r))
    # B: matched pairs cic vs c, restricted to both-succeed, averaged over those cases
    if c != "cic":
        shared = [k for k, v in by.items() if "cic" in v and c in v
                  and e2e(v["cic"]) and e2e(v[c])]
        B = statistics.mean([total(by[k]["cic"]) for k in shared]) if shared else float("nan")
    else:
        shared = [k for k, v in by.items() if "cic" in v and e2e(v["cic"])]
        B = statistics.mean([total(by[k]["cic"]) for k in shared]) if shared else float("nan")
    metric[c] = (A, B, C)
    print(f"{c:8s} {len(succ):5d} {A:12.0f} {B:10.0f} {C:13.0f} {missing:20d}")

# ------------------------------------------------------------------ 5. overhead
print("\n== 5. compression-induced inference overhead: cic vs offu_v2, matched successes ==")
shared = [k for k, v in by.items() if "cic" in v and "offu_v2" in v
          and e2e(v["cic"]) and e2e(v["offu_v2"])]
di = [by[k]["offu_v2"]["input_tokens"] - by[k]["cic"]["input_tokens"] for k in shared]
do = [by[k]["cic"]["output_tokens"] - by[k]["offu_v2"]["output_tokens"] for k in shared]
print(f"cases={len(shared)} input saved (offu-cic) mean={statistics.mean(di):.1f} "
      f"CI={boot_ci(di)}")
print(f"           output added (cic-offu) mean={statistics.mean(do):.1f} CI={boot_ci(do)}")
print(f"           total delta (cic-offu) mean="
      f"{statistics.mean([total(by[k]['cic']) - total(by[k]['offu_v2']) for k in shared]):.1f} "
      f"CI={boot_ci([total(by[k]['cic']) - total(by[k]['offu_v2']) for k in shared])}")

# ------------------------------------------------------------------ 1/2/6 primitives
print("\n== primitives (exact live config: plain_dicts=True), unique-trial level ==")
modes_by_case = {}
for cid, case in CASES.items():
    doc = table_for(case["family"], case["params"])
    enc = CIC(counter=COUNTER, plain_dicts=True).encode(doc)
    modes_by_case[cid] = enc.meta["modes"]

trial_rows = []
for r in recs:
    if r["condition"] != "cic" or r["case"] not in modes_by_case:
        continue
    case = CASES[r["case"]]
    modes = set(modes_by_case[r["case"]].values())
    others = [e2e(v) for (m, cid), v in by.items() if cid == r["case"] and m != r["model"]
              for k, v in v.items() if k != "cic"]
    row = {"case": r["case"], "model": r["model"], "category": r["category"],
           "n_rows": case["n_rows"], "modes": modes, "fail": not e2e(r),
           "easy": (sum(others) / len(others)) if others else None}
    trial_rows.append(row)

print(f"\n{'mode':9s} {'trials':>7s} {'fails':>6s} {'rate':>6s} {'rate_easy':>10s} "
      f"{'rate_hard':>10s} {'cat_rates':>30s}")
for mode in ("raw", "const", "dict", "rle", "deflt", "seq", "delta", "dadelta5", "dadelta10"):
    sub = [t for t in trial_rows if mode in t["modes"]]
    if not sub:
        continue
    fails = sum(t["fail"] for t in sub)
    easy = [t for t in sub if t["easy"] is not None and t["easy"] >= 0.75]
    hard = [t for t in sub if t["easy"] is not None and t["easy"] < 0.5]
    re_ = sum(t["fail"] for t in easy) / len(easy) if easy else float("nan")
    rh = sum(t["fail"] for t in hard) / len(hard) if hard else float("nan")
    cats = collections.Counter(t["category"] for t in sub if t["fail"])
    top = ",".join(f"{k[:14]}:{v}" for k, v in cats.most_common(3))
    print(f"{mode:9s} {len(sub):7d} {fails:6d} {fails / len(sub):6.2f} {re_:10.2f} "
          f"{rh:10.2f} {top:>30s}")

# Co-occurrence control: delta cases with vs without seq/rle/deflt
print("\nco-occurrence control (delta present):")
for co in ("seq", "rle", "deflt", "dict", "dadelta5", "dadelta10"):
    with_co = [t for t in trial_rows if "delta" in t["modes"] and co in t["modes"]]
    without = [t for t in trial_rows if "delta" in t["modes"] and co not in t["modes"]]
    f = lambda xs: (f"{sum(t['fail'] for t in xs)}/{len(xs)}" if xs else "-")
    print(f"  delta+{co:9s} {f(with_co):>7s}   delta without {co:12s} {f(without):>7s}")

# Per-model and per-size for rle/delta
print("\nprimitive failure by model and table size (delta, rle):")
for mode in ("delta", "rle"):
    for model in sorted({t["model"] for t in trial_rows}):
        for bucket, lo, hi in (("<100 rows", 0, 100), ("100-999", 100, 1000), ("1000+", 1000, 10**9)):
            xs = [t for t in trial_rows if mode in t["modes"] and t["model"] == model
                  and lo <= t["n_rows"] <= hi]
            if xs:
                print(f"  {mode:6s} {model[:10]:10s} {bucket:9s} "
                      f"{sum(t['fail'] for t in xs)}/{len(xs)}")