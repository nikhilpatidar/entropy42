"""UCI Bank Marketing loader (E7 real-data replication).

Source: UCI Machine Learning Repository, dataset 222, "Bank Marketing"
(Moro, Rita & Cortez). Licence: CC BY 4.0 — verified on the dataset page
(https://archive.ics.uci.edu/dataset/222/bank+marketing) on 2026-12-10.
Download: https://archive.ics.uci.edu/static/public/222/bank+marketing.zip

The data is NOT committed: it describes bank clients and the brief instructs us to avoid
exposing private information. This loader reads from a local cache, verifies the SHA-256,
takes a seeded subset, and builds queries whose answers are computed from the subset.

File hash (bank-additional/bank-additional-full.csv):
    74adfc578bf77a7ff4bb1ba4a9f8709d9e3c6907342959c2c8416847e0afb4d8
"""

from __future__ import annotations

import csv
import hashlib
import os
import random
from collections import Counter
from pathlib import Path

from entropy42.datasets.synthetic import Dataset, Query

SHA256 = "74adfc578bf77a7ff4bb1ba4a9f8709d9e3c6907342959c2c8416847e0afb4d8"
# Columns are parsed by declared role, not guessed: the raw file writes some economic
# indicators as "5191" and others as "5099.1", which an int-first heuristic would turn into
# a genuinely mixed-type column and make the codecs' type rules reject the table.
INT_COLS = {"age", "duration", "campaign", "pdays", "previous"}
FLOAT_COLS = {"emp.var.rate", "cons.price.idx", "cons.conf.idx", "euribor3m", "nr.employed"}


def default_path() -> Path:
    root = Path(os.environ.get("ENTROPY42_DATA", Path.home() / ".cache" / "entropy42-data"))
    return root / "bank-additional" / "bank-additional-full.csv"


def available() -> bool:
    return default_path().exists()


def _parse(cell: str, col: str) -> object:
    v = cell.strip()
    if v == "":
        return None
    if col in INT_COLS:
        return int(v)
    if col in FLOAT_COLS:
        return float(v)
    return v


def load(n: int = 2000, seed: int = 123, path: Path | None = None) -> Dataset:
    p = Path(path) if path else default_path()
    if not p.exists():
        raise FileNotFoundError(
            f"{p} not found. Download the UCI Bank Marketing dataset and extract it there, "
            "or set ENTROPY42_DATA. See datasets/SOURCES.md."
        )
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    if digest != SHA256:
        raise ValueError(f"hash mismatch for {p}: {digest} != {SHA256}")

    with p.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter=";")
        raw = list(reader)
    cols = list(raw[0].keys())
    rng = random.Random(seed)
    idx = sorted(rng.sample(range(len(raw)), min(n, len(raw))))
    rows = []
    for i in idx:
        r = raw[i]
        # `id` is a synthetic row number added by this loader, not a field of the dataset.
        row = {"id": len(rows) + 1}
        for c in cols:
            row[c] = _parse(r[c], c)
        rows.append(row)

    yes = sum(1 for r in rows if r["y"] == "yes")
    defaults_yes = sum(1 for r in rows if r["default"] == "yes")
    never = sum(1 for r in rows if r["pdays"] == 999)
    job = Counter(r["job"] for r in rows).most_common(1)[0][0]
    mgmt_yes = sum(1 for r in rows if r["job"] == "management" and r["y"] == "yes")
    housing_yes = sum(1 for r in rows if r["housing"] == "yes")
    q = [
        Query("How many rows have y = yes?", str(yes), "numeric"),
        Query("How many rows have default = yes?", str(defaults_yes), "numeric"),
        Query("How many rows have pdays = 999?", str(never), "numeric"),
        Query("Which job category occurs most often?", job, "exact"),
        Query("How many rows have job = management and y = yes?", str(mgmt_yes), "numeric"),
        Query("How many rows have housing = yes?", str(housing_yes), "numeric"),
    ]
    brief = (
        f"{len(rows)} rows sampled with seed {seed} from the UCI Bank Marketing dataset "
        f"(41,188 rows, CC BY 4.0); columns include categorical campaign attributes and "
        "numeric economic indicators. Most categorical values repeat heavily."
    )
    return Dataset("bank_marketing", brief, rows, q)
