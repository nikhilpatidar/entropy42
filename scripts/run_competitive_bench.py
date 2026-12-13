"""E17: competitive offline benchmark — CIC vs TOON / JTON / ONTO / minjson / CSV / OFFU V2.

Every representation carries identical information and is verified by decode-to-equality.
Measures payload tokens, legend tokens, complete prompt tokens (harness template), latency.

Run:  .venv-bench/bin/python scripts/run_competitive_bench.py
"""
import hashlib
import importlib.metadata as md
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import onto  # noqa: E402
import toon_format  # noqa: E402
import jton  # noqa: E402

from entropy42.codecs import MinifiedJSON, TypedCSV  # noqa: E402
from entropy42.codecs.tabular import parse_scalar  # noqa: E402
from entropy42.codecs.cic import CIC  # noqa: E402
from entropy42.codecs.offu_v2 import OffuV2  # noqa: E402
from entropy42.datasets import bank_marketing  # noqa: E402
from entropy42.datasets.synthetic import FAMILIES  # noqa: E402
from entropy42.evaluators.comprehension import PROMPT_TEMPLATE  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results"
COUNTER = get_counter("cl100k")

FRESH_SEEDS = {
    "users_defaults": [101, 202],
    "event_log": [103, 204],
    "cat_lookup": [107, 208],
    "numeric_grid": [109, 210],
    "agent_state": [113, 214],
    "incompressible": [127, 216],
}
CONFIG_SEEDS = {"users_defaults": 7, "event_log": 11, "cat_lookup": 23,
                "numeric_grid": 31, "agent_state": 41, "incompressible": 53}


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


def codec_rep(codec):
    def enc(doc):
        res = codec.encode(doc)
        return res.payload, (res.legend or "")
    def dec(payload):
        return codec.decode(payload)
    return enc, dec, "codec"


def text_rep(enc_fn, dec_fn):
    def enc(doc):
        return enc_fn(doc), ""
    return enc, dec_fn, "text"


def jton_rep():
    def enc(doc):
        return jton.dumps(doc), jton.format_hint("zen_grid")
    return enc, jton.loads, "text"


def get_representations():
    return {
        "minjson": codec_rep(MinifiedJSON()),
        "csv": codec_rep(TypedCSV()),
        "toon": text_rep(toon_format.dumps, toon_format.loads),
        "jton": jton_rep(),
        "onto": text_rep(lambda d: onto.dumps(d, entity_name="T"), onto.loads),
        "offu_v2": codec_rep(OffuV2(counter=COUNTER)),
        "cic": codec_rep(CIC(counter=COUNTER)),
        "cic_nosearch": codec_rep(CIC(counter=COUNTER, local_search=False)),
        "cic_norules": codec_rep(CIC(counter=COUNTER, allowed=(
            "raw", "const", "dict", "rle", "delta", "dadelta5", "dadelta10"))),
        "cic_core": codec_rep(CIC(counter=COUNTER, allowed=("raw", "dict", "rle"))),
    }


def build_datasets():
    ds = {}
    for fam, seed in CONFIG_SEEDS.items():
        ds[fam] = FAMILIES[fam](seed=seed)
    for fam, seeds in FRESH_SEEDS.items():
        for s in seeds:
            ds[f"{fam}_s{s}"] = FAMILIES[fam](seed=s)
    if bank_marketing.available():
        ds["bank_marketing"] = bank_marketing.load()
    ds["users_1000_s77"] = FAMILIES["users_defaults"](n=1000, n_exc=15, seed=77)
    return ds


def main():
    datasets = build_datasets()
    reps = get_representations()
    versions = {
        "toon-format": md.version("toon-format"),
        "jton": md.version("jton"),
        "onto": md.version("onto"),
        "onto_git": "ea168805cb9950378a1040ca6ee73daf53243bd3",
        "tokenizer": "tiktoken cl100k_base",
        "python": sys.version.split()[0],
    }
    rows = []
    for ds_name, d in datasets.items():
        doc = d.doc
        base_payload = MinifiedJSON().encode(doc).payload
        minjson_tokens = COUNTER.count(base_payload)
        base_prompt = PROMPT_TEMPLATE.format(payload=base_payload, legend_note="", question="Q")
        base_prompt_tokens = COUNTER.count(base_prompt)
        for rep, (enc, dec, _kind) in reps.items():
            t0 = time.perf_counter()
            try:
                payload, legend = enc(doc)
                enc_err = None
            except Exception as exc:  # noqa: BLE001
                enc_err = f"{type(exc).__name__}: {str(exc)[:160]}"
            enc_ms = (time.perf_counter() - t0) * 1000
            if enc_err is not None:
                rows.append({"dataset": ds_name, "rep": rep, "ok": False, "error": enc_err})
                print(f"{ds_name:22s} {rep:13s} REFUSED {enc_err[:70]}")
                continue
            t0 = time.perf_counter()
            try:
                back = dec(payload)
                dec_err = None
            except Exception as exc:  # noqa: BLE001
                dec_err = f"{type(exc).__name__}: {str(exc)[:160]}"
            dec_ms = (time.perf_counter() - t0) * 1000
            ok = dec_err is None and equal(doc, back)
            payload_tokens = COUNTER.count(payload)
            legend_tokens = COUNTER.count(legend) if legend else 0
            prompt = PROMPT_TEMPLATE.format(
                payload=payload,
                legend_note=(f"\nFormat explanation: {legend}\n" if legend else ""),
                question="Q")
            prompt_tokens = COUNTER.count(prompt)
            row = {
                "dataset": ds_name, "rep": rep, "ok": True, "roundtrip": ok,
                "decode_error": dec_err, "n_rows": len(doc), "n_cols": len(doc[0]),
                "minjson_tokens": minjson_tokens,
                "payload_tokens": payload_tokens, "legend_tokens": legend_tokens,
                "prompt_tokens": prompt_tokens,
                "payload_chars": len(payload),
                "ratio_payload": round(payload_tokens / minjson_tokens, 4),
                "ratio_prompt": round(prompt_tokens / base_prompt_tokens, 4),
                "encode_ms": round(enc_ms, 2), "decode_ms": round(dec_ms, 2),
            }
            rows.append(row)
            print(f"{ds_name:22s} {rep:13s} payload={payload_tokens:8d} "
                  f"prompt={prompt_tokens:8d} rt={'OK' if ok else 'FAIL'}")
    cfg = {"fresh_seeds": FRESH_SEEDS, "config_seeds": CONFIG_SEEDS, "reps": list(reps)}
    h = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:12]
    out = RESULTS / f"competitive-{time.strftime('%Y%m%dT%H%M%S')}-{h}.json"
    out.write_text(json.dumps({"versions": versions, "config": cfg, "rows": rows}, indent=1),
                   encoding="utf-8")
    n_fail = sum(1 for r in rows if not r.get("ok") or not r.get("roundtrip", True))
    print(f"\nrows={len(rows)} failures={n_fail}; wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
