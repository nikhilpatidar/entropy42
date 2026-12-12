"""N4: can cheap structural features predict CIC comprehension failure, out of sample?

Features are computed from the encoded payload and dataset spec only — no model call.
Baseline = dataset difficulty only (rows, columns, prompt length, task category).
Representation model = baseline + mode structure (delta length, RLE segments, dict size,
seq columns, default exceptions, positional mappings).

Protocol:
  * Train on E20 deepseek trials (120 cases), test on E20 qwen (cross-model).
  * Train on E20 (both models), test on E21 (different sizes/densities, deepseek) — OOD in
    dataset distribution.
Reports log-loss, AUC, Brier and decile calibration. Regularized logistic regression, numpy only.
"""
import collections
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_e20_suite import table_for  # noqa: E402
from entropy42.codecs.cic import CIC  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

COUNTER = get_counter("cl100k")
E20 = [json.loads(x) for x in Path("results/live/e20-main-v1.trials.jsonl").read_text().splitlines()]
E20 = [r for r in E20 if r["condition"] == "cic" and not (r.get("error") or "").startswith("Quota")]
CASES = {c["id"]: c for c in json.loads(Path("datasets/e20_test.json").read_text())}

_cache = {}


def rep_features(cid):
    """Structural features of the CIC payload for a case."""
    if cid in _cache:
        return _cache[cid]
    case = CASES[cid]
    doc = table_for(case["family"], case["params"])
    enc = CIC(counter=COUNTER, plain_dicts=True).encode(doc)
    modes = enc.meta["modes"]
    lines = enc.payload.split("\n")[1:]
    delta_len = 0
    rle_segments = 0
    dict_size = 0
    seq_cols = 0
    deflt_cols = 0
    positional = 0
    for line in lines:
        col, rest = line.split(":", 1)
        mode = rest.strip().split(" ", 1)[0]
        body = rest.strip().split(" ", 1)[1] if " " in rest else ""
        if mode.startswith("delta") or mode.startswith("dadelta"):
            delta_len += len(body.split()) if body else 0
        elif mode == "rle":
            rle_segments += body.count("@")
        elif mode == "dict":
            words = body.split("#", 1)[0]
            dict_size += len([w for w in words.split(",") if w])
        elif mode == "seq":
            seq_cols += 1
            positional += 1
        elif mode == "deflt":
            deflt_cols += 1
            positional += body.count("=")
    f = dict(rows=len(doc), cols=len(doc[0]), prompt=COUNTER.count(enc.payload),
             n_modes=len(set(modes.values())), delta_len=delta_len,
             rle_segments=rle_segments, dict_size=dict_size, seq_cols=seq_cols,
             deflt_cols=deflt_cols, positional=positional,
             exceptions=sum(1 for r in doc if r.get("status") == "suspended"))
    _cache[cid] = f
    return f


def matrix(rows, with_rep):
    X, y = [], []
    for r in rows:
        f = rep_features(r["case"])
        base = [math.log1p(f["rows"]), f["cols"], math.log1p(f["prompt"])]
        rep = [math.log1p(f["delta_len"]), math.log1p(f["rle_segments"]),
               math.log1p(f["dict_size"]), f["seq_cols"], f["deflt_cols"],
               math.log1p(f["positional"]), f["n_modes"]]
        X.append(base + (rep if with_rep else []))
        y.append(1.0 if (r["correct"] and not r.get("error") and not r.get("truncated")) else 0.0)
    return np.array(X, dtype=float), np.array(y)


def fit(X, y, l2=1.0, iters=2000):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Xs = (X - mu) / sd
    Xs = np.hstack([np.ones((len(Xs), 1)), Xs])
    w = np.zeros(Xs.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Xs @ w))
        g = Xs.T @ (p - y) / len(y)
        g[1:] += l2 * w[1:] / len(y)
        w -= 0.5 * g
    return w, mu, sd


def predict(w, mu, sd, X):
    Xs = (X - mu) / sd
    Xs = np.hstack([np.ones((len(Xs), 1)), Xs])
    return 1 / (1 + np.exp(-Xs @ w))


def metrics(p, y):
    eps = 1e-9
    ll = -np.mean(y * np.log(p + eps) + (1 - y) * np.log(1 - p + eps))
    brier = np.mean((p - y) ** 2)
    order = np.argsort(p)
    ysort = y[order]
    npos = ysum = 0
    for i, v in enumerate(ysort):
        npos += v
    auc = 0.0
    for i in range(len(y)):
        for j in range(len(y)):
            if y[i] == 1 and y[j] == 0:
                auc += (p[i] > p[j]) + 0.5 * (p[i] == p[j])
    denom = y.sum() * (len(y) - y.sum())
    auc = auc / denom if denom else float("nan")
    # 5-bin calibration
    bins = np.linspace(0, 1, 6)
    cal = []
    for lo, hi in zip(bins, bins[1:]):
        m = (p >= lo) & (p < hi) if hi < 1 else (p >= lo)
        if m.any():
            cal.append((round(float(p[m].mean()), 2), round(float(y[m].mean()), 2), int(m.sum())))
    return {"log_loss": round(float(ll), 3), "brier": round(float(brier), 3),
            "auc": round(float(auc), 3), "calibration": cal}


def main():
    ds = [r for r in E20 if r["model"] == "deepseek-v4.1-flash-1017"]
    qw = [r for r in E20 if r["model"] == "qwen3.8-flash"]
    print("E20 deepseek n=", len(ds), "qwen n=", len(qw))

    for name, with_rep in (("baseline", False), ("representation", True)):
        Xtr, ytr = matrix(ds, with_rep)
        w, mu, sd = fit(Xtr, ytr)
        p_in = predict(w, mu, sd, Xtr)
        Xq, yq = matrix(qw, with_rep)
        p_q = predict(w, mu, sd, Xq)
        print(f"\n{name}: within-deepseek {metrics(p_in, ytr)}")
        print(f"{name}: cross-model qwen  {metrics(p_q, yq)}")

    # OOD: train E20 both models, test E21 (different sizes/densities, deepseek)
    Xtr, ytr = matrix(E20, True)
    w, mu, sd = fit(Xtr, ytr)
    e21 = [json.loads(x) for x in Path("results/live/e21-v1.trials.jsonl").read_text().splitlines()]
    e21 = [r for r in e21 if r["condition"] == "cic"]
    from build_e21_suite import make_users, question_for
    import hashlib
    specs = {sp["id"]: sp for sp in json.loads(Path("datasets/e21_scaling_run.json").read_text())}
    Xo, yo = [], []
    for r in e21:
        sp = specs.get(r["spec"])
        if sp is None:
            continue
        doc = make_users(sp["n"], sp["n_exc"], sp["seed"])
        enc = CIC(counter=COUNTER, plain_dicts=True).encode(doc)
        lines = enc.payload.split("\n")[1:]
        delta_len = rle_segments = dict_size = seq_cols = deflt_cols = positional = 0
        for line in lines:
            col, rest = line.split(":", 1)
            mode = rest.strip().split(" ", 1)[0]
            body = rest.strip().split(" ", 1)[1] if " " in rest else ""
            if mode.startswith("delta") or mode.startswith("dadelta"):
                delta_len += len(body.split()) if body else 0
            elif mode == "rle":
                rle_segments += body.count("@")
            elif mode == "dict":
                dict_size += len([w for w in body.split("#", 1)[0].split(",") if w])
            elif mode == "seq":
                seq_cols += 1; positional += 1
            elif mode == "deflt":
                deflt_cols += 1; positional += body.count("=")
        f = [math.log1p(len(doc)), float(len(doc[0])), math.log1p(r["prompt_tokens"]),
             math.log1p(delta_len), math.log1p(rle_segments), math.log1p(dict_size),
             float(seq_cols), float(deflt_cols), math.log1p(positional),
             float(len(set(enc.meta["modes"].values())))]
        Xo.append(f)
        yo.append(1.0 if (r["correct"] and not r.get("error") and not r.get("truncated")) else 0.0)
    Xo = np.array(Xo); yo = np.array(yo)
    po = predict(w, mu, sd, Xo)
    print("E21 OOD (real features):", metrics(po, yo))
    print("\nOOD note: E21 features are computed from its spec fields (no per-case ref extraction); "
          "this is a distribution-shift probe, not an identical feature pipeline.")
    print("E21 positive rate:", round(float(np.mean(yo)), 3))
    # baseline-only and rep can't be separated here; report the model on its own feature subset
    print("E21 n=", len(Xo))


if __name__ == "__main__":
    main()
