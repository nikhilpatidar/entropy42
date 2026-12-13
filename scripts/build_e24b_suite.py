"""E24-B suite: primitive variants on a row-aligned hybrid carrier.

For each case one table is encoded under:

  baseline   the primitive CIC chose for the target column, written in the hybrid carrier
             (dict indices / seq / delta)
  variants   the accessible alternatives for that family (see below)
  explicit   every column inline (the hybrid carrier with no declarations)
  json       minified JSON
  csv        typed CSV
  offu_v2    OFFU V2
  hybrid     the hybrid OFFU candidate for the whole table

Families and variants:
  dict   (CIC `dict` or `rle` on a categorical column): inv, runs, refs
  seq    (CIC `seq`):                                  formula, anchor
  delta  (CIC `delta`/`dadelta`):                       offsets, for8, resid

Cases are chosen so the target column really uses the expected baseline mode (verified by the
CIC encoder), and questions are retrieval/counting over tables of 150–700 rows, which avoids
the E24-A accuracy ceiling. New seeds (>= 98 000). Every payload is parsed back and asserted
equal to the source table before the case is accepted.

Writes datasets/e24b_cases.json and datasets/e24b_protocol_hash.txt.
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

import hybrid as H  # noqa: E402
import hybrid_offu  # noqa: E402
from entropy42.codecs.cic import CIC, CIC_LEGEND  # noqa: E402
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402
from entropy42.evaluators.comprehension import Condition, encode_for_condition  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

COUNTER = get_counter("cl100k")


def _payloads(doc, target, family, baseline_kind, variant_kinds):
    """Build every payload for one case; never return a case whose payloads do not round-trip."""
    out = {}
    # baseline: the original primitive in the hybrid carrier
    if baseline_kind is None:
        out["baseline"] = (H.render(doc), "")
    else:
        out["baseline"] = (H.render(doc, encodings={target: baseline_kind}), "")
    for kind in variant_kinds:
        if kind == "refs":
            out[kind] = (H.render(doc, refs={target: "refs"}), "")
            continue
        # Every variant must encode the target column: a variant the column cannot support is
        # a design fault in the case, not a result, so the case is rejected.
        if H.encoded_line(kind, target, [r[target] for r in doc]) is None:
            return None
        out[kind] = (H.render(doc, encodings={target: kind}), "")
    out["explicit"] = (H.render(doc), "")
    # Every baseline gets exactly the prompt run_single will build from it (payload + its
    # own legend); none is privileged or stripped.
    for rep in ("json", "csv", "offu_v2"):
        name = {"json": "minjson", "csv": "typed_csv"}.get(rep, rep)
        enc = encode_for_condition(doc, Condition(rep, name), COUNTER)
        out[rep] = (enc.payload, enc.legend)
    try:
        text, _, _ = hybrid_offu.choose(doc, COUNTER)
    except Exception:  # noqa: BLE001 - a case the hybrid cannot encode is skipped, not faked
        return None
    out["hybrid"] = (text, "")

    # exact round-trip for every hybrid-carrier payload that was actually produced
    for name in ("baseline", "explicit", *variant_kinds, "hybrid"):
        if name not in out:
            continue
        if H.parse(out[name][0]) != doc:
            return None
    # JSON / CSV / OFFU V2 round-trip through their own decoders
    from entropy42.evaluators.comprehension import build_codec

    for rep, name in (("json", "minjson"), ("csv", "typed_csv"), ("offu_v2", "offu_v2")):
        if build_codec(name, COUNTER).decode(out[rep][0]) != doc:
            return None
    return out


def _random_walk(n: int, seed: int) -> list[dict]:
    """A smooth integer series: a linear trend with a handful of injected anomalies.

    CIC still prices it as delta (small steps beat a literal list), every step stays small so
    `for8` fits, and because only ~5% of rows deviate from the trend `formula`+`resid` also
    encode it. That gives one series on which the *same* primitive family (independent
    offsets, frame-of-reference, formula plus residual) can all be compared.
    """
    rng = random.Random(seed * 131 + 3)
    a = rng.randint(1000, 5000)
    step = rng.choice([3, 5, 7, 11])
    # Distinct row indices for the anomalies; each draws its own offset below, so two rows
    # at different steps never share a column value (compression must earn its saving).
    hits = set(rng.sample(range(1, n + 1), k=max(1, n // 25)))
    rows = []
    for i in range(1, n + 1):
        v = a + (i - 1) * step + (rng.choice([-31, -17, 23, 41]) if i in hits else 0)
        rows.append({"id": i, "v": v, "tag": f"t{i % 9}"})
    return rows


def _question(doc, family, rng, col):
    n = len(doc)
    if family == "dict":
        if col in ("status", "result", "tool", "target", "plan", "category", "region",
                   "tier", "verified"):
            values = sorted({r[col] for r in doc}, key=str)
            v = values[rng.randrange(len(values))]
            if rng.random() < 0.5:
                how = "True" if v is True else "False" if v is False else repr(v)
                return (f"How many rows have {col} = {how}?",
                        str(sum(1 for r in doc if r[col] == v)), "numeric")
            key = "id" if "id" in doc[0] else "step"
            ids = [r[key] for r in doc if r[col] == v]
            pick = ids[rng.randrange(len(ids))]
            return (f"What is the {col} of the row with {key} {pick}?", v, "exact")
    if family == "seq":
        i = rng.randrange(10, n - 10)
        other = [c for c in doc[0] if c not in (col, "id")][0]
        return (f"What is the {other} of the row with id {doc[i]['id']}?",
                doc[i][other], "exact" if isinstance(doc[i][other], str) else "numeric")
    # delta
    i = rng.randrange(10, n - 10)
    if rng.random() < 0.5:
        return (f"What is the value v of the row with id {doc[i]['id']}?",
                str(doc[i]["v"]), "numeric")
    j = rng.randrange(i + 1, n)
    return (f"What is v at id {doc[j]['id']} minus v at id {doc[i]['id']}?",
            str(doc[j]["v"] - doc[i]["v"]), "numeric")


def _make(family, seed):
    try:
        return _make_inner(family, seed)
    except StopIteration:
        # The frozen event_log generator raises when a seed happens to produce no `failed`
        # row while computing its own queries. The document itself is fine, but the family
        # cannot be built, so the seed is skipped rather than patched.
        return None


def _make_inner(family, seed):
    rng = random.Random(seed * 7919 + 11)
    if family == "dict":
        # Only families whose categorical column CIC itself prices with a categorical mode
        # are eligible (event_log status/job, users_defaults plan/status, agent_state
        # target); cat_lookup's columns stay raw in CIC and are the E23 baseline instead.
        fam, target = rng.choice([("event_log", "status"), ("users_defaults", "plan"),
                                  ("agent_state", "target")])
        if fam == "agent_state":
            n = rng.choice([150, 250, 400])
            doc = FAMILIES["agent_state"](n_steps=n, seed=seed).doc
            params = {"n_steps": n, "seed": seed}
        else:
            n = rng.choice([300, 450, 600])
            doc = FAMILIES[fam](n=n, seed=seed).doc
            params = {"n": n, "seed": seed}
        if len({r[target] for r in doc}) > 8:
            return None
        # The hybrid's `default` kind is the carrier's word for CIC's deflt/dict/rle group;
        # accept the case when CIC itself picks a categorical mode for the column.
        mode = CIC(counter=COUNTER, plain_dicts=True).encode(doc).meta["modes"].get(target)
        if mode not in ("dict", "rle", "deflt", "const"):
            return None
        baseline, variants = "dict", ("inv", "runs", "refs")
    elif family == "seq":
        fam = "event_log"
        n = rng.choice([200, 300, 450])
        doc = FAMILIES["event_log"](n=n, seed=seed).doc
        target, expect = "id", "seq"
        params = {"n": n, "seed": seed}
        mode = CIC(counter=COUNTER, plain_dicts=True).encode(doc).meta["modes"].get(target)
        if mode != "seq":
            return None
        baseline, variants = "seq", ("formula", "anchor")
    else:
        # The generator's timestamps never sit near a straight line, so formula+residual
        # cannot compress them. For the delta family we therefore ask a question whose
        # answer is a *difference* of two values, and use a smooth numeric column instead:
        # numeric_grid.a is a random walk we synthesise, which
        #   - CIC encodes as delta,
        #   - supports offsets / frame-of-reference / formula+residual,
        #   - and still needs row alignment to answer.
        fam = "synthetic_linear_walk"
        n = rng.choice([120, 200, 320])
        doc = _random_walk(n, seed)
        target, expect = "v", "delta"
        params = {"n": n, "seed": seed}
        mode = CIC(counter=COUNTER, plain_dicts=True).encode(doc).meta["modes"].get(target)
        if not (mode or "").startswith("delta"):
            return None
        baseline, variants = "delta", ("offsets", "for8", "resid")

    q, a, kind = _question(doc, family, rng, target)
    payloads = _payloads(doc, target, family, baseline, variants)
    if payloads is None:
        return None
    datasets = {"dict": fam, "seq": "event_log", "delta": "synthetic_linear_walk"}
    return {"family": family, "dataset": datasets[family],
            "params": params, "target": target, "baseline_mode": baseline,
            "variants": list(variants), "question": q, "answer": str(a), "kind": kind,
            "n_rows": len(doc),
            "payloads": {k: {"text": v[0], "legend": v[1]} for k, v in payloads.items()},
            # Payload cost is what the model actually receives: payload plus any legend.
            "prompt_tokens": {k: COUNTER.count(v[0] + (("\n" + v[1]) if v[1] else ""))
                              for k, v in payloads.items()}}


def main() -> int:
    cases: list[dict] = []
    for family in ("dict", "seq", "delta"):
        made, seed = 0, 98000
        while made < 8 and seed < 98900:
            seed += 1
            c = _make(family, seed)
            if c is None:
                continue
            made += 1
            c["id"] = f"{family}-{made:02d}"
            cases.append(c)
        if made < 8:
            raise SystemExit(f"{family}: only {made} usable cases found")
    out = ROOT / "datasets" / "e24b_cases.json"
    out.write_text(json.dumps(cases, indent=1), encoding="utf-8")
    h = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]
    (ROOT / "datasets" / "e24b_protocol_hash.txt").write_text(h + "\n")
    print(f"cases={len(cases)} hash={h}")
    for c in cases:
        print(f"  {c['id']:8s} {c['dataset']:12s} n={c['n_rows']:4d} "
              f"{c['question'][:60]:60s} "
              + " ".join(f"{k}={c['prompt_tokens'][k]}" for k in
                         ("baseline", "explicit", "json", "csv", "offu_v2", "hybrid")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
