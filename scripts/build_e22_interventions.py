"""E22: controlled primitive interventions.

Each case produces TWO payloads that are byte-identical except for ONE column's line:
the implicit encoding CIC chose for that column, versus explicit `raw` values. The header,
legend, all other columns and the question are identical, so any paired difference is caused
by that transformation alone.

Interventions:
  A delta        -> raw absolute values      (event_log.t)
  B rle          -> raw values               (event_log.status, agent_state.result)
  C deflt        -> raw values               (users_defaults.status/verified/plan)
  D dict         -> raw semantic values      (agent_state.tool/target, cat_lookup.category)
  E seq          -> raw values               (id / step columns)
  F positional id (seq/const id) -> raw explicit ids (alignment cue)

RLE "semantically labelled pairs" (a different RLE spelling) would need a grammar change; it
is NOT tested here and is reported as untested rather than approximated.

New seeds only (>= 50,000). Every payload is round-trip verified.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs.cic import CIC, CIC_LEGEND  # noqa: E402
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

COUNTER = get_counter("cl100k")
CIC_ENC = CIC(counter=COUNTER, plain_dicts=True)


def split_payload(payload):
    lines = payload.split("\n")
    head, cols = lines[0], lines[1:]
    return head, cols


def replace_column(payload, col, new_mode, values):
    """Return payload with `col`'s line replaced by `new_mode` encoding of values."""
    head, cols = split_payload(payload)
    body = CIC_ENC._encode_mode(new_mode, values, {})
    if body is None:
        return None
    out = []
    replaced = False
    for line in cols:
        if line.split(":", 1)[0] == col:
            out.append(f"{col}:{CIC_ENC._type_of(values)} {body}")
            replaced = True
        else:
            out.append(line)
    if not replaced:
        return None
    return "\n".join([head, *out])


# small helpers on the codec instance (kept here so cic.py stays untouched)
def _type_of(values):
    from entropy42.codecs.tabular import column_type

    return column_type(list(values))


CIC_ENC._type_of = staticmethod(_type_of)


def build_case(kind, seed):
    """Return dict with family, params, doc, question, answer, target column and implicit mode."""
    rng = __import__("random").Random(seed * 31 + 7)
    if kind in ("delta", "rle", "seq", "positional"):
        n = rng.choice([120, 200, 300])
        doc = FAMILIES["event_log"](n=n, seed=seed).doc
        if kind == "delta":
            i = rng.randrange(10, len(doc) - 5)
            return dict(kind=kind, family="event_log", params={"n": n, "seed": seed}, doc=doc,
                        col="t", question=f"What is the timestamp t of the row with id {doc[i]['id']}?",
                        answer=str(doc[i]["t"]), qkind="numeric")
        if kind == "rle":
            return dict(kind=kind, family="event_log", params={"n": n, "seed": seed}, doc=doc,
                        col="status", question="How many rows have status failed?",
                        answer=str(sum(1 for r in doc if r["status"] == "failed")), qkind="numeric")
        if kind == "seq":
            i = rng.randrange(1, len(doc) - 1)
            return dict(kind=kind, family="event_log", params={"n": n, "seed": seed}, doc=doc,
                        col="id", question=f"What is the status of the row with id {i}?",
                        answer=doc[i - 1]["status"], qkind="exact")
        # positional: same question, but the id column carries the alignment cue
        i = rng.randrange(1, len(doc) - 1)
        return dict(kind=kind, family="event_log", params={"n": n, "seed": seed}, doc=doc,
                    col="id", question=f"What is the timestamp t of the row with id {i}?",
                    answer=str(doc[i - 1]["t"]), qkind="numeric")

    if kind == "deflt":
        n = rng.choice([300, 600, 1000])
        n_exc = max(3, round(n * rng.choice([0.01, 0.02, 0.05])))
        doc = FAMILIES["users_defaults"](n=n, n_exc=n_exc, seed=seed).doc
        col = rng.choice(["status", "verified", "plan"])
        if rng.random() < 0.5:
            val = {"status": "suspended", "verified": False, "plan": "premium"}[col]
            q = {"status": "How many users have status suspended?",
                 "verified": "How many users are not verified?",
                 "plan": "How many users have plan premium?"}[col]
            ans = sum(1 for r in doc if r[col] == val)
        else:
            q = "How many users have plan premium and are NOT verified?"
            ans = sum(1 for r in doc if r["plan"] == "premium" and not r["verified"])
            col = "plan"
        return dict(kind=kind, family="users_defaults", params={"n": n, "n_exc": n_exc, "seed": seed},
                    doc=doc, col=col, question=q, answer=str(ans), qkind="numeric")

    if kind == "dict":
        n = rng.choice([100, 300])
        doc = FAMILIES["agent_state"](n_steps=n, seed=seed).doc
        i = rng.randrange(0, len(doc))
        return dict(kind=kind, family="agent_state", params={"n_steps": n, "seed": seed}, doc=doc,
                    col="target", question=f"Which target file was used at step {doc[i]['step']}?",
                    answer=doc[i]["target"], qkind="exact")

    raise KeyError(kind)


def build_pairs(case):
    """Return (implicit_payload, explicit_payload, implicit_mode) or None if not constructible."""
    enc = CIC_ENC.encode(case["doc"])
    mode = enc.meta["modes"].get(case["col"])
    values = [r[case["col"]] for r in case["doc"]]
    if mode not in ("delta", "dadelta5", "dadelta10", "rle", "deflt", "dict", "seq", "const"):
        return None
    explicit = replace_column(enc.payload, case["col"], "raw", values)
    if explicit is None:
        return None
    # verify both reconstruct exactly
    if CIC_ENC.decode(enc.payload) != case["doc"]:
        return None
    if CIC_ENC.decode(explicit) != case["doc"]:
        return None
    # verify the payloads differ only in that line
    a = enc.payload.split("\n")
    b = explicit.split("\n")
    if len(a) != len(b) or [x for x in a if x.split(":", 1)[0] != case["col"]] != \
            [x for x in b if x.split(":", 1)[0] != case["col"]]:
        return None
    return enc.payload, explicit, mode


def main():
    out = []
    for kind in ("delta", "rle", "deflt", "dict", "seq", "positional"):
        made = 0
        seed = 50000
        attempts = 0
        while made < 12 and attempts < 400:
            seed += 1
            attempts += 1
            case = build_case(kind, seed)
            pairs = build_pairs(case)
            if pairs is None:
                continue
            made += 1
            out.append({
                "id": f"{kind}-{made:02d}", "kind": kind, "family": case["family"],
                "params": case["params"], "col": case["col"], "mode": pairs[2],
                "question": case["question"], "answer": case["answer"], "qkind": case["qkind"],
                "payload_implicit": pairs[0], "payload_explicit": pairs[1],
                "prompt_tokens_implicit": COUNTER.count(pairs[0]),
                "prompt_tokens_explicit": COUNTER.count(pairs[1]),
            })
    Path("datasets/e22_interventions.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    h = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()[:12]
    Path("datasets/e22_protocol_hash.txt").write_text(h + "\n")
    by = {}
    for c in out:
        by.setdefault(c["kind"], []).append(c)
    for k, v in by.items():
        print(f"{k:11s} n={len(v):2d} modes={sorted({x['mode'] for x in v})} "
              f"tokens implicit/explicit mean="
              f"{sum(x['prompt_tokens_implicit'] for x in v) // len(v)}/"
              f"{sum(x['prompt_tokens_explicit'] for x in v) // len(v)}")
    print("hash", h)


if __name__ == "__main__":
    main()
