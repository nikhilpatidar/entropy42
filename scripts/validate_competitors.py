"""Validate competitor round-trips rigorously (encode -> decode -> structural equality).

Writes results/competitors-validation-<hash>.json and prints one line per (dataset, format).
"""
import importlib.metadata as md
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import onto  # noqa: E402
import toon_format  # noqa: E402
import jton  # noqa: E402

from entropy42.datasets import all_datasets  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results"


def equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    return a == b


def first_diff(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if not equal(x, y):
            return i, x, y
    return None


FORMATS = {
    "toon": (lambda d, name: toon_format.dumps(d), lambda s: toon_format.loads(s)),
    "jton": (lambda d, name: jton.dumps(d), lambda s: jton.loads(s)),
    "onto": (lambda d, name: onto.dumps(d, entity_name="T"), lambda s: onto.loads(s)),
}


def main():
    versions = {
        "toon-format": md.version("toon-format"),
        "jton": md.version("jton"),
        "onto": md.version("onto"),
        "onto_git": "ea168805cb9950378a1040ca6ee73daf53243bd3",
        "python": sys.version.split()[0],
    }
    rows = []
    for ds_name, ds in all_datasets().items():
        doc = ds.doc
        for fmt, (enc_f, dec_f) in FORMATS.items():
            row = {"dataset": ds_name, "format": fmt, "n_rows": len(doc)}
            t0 = time.perf_counter()
            try:
                s = enc_f(doc, ds_name)
            except Exception as exc:  # noqa: BLE001
                row.update(ok=False, stage="encode", error=f"{type(exc).__name__}: {exc}"[:200])
                row["ms"] = round((time.perf_counter() - t0) * 1000, 2)
                rows.append(row)
                continue
            enc_ms = (time.perf_counter() - t0) * 1000
            t0 = time.perf_counter()
            try:
                back = dec_f(s)
            except Exception as exc:  # noqa: BLE001
                row.update(ok=False, stage="decode", error=f"{type(exc).__name__}: {exc}"[:200],
                           chars=len(s), enc_ms=round(enc_ms, 2))
                row["ms"] = round(enc_ms + (time.perf_counter() - t0) * 1000, 2)
                rows.append(row)
                continue
            dec_ms = (time.perf_counter() - t0) * 1000
            if not isinstance(back, list):
                row.update(ok=False, stage="shape", error=f"decoded {type(back).__name__}")
            elif len(back) != len(doc):
                row.update(ok=False, stage="rows", error=f"{len(back)} != {len(doc)}")
            else:
                d = first_diff(doc, back)
                if d is None:
                    row.update(ok=True, stage="done")
                else:
                    i, x, y = d
                    row.update(ok=False, stage="value", error=f"row {i}: {x!r} != {y!r}"[:200],
                               sample_row=i,
                               sample_keys=sorted(doc[i])[:6])
            row.update(chars=len(s), enc_ms=round(enc_ms, 2), dec_ms=round(dec_ms, 2))
            rows.append(row)
    by = {}
    for r in rows:
        by.setdefault(r["dataset"], {})[r["format"]] = r
    for ds_name in by:
        for r in rows:
            if r["dataset"] == ds_name:
                st = "OK" if r["ok"] else "FAIL"
                print(f"{ds_name:18s} {r['format']:5s} {st:4s} chars={r.get('chars', 0):8d} "
                      f"enc={r.get('enc_ms', 0):8.2f} dec={r.get('dec_ms', 0):8.2f} "
                      f"{'' if r['ok'] else r.get('stage', '') + ': ' + r.get('error', '')}")
    out = RESULTS / f"competitors-validation-{versions['onto_git'][:8]}.json"
    out.write_text(json.dumps({"versions": versions, "rows": rows}, indent=1), encoding="utf-8")
    n_ok = sum(1 for r in rows if r["ok"])
    print(f"\n{n_ok}/{len(rows)} valid; wrote {out}")


if __name__ == "__main__":
    main()
