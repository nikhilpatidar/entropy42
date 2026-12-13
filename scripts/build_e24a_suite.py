"""E24-A: row-alignment layout experiment.

One table per case, rendered under all six alignment arms of `align_arms.py`:
row_explicit (A), col_lists (B), col_anchor8 (C), row_blocks4 (D), defaults_rows (E),
structural (F). Every arm carries identical values; only the spatial arrangement differs.
Each arm's payload is parsed back and asserted equal to the source document before the case
is accepted, so no arm can be answered from a different table.

  python scripts/build_e24a_suite.py

Writes datasets/e24a_cases.json and datasets/e24a_protocol_hash.txt.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import align_arms as A  # noqa: E402
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

# (family, kwargs, query index). Seeds are fresh (>= 96 000) and never used before.
SPECS = [
    ("users_defaults", dict(n=120, n_exc=10, seed=96001), 1),
    ("users_defaults", dict(n=120, n_exc=10, seed=96002), 3),
    ("users_defaults", dict(n=120, n_exc=10, seed=96003), 0),
    ("users_defaults", dict(n=120, n_exc=10, seed=96004), 2),
    ("event_log", dict(n=160, seed=96005), 2),
    ("event_log", dict(n=160, seed=96006), 3),
    ("event_log", dict(n=160, seed=96007), 0),
    ("event_log", dict(n=160, seed=96008), 1),
    ("cat_lookup", dict(n=80, seed=96009), 0),
    ("cat_lookup", dict(n=80, seed=96010), 1),
    ("cat_lookup", dict(n=80, seed=96011), 2),
    ("cat_lookup", dict(n=80, seed=96012), 0),
    ("numeric_grid", dict(n=60, seed=96013), 1),
    ("numeric_grid", dict(n=60, seed=96014), 2),
    ("agent_state", dict(n_steps=40, seed=96015), 0),
    ("agent_state", dict(n_steps=40, seed=96016), 2),
]


def main() -> int:
    counter = get_counter("cl100k")
    cases = []
    for fam, kwargs, qi in SPECS:
        ds = FAMILIES[fam](**kwargs)
        doc, q = ds.doc, ds.queries[qi]
        payloads, tokens, parsed = {}, {}, {}
        for arm in A.ARMS:
            text = A.render(doc, arm)
            back = A.parse(text, arm)
            if back != doc:
                raise AssertionError(f"{fam} {kwargs} {arm}: round-trip mismatch")
            payloads[arm] = {"text": text, "legend": A.LEGENDS[arm]}
            tokens[arm] = counter.count(text)
            parsed[arm] = back
        # Every arm must convey the same table (identical multiset of rows).
        ref = sorted(json.dumps(r, sort_keys=True) for r in doc)
        for arm, back in parsed.items():
            assert sorted(json.dumps(r, sort_keys=True) for r in back) == ref, arm
        cases.append({
            "id": f"e24a-{len(cases):02d}", "family": fam, "params": kwargs,
            "n_rows": len(doc), "question": q.q, "answer": q.answer, "kind": q.kind,
            "payloads": payloads, "prompt_tokens": tokens,
        })

    out = ROOT / "datasets" / "e24a_cases.json"
    out.write_text(json.dumps(cases, indent=1), encoding="utf-8")
    h = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]
    (ROOT / "datasets" / "e24a_protocol_hash.txt").write_text(h + "\n")
    mean = {arm: sum(c["prompt_tokens"][arm] for c in cases) // len(cases) for arm in A.ARMS}
    print(f"cases={len(cases)} arms={len(A.ARMS)} hash={h}")
    print("mean payload tokens: " + "  ".join(f"{k}={v}" for k, v in mean.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
