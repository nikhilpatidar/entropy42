"""E24: semantic-accessibility variants, one column replaced at a time.

For each case we build four payloads from the same base CIC payload:
  baseline   the CIC-encoded line for the target column (existing grammar)
  variant    the alternative readable encoding for that column
  explicit   the raw value list for that column
  (plus the untouched base columns in every arm)

Arms:
  dict   : baseline=CIC dict      variant=abbreviations   explicit=raw
  inv    : baseline=CIC dict      variant=inverted ranges explicit=raw
  seq    : baseline=CIC seq       variant=formula         explicit=raw
  anchor : baseline=CIC delta     variant=anchors every 8 explicit=raw
  for    : baseline=CIC delta     variant=frame-of-reference(8) explicit=raw
Only cases where the target column actually uses the expected baseline mode are kept.
New seeds (>= 90 000); every arm round-trip verified.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import variants as V  # noqa: E402
from entropy42.codecs.cic import CIC, CIC_LEGEND  # noqa: E402
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

COUNTER = get_counter("cl100k")
ENC = CIC(counter=COUNTER, plain_dicts=True)


def replace(payload, col, new_line):
    head, *cols = payload.split("\n")
    out = [new_line if line.split(":", 1)[0] == col else line for line in cols]
    return "\n".join([head, *out])


def build(seed, arm):
    if arm in ("dict", "inv"):
        doc = FAMILIES["event_log"](n=160, seed=seed).doc
        col = "status"
        expect = "rle" if arm == "inv" else "dict"
        # CIC chooses rle for status; for the dict arm compare against raw is not fair,
        # so dict arm uses agent_state.target (dict) instead.
        if arm == "dict":
            doc = FAMILIES["agent_state"](n_steps=120, seed=seed).doc
            col = "target"
            expect = "dict"
        i = 20
        q = (f"Which target file was used at step {doc[20]['step']}" if arm == "dict"
             else "What is the status of the row with id 20?")
        a = doc[19]["target"] if arm == "dict" else doc[19]["status"]
        kind = "exact"
    elif arm == "seq":
        doc = FAMILIES["event_log"](n=160, seed=seed).doc
        col, expect = "id", "seq"
        q, a, kind = "What is the status of the row with id 20?", doc[19]["status"], "exact"
    else:
        doc = FAMILIES["event_log"](n=160, seed=seed).doc
        col, expect = "t", "delta"
        q, a, kind = "What is the timestamp t of the row with id 20?", str(doc[19]["t"]), "numeric"
    base = ENC.encode(doc)
    if base.meta["modes"].get(col) != expect:
        return None
    vals = [r[col] for r in doc]
    typ = "str" if isinstance(vals[0], str) else "int"
    if arm == "dict":
        vline = V.dict_abbrev(col, vals)
    elif arm == "inv":
        vline = V.inv_ranges(col, vals)
    elif arm == "seq":
        vline = V.seq_formula(col, vals)
    elif arm == "anchor":
        vline = V.seq_anchor(col, vals, 8)
    else:
        vline = V.delta_for(col, vals, 8)
    if not vline:
        return None
    vline = f"{col}:{typ} " + vline.split(": ", 1)[1]
    els = ENC._encode_mode("raw", vals, {})
    eline = f"{col}:{typ} {els}"
    arms = {"baseline": base.payload, "variant": replace(base.payload, col, vline),
            "explicit": replace(base.payload, col, eline)}
    # verify all three reconstruct: baseline via CIC; variant via its own parser;
    # explicit via CIC. The variant line is not CIC grammar, so decode it separately.
    if ENC.decode(arms["baseline"]) != doc or ENC.decode(arms["explicit"]) != doc:
        return None
    parsed = {"dict": lambda b: V.parse_dict_abbrev(b, typ),
              "inv": lambda b: V.parse_inv_ranges(b, typ),
              "seq": lambda b: V.parse_seq_formula(b, typ),
              "anchor": lambda b: V.parse_seq_anchor(b, typ),
              "for": lambda b: V.parse_delta_for(b, typ)}[arm]
    vbody = arms["variant"].splitlines()
    vline_found = [l for l in vbody if l.startswith(col + ":")]
    if len(vline_found) != 1:
        return None
    body = vline_found[0].split(": ", 1)[1].split(" ", 1)[1] if " " in vline_found[0].split(": ", 1)[1] else vline_found[0].split(": ", 1)[1]
    if parsed(body) != vals:
        return None
    return {"family": "event_log", "params": {"n": 160, "seed": seed},
            "col": col, "arm": arm, "question": q, "answer": a, "kind": kind,
            "payloads": {k: v for k, v in arms.items()},
            "prompt_tokens": {k: COUNTER.count(v) for k, v in arms.items()}}


def main():
    out = []
    for arm in ("dict", "inv", "seq", "anchor", "for"):
        made, seed = 0, 90000
        while made < 8 and seed < 90600:
            seed += 1
            c = build(seed, arm)
            if c is None:
                continue
            made += 1
            c["id"] = f"{arm}-{made:02d}"
            out.append(c)
    Path("datasets/e24_cases.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    h = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()[:12]
    Path("datasets/e24_protocol_hash.txt").write_text(h + "\n")
    import collections
    by = collections.defaultdict(list)
    for c in out:
        by[c["arm"]].append(c)
    for arm, v in by.items():
        print(f"{arm:7s} n={len(v):2d} " + " ".join(
            f"{k}={sum(x['prompt_tokens'][k] for x in v) // len(v)}" for k in
            ("baseline", "variant", "explicit")))
    print("total", len(out), "hash", h)


if __name__ == "__main__":
    main()
