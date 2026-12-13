"""Synthetic dataset families with deterministic ground truth.

Every family returns a ``Dataset``: the document, a human-readable task brief, and
queries whose answers are computed *from the structure* (never typed by hand), so
comprehension scores are exactly checkable without an LLM judge.

Families are chosen to span the redundancy spectrum:

    users_defaults   high redundancy + few exceptions   (OFFU-friendly)
    event_log        long runs + monotone timestamps    (RLE/delta-friendly)
    cat_lookup       random categorical rows            (OFFU-hostile)
    numeric_grid     dense numeric matrix                (delta-hostile)
    agent_state      semi-structured agent/tool history  (mixed)
    incompressible   random identifiers per row          (adversarial)

All generators take an explicit ``seed`` and are pure functions of it.
"""

from __future__ import annotations

import random
import string
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Query:
    q: str
    answer: str
    kind: str = "exact"  # exact | numeric | set
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Dataset:
    name: str
    brief: str
    doc: Any
    queries: list[Query]

    def __len__(self) -> int:
        return len(self.doc) if isinstance(self.doc, list) else 1


def _ids(n: int) -> range:
    return range(1, n + 1)


# ---------------------------------------------------------------- users_defaults
def users_defaults(n: int = 1000, n_exc: int = 12, seed: int = 7) -> Dataset:
    rng = random.Random(seed)
    rows = [{"id": i, "status": "active", "verified": True, "plan": "free"} for i in _ids(n)]
    exc_rows = sorted(rng.sample(range(n), n_exc))
    for j, r in enumerate(exc_rows):
        row = rows[r]
        choice = j % 3
        if choice == 0:
            row["status"] = "suspended"
            row["verified"] = False
        elif choice == 1:
            row["plan"] = "premium"
        else:
            row["plan"] = "premium"
            row["verified"] = False
    suspended = sum(1 for r in rows if r["status"] == "suspended")
    premium = [r["id"] for r in rows if r["plan"] == "premium"]
    unverified = sum(1 for r in rows if not r["verified"])
    q = [
        Query("How many users have status suspended?", str(suspended), "numeric"),
        Query(
            "Which user ids have plan premium? List them ascending, comma-separated.",
            ",".join(str(i) for i in premium),
            "set",
        ),
        Query("How many users are not verified?", str(unverified), "numeric"),
        Query(f"What is the plan of user {exc_rows[0] + 1}?", rows[exc_rows[0]]["plan"], "exact"),
        Query(
            "How many users are active and verified?",
            str(sum(1 for r in rows if r["status"] == "active" and r["verified"])),
            "numeric",
        ),
    ]
    brief = (
        f"A user table with {n} rows and columns id, status, verified, plan. "
        "Most rows are identical."
    )
    return Dataset("users_defaults", brief, rows, q)


# -------------------------------------------------------------------- event_log
def event_log(n: int = 400, seed: int = 11) -> Dataset:
    rng = random.Random(seed)
    rows = []
    t = 1_700_000_000
    i = 1
    while len(rows) < n:
        status = rng.choice(["ok", "ok", "ok", "retry", "failed"])
        run = min(n - len(rows), rng.randint(3, 9))
        for _ in range(run):
            t += rng.choice([1, 2, 3, 5, 8])
            rows.append({"id": i, "t": t, "job": f"job{(i - 1) // 50 + 1}", "status": status})
            i += 1
    runs = sum(1 for a, b in zip(rows, rows[1:]) if a["status"] != b["status"]) + 1
    failed = sum(1 for r in rows if r["status"] == "failed")
    first_failed = next(r["t"] for r in rows if r["status"] == "failed")
    q = [
        Query(
            "How many status runs (maximal consecutive equal-status groups) are there?",
            str(runs),
            "numeric",
        ),
        Query("How many rows have status failed?", str(failed), "numeric"),
        Query("What is the timestamp t of the first failed row?", str(first_failed), "numeric"),
        Query("Which is the last job id present?", rows[-1]["job"], "exact"),
    ]
    return Dataset(
        "event_log",
        f"An event log with {n} rows: id, t (epoch seconds), job, status. "
        "Rows arrive in long runs of the same status.",
        rows,
        q,
    )


# ------------------------------------------------------------------- cat_lookup
def cat_lookup(n: int = 300, seed: int = 23) -> Dataset:
    rng = random.Random(seed)
    words = [f"w{i}" for i in range(40)]
    rows = []
    for i in _ids(n):
        rows.append(
            {
                "id": i,
                "category": rng.choice(words),
                "region": rng.choice(["north", "south", "east", "west", "central"]),
                "tier": rng.choice([1, 2, 3, 4]),
                "score": round(rng.uniform(0, 100), 2),
            }
        )
    target = rows[n // 2]
    q = [
        Query(f"What is the score of id {target['id']}?", f"{target['score']:.2f}", "numeric"),
        Query("How many rows have tier 4?", str(sum(1 for r in rows if r["tier"] == 4)), "numeric"),
        Query(
            "How many rows are region east and tier 1?",
            str(sum(1 for r in rows if r["region"] == "east" and r["tier"] == 1)),
            "numeric",
        ),
    ]
    return Dataset(
        "cat_lookup", f"A {n}-row catalogue table with mostly unique categorical values.", rows, q
    )


# ----------------------------------------------------------------- numeric_grid
def numeric_grid(n: int = 250, seed: int = 31) -> Dataset:
    rng = random.Random(seed)
    rows = [
        {
            "id": i,
            "a": rng.randint(0, 100),
            "b": round(rng.uniform(-1, 1), 3),
            "c": rng.randint(1000, 9999),
        }
        for i in _ids(n)
    ]
    total_a = sum(r["a"] for r in rows)
    q = [
        Query("What is the sum of column a over all rows?", str(total_a), "numeric"),
        Query(
            "Which id has the largest a value?",
            str(max(rows, key=lambda r: r["a"])["id"]),
            "numeric",
        ),
        Query("How many rows have b < 0?", str(sum(1 for r in rows if r["b"] < 0)), "numeric"),
    ]
    return Dataset(
        "numeric_grid", f"A dense numeric grid: {n} rows, integer and float columns.", rows, q
    )


# ------------------------------------------------------------------ agent_state
def agent_state(n_steps: int = 60, seed: int = 41) -> Dataset:
    rng = random.Random(seed)
    tools = ["search", "read_file", "write_file", "run_tests", "git_diff"]
    rows = []
    for step in range(1, n_steps + 1):
        tool = rng.choice(tools)
        rows.append(
            {
                "step": step,
                "tool": tool,
                "target": f"src/module_{step % 7}.py",
                "result": rng.choice(["ok", "ok", "ok", "error", "skipped"]),
                "note": rng.choice(["", "", "cached", "retry scheduled"]),
            }
        )
    errs = [r["step"] for r in rows if r["result"] == "error"]
    q = [
        Query("How many steps ended with result error?", str(len(errs)), "numeric"),
        Query(
            "At which step number did run_tests first appear?",
            str(next(r["step"] for r in rows if r["tool"] == "run_tests")),
            "numeric",
        ),
        Query("Which tool was used at the final step?", rows[-1]["tool"], "exact"),
    ]
    return Dataset(
        "agent_state",
        f"An agent trajectory with {n_steps} steps (tool, target, result, note).",
        rows,
        q,
    )


# ------------------------------------------------------------------ incompressible
def incompressible(n: int = 200, seed: int = 53) -> Dataset:
    rng = random.Random(seed)
    alphabet = string.ascii_letters + string.digits

    def token(k: int = 24) -> str:
        return "".join(rng.choice(alphabet) for _ in range(k))

    rows = [{"id": i, "nonce": token(), "ref": token(16)} for i in _ids(n)]
    q = [
        Query(f"What is the nonce of id {rows[n // 3]['id']}?", rows[n // 3]["nonce"], "exact"),
        Query("How many rows are in the table (excluding header)?", str(n), "numeric"),
    ]
    return Dataset(
        "incompressible",
        f"{n} rows of random high-entropy identifiers; by construction there is nothing "
        "to compress without information loss.",
        rows,
        q,
    )


FAMILIES: dict[str, Callable[..., Dataset]] = {
    "users_defaults": users_defaults,
    "event_log": event_log,
    "cat_lookup": cat_lookup,
    "numeric_grid": numeric_grid,
    "agent_state": agent_state,
    "incompressible": incompressible,
}


def build(name: str, **kwargs: Any) -> Dataset:
    if name not in FAMILIES:
        raise KeyError(f"unknown dataset {name!r}; have {sorted(FAMILIES)}")
    return FAMILIES[name](**kwargs)


def all_datasets() -> dict[str, Dataset]:
    """Synthetic families plus any licensed real data already cached locally."""
    out = {name: fn() for name, fn in FAMILIES.items()}
    try:
        from entropy42.datasets import bank_marketing

        if bank_marketing.available():
            out["bank_marketing"] = bank_marketing.load()
    except Exception:
        pass
    return out
