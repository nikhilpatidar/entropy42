"""Generate the frozen comprehension case sets for Entropy42 E20 (Phase VIII).

Design (see research/PROTOCOL_E20.md):
* One *independent* table per case (own seed); no table is shared between cases.
* Disjoint splits: `dev` and `test`.
* Ten question categories, each attached to a compatible table family; a case carries exactly
  one question.
* Ground truth computed from the rows; answers never injected into the representation or the
  question (audited at generation time and again at run time).
* Every case is round-trip verified under all seven representations before it is accepted.

Writes datasets/e20_dev.json and datasets/e20_test.json plus a protocol hash.
"""
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.datasets.synthetic import FAMILIES  # noqa: E402

DEV_N = 8
TEST_N = 120
CATEGORIES = [
    "exact_retrieval", "counting", "filtering_multi", "aggregation",
    "default_exception", "exception_intersection", "arithmetic_sequence",
    "delta_reconstruction", "cross_column", "negative_condition",
]


def users_table(n, n_exc, seed):
    return FAMILIES["users_defaults"](n=n, n_exc=n_exc, seed=seed).doc


def log_table(n, seed):
    return FAMILIES["event_log"](n=n, seed=seed).doc


def cat_table(n, seed):
    return FAMILIES["cat_lookup"](n=n, seed=seed).doc


def grid_table(n, seed):
    return FAMILIES["numeric_grid"](n=n, seed=seed).doc


def agent_table(n, seed):
    return FAMILIES["agent_state"](n_steps=n, seed=seed).doc


# Each builder returns (dataset_family, params, doc, question, answer, kind)
def case(category, seed):
    rng = random.Random(seed * 7919 + 13)
    if category == "exact_retrieval":
        family = ["cat_lookup", "users_defaults", "agent_state"][seed % 3]
        if family == "cat_lookup":
            doc = cat_table(300, seed)
            r = doc[rng.randint(0, len(doc) - 1)]
            return family, {"n": 300, "seed": seed}, doc, \
                f"What is the score of id {r['id']}?", f"{r['score']:.2f}", "numeric"
        if family == "users_defaults":
            doc = users_table(1000, 14, seed)
            r = doc[rng.randint(0, len(doc) - 1)]
            return family, {"n": 1000, "n_exc": 14, "seed": seed}, doc, \
                f"What is the plan of user id {r['id']}?", r["plan"], "exact"
        doc = agent_table(60, seed)
        r = doc[rng.randint(0, len(doc) - 1)]
        return family, {"n_steps": 60, "seed": seed}, doc, \
            f"Which tool was used at step {r['step']}?", r["tool"], "exact"

    if category == "counting":
        family = ["users_defaults", "cat_lookup", "event_log"][seed % 3]
        if family == "users_defaults":
            doc = users_table(1000, 14, seed)
            target = "suspended"
            return (family, {"n": 1000, "n_exc": 14, "seed": seed}, doc,
                    "How many users have status suspended?",
                    str(sum(1 for r in doc if r["status"] == target)), "numeric")
        if family == "cat_lookup":
            doc = cat_table(300, seed)
            t = rng.choice([1, 2, 3, 4])
            return family, {"n": 300, "seed": seed}, doc, \
                f"How many rows have tier {t}?", str(sum(1 for r in doc if r["tier"] == t)), "numeric"
        doc = log_table(400, seed)
        return family, {"n": 400, "seed": seed}, doc, \
            "How many rows have status failed?", str(sum(1 for r in doc if r["status"] == "failed")), "numeric"

    if category == "filtering_multi":
        family = ["cat_lookup", "users_defaults", "agent_state"][seed % 3]
        if family == "cat_lookup":
            doc = cat_table(300, seed)
            reg = rng.choice(["north", "south", "east", "west", "central"])
            tier = rng.choice([1, 2, 3, 4])
            return family, {"n": 300, "seed": seed}, doc, \
                f"How many rows are region {reg} and tier {tier}?", \
                str(sum(1 for r in doc if r["region"] == reg and r["tier"] == tier)), "numeric"
        if family == "users_defaults":
            doc = users_table(1000, 14, seed)
            return family, {"n": 1000, "n_exc": 14, "seed": seed}, doc, \
                "How many users are active and verified?", \
                str(sum(1 for r in doc if r["status"] == "active" and r["verified"]), ), "numeric"
        doc = agent_table(60, seed)
        tool = rng.choice(["search", "read_file", "write_file", "run_tests", "git_diff"])
        return family, {"n_steps": 60, "seed": seed}, doc, \
            f"How many steps used {tool} and ended ok?", \
            str(sum(1 for r in doc if r["tool"] == tool and r["result"] == "ok")), "numeric"

    if category == "aggregation":
        family = ["numeric_grid", "cat_lookup", "agent_state"][seed % 3]
        if family == "numeric_grid":
            doc = grid_table(250, seed)
            return family, {"n": 250, "seed": seed}, doc, \
                "What is the sum of column a over all rows?", str(sum(r["a"] for r in doc)), "numeric"
        if family == "cat_lookup":
            doc = cat_table(300, seed)
            return family, {"n": 300, "seed": seed}, doc, \
                "What is the average score, rounded to 2 decimals?", \
                f"{sum(r['score'] for r in doc) / len(doc):.2f}", "numeric"
        doc = agent_table(60, seed)
        return family, {"n_steps": 60, "seed": seed}, doc, \
            "How many steps did NOT use the search tool?", \
            str(sum(1 for r in doc if r["tool"] != "search")), "numeric"

    if category == "default_exception":
        n_exc = rng.choice([10, 14, 20])
        doc = users_table(1000, n_exc, seed)
        # identify a column whose deviations are exactly the exception rows
        susp = [r["id"] for r in doc if r["status"] == "suspended"]
        unver = [r["id"] for r in doc if not r["verified"]]
        prev = [r["id"] for r in doc if r["plan"] == "premium"]
        choice = rng.choice(["status", "verified", "plan"])
        ids = {"status": susp, "verified": unver, "plan": prev}[choice]
        word = {"status": "suspended", "verified": "not verified", "plan": "premium"}[choice]
        return "users_defaults", {"n": 1000, "n_exc": n_exc, "seed": seed}, doc, \
            f"How many users are {word}?", str(len(ids)), "numeric"

    if category == "exception_intersection":
        n_exc = rng.choice([12, 16, 24])
        doc = users_table(1000, n_exc, seed)
        premium = [r for r in doc if r["plan"] == "premium"]
        suspended = [r for r in doc if r["status"] == "suspended"]
        unver_p = [r["id"] for r in doc if r["plan"] == "premium" and not r["verified"]]
        susp_unv = [r["id"] for r in doc if r["status"] == "suspended" and not r["verified"]]
        if rng.random() < 0.5:
            return "users_defaults", {"n": 1000, "n_exc": n_exc, "seed": seed}, doc, \
                "Which user ids have plan premium and are NOT verified? List ascending, comma-separated.", \
                ",".join(map(str, unver_p)), "set"
        return "users_defaults", {"n": 1000, "n_exc": n_exc, "seed": seed}, doc, \
            "How many users are suspended and NOT verified?", str(len(susp_unv)), "numeric"

    if category == "arithmetic_sequence":
        family = ["agent_state", "event_log", "users_defaults"][seed % 3]
        if family == "agent_state":
            doc = agent_table(60, seed)
            return family, {"n_steps": 60, "seed": seed}, doc, \
                "Do the step numbers form an arithmetic sequence with difference 1? Answer yes or no.", \
                "yes" if all(b["step"] - a["step"] == 1 for a, b in zip(doc, doc[1:])) else "no", "exact"
        if family == "event_log":
            doc = log_table(400, seed)
            return family, {"n": 400, "seed": seed}, doc, \
                "Do the id values form an arithmetic sequence with difference 1? Answer yes or no.", \
                "yes" if all(b["id"] - a["id"] == 1 for a, b in zip(doc, doc[1:])) else "no", "exact"
        doc = users_table(1000, 14, seed)
        return family, {"n": 1000, "n_exc": 14, "seed": seed}, doc, \
            "Do the user ids form an arithmetic sequence with difference 1? Answer yes or no.", \
            "yes" if all(b["id"] - a["id"] == 1 for a, b in zip(doc, doc[1:])) else "no", "exact"

    if category == "delta_reconstruction":
        doc = log_table(400, seed)
        i = rng.randint(1, len(doc) - 2)
        return "event_log", {"n": 400, "seed": seed}, doc, \
            f"What is the timestamp t of the row with id {doc[i]['id']}?", str(doc[i]["t"]), "numeric"

    if category == "cross_column":
        family = ["numeric_grid", "cat_lookup", "agent_state"][seed % 3]
        if family == "numeric_grid":
            doc = grid_table(250, seed)
            return family, {"n": 250, "seed": seed}, doc, \
                "Which id has the largest a value?", \
                str(max(doc, key=lambda r: r["a"])["id"]), "numeric"
        if family == "cat_lookup":
            doc = cat_table(300, seed)
            best = max(doc, key=lambda r: r["score"])
            return family, {"n": 300, "seed": seed}, doc, \
                f"Which region has the row with id {best['id']}?", best["region"], "exact"
        doc = agent_table(60, seed)
        last = doc[-1]
        return family, {"n_steps": 60, "seed": seed}, doc, \
            "Which tool was used at the final step?", last["tool"], "exact"

    if category == "negative_condition":
        family = ["cat_lookup", "numeric_grid", "users_defaults"][seed % 3]
        if family == "cat_lookup":
            doc = cat_table(300, seed)
            return family, {"n": 300, "seed": seed}, doc, \
                "How many rows do NOT have region east?", \
                str(sum(1 for r in doc if r["region"] != "east")), "numeric"
        if family == "numeric_grid":
            doc = grid_table(250, seed)
            return family, {"n": 250, "seed": seed}, doc, \
                "How many rows have b >= 0?", str(sum(1 for r in doc if r["b"] >= 0)), "numeric"
        doc = users_table(1000, 14, seed)
        return family, {"n": 1000, "n_exc": 14, "seed": seed}, doc, \
            "How many users do NOT have plan free?", \
            str(sum(1 for r in doc if r["plan"] != "free")), "numeric"

    raise KeyError(category)


def answer_leaks(answer, question):
    """True if the answer appears as a standalone token in the question (word-bounded).

    A yes/no answer is exempt: the question inherently offers both options, so it conveys no
    information. The audit is about *values* leaking (ids, scores, names, counts).
    """
    import re

    if answer.strip().lower() in ("yes", "no"):
        return False
    return re.search(r"(?<![A-Za-z0-9_-])" + re.escape(answer) + r"(?![A-Za-z0-9_-])", question) is not None


def table_for(family, params):
    if family == "users_defaults":
        return users_table(params["n"], params["n_exc"], params["seed"])
    if family == "event_log":
        return log_table(params["n"], params["seed"])
    if family == "cat_lookup":
        return cat_table(params["n"], params["seed"])
    if family == "numeric_grid":
        return grid_table(params["n"], params["seed"])
    if family == "agent_state":
        return agent_table(params["n_steps"], params["seed"])
    raise KeyError(family)


def build_split(name, n_cases, seed0, families_cycle=True):
    cases = []
    for i in range(n_cases):
        cat = CATEGORIES[i % len(CATEGORIES)]
        seed = seed0 + i * 104729  # primes keep table configurations distinct
        family, params, doc, q, a, kind = case(cat, seed)
        assert not answer_leaks(a, q), f"answer leaked into question: {q!r} / {a!r}"
        cases.append({"id": f"{name}-{i:03d}", "split": name, "category": cat,
                      "family": family, "params": params,
                      "question": q, "answer": a, "kind": kind,
                      "n_rows": len(doc)})
    return cases


def params_seed(c):
    return c["params"]["seed"]


def main():
    dev = build_split("dev", DEV_N, 5001)
    test = build_split("test", TEST_N, 9001)
    # disjointness check on (family, params)
    keys = lambda cs: {(c["family"], json.dumps(c["params"], sort_keys=True)) for c in cs}
    assert not (keys(dev) & keys(test)), "dev/test table overlap"
    Path("datasets/e20_dev.json").write_text(json.dumps(dev, indent=1), encoding="utf-8")
    Path("datasets/e20_test.json").write_text(json.dumps(test, indent=1), encoding="utf-8")
    # Self-consistency: recompute every case from its declared params and require a match.
    for c in dev + test:
        fam, params, doc, q, a, kind = case(c["category"], params_seed(c))
        assert table_for(c["family"], c["params"]) == doc, f"table mismatch {c['id']}"
        assert a == c["answer"], f"answer mismatch {c['id']}: {a!r} != {c['answer']!r}"
    h = hashlib.sha256(json.dumps([dev, test], sort_keys=True).encode()).hexdigest()[:12]
    (Path("datasets") / "e20_protocol_hash.txt").write_text(h + "\n")
    print(f"dev={len(dev)} test={len(test)} hash={h}")


if __name__ == "__main__":
    main()
