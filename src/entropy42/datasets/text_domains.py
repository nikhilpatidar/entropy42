"""Text-domain datasets: source code, git diff, CI log, nested API response.

These exist to test whether the tabular codecs' wins transfer. They are represented as raw
text (or nested JSON) so table codecs refuse and only text codecs apply.

Source code is sampled from this repository's own MIT-licensed modules — real code, no
licensing ambiguity. The other domains are generated deterministically.
"""

from __future__ import annotations

import random
from pathlib import Path

from entropy42.datasets.synthetic import Dataset, Query

NL = "\n"


def _repo_files(limit: int = 3) -> list[Path]:
    root = Path(__file__).resolve().parents[3]
    files = sorted((root / "src" / "entropy42" / "codecs").glob("*.py"))
    return files[:limit]


def source_code(limit: int = 3) -> Dataset:
    parts = []
    for p in _repo_files(limit):
        parts.append(f"# --- {p.name} ---")
        parts.append(p.read_text())
    text = NL.join(parts)
    lines = text.splitlines()
    defs = sum(1 for ln in lines if ln.lstrip().startswith("def "))
    classes = sum(1 for ln in lines if ln.lstrip().startswith("class "))
    raises = sum(1 for ln in lines if "raise ValueError" in ln)
    q = [
        Query(
            "How many lines in the text start with a def statement (after indentation)?",
            str(defs),
            "numeric",
        ),
        Query("How many lines define a class?", str(classes), "numeric"),
        Query("How many lines contain 'raise ValueError'?", str(raises), "numeric"),
    ]
    return Dataset("source_code", "Three Python modules concatenated in one text block.", text, q)


def git_diff(n_hunks: int = 24, seed: int = 77) -> Dataset:
    rng = random.Random(seed)
    out = [
        "diff --git a/src/module.py b/src/module.py",
        "--- a/src/module.py",
        "+++ b/src/module.py",
    ]
    added = removed = 0
    for h in range(n_hunks):
        start = h * 20 + 1
        out.append(f"@@ -{start},7 +{start},8 @@ def handler_{h}(request):")
        ctx = [
            f"    value_{h} = request.get('k{h}')",
            "    if value is None:",
            "        return None",
        ]
        out.extend(" " + c for c in ctx)
        out.append(f"-    log('old {h}')")
        removed += 1
        out.append(f"+    log('new {h}')")
        out.append(f"+    metrics.incr('h{h}')")
        added += 2
        out.extend(["      yield item", "", "  # end hunk"])
    text = NL.join(out)
    files_changed = 1
    q = [
        Query(
            "How many lines are added (start with '+', excluding the +++ header)?",
            str(added),
            "numeric",
        ),
        Query(
            "How many lines are removed (start with '-', excluding the --- header)?",
            str(removed),
            "numeric",
        ),
        Query("How many hunks (lines starting with @@) are there?", str(n_hunks), "numeric"),
        Query("How many files are changed?", str(files_changed), "numeric"),
    ]
    return Dataset("git_diff", "A unified diff with many repeated context lines.", text, q)


def ci_log(n_lines: int = 400, seed: int = 91) -> Dataset:
    rng = random.Random(seed)
    levels = ["INFO", "INFO", "INFO", "DEBUG", "WARN", "ERROR"]
    lines = []
    t = 1_700_000_000
    errors = 0
    first_error_t = None
    for i in range(n_lines):
        t += rng.randint(1, 4)
        level = rng.choice(levels)
        if level == "ERROR":
            errors += 1
            first_error_t = first_error_t if first_error_t is not None else t
            msg = rng.choice(["connection reset", "timeout after 30s", "HTTP 503"])
        elif level == "WARN":
            msg = rng.choice(["retrying in 1s", "slow query 1200ms"])
        else:
            msg = rng.choice(["step completed", "cache hit", "artifact uploaded", "checkout ok"])
        lines.append(f"{t} {level} {msg} job=build-{i // 50} attempt={i % 3 + 1}")
    text = NL.join(lines)
    q = [
        Query("How many lines are at level ERROR?", str(errors), "numeric"),
        Query("What is the timestamp of the first ERROR line?", str(first_error_t), "numeric"),
        Query(
            "How many distinct job values (job=...) appear?",
            str(len({ln.split("job=")[1].split()[0] for ln in lines})),
            "numeric",
        ),
    ]
    return Dataset(
        "ci_log", f"A {n_lines}-line CI log with timestamps, levels and repeated messages.", text, q
    )


def ci_log_repetitive(n_lines: int = 400, seed: int = 97) -> Dataset:
    """Same shape as ci_log, but the message/level alphabet is tiny and job/attempt constant.

    This isolates the property that columnar transposition actually needs: redundancy *within*
    columns, not merely a regular line format.
    """
    rng = random.Random(seed)
    msgs = [
        ("INFO", "step completed"),
        ("INFO", "cache hit"),
        ("DEBUG", "artifact uploaded"),
        ("WARN", "retrying in 1s"),
        ("ERROR", "timeout after 30s"),
    ]
    lines = []
    t = 1_700_000_000
    errors = 0
    first_error_t = None
    for _ in range(n_lines):
        t += rng.randint(1, 3)
        level, msg = rng.choice(msgs)
        if level == "ERROR":
            errors += 1
            first_error_t = first_error_t if first_error_t is not None else t
        lines.append(f"{t} {level} {msg} job=build-1")
    text = NL.join(lines)
    q = [
        Query("How many lines are at level ERROR?", str(errors), "numeric"),
        Query("What is the timestamp of the first ERROR line?", str(first_error_t), "numeric"),
        Query(
            "How many distinct messages appear (ignoring the timestamp)?",
            str(len({ln.split(" ", 2)[2] for ln in lines})),
            "numeric",
        ),
    ]
    return Dataset(
        "ci_log_repetitive", f"A {n_lines}-line CI log with only five distinct messages.", text, q
    )


def nested_api(n: int = 60, seed: int = 113) -> Dataset:
    rng = random.Random(seed)
    statuses = ["paid", "pending", "refunded", "failed"]
    orders = []
    for i in range(1, n + 1):
        items = [
            {
                "sku": f"SKU-{rng.randint(100, 999)}",
                "qty": rng.randint(1, 5),
                "price": round(rng.uniform(3, 90), 2),
            }
            for _ in range(rng.randint(1, 3))
        ]
        orders.append(
            {
                "order_id": i,
                "customer": {"id": 1000 + (i % 17), "segment": rng.choice(["smb", "ent"])},
                "status": rng.choice(statuses),
                "items": items,
                "total": round(sum(x["qty"] * x["price"] for x in items), 2),
                "meta": {"currency": "EUR", "channel": rng.choice(["web", "api", "store"])},
            }
        )
    doc = {"orders": orders, "page": 1, "page_size": n}
    paid = sum(1 for o in orders if o["status"] == "paid")
    items_total = sum(len(o["items"]) for o in orders)
    first_item = orders[0]["items"][0]["sku"]
    q = [
        Query("How many orders have status 'paid'?", str(paid), "numeric"),
        Query("How many item objects are there across all orders?", str(items_total), "numeric"),
        Query("What is the sku of the first item of the first order?", first_item, "exact"),
    ]
    return Dataset(
        "nested_api", "A paginated JSON API response with nested orders and items.", doc, q
    )
