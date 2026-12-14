#!/usr/bin/env python
"""Build the pre-registered out-of-distribution (OOD) evaluation suite.

This is an *independent* suite: its synthetic families and questions are written here, not in the
E24-B / comprehension generators, and the build never reads any evaluation result. The frozen
codecs are used verbatim:

    json          MinifiedJSON       (entropy42.codecs.tabular_codecs)
    csv           TypedCSVv2         (entropy42.codecs.tabular_v2)
    offu_v2       OffuV2Strict       (entropy42.codecs.tabular_v2)
    toon          ToonCodec          (entropy42.codecs.external; skipped if not importable)
    row_template  RowTemplate        (entropy42.codecs.candidates)  [development arm]
    group_defaults GroupDefaults     (entropy42.codecs.candidates)  [development arm]

Contents (see datasets/ood/GENERATING.md for the full pre-registration):

  A. one real schema already in the repo — UCI Bank Marketing (CC BY 4.0), via the committed
     loader; a case is built only when the hash-verified cache is present. No download.
  B. six independently constructed synthetic families covering correlated records, irregular
     records, nullable/mixed fields, sparse exceptions, numerical data (floats/negatives/signed
     zeros), and an incompressible negative control. Seeds >= 150000.
  C. five deterministic question kinds (retrieval, filtering, counting, aggregation, cross-field)
     whose answers are *computed from the table* and recomputed here before the case is stored.

Every stored payload strict-round-trips to the source table before the case is accepted; a
representation that refuses a table is recorded as unavailable for that case, never dropping it.

Usage: .venv/bin/python scripts/build_ood_suite.py
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import string
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from entropy42.codecs.candidates import GroupDefaults, RowTemplate
from entropy42.codecs.tabular_codecs import MinifiedJSON
from entropy42.codecs.tabular_v2 import OffuV2Strict, TypedCSVv2
from entropy42.exact import strict_equal
from entropy42.tokenizers import get_counter

COUNTER = get_counter("cl100k")

# The frozen base codecs (never wrapped or tuned per case).
BASE: dict[str, Any] = {
    "json": MinifiedJSON(),
    "csv": TypedCSVv2(),
    "offu_v2": OffuV2Strict(COUNTER),
    "row_template": RowTemplate(COUNTER),
    "group_defaults": GroupDefaults(COUNTER),
}

# Pre-registered seeds and sizes.
BASE_SEED = 150000
BANK_SEED = 123  # the loader's own contract; real cases reproduce it exactly
BANK_N = 160
SYNTH_PER_FAMILY = 19  # 6 families * 19 + 6 real = 120 cases
SUITE_CAP = 480  # compute cap: cases * 6 reps * 2 policies * 2 models

# Representations stored per case, in a stable order.
REPS = ("json", "csv", "offu_v2", "toon", "row_template", "group_defaults")


# --------------------------------------------------------------------------- codec plumbing
def _toon_codec():
    try:
        import toon_format  # noqa: F401
    except ImportError:
        return None
    from entropy42.codecs.external import ToonCodec

    return ToonCodec()


def build_payloads(doc: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    """Encode ``doc`` under every representation; strict-round-trip each.

    Returns ``(payloads, unavailable)``. A representation that raises, or whose decode does not
    strict-equal the source, is recorded as unavailable for this case rather than dropping it.
    """
    payloads: dict[str, Any] = {}
    unavailable: list[str] = []
    codecs: dict[str, Any] = dict(BASE)
    toon = _toon_codec()
    if toon is not None:
        codecs["toon"] = toon
    for rep in REPS:
        codec = codecs.get(rep)
        if codec is None:
            unavailable.append(rep)
            continue
        try:
            enc = codec.encode(doc)
        except Exception:
            unavailable.append(rep)
            continue
        try:
            back = codec.decode(enc.payload)
        except Exception:
            unavailable.append(rep)
            continue
        if not strict_equal(back, doc):
            unavailable.append(rep)
            continue
        payloads[rep] = {"text": enc.payload, "legend": enc.legend or ""}
    return payloads, unavailable


# --------------------------------------------------------------------------- synthetic families
# Each family returns (doc, rebuild_params). rebuild_params is enough to regenerate the table
# byte-identically from (family, params), which is how the test re-derives the document.

def _fam_correlated(seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Two columns that always co-vary: grade and quota_pct come from one of three fixed pairs."""
    rng = random.Random(seed)
    n = rng.choice([140, 220, 300, 380])
    pairs = [("bronze", 10), ("silver", 25), ("gold", 50)]
    rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        grade, quota = rng.choice(pairs)
        rows.append({"acct": f"a{i:04d}", "grade": grade, "quota_pct": quota,
                     "active": rng.random() < 0.7})
    return rows, {"n": n, "seed": seed, "pairs": [list(p) for p in pairs]}


def _fam_irregular(seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A meter reading with varying step sizes and one abrupt mid-table shift."""
    rng = random.Random(seed)
    n = rng.choice([120, 200, 260, 340])
    steps = [1, 2, 3, -4]
    reset_at = rng.randint(n // 3, 2 * n // 3)
    reset_delta = rng.choice([-40, -25, 30, 45])
    val = rng.randint(100, 400)
    rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        if i == reset_at:
            val += reset_delta
        else:
            val += rng.choice(steps)
        rows.append({"tick": i, "meter": val, "sensor": f"s{(i % 5)}"})
    return rows, {"n": n, "seed": seed, "steps": steps, "reset_at": reset_at,
                  "reset_delta": reset_delta, "start": None}


def _fam_nullable(seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Nullable and mixed-type fields: int-with-holes, str-with-holes, float, bool."""
    rng = random.Random(seed)
    n = rng.choice([150, 230, 320])
    rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        qty = None if rng.random() < 0.25 else rng.randint(0, 40)
        note = None if rng.random() < 0.3 else rng.choice(["ok", "late", "hold", ""])
        rows.append({"rec": i, "qty": qty, "note": note,
                     "price": round(rng.uniform(-5, 50), 2),
                     "paid": rng.random() < 0.5})
    return rows, {"n": n, "seed": seed}


def _fam_sparse(seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Flat categorical columns with a seeded 2-5% of deviating rows."""
    rng = random.Random(seed)
    n = rng.choice([160, 240, 320, 400])
    frac = rng.uniform(0.02, 0.05)
    n_exc = max(3, int(n * frac))
    rows = [{"ord": i, "region": "emea", "channel": "retail", "units": rng.randint(1, 9)}
            for i in range(1, n + 1)]
    for r in rng.sample(range(n), n_exc):
        rows[r]["region"] = rng.choice(["apac", "amer"])
        rows[r]["channel"] = rng.choice(["online", "partner"])
    return rows, {"n": n, "seed": seed, "frac": round(frac, 4), "n_exc": n_exc}


def _fam_numeric(seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Floats, negatives, signed zeros, and a mixed int/float column."""
    rng = random.Random(seed)
    n = rng.choice([120, 180, 260])
    rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        score = round(rng.uniform(-20, 20), 3)
        if rng.random() < 0.1:
            score = -0.0  # explicit signed zero
        delta = rng.choice([rng.randint(-5, 5), round(rng.uniform(-1, 1), 2)])
        rows.append({"item": f"i{i:03d}", "score": score, "delta": delta})
    return rows, {"n": n, "seed": seed}


def _fam_incompressible(seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A negative control: a unique high-entropy id per row, no structure to exploit."""
    rng = random.Random(seed)
    n = rng.choice([120, 160, 200])
    alphabet = string.ascii_letters + string.digits
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        while True:
            uid = "".join(rng.choice(alphabet) for _ in range(16))
            if uid not in seen:
                seen.add(uid)
                break
        rows.append({"uid": uid, "bucket": rng.randint(0, 3)})
    return rows, {"n": n, "seed": seed}


FAMILIES: dict[str, Callable[[int], tuple[list[dict[str, Any]], dict[str, Any]]]] = {
    "corr_covary": _fam_correlated,
    "irreg_shift": _fam_irregular,
    "nullable_mixed": _fam_nullable,
    "sparse_exc": _fam_sparse,
    "numeric_vals": _fam_numeric,
    "incompressible_neg": _fam_incompressible,
}


# --------------------------------------------------------------------------- question rules
# Each rule returns (question, answer, kind). The answer is a scalar; it is stringified by the
# caller. ``key``/``val`` column choices are deterministic from the seed.

def _fmt_num(x: Any) -> str:
    """Render a number the scorer's numeric comparator accepts, preserving float meaning."""
    if isinstance(x, int) and not isinstance(x, bool):
        return str(x)
    if isinstance(x, float):
        if x.is_integer() and math.isfinite(x):
            return str(int(x))
        return repr(x)
    return str(x)


def _scalar_text(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return v
    return _fmt_num(v)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _seq_sum(xs: list[Any]) -> Any:
    """Left-to-right float sum with 3.11 semantics on every interpreter.

    CPython 3.12 changed the built-in ``sum()`` over floats to Neumaier-compensated
    summation, which moves the last digits of some aggregates and would make the stored
    answers depend on the interpreter. An explicit accumulator reproduces the 3.11 result
    everywhere, so a reader re-runs the rule and gets the stored answer on 3.11, 3.12 and
    3.13 alike. The stored answers were produced this way; do not swap for ``math.fsum``,
    which is a different (correctly rounded) value on two cases.
    """
    acc = 0
    for x in xs:
        acc = acc + x
    return acc


def _col(doc: list[dict[str, Any]], name: str) -> str:
    return name


# The question rules are *deterministic functions of (doc, kind, index)*: no shared RNG stream, so
# regenerating the document and re-running the rule always reproduces the same answer. ``index``
# selects the concrete column / row / value within the family; it is stored per case so a reader
# can re-derive the question.
def _question(doc: list[dict[str, Any]], kind: str, index: int) -> tuple[str, str, str]:
    cols = list(doc[0])
    n = len(doc)
    if kind == "retrieval":
        # exact lookup by key -> a non-key column value
        key, value = _retrieval_cols(doc)
        target = doc[index % n]
        return (
            f"What is the {value} of the row where {key} = {_scalar_text(target[key])}?",
            _scalar_text(target[value]),
            "exact" if isinstance(target[value], str) else "numeric",
        )
    if kind == "filtering":
        c = _filter_col(doc)
        v = sorted({r[c] for r in doc}, key=_sort_key)[index % len({r[c] for r in doc})]
        cnt = sum(1 for r in doc if r[c] == v)
        return f"How many rows have {c} = {_scalar_text(v)}?", str(cnt), "numeric"
    if kind == "counting":
        c = _count_col(doc)
        distinct = sorted({r[c] for r in doc}, key=_sort_key)
        v = distinct[index % len(distinct)]
        cnt = sum(1 for r in doc if r[c] == v)
        return f"How many rows have {c} = {_scalar_text(v)}?", str(cnt), "numeric"
    if kind == "aggregation":
        c = _agg_col(doc)
        op = ("sum", "mean", "min", "max")[index % 4]
        vals = [r[c] for r in doc if _is_num(r[c])]
        if not vals:
            return _question(doc, "counting", index)
        total = _seq_sum(vals)
        a = {"sum": total, "mean": total / len(vals),
             "min": min(vals), "max": max(vals)}[op]
        return f"What is the {op} of the {c} column?", _fmt_num(a), "numeric"
    if kind == "crossfield":
        try:
            c1, c2, answer_col = _crossfield_cols(doc)
        except ValueError:
            # not enough categorical columns for a genuine two-condition lookup; degrade to
            # retrieval so the answer is still computed from the table.
            return _question(doc, "retrieval", index)
        v1 = sorted({r[c1] for r in doc}, key=_sort_key)[0]
        distinct2 = sorted({r[c2] for r in doc}, key=_sort_key)
        v2 = distinct2[index % len(distinct2)]
        hits = [r for r in doc if r[c1] == v1 and r[c2] == v2]
        if not hits:
            return _question(doc, "filtering", index)
        vv = hits[0][answer_col]
        return (
            f"What is the {answer_col} of the row where {c1} = {_scalar_text(v1)} "
            f"and {c2} = {_scalar_text(v2)}?",
            _scalar_text(vv),
            "exact" if isinstance(vv, str) else "numeric",
        )
    raise ValueError(f"unknown question kind {kind!r}")


def _sort_key(v: Any):
    # Stable total order across mixed types for deterministic value selection.
    return (type(v).__name__, str(v))


def _retrieval_cols(doc: list[dict[str, Any]]) -> tuple[str, str]:
    cols = list(doc[0])
    key = next((c for c in cols if c in ("acct", "tick", "rec", "ord", "item", "uid", "id")),
               cols[0])
    value = next((c for c in cols if c != key and not _is_keyish(c)), cols[-1])
    return key, value


def _is_keyish(c: str) -> bool:
    return c in ("uid", "acct")


def _filter_col(doc: list[dict[str, Any]]) -> str:
    cols = list(doc[0])
    cat = [c for c in cols if isinstance(doc[0][c], (str, bool))]
    return cat[0] if cat else cols[0]


def _count_col(doc: list[dict[str, Any]]) -> str:
    cols = list(doc[0])
    cat = [c for c in cols if isinstance(doc[0][c], str) and len({r[c] for r in doc}) <= 8]
    if not cat:
        cat = [c for c in cols if isinstance(doc[0][c], str)]
    return cat[0] if cat else cols[0]


def _agg_col(doc: list[dict[str, Any]]) -> str:
    cols = list(doc[0])
    nums = [c for c in cols if _is_num(doc[0][c])]
    if not nums:
        # no numeric column: aggregation degrades to counting on the first string column
        return _count_col(doc)
    return nums[0]


def _crossfield_cols(doc: list[dict[str, Any]]) -> tuple[str, str, str]:
    cols = list(doc[0])
    cats = [c for c in cols if isinstance(doc[0][c], (str, bool))]
    if len(cats) < 2:
        raise ValueError("cross-field needs two categorical columns")
    c1, c2 = cats[0], cats[1]
    answer_col = next((c for c in cols if c not in (c1, c2)), cols[-1])
    return c1, c2, answer_col


# Question kind rotation across a family's cases: each family exercises all five kinds.
KINDS = ("retrieval", "filtering", "counting", "aggregation", "crossfield")


def kind_for(index: int) -> str:
    return KINDS[index % len(KINDS)]


# --------------------------------------------------------------------------- real (bank marketing)
def _bank_cases() -> list[dict[str, Any]]:
    from entropy42.datasets import bank_marketing

    if not bank_marketing.available():
        print("NOTE: UCI Bank Marketing cache absent; real-world cases skipped "
              "(no download attempted). See datasets/SOURCES.md.", file=sys.stderr)
        return []
    ds = bank_marketing.load(n=BANK_N, seed=BANK_SEED)
    doc = ds.doc
    cases: list[dict[str, Any]] = []
    for j in range(min(6, len(doc))):
        kind = kind_for(j)
        q, a, ak = _question(doc, kind, j)
        # recompute guard: re-run the deterministic rule and require agreement
        q2, a2, ak2 = _question(doc, kind, j)
        if (q2, a2, ak2) != (q, a, ak):
            raise AssertionError(f"bank case {j}: question not reproducible")
        cases.append(_make_case(
            case_id=f"bank-{j:02d}",
            provenance={"dataset": "uci_bank_marketing", "licence": "CC BY 4.0",
                        "loader_seed": BANK_SEED, "n_sample": BANK_N,
                        "source": "src/entropy42/datasets/bank_marketing.py"},
            family="real_uci",
            doc=doc,
            question=q, answer=a, kind=ak,
            rebuild={"kind": kind, "index": j, "family": "real_uci"},
        ))
    return cases


# --------------------------------------------------------------------------- case assembly
def _make_case(
    case_id: str,
    provenance: dict[str, Any],
    family: str,
    doc: list[dict[str, Any]],
    question: str,
    answer: str,
    kind: str,
    rebuild: dict[str, Any],
) -> dict[str, Any]:
    payloads, unavailable = build_payloads(doc)
    return {
        "id": case_id,
        "provenance": provenance,
        "family": family,
        "n_rows": len(doc),
        "question": question,
        "answer": answer,
        "kind": kind,
        "rebuild": rebuild,
        "payloads": payloads,
        "unavailable_reps": unavailable,
    }


def _synth_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    seed = BASE_SEED
    for family in FAMILIES:
        for j in range(SYNTH_PER_FAMILY):
            seed += 1
            doc, params = FAMILIES[family](seed)
            qk = kind_for(j)
            q, a, ak = _question(doc, qk, j)
            # Recompute guard: regenerate the doc from the stored params and re-run the rule.
            doc2 = _rebuild(family, params)
            q2, a2, ak2 = _question(doc2, qk, j)
            if (q2, a2, ak2) != (q, a, ak):
                raise AssertionError(f"{family} seed {seed}: answer not reproducible")
            cases.append(_make_case(
                case_id=f"{family}-{seed}",
                provenance={"dataset": "synthetic_ood", "licence": "MIT",
                            "generator_seed": seed, "builder": "scripts/build_ood_suite.py"},
                family=family,
                doc=doc,
                question=q, answer=a, kind=ak,
                rebuild={"family": family, "params": params, "kind": qk,
                         "index": j, "seed": seed},
            ))
    return cases


def _rebuild(family: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Regenerate a synthetic table from its stored rebuild parameters (deterministic)."""
    doc, _ = FAMILIES[family](params["seed"])
    return doc


# --------------------------------------------------------------------------- sample size
def _required_cases_formula() -> int:
    """Closed-form paired McNemar sample size for non-inferiority at the margin."""
    z_alpha = 1.6449  # one-sided alpha = 0.05
    z_beta = 0.8416  # power = 0.80
    p_d = 0.10  # worst-case discordance
    delta = 0.02  # 2 percentage-point margin
    return math.ceil((z_alpha + z_beta) ** 2 * p_d / delta ** 2)


def _required_cases_sim(trials: int = 4000, n_cases: int = 400) -> int:
    """Empirical case count at which the McNemar test reaches 80% power.

    Draws paired binary outcomes where representation R is worse than typed CSV by the margin
    carried on a 10% discordance base, runs an exact-ish McNemar statistic, and reports the
    smallest n at which the null "R is non-inferior" is rejected with >= 80% frequency.
    """
    rng = random.Random(20261214)
    z = 1.6449
    # Under the alternative the discordant pairs favour CSV; the McNemar chi-square is (b-c)^2/(b+c).
    p_d = 0.10
    delta = 0.02
    # expected discordant split under the alternative: net shift of delta on p_d discordance
    p_r_only = p_d * (0.5 - delta / (2 * p_d))
    p_csv_only = p_d * (0.5 + delta / (2 * p_d))
    best = n_cases
    for n in range(20, n_cases + 1, 20):
        rejects = 0
        for _ in range(trials):
            b = 0  # CSV correct, R wrong
            c = 0  # R correct, CSV wrong
            for _ in range(n):
                u = rng.random()
                if u < p_csv_only:
                    b += 1
                elif u < p_csv_only + p_r_only:
                    c += 1
            if b + c > 0 and (b - c) ** 2 / (b + c) > z ** 2:
                rejects += 1
        power = rejects / trials
        if power >= 0.80:
            best = n
            break
    return best


def _print_sample_size(n_cases: int) -> None:
    formula = _required_cases_formula()
    sim = _required_cases_sim()
    chosen = n_cases
    print(f"[sample size] formula required paired cases ~= {formula}")
    print(f"[sample size] simulation required cases ~= {sim} (capped at search bound 400)")
    print(f"[sample size] chosen suite size = {chosen}; compute cap = {SUITE_CAP}")
    print(f"[sample size] trial count (2 policies x 2 models x 6 reps) = {chosen * 2 * 2 * 6}")
    if chosen < formula:
        print("[sample size] WARNING: the chosen size is BELOW the pre-registered requirement "
              f"({chosen} < {formula}). This suite can detect a large accuracy deficit against "
              "typed CSV but is UNDER-POWERED to certify 2-point non-inferiority at 80% power; "
              "the analysis labels the verdict accordingly. See datasets/ood/GENERATING.md.")


# --------------------------------------------------------------------------- main
def main() -> int:
    cases: list[dict[str, Any]] = []
    cases.extend(_bank_cases())
    cases.extend(_synth_cases())

    # Family coverage check: every required family present.
    present = {c["family"] for c in cases}
    required = set(FAMILIES)
    missing = required - present
    if missing:
        raise SystemExit(f"missing required families: {sorted(missing)}")

    # Unavailable-representation report.
    unavail: dict[str, int] = {}
    for c in cases:
        for rep in c["unavailable_reps"]:
            unavail[rep] = unavail.get(rep, 0) + 1

    out = ROOT / "datasets" / "ood_cases.json"
    out.write_text(json.dumps(cases, indent=1), encoding="utf-8")
    h = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]
    (ROOT / "datasets" / "ood_protocol_hash.txt").write_text(h + "\n")

    _print_sample_size(len(cases))
    print(f"cases={len(cases)} hash={h}")
    print(f"families={sorted(present)}")
    print(f"unavailable reps (count of cases): {unavail or 'none'}")
    for rep in REPS:
        n = sum(1 for c in cases if rep in c["payloads"])
        print(f"  {rep:<15} stored for {n}/{len(cases)} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
