"""Build the 40-case paired question suite for the CIC comprehension experiment (E18).

Categories per dataset: exact retrieval, counting, filtering, aggregation, intersecting
exception sets, arithmetic sequence reasoning, multi-column relationships.

Ground truth is computed from the rows; nothing is typed by hand and nothing about the
answer is placed in the representation. Writes datasets/e18_cases.json.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.datasets.synthetic import FAMILIES  # noqa: E402


def rows_fam(name, **kw):
    return FAMILIES[name](**kw).doc


def users_cases(rows):
    n = len(rows)
    suspended = [r["id"] for r in rows if r["status"] == "suspended"]
    premium = [r["id"] for r in rows if r["plan"] == "premium"]
    unverified_premium = [r["id"] for r in rows if r["plan"] == "premium" and not r["verified"]]
    target = rows[n // 2]
    return [
        ("How many users have status suspended?", str(len(suspended)), "numeric"),
        ("Which user ids have plan premium? List them ascending, comma-separated.",
         ",".join(map(str, premium)), "set"),
        ("How many users are active and verified?",
         str(sum(1 for r in rows if r["status"] == "active" and r["verified"])), "numeric"),
        (f"What is the plan of user id {target['id']}?", target["plan"], "exact"),
        ("Which user ids have plan premium and are NOT verified? List them ascending, "
         "comma-separated.",
         ",".join(map(str, unverified_premium)), "set"),
        ("Are the counts of suspended users and unverified premium users equal? "
         "Answer yes or no.",
         "yes" if len(suspended) == len(unverified_premium) else "no", "exact"),
        ("What is the smallest user id with plan premium?", str(min(premium)), "numeric"),
        ("How many users are suspended and NOT verified?",
         str(sum(1 for r in rows if r["status"] == "suspended" and not r["verified"])), "numeric"),
    ]


def log_cases(rows):
    failed = [r for r in rows if r["status"] == "failed"]
    runs = 1 + sum(1 for a, b in zip(rows, rows[1:]) if a["status"] != b["status"])
    gaps = [b["t"] - a["t"] for a, b in zip(rows, rows[1:])]
    ids = [r["id"] for r in rows]
    retry_10_20 = [r["id"] for r in rows if r["status"] == "retry" and 10 <= r["id"] <= 20]
    avg_gap = sum(gaps) / len(gaps)
    return [
        ("How many status runs (maximal consecutive equal-status groups) are there?",
         str(runs), "numeric"),
        ("How many rows have status failed?", str(len(failed)), "numeric"),
        ("What is the timestamp t of the first failed row?", str(failed[0]["t"]), "numeric"),
        ("What is the smallest gap between consecutive timestamps t?", str(min(gaps)), "numeric"),
        ("Do the id values form the arithmetic sequence 1,2,3,... with constant difference? "
         "Answer yes or no.",
         "yes" if all(b - a == 1 for a, b in zip(ids, ids[1:])) else "no", "exact"),
        ("How many rows have status 'ok' immediately followed (row after) by status 'failed'?",
         str(sum(1 for a, b in zip(rows, rows[1:]) if a["status"] == "ok" and b["status"] == "failed")),
         "numeric"),
        ("What is the average gap between consecutive timestamps, rounded to 2 decimals?",
         f"{avg_gap:.2f}", "numeric"),
        ("Which ids from 10 to 20 inclusive have status retry? List them ascending, "
         "comma-separated.",
         ",".join(map(str, retry_10_20)), "set"),
    ]


def cat_cases(rows):
    n = len(rows)
    target = rows[n // 2]
    east = [r for r in rows if r["region"] == "east"]
    east_t1 = [r for r in rows if r["region"] == "east" and r["tier"] == 1]
    north_t4 = [r for r in rows if r["region"] == "north" and r["tier"] == 4]
    best = max(rows, key=lambda r: r["score"])
    return [
        (f"What is the score of id {target['id']}?", f"{target['score']:.2f}", "numeric"),
        ("How many rows have tier 4?", str(sum(1 for r in rows if r["tier"] == 4)), "numeric"),
        ("How many rows are region east and tier 1?", str(len(east_t1)), "numeric"),
        ("Which id has the highest score?", str(best["id"]), "numeric"),
        ("How many rows are region east? (count only this condition)", str(len(east)), "numeric"),
        ("Are the counts of north-tier-4 rows and tier-4 rows equal? Answer yes or no.",
         "yes" if len(north_t4) == sum(1 for r in rows if r["tier"] == 4) else "no", "exact"),
        ("How many rows have region central and tier 2?",
         str(sum(1 for r in rows if r["region"] == "central" and r["tier"] == 2)), "numeric"),
        ("What is the smallest id whose score is greater than 99?",
         str(min((r["id"] for r in rows if r["score"] > 99), default=-1)), "numeric"),
    ]


def grid_cases(rows):
    total_a = sum(r["a"] for r in rows)
    neg_b = [r for r in rows if r["b"] < 0]
    max_b = max(rows, key=lambda r: r["b"])
    a_all_diff = all(b["a"] - a["a"] != 0 for a, b in zip(rows, rows[1:]))
    return [
        ("What is the sum of column a over all rows?", str(total_a), "numeric"),
        ("Which id has the largest a value?", str(max(rows, key=lambda r: r["a"])["id"]), "numeric"),
        ("How many rows have b < 0?", str(len(neg_b)), "numeric"),
        ("What is the average of column a, rounded to 2 decimals?",
         f"{total_a / len(rows):.2f}", "numeric"),
        ("Which id has the smallest b value?", str(min(rows, key=lambda r: r["b"])["id"]), "numeric"),
        ("Are the a values of consecutive rows always different (no two consecutive equal)? "
         "Answer yes or no.", "yes" if a_all_diff else "no", "exact"),
        ("How many rows have c greater than 9000?",
         str(sum(1 for r in rows if r["c"] > 9000)), "numeric"),
        ("What is the id of the row where b is exactly the maximum and a is greater than 50? "
         "Answer the id, or 0 if no such row.",
         str(max_b["id"] if max_b["a"] > 50 else 0), "numeric"),
    ]


def agent_cases(rows):
    errors = [r["step"] for r in rows if r["result"] == "error"]
    run_tests = [r["step"] for r in rows if r["tool"] == "run_tests"]
    note_retry = sum(1 for r in rows if r["note"] == "retry scheduled")
    both_ok = sum(1 for r in rows if r["result"] == "ok" and r["tool"] == "write_file")
    not_search = sum(1 for r in rows if r["tool"] != "search")
    last = rows[-1]
    return [
        ("How many steps ended with result error?", str(len(errors)), "numeric"),
        ("At which step number did run_tests first appear?", str(run_tests[0]), "numeric"),
        ("Which tool was used at the final step?", last["tool"], "exact"),
        ("How many steps have note 'retry scheduled'?", str(note_retry), "numeric"),
        ("How many steps used write_file and ended ok?", str(both_ok), "numeric"),
        ("Do the step numbers form an arithmetic sequence with step 1? Answer yes or no.",
         "yes" if all(b["step"] - a["step"] == 1 for a, b in zip(rows, rows[1:])) else "no",
         "exact"),
        ("How many steps did NOT use the search tool?", str(not_search), "numeric"),
        ("What is the step number of the last error, or 0 if there were no errors?",
         str(errors[-1] if errors else 0), "numeric"),
    ]


def main():
    suite = {
        "users_defaults": users_cases(rows_fam("users_defaults", n=1000, n_exc=16)),
        "event_log": log_cases(rows_fam("event_log", n=400)),
        "cat_lookup": cat_cases(rows_fam("cat_lookup", n=300)),
        "numeric_grid": grid_cases(rows_fam("numeric_grid", n=250)),
        "agent_state": agent_cases(rows_fam("agent_state", n_steps=60)),
    }
    out = []
    for ds, cases in suite.items():
        for i, (q, a, kind) in enumerate(cases):
            out.append({"id": f"{ds}-{i}", "dataset": ds, "question": q,
                        "answer": a, "kind": kind})
    assert len(out) == 40, len(out)
    Path("datasets/e18_cases.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote datasets/e18_cases.json with {len(out)} cases")


if __name__ == "__main__":
    main()
