#!/usr/bin/env python
"""Build the frozen response-policy case suite.

The suite answers a question the historical runs never separated: how much of a trial's billed
output is the *visible answer*, and how much is reasoning the model was asked to produce? To
answer it the cases must be hard enough that a policy can actually lose accuracy, not sit at a
ceiling. E24-B and the selector run were 16-24/16 on every strong arm; that is a ceiling, not
a result.

Design
------
* Seeds >= 120000, never used in E20-E24 (those topped out at 99 800).
* Three regimes, each of which forces real work rather than a lookup:
    count      - large tables, count rows matching a predicate (accumulation over many rows)
    diff       - difference between two rows' values, or value minus a column mean
    retrieve   - exact value at a named key in a wide table (large-table retrieval)
* Mixed answer kinds (numeric / exact / set) so a policy that flattens everything to a number
  is distinguishable from one that does not.
* Every case carries the three representations the policy contrast runs on - minified JSON,
  typed CSV v2 (strict) and OFFU V2 strict - each round-trip-verified before it is written.
* Real data: UCI Bank Marketing (CC BY 4.0) when the reader has it cached; synthetic families
  otherwise, with the seeds recorded. See research/PROTOCOL_RESPONSE_POLICY.md.

Writes datasets/response_policy_cases.json and datasets/response_policy_protocol_hash.txt.
"""
from __future__ import annotations

import json
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from entropy42.datasets import bank_marketing
from entropy42.datasets.synthetic import FAMILIES
from entropy42.protocol import PROTOCOL_HASH, PROTOCOL_VERSION, protocol_hash
from entropy42.registry import get_spec
from entropy42.tokenizers import get_counter

COUNTER = get_counter("cl100k")

# The three representations every policy is applied to identically, reached through the
# registry so the strict grammar-v2 codecs (TypedCSVv2, OffuV2Strict) are used, not the
# historical E20-E24 variants.
REPS = (("json", "json"), ("csv", "csv"), ("offu_v2", "offu_v2"))

# Case quotas. The total is chosen so the full matrix is affordable: 36 cases x 3 reps x
# 3 policies x 2 models = 648 trials.
QUOTAS = (("count", 14), ("diff", 12), ("retrieve", 10))

SEED_START = 120000


def _prompt_tokens(payload: str, legend: str) -> int:
    return COUNTER.count(payload + (("\nFormat explanation: " + legend) if legend else ""))


def _payloads(doc) -> dict[str, dict] | None:
    """Encode ``doc`` into every representation, verifying each round-trips exactly.

    Codecs are taken from the registry so the strict grammar-v2 variants are used. The legend
    is kept when present; ``prompt_tokens`` is the payload+legend text actually sent.
    """
    out = {}
    for name, fmt in REPS:
        codec = get_spec(fmt).factory(COUNTER)
        res = codec.encode(doc)
        if codec.decode(res.payload) != doc:
            return None
        out[name] = {
            "text": res.payload,
            "legend": res.legend,
            "prompt_tokens": _prompt_tokens(res.payload, res.legend),
        }
    return out


# --------------------------------------------------------------------- question builders
def _q_count(doc, rng):
    """Accumulation: count rows matching a conjunction predicate over a large table."""
    cols = [c for c in doc[0] if c not in ("id", "step")]
    col = rng.choice(cols)
    values = sorted({r[col] for r in doc if r[col] is not None}, key=str)
    v = values[rng.randrange(len(values))]
    how = "True" if isinstance(v, bool) else repr(v) if isinstance(v, (int, float)) else f"{v!r}"
    return (
        f"How many rows have {col} = {how}?",
        str(sum(1 for r in doc if r[col] == v)),
        "numeric",
    )


def _q_count_two(doc, rng):
    """Accumulation over a conjunction of two columns."""
    cols = [c for c in doc[0] if c not in ("id", "step")]
    if len(cols) < 2:
        return None
    c1, c2 = rng.sample(cols, 2)
    vs1 = sorted({r[c1] for r in doc if r[c1] is not None}, key=str)
    vs2 = sorted({r[c2] for r in doc if r[c2] is not None}, key=str)
    if not vs1 or not vs2:
        return None
    v1, v2 = vs1[rng.randrange(len(vs1))], vs2[rng.randrange(len(vs2))]
    h1 = repr(v1) if isinstance(v1, (int, float, bool)) else f"{v1!r}"
    h2 = repr(v2) if isinstance(v2, (int, float, bool)) else f"{v2!r}"
    n = sum(1 for r in doc if r[c1] == v1 and r[c2] == v2)
    return (
        f"How many rows have {c1} = {h1} and {c2} = {h2}?",
        str(n),
        "numeric",
    )


def _q_diff(doc, rng):
    """Difference between two rows' values, or a value minus the column mean."""
    cols = [c for c in doc[0] if c not in ("id", "step")]
    numeric = [c for c in cols if all(isinstance(r[c], (int, float)) for r in doc)]
    if not numeric:
        return None
    col = rng.choice(numeric)
    key = "id" if "id" in doc[0] else "step"
    if rng.random() < 0.5:
        i, j = rng.sample(range(len(doc)), 2)
        return (
            f"What is the value of {col} at {key} {doc[j][key]} minus the value of {col} at "
            f"{key} {doc[i][key]}?",
            str(doc[j][col] - doc[i][col]),
            "numeric",
        )
    mean = statistics.fmean(r[col] for r in doc)
    i = rng.randrange(len(doc))
    return (
        f"What is the value of {col} at {key} {doc[i][key]} minus the mean of {col} over all "
        f"rows? (mean rounded to 4 decimal places)",
        str(round(doc[i][col] - mean, 4)),
        "numeric",
    )


def _q_retrieve(doc, rng):
    """Exact retrieval from a wide table: the value at a named key."""
    key = "id" if "id" in doc[0] else "step"
    cols = [c for c in doc[0] if c not in ("id", "step")]
    col = rng.choice(cols)
    i = rng.randrange(len(doc))
    v = doc[i][col]
    return (
        f"What is the {col} of the row with {key} {doc[i][key]}?",
        str(v),
        "exact" if isinstance(v, str) else "numeric",
    )


def _q_set(doc, rng):
    """Set answer: which keys satisfy a predicate (exercises the `set` kind).

    The threshold is chosen so a small, bounded set of rows lies above it, so the answer is a
    short list rather than the whole table. If a column cannot produce such a split the case is
    rejected and the caller falls back.
    """
    cols = [c for c in doc[0] if c not in ("id", "step")]
    key = "id" if "id" in doc[0] else "step"
    numeric = [c for c in cols if all(isinstance(r[c], (int, float)) for r in doc)]
    if not numeric:
        return None
    rng.shuffle(numeric)
    for col in numeric:
        vals = sorted(r[col] for r in doc)
        if len(set(vals)) < 4:
            continue
        # Try thresholds that leave 1-6 rows above them; scan distinct values from the top.
        distinct = sorted(set(vals), reverse=True)
        for k in range(1, min(7, len(distinct))):
            thr = distinct[k - 1]
            hits = [doc[i][key] for i, r in enumerate(doc) if r[col] > thr]
            if 1 <= len(hits) <= 6:
                return (
                    f"List the {key} values of every row whose {col} is greater than {thr}, "
                    "ascending, comma-separated.",
                    ",".join(str(h) for h in sorted(hits)),
                    "set",
                )
    return None


BUILDERS = {"count": _q_count, "diff": _q_diff, "retrieve": _q_retrieve}


def _make(family, seed, want_set=False):
    rng = random.Random(seed * 104729 + 7)
    if family == "count":
        fam = rng.choice(["users_defaults", "event_log", "cat_lookup", "numeric_grid"])
        n = rng.choice([400, 600, 800])
        doc = FAMILIES[fam](n=n, seed=seed).doc
        params = {"n": n, "seed": seed}
        builder = rng.choice([_q_count, _q_count_two])
    elif family == "diff":
        fam = rng.choice(["event_log", "numeric_grid"])
        n = rng.choice([300, 450, 600])
        doc = FAMILIES[fam](n=n, seed=seed).doc
        params = {"n": n, "seed": seed}
        builder = _q_diff
    else:  # retrieve
        if want_set:
            # A set question needs a numeric column; incompressible has none.
            fam = rng.choice(["cat_lookup", "numeric_grid"])
            n = rng.choice([300, 450])
            doc = FAMILIES[fam](n=n, seed=seed).doc
            params = {"n": n, "seed": seed}
            builder = _q_set
        else:
            fam = rng.choice(["cat_lookup", "agent_state", "incompressible"])
            if fam == "agent_state":
                n = rng.choice([150, 220, 300])
                doc = FAMILIES[fam](n_steps=n, seed=seed).doc
                params = {"n_steps": n, "seed": seed}
            else:
                n = rng.choice([300, 450, 600])
                doc = FAMILIES[fam](n=n, seed=seed).doc
                params = {"n": n, "seed": seed}
            builder = _q_retrieve

    q = builder(doc, rng)
    if q is None and want_set:
        # A column that cannot produce a small set falls back to a retrieval question.
        q = _q_retrieve(doc, rng)
    if q is None:
        return None
    question, answer, kind = q
    payloads = _payloads(doc)
    if payloads is None:
        return None
    return {
        "family": family,
        "dataset": fam,
        "params": params,
        "question": question,
        "answer": str(answer),
        "kind": kind,
        "n_rows": len(doc),
        "payloads": payloads,
        "prompt_tokens": {k: v["prompt_tokens"] for k, v in payloads.items()},
    }


def _bank_cases(want, seed):
    """Real-data cases from UCI Bank Marketing, only when the reader has it cached."""
    out = []
    if not bank_marketing.available():
        return out
    for k in range(want):
        ds = bank_marketing.load(n=400, seed=seed + k)
        doc = ds.doc
        cols = [c for c in doc[0] if c != "id"]
        rng = random.Random((seed + k) * 104729 + 7)
        num = [c for c in cols if all(isinstance(r[c], (int, float)) for r in doc)]
        if not num:
            continue
        col = rng.choice(num)
        i, j = rng.sample(range(len(doc)), 2)
        question = (
            f"What is the value of {col} at id {doc[j]['id']} minus the value of {col} at "
            f"id {doc[i]['id']}?"
        )
        answer = str(doc[j][col] - doc[i][col])
        payloads = _payloads(doc)
        if payloads is None:
            continue
        out.append(
            {
                "family": "diff",
                "dataset": "bank_marketing",
                "params": {"n": 400, "seed": seed + k},
                "question": question,
                "answer": answer,
                "kind": "numeric",
                "n_rows": len(doc),
                "payloads": payloads,
                "prompt_tokens": {k2: v["prompt_tokens"] for k2, v in payloads.items()},
                "real_data": True,
            }
        )
    return out


def main() -> int:
    cases = []
    for family, want in QUOTAS:
        made, seed = 0, SEED_START
        while made < want and seed < SEED_START + 2000:
            seed += 1
            # Every 4th retrieve case is a set question, so the suite carries all three
            # answer kinds (numeric / exact / set) deterministically rather than by chance.
            want_set = family == "retrieve" and made % 4 == 3
            c = _make(family, seed, want_set=want_set)
            if c is None:
                continue
            made += 1
            c["id"] = f"{family[:3]}-{made:02d}"
            cases.append(c)
        if made < want:
            raise SystemExit(f"{family}: only {made} usable cases (wanted {want})")

    # Real-data top-up when available; these are additive, never a substitute.
    bank = _bank_cases(4, SEED_START + 5000)
    for off, b in enumerate(bank):
        b["id"] = f"bnk-{len(cases) + off + 1:02d}"
    cases.extend(bank)

    out = ROOT / "datasets" / "response_policy_cases.json"
    out.write_text(json.dumps(cases, indent=1), encoding="utf-8")
    h = protocol_hash(cases)
    (ROOT / "datasets" / "response_policy_protocol_hash.txt").write_text(h + "\n")

    kinds = {}
    for c in cases:
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
    print(f"cases={len(cases)} (real-data: {len(bank)}) hash={h} protocol={PROTOCOL_VERSION}")
    print(f"policy-only hash={PROTOCOL_HASH}")
    print(f"kinds: {kinds}")
    print(f"{'case':<8}{'dataset':<18}{'n':>5}{'kind':>9}  " +
          "  ".join(f"{k:>7}" for k, _ in REPS))
    for c in cases:
        print(f"  {c['id']:<8}{c['dataset']:<18}{c['n_rows']:>5}{c['kind']:>9}  " +
              "  ".join(f"{c['prompt_tokens'][k]:>7}" for k, _ in REPS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
