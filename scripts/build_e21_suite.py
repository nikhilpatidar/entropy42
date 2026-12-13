"""E21: controlled scaling of the counting structure (Phase VIII section 6/7).

Favourable case: one modal column with `d` exception rows; the count is n - d.
Unfavourable case: the same table but the asked column's deviations are entangled with two
other columns' independent exceptions (intersection required), and at high density the
"compute from n minus exceptions" path is no longer cheaper than scanning.

Generates case descriptors only (tables are rebuilt deterministically from the spec), so the
set is reproducible and auditable. Live runs are driven by scripts/run_e21.py.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def make_users(n, n_exc, seed):
    """users_defaults with an exact number of exception rows."""
    from entropy42.datasets.synthetic import users_defaults

    return users_defaults(n=n, n_exc=n_exc, seed=seed).doc


def density_specs():
    sizes = [30, 100, 300, 1000, 3000, 10000]
    densities = [0.0, 0.001, 0.01, 0.02, 0.05, 0.10, 0.25, 0.50]
    out = []
    seed = 20000
    for n in sizes:
        for d in densities:
            n_exc = int(round(n * d))
            if d > 0 and n_exc == 0:
                n_exc = 1
            out.append({"id": f"fav-n{n}-d{int(d * 1000):04d}", "n": n, "density": d,
                        "n_exc": n_exc, "flavour": "favourable", "seed": seed})
            seed += 1
    # Fixed-count comparison: same absolute exception count at different sizes.
    for n in (300, 1000, 3000, 10000):
        for k in (10, 50, 200):
            out.append({"id": f"fixed-n{n}-k{k}", "n": n, "density": k / n,
                        "n_exc": k, "flavour": "fixed_count", "seed": seed})
            seed += 1
    # Unfavourable: intersection of two exception sets, moderate and high density.
    for n in (300, 1000, 3000):
        for d in (0.02, 0.10, 0.25):
            out.append({"id": f"unfav-n{n}-d{int(d * 1000):04d}", "n": n, "density": d,
                        "n_exc": max(2, int(round(n * d))), "flavour": "unfavourable",
                        "seed": seed})
            seed += 1
    return out


def question_for(spec):
    """Deterministic question and answer for a spec (computed at run time from rows)."""
    if spec["flavour"] == "unfavourable":
        return ("How many users are suspended AND NOT verified?",
                lambda doc: str(sum(1 for r in doc if r["status"] == "suspended"
                                    and not r["verified"])))
    return ("How many users are suspended?",
            lambda doc: str(sum(1 for r in doc if r["status"] == "suspended")))


def main():
    specs = density_specs()
    Path("datasets/e21_scaling_specs.json").write_text(json.dumps(specs, indent=1))
    print(f"{len(specs)} scaling specs; sizes {sorted({s['n'] for s in specs})}")


if __name__ == "__main__":
    main()
