"""E24 selector suite: does a frozen table-statistics selector beat always-CSV?

16 fresh-schema cases (seeds >= 99 000) drawn from the regimes E24-B separated:

  default-heavy   users_defaults / event_log / agent_state, where OFFU V2 won
  sequential      event_log, where OFFU V2 won
  linear walk     the synthetic walk, where typed CSV won

The selector (`scripts/select_rep.py`) was fixed from E24-A/E24-B before this suite
existed. It prices typed CSV, OFFU V2 and minified JSON by the prompt run_single sends
(payload + legend), verifies an exact round-trip through the chosen codec, and keeps the
cheapest. It does not look at the question, the answer, or this suite.

Every case also carries its own typed CSV, OFFU V2 and JSON payloads, so one run compares
`selector` against each fixed alternative on the same question. Writes
datasets/e24_selector_cases.json and datasets/e24_selector_protocol_hash.txt.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import select_rep  # noqa: E402
from build_e24b_suite import _random_walk  # noqa: E402
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402
from entropy42.evaluators.comprehension import Condition, build_codec, encode_for_condition  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

COUNTER = get_counter("cl100k")
REPS = (("csv", "typed_csv"), ("offu_v2", "offu_v2"), ("json", "minjson"))


def _prompt_tokens(payload: str, legend: str) -> int:
    return COUNTER.count(payload + (("\n" + legend) if legend else ""))


def _payloads(doc) -> dict[str, dict] | None:
    out = {}
    for name, codec in REPS:
        enc = encode_for_condition(doc, Condition(name, codec), COUNTER)
        if build_codec(codec, COUNTER).decode(enc.payload) != doc:
            return None
        out[name] = {"text": enc.payload, "legend": enc.legend,
                     "prompt_tokens": _prompt_tokens(enc.payload, enc.legend)}
    name, payload, legend, priced = select_rep.choose(doc, COUNTER)
    out["selector"] = {"text": payload, "legend": legend,
                       "prompt_tokens": _prompt_tokens(payload, legend),
                       "chosen": name, "priced": priced}
    return out


def _q_dict(doc, col, rng):
    values = sorted({r[col] for r in doc}, key=str)
    v = values[rng.randrange(len(values))]
    if isinstance(v, bool):
        how = "True" if v else "False"
    else:
        how = repr(v)
    key = "id" if "id" in doc[0] else "step"
    if rng.random() < 0.5:
        return (f"How many rows have {col} = {how}?",
                str(sum(1 for r in doc if r[col] == v)), "numeric")
    hits = [r[key] for r in doc if r[col] == v]
    return (f"What is the {col} of the row with {key} {hits[rng.randrange(len(hits))]}?",
            v, "exact")


def _q_seq(doc, col, rng):
    i = rng.randrange(10, len(doc) - 10)
    other = [c for c in doc[0] if c not in (col, "id")][0]
    v = doc[i][other]
    return (f"What is the {other} of the row with id {doc[i]['id']}?", v,
            "exact" if isinstance(v, str) else "numeric")


def _q_delta(doc, rng):
    i = rng.randrange(10, len(doc) - 10)
    if rng.random() < 0.5:
        return (f"What is the value v of the row with id {doc[i]['id']}?",
                str(doc[i]["v"]), "numeric")
    j = rng.randrange(i + 1, len(doc))
    return (f"What is v at id {doc[j]['id']} minus v at id {doc[i]['id']}?",
            str(doc[j]["v"] - doc[i]["v"]), "numeric")


def _make(family, seed):
    rng = random.Random(seed * 104729 + 7)
    if family == "default":
        fam = rng.choice(["users_defaults", "event_log", "agent_state"])
        if fam == "agent_state":
            n = rng.choice([200, 320, 450])
            doc = FAMILIES[fam](n_steps=n, seed=seed).doc
            params = {"n_steps": n, "seed": seed}
        else:
            n = rng.choice([300, 450, 600])
            doc = FAMILIES[fam](n=n, seed=seed).doc
            params = {"n": n, "seed": seed}
        cols = [c for c in doc[0] if c not in ("id", "step")]
        col = rng.choice(cols)
        q, a, kind = _q_dict(doc, col, rng)
    elif family == "sequential":
        fam = "event_log"
        n = rng.choice([200, 300, 450])
        try:
            doc = FAMILIES[fam](n=n, seed=seed).doc
        except StopIteration:
            return None
        params, col = {"n": n, "seed": seed}, "id"
        q, a, kind = _q_seq(doc, col, rng)
    else:
        fam = "synthetic_linear_walk"
        n = rng.choice([120, 200, 320])
        doc = _random_walk(n, seed)
        params, col = {"n": n, "seed": seed}, "v"
        q, a, kind = _q_delta(doc, rng)
    payloads = _payloads(doc)
    if payloads is None:
        return None
    return {"family": family, "dataset": fam, "params": params, "target": col,
            "question": q, "answer": str(a), "kind": kind, "n_rows": len(doc),
            "payloads": payloads,
            "prompt_tokens": {k: v["prompt_tokens"] for k, v in payloads.items()}}


def main() -> int:
    cases = []
    for family, want in (("default", 6), ("sequential", 4), ("linear", 6)):
        made, seed = 0, 99000
        while made < want and seed < 99800:
            seed += 1
            c = _make(family, seed)
            if c is None:
                continue
            made += 1
            c["id"] = f"{family[:3]}-{made:02d}"
            cases.append(c)
        if made < want:
            raise SystemExit(f"{family}: only {made} usable cases")
    out = ROOT / "datasets" / "e24_selector_cases.json"
    out.write_text(json.dumps(cases, indent=1), encoding="utf-8")
    h = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]
    (ROOT / "datasets" / "e24_selector_protocol_hash.txt").write_text(h + "\n")
    print(f"cases={len(cases)} hash={h}")
    for c in cases:
        print(f"  {c['id']:7s} {c['dataset']:22s} n={c['n_rows']:4d} "
              f"chose={c['payloads']['selector']['chosen']:8s} "
              + " ".join(f"{k}={c['prompt_tokens'][k]}" for k in
                         ("csv", "offu_v2", "json", "selector")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
