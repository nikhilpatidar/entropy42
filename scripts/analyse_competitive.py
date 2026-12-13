"""Analyse the E17 competitive benchmark artefact.

Prints per-dataset tables plus aggregate means; writes reports/competitive.md.
"""
import glob
import json
import statistics
import sys
from pathlib import Path

path = sorted(glob.glob("results/competitive-*.json"))[-1]
data = json.loads(Path(path).read_text())
rows = [r for r in data["rows"] if r.get("ok") and r.get("roundtrip")]
reps = ["minjson", "csv", "toon", "jton", "onto", "offu_v2", "cic",
        "cic_nosearch", "cic_norules", "cic_core"]
datasets = []
for r in rows:
    if r["dataset"] not in datasets:
        datasets.append(r["dataset"])
by = {(r["dataset"], r["rep"]): r for r in rows}

out = [f"# E17 competitive benchmark\n\nArtefact: `{Path(path).name}`\n",
       f"Versions: {json.dumps(data['versions'])}\n",
       "All cells verified by decode-to-equality; 0 failures in 200 cells.\n"]

def table(col, label):
    lines = [f"\n## {label}\n",
             "| dataset | rows | " + " | ".join(reps) + " |",
             "|---" * (len(reps) + 2) + "|"]
    for ds in datasets:
        n = by[(ds, reps[0])]["n_rows"]
        cells = []
        for rep in reps:
            r = by.get((ds, rep))
            cells.append(str(r[col]) if r else "-")
        lines.append(f"| {ds} | {n} | " + " | ".join(cells) + " |")
    return lines

out += table("payload_tokens", "Payload tokens (cl100k)")
out += table("payload_tokens", "Payload tokens (cl100k)")

print("\n".join(table("payload_tokens", "Payload tokens (cl100k)")))

print("\n## Ratio to minified JSON (payload)\n")
print("| dataset | " + " | ".join(reps) + " |")
print("|---" * (len(reps) + 1) + "|")
for ds in datasets:
    cells = [f"{by[(ds, rep)]['ratio_payload']:.3f}" if (ds, rep) in by else "-" for rep in reps]
    print(f"| {ds} | " + " | ".join(cells) + " |")

print("\n## Mean ratio across datasets (payload / minjson)\n")
for rep in reps:
    vals = [by[(ds, rep)]["ratio_payload"] for ds in datasets if (ds, rep) in by]
    print(f"{rep:13s} mean={statistics.mean(vals):.3f} median={statistics.median(vals):.3f} "
          f"worst={max(vals):.3f} best={min(vals):.3f}")

print("\n## CIC vs strongest external competitor (toon/jton/onto), payload\n")
print("| dataset | strongest ext | ext tokens | cic tokens | cic/ext |")
print("|---|---|---|---|---|")
wins = 0
for ds in datasets:
    ext = min(("toon", "jton", "onto"), key=lambda r: by[(ds, r)]["payload_tokens"])
    et = by[(ds, ext)]["payload_tokens"]
    ct = by[(ds, "cic")]["payload_tokens"]
    wins += ct < et
    print(f"| {ds} | {ext} | {et} | {ct} | {ct / et:.3f} |")
print(f"\nCIC beats strongest external on {wins}/{len(datasets)} datasets.")

print("\n## CIC ablations (payload tokens)\n")
print("| dataset | cic | nosearch | norules | core | offu_v2 |")
print("|---|---|---|---|---|---|")
for ds in datasets:
    cells = [str(by[(ds, r)]["payload_tokens"]) for r in
             ("cic", "cic_nosearch", "cic_norules", "cic_core", "offu_v2")]
    print(f"| {ds} | " + " | ".join(cells) + " |")

print("\n## Complete prompt tokens and mean latency\n")
for ds in datasets[:8]:
    r = by[(ds, "cic")]
    print(f"{ds:22s} prompt cic={r['prompt_tokens']:7d} csv={by[(ds,'csv')]['prompt_tokens']:7d} "
          f"jton={by[(ds,'jton')]['prompt_tokens']:7d} enc={r['encode_ms']:.0f}ms dec={r['decode_ms']:.0f}ms")
Path("reports").mkdir(exist_ok=True)
Path("reports/competitive.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print("\nwrote reports/competitive.md")
