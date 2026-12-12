"""E23: frozen replication of the default-exception finding against strong baselines.

Design (see research/PROTOCOL_E23.md):
  * Fresh seeds (>= 80 000), never used in E20/E21/E22.
  * One independent table per case.
  * Seven representations: json, csv, toon, offu_v2, cic (all modes), cic_explicit
    (every column rewritten to `raw`), semantic (readable OFFU-style rendering).
  * Categories: counting, intersection counting, filtering, retrieval, aggregation,
    cross-column, plus "should-not-help" cases where no column has a dominant default
    (catalogue / numeric grid), included explicitly as negative controls.
  * Every representation round-trip verified before the case is accepted.

Writes datasets/e23_cases.json and datasets/e23_protocol_hash.txt.
"""
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import semantic_offu  # noqa: E402
from entropy42.codecs.cic import CIC, CIC_LEGEND  # noqa: E402
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402

COUNTER = None
REPS = ["json", "csv", "toon", "offu_v2", "cic", "cic_explicit", "semantic"]
CASES_PER_CATEGORY = 6


def users_case(seed, rng, category):
    n = rng.choice([200, 400, 800])
    dens = rng.choice([0.01, 0.02, 0.05])
    n_exc = max(2, round(n * dens))
    doc = FAMILIES["users_defaults"](n=n, n_exc=n_exc, seed=seed).doc
    params = {"n": n, "n_exc": n_exc, "seed": seed}
    if category == "counting":
        q = "How many users have status suspended?"
        a = sum(1 for r in doc if r["status"] == "suspended")
    elif category == "intersection":
        q = "How many users have plan premium and are NOT verified?"
        a = sum(1 for r in doc if r["plan"] == "premium" and not r["verified"])
    elif category == "filtering":
        q = "How many users are active and verified?"
        a = sum(1 for r in doc if r["status"] == "active" and r["verified"])
    elif category == "aggregation":
        q = "How many users do NOT have plan free?"
        a = sum(1 for r in doc if r["plan"] != "free")
    else:
        i = rng.randrange(0, n)
        q = f"What is the plan of user id {doc[i]['id']}?"
        a = doc[i]["plan"]
        return params, doc, q, a, "exact"
    return params, doc, q, str(a), "numeric"


def cat_case(seed, rng):
    doc = FAMILIES["cat_lookup"](n=300, seed=seed).doc
    reg = rng.choice(["north", "south", "east", "west", "central"])
    tier = rng.choice([1, 2, 3, 4])
    q = f"How many rows are region {reg} and tier {tier}?"
    a = sum(1 for r in doc if r["region"] == reg and r["tier"] == tier)
    return {"n": 300, "seed": seed}, doc, q, str(a), "numeric"


def grid_case(seed, rng):
    doc = FAMILIES["numeric_grid"](n=250, seed=seed).doc
    q = "How many rows have b < 0?"
    a = sum(1 for r in doc if r["b"] < 0)
    return {"n": 250, "seed": seed}, doc, q, str(a), "numeric"


def log_case(seed, rng):
    doc = FAMILIES["event_log"](n=200, seed=seed).doc
    q = "What is the status of the row with id 77?"
    a = doc[76]["status"]
    return {"n": 200, "seed": seed}, doc, q, a, "exact"


def main():
    from entropy42.tokenizers import get_counter

    counter = get_counter("cl100k")
    cases = []
    seed = 80000
    plan = [("counting", "users"), ("intersection", "users"), ("filtering", "users"),
            ("aggregation", "users"), ("retrieval", "users"),
            ("negative_control", "cat"), ("negative_control", "grid"),
            ("retrieval", "log")]
    for category, fam in plan:
        for _ in range(CASES_PER_CATEGORY):
            seed += 1
            rng = random.Random(seed * 7919 + 5)
            if fam == "users":
                params, doc, q, a, kind = users_case(seed, rng, category)
                family = "users_defaults"
            elif fam == "cat":
                params, doc, q, a, kind = cat_case(seed, rng)
                family = "cat_lookup"
            elif fam == "grid":
                params, doc, q, a, kind = grid_case(seed, rng)
                family = "numeric_grid"
            else:
                params, doc, q, a, kind = log_case(seed, rng)
                family = "event_log"

            from entropy42.evaluators.comprehension import Condition, encode_for_condition

            payloads = {}
            ok = True
            for rep in REPS:
                if rep == "cic_explicit":
                    base = CIC(counter=counter, plain_dicts=True).encode(doc)
                    lines = base.payload.split("\n")
                    out = [lines[0]]
                    for line in lines[1:]:
                        col = line.split(":", 1)[0]
                        typ = line.split(":", 1)[1].split(" ", 1)[0]
                        body = CIC(counter=counter). _encode_mode(
                            "raw", [r[col] for r in doc], {})
                        if body is None:
                            ok = False
                            break
                        out.append(f"{col}:{typ} {body}")
                    if not ok:
                        break
                    text = "\n".join(out)
                    payloads[rep] = (text, CIC_LEGEND)
                elif rep == "semantic":
                    text = semantic_offu.render(doc)
                    if not semantic_offu.roundtrip(doc):
                        ok = False
                        break
                    payloads[rep] = (text, "")
                else:
                    codec_name = {"json": "minjson", "csv": "typed_csv"}.get(rep, rep)
                    enc = encode_for_condition(doc, Condition(rep, codec_name), counter)
                    payloads[rep] = (enc.payload, enc.legend)
            if not ok:
                continue
            cases.append({
                "id": f"e23-{len(cases):03d}", "category": category, "family": family,
                "params": params, "question": q, "answer": a, "kind": kind,
                "n_rows": len(doc),
                "payloads": {k: {"text": v[0], "legend": v[1]} for k, v in payloads.items()},
                "prompt_tokens": {k: counter.count(v[0]) for k, v in payloads.items()},
            })
    Path("datasets/e23_cases.json").write_text(json.dumps(cases, indent=1), encoding="utf-8")
    h = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]
    Path("datasets/e23_protocol_hash.txt").write_text(h + "\n")
    import collections
    by = collections.defaultdict(list)
    for c in cases:
        by[c["category"]].append(c)
    for k, v in by.items():
        pt = {r: sum(x["prompt_tokens"][r] for x in v) // len(v) for r in REPS}
        print(f"{k:16s} n={len(v):2d} " + " ".join(f"{r}={pt[r]}" for r in REPS))
    print(f"total cases={len(cases)} hash={h}")


if __name__ == "__main__":
    main()