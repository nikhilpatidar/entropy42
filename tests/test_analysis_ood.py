"""Tests for the out-of-distribution layer of the offline analysis.

``reports/OOD_ANALYSIS.md`` is written from these numbers.  The tests pin the
family provenance table, the per-family cells of the OOD suite, and the
determinism of the script that prints them.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from analysis.analysis import (
    PROVENANCE_BY_FAMILY,
    family_paired_difference,
    summarise_by_family,
)
from analysis.records import EXPERIMENTS_BY_NAME, load_trials

SCRIPT = ROOT / "scripts" / "analysis" / "run_analysis.py"


def test_the_provenance_table_separates_tuned_families_from_unseen_ones() -> None:
    """The two axes the records use: payload tuning, and live comprehension."""
    tuned = {
        family
        for family, p in PROVENANCE_BY_FAMILY.items()
        if p.payload_tuning
    }
    assert {
        "users_defaults",
        "event_log",
        "cat_lookup",
        "numeric_grid",
        "agent_state",
        "incompressible",
        "users",
        "bank_marketing",
        "uci_bank_marketing",
        "real_uci",
    } <= tuned
    unseen = {
        family
        for family, p in PROVENANCE_BY_FAMILY.items()
        if not p.payload_tuning and not p.live_comprehension
    }
    assert {
        "corr_covary",
        "irreg_shift",
        "nullable_mixed",
        "sparse_exc",
        "numeric_vals",
        "incompressible_neg",
        "synthetic_ood",
    } <= unseen
    for family, p in PROVENANCE_BY_FAMILY.items():
        assert p.kind in {"table", "structural", "suite label"}
        assert p.source


def test_the_ood_suite_families_are_the_ones_the_suite_wrote() -> None:
    """The six synthetic families and the real-bank family are what OOD-V1 ran."""
    trials = load_trials(EXPERIMENTS_BY_NAME["ood-v1"])
    families = {t.family for t in trials}
    assert families == {
        "corr_covary",
        "irreg_shift",
        "nullable_mixed",
        "sparse_exc",
        "numeric_vals",
        "incompressible_neg",
        "real_uci",
    }
    for family in families:
        assert family in PROVENANCE_BY_FAMILY


def test_the_per_family_cells_are_the_published_ones() -> None:
    """The cell counts of reports/OOD_V1.md, read back out of the store."""
    trials = load_trials(EXPERIMENTS_BY_NAME["ood-v1"])
    cells = {
        (c.model, c.representation, c.family): (c.summary.n_e2e, c.summary.n_trials)
        for c in summarise_by_family(trials)
    }
    expected = {
        ("deepseek-v4.1-flash-1017", "csv", "nullable_mixed"): (15, 19),
        ("deepseek-v4.1-flash-1017", "group_defaults", "nullable_mixed"): (13, 19),
        ("deepseek-v4.1-flash-1017", "offu_v2", "nullable_mixed"): (13, 19),
        ("deepseek-v4.1-flash-1017", "row_template", "nullable_mixed"): (14, 19),
        ("deepseek-v4.1-flash-1017", "csv", "real_uci"): (6, 6),
        ("deepseek-v4.1-flash-1017", "group_defaults", "real_uci"): (4, 6),
        ("qwen3.8-flash", "csv", "nullable_mixed"): (15, 19),
        ("qwen3.8-flash", "group_defaults", "nullable_mixed"): (9, 19),
        ("qwen3.8-flash", "offu_v2", "nullable_mixed"): (13, 19),
        ("qwen3.8-flash", "row_template", "nullable_mixed"): (13, 19),
        ("qwen3.8-flash", "csv", "real_uci"): (6, 6),
        ("qwen3.8-flash", "group_defaults", "real_uci"): (5, 6),
    }
    for key, value in expected.items():
        assert cells[key] == value, key


def test_toon_refuses_the_schemas_it_cannot_carry() -> None:
    """A missing arm is a refusal, not a failure: the case is kept."""
    trials = load_trials(EXPERIMENTS_BY_NAME["ood-v1"])
    toon = {
        t.family for t in trials if t.representation == "toon" and t.model.startswith("deepseek")
    }
    assert "numeric_vals" not in toon
    assert "real_uci" not in toon
    assert toon == {"corr_covary", "irreg_shift", "nullable_mixed", "sparse_exc", "incompressible_neg"}


def test_the_only_degradation_that_clears_the_bar_is_on_the_mixed_and_bank_families() -> None:
    """The per-family paired difference against typed CSV, cell by cell.

    These are the numbers ``reports/OOD_ANALYSIS.md`` publishes.  One case is
    one twentieth of a family of nineteen, so a difference of one case shows as
    0.053 and a difference of two cases as 0.105.
    """
    trials = load_trials(EXPERIMENTS_BY_NAME["ood-v1"])
    expected = {
        # deepseek, OFFU V2 against typed CSV
        ("deepseek-v4.1-flash-1017", "offu_v2"): {
            "corr_covary": -0.052632,
            "incompressible_neg": 0.0,
            "irreg_shift": 0.0,
            "nullable_mixed": -0.105263,
            "numeric_vals": 0.0,
            "real_uci": 0.0,
            "sparse_exc": -0.105263,
        },
        # qwen, OFFU V2 against typed CSV
        ("qwen3.8-flash", "offu_v2"): {
            "corr_covary": -0.052632,
            "incompressible_neg": 0.0,
            "irreg_shift": 0.052632,
            "nullable_mixed": -0.105263,
            "numeric_vals": 0.052632,
            "real_uci": 0.0,
            "sparse_exc": 0.0,
        },
        # deepseek, group defaults against typed CSV
        ("deepseek-v4.1-flash-1017", "group_defaults"): {
            "corr_covary": 0.0,
            "incompressible_neg": -0.052632,
            "irreg_shift": 0.0,
            "nullable_mixed": -0.105263,
            "numeric_vals": 0.0,
            "real_uci": -0.333333,
            "sparse_exc": -0.052632,
        },
        # qwen, group defaults against typed CSV
        ("qwen3.8-flash", "group_defaults"): {
            "corr_covary": 0.0,
            "incompressible_neg": 0.0,
            "irreg_shift": 0.0,
            "nullable_mixed": -0.315789,
            "numeric_vals": 0.052632,
            "real_uci": -0.166667,
            "sparse_exc": 0.0,
        },
    }
    for (model, representation), by_family in expected.items():
        rows = [t for t in trials if t.model == model]
        for family, point in by_family.items():
            diff = family_paired_difference(rows, family, "csv", representation)
            assert diff["n"] in (19, 6), (model, representation, family, diff["n"])
            assert round(diff["point"], 6) == point, (model, representation, family)


def test_the_degradation_that_survives_the_bar_is_on_nullable_mixed() -> None:
    """OFFU V2 and group defaults lose ground on the mixed-type family."""
    trials = load_trials(EXPERIMENTS_BY_NAME["ood-v1"])
    for model in ("deepseek-v4.1-flash-1017", "qwen3.8-flash"):
        rows = [t for t in trials if t.model == model]
        mixed = family_paired_difference(rows, "nullable_mixed", "csv", "offu_v2")
        assert mixed["n"] == 19
        assert mixed["point"] < 0
        bank = family_paired_difference(rows, "real_uci", "csv", "group_defaults")
        assert bank["n"] == 6
        assert bank["point"] < 0


def test_the_script_runs_on_the_committed_records_without_error() -> None:
    """The analysis must run offline against the records that are committed."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "out-of-distribution behaviour" in result.stdout
    assert "cost per correct answer" in result.stdout


def test_the_script_produces_stable_output() -> None:
    """Two runs of the same script on the same records print the same thing."""
    first = subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT, check=False
    )
    second = subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT, check=False
    )
    assert first.returncode == 0 and second.returncode == 0
    assert first.stdout == second.stdout


def test_the_script_writes_nothing_into_the_results_directory() -> None:
    """A read-only guarantee that has to hold for every run."""
    before = sorted(p.name for p in (ROOT / "results").rglob("*"))
    subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=ROOT, check=False
    )
    after = sorted(p.name for p in (ROOT / "results").rglob("*"))
    assert before == after
