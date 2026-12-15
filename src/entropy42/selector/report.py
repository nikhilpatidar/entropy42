"""Reproduce the held-out evaluation reported in ``docs/SELECTOR_DESIGN.md``.

    python -m entropy42.selector.report
    python -m entropy42.selector.report --candidate-set extended --json

Everything is read from disk: the OOD case file (``datasets/ood_cases.json``) and the OOD
trial store (``results/live/ood-v1.trials.jsonl``). No model is called.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

from entropy42.selector.costmodel import choose_output_quantile, fit_cost_model
from entropy42.selector.evaluation import (
    fixed_split,
    leave_one_family_out,
    render_report,
    split_by_family_index,
)
from entropy42.selector.records import load_cases, load_trials

DEFAULT_RATIOS = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0)


def repo_root(start: Path | None = None) -> Path:
    """The repository root: the nearest ancestor holding ``datasets/ood_cases.json``."""
    here = (start or Path(__file__).resolve()).resolve()
    for parent in [here, *here.parents]:
        if (parent / "datasets" / "ood_cases.json").exists():
            return parent
    raise FileNotFoundError("could not find the repository root (datasets/ood_cases.json)")


def load_corpus(root: Path | None = None) -> tuple[list, dict[str, Any]]:
    """Load the OOD case file and the OOD trial store into records.

    ``root`` is the checkout that holds both artefacts. The case file is committed, but the
    trial store is a research artifact (``results/live/`` is gitignored), so a worktree that
    does not carry it must point at the checkout that does.
    """
    from entropy42.tokenizers import get_counter

    root = root or repo_root()
    cases = load_cases(root / "datasets" / "ood_cases.json")
    trials_path = root / "results" / "live" / "ood-v1.trials.jsonl"
    if not trials_path.exists():
        raise FileNotFoundError(
            f"{trials_path} is missing; the OOD trial store is a research artifact and is "
            "not committed (pass --corpus-root to point at the checkout that has it)"
        )
    records = load_trials(trials_path, cases, get_counter("cl100k"))
    info = {
        "root": str(root),
        "cases": len(cases),
        "records": len(records),
        "families": sorted({r.family for r in records}),
        "models": sorted({r.model for r in records}),
        "representations": sorted({r.representation for r in records}),
    }
    return records, info


def blocklocal_measurement(root: Path | None = None) -> dict[str, Any]:
    """Measure the *input* side of a block-local plan against the best single representation.

    The input side is exact: the assembled prompt is built offline, so its token count is
    known. The output and accuracy sides of a mixed-representation prompt have never been
    measured in this repository, so they are not claimed here.
    """
    from entropy42.selector.blocks import plan_blocks
    from entropy42.selector.candidates import candidate_names, encode_candidate
    from entropy42.selector.decision import payload_token_count
    from entropy42.selector.pricing import relative_regime
    from entropy42.tokenizers import get_counter

    root = root or repo_root()
    cases = load_cases(root / "datasets" / "ood_cases.json")
    counter = get_counter("cl100k")
    pricing = relative_regime(5.0)
    selection = choose_output_quantile(
        load_trials(root / "results" / "live" / "ood-v1.trials.jsonl", cases, counter),
        candidate_set="public",
        price_ratios=DEFAULT_RATIOS,
    )
    model = fit_cost_model(
        load_trials(root / "results" / "live" / "ood-v1.trials.jsonl", cases, counter),
        candidate_set="public",
        output_quantile=float(selection["quantile"]),
        fitted_on="all OOD families",
    )
    names = candidate_names("public")
    out: dict[str, Any] = {"per_n_blocks": {}, "note": "input side only; output and accuracy are unmeasured"}
    for n_blocks in (2, 4):
        deltas: list[int] = []
        mixed = 0
        blocks_total = 0
        for case_id, case in sorted(cases.items()):
            doc = _decode_document(case)
            if doc is None:
                continue
            single_best = None
            for name in names:
                enc = encode_candidate(name, doc, counter)
                if not enc.eligible:
                    continue
                n = payload_token_count(enc.payload, enc.legend, counter)
                if single_best is None or n < single_best:
                    single_best = n
            if single_best is None:
                continue
            plan = plan_blocks(
                doc, pricing, model, n_blocks=n_blocks, candidate_set="public", counter=counter
            )
            deltas.append(plan.payload_tokens - single_best)
            blocks_total += plan.n_blocks
            mixed += 1 if len(set(plan.representations)) > 1 else 0
        out["per_n_blocks"][str(n_blocks)] = {
            "cases": len(deltas),
            "mean_payload_token_delta": statistics.mean(deltas) if deltas else 0.0,
            "median_payload_token_delta": statistics.median(deltas) if deltas else 0.0,
            "cases_with_mixed_representations": mixed,
            "blocks": blocks_total,
        }
    return out


def _decode_document(case: dict) -> list | None:
    """Rebuild the document from the case file's typed-CSV payload."""
    from entropy42.codecs.tabular_v2 import TypedCSVv2

    payload = (case.get("payloads") or {}).get("csv")
    if not payload:
        return None
    try:
        return TypedCSVv2().decode(payload["text"])
    except Exception:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--candidate-set", default="public", choices=("public", "extended"))
    ap.add_argument(
        "--corpus-root",
        default="",
        help="checkout holding datasets/ood_cases.json and results/live/ood-v1.trials.jsonl",
    )
    ap.add_argument("--json", action="store_true", help="emit the report as JSON")
    ap.add_argument("--out", default="", help="write the JSON report to this path")
    args = ap.parse_args(argv)

    records, info = load_corpus(Path(args.corpus_root) if args.corpus_root else None)
    families = info["families"]
    fit_fams, eval_fams = split_by_family_index(families)

    payload: dict[str, Any] = {"corpus": info, "candidate_set": args.candidate_set}

    fixed_report, fixed_info = fixed_split(
        records,
        fit_fams,
        candidate_set=args.candidate_set,
        price_ratios=DEFAULT_RATIOS,
    )
    payload["fixed_split"] = {
        "fit_families": fixed_info["fit_families"],
        "eval_families": fixed_info["eval_families"],
        "output_quantile": fixed_info["output_quantile"],
        "report": fixed_report.to_schema(),
    }

    lofo_report, lofo_info = leave_one_family_out(
        records,
        candidate_set=args.candidate_set,
        price_ratios=DEFAULT_RATIOS,
    )
    payload["leave_one_family_out"] = {
        "folds": [
            {k: v for k, v in fold.items() if k not in ("selection", "model")}
            for fold in lofo_info["folds"]
        ],
        "per_family": {
            fam: rep.to_schema() for fam, rep in lofo_info["fold_reports"].items()
        },
        "report": lofo_report.to_schema(),
    }

    # The shipped profile set: fitted on every family, with the output quantile chosen by
    # the same inner cross-validation.
    selection = choose_output_quantile(
        records, candidate_set=args.candidate_set, price_ratios=DEFAULT_RATIOS
    )
    shipped = fit_cost_model(
        records,
        candidate_set=args.candidate_set,
        output_quantile=float(selection["quantile"]),
        fitted_on="all OOD families",
    )
    payload["shipped_model"] = {
        "output_quantile": selection,
        "profiles": shipped.to_schema(),
    }

    # Block-local representation: the input side is exactly measurable offline.
    blocks = blocklocal_measurement(Path(args.corpus_root) if args.corpus_root else None)
    payload["block_local"] = blocks

    if args.json:
        text = json.dumps(payload, indent=2, sort_keys=True)
        if args.out:
            Path(args.out).write_text(text + "\n")
            print(f"wrote {args.out}")
        else:
            print(text)
        return 0

    print(f"corpus: {info['cases']} cases, {info['records']} records, "
          f"families={info['families']}")
    print(f"candidate set: {args.candidate_set}")
    print()
    print(f"fixed split: fit={fixed_info['fit_families']} eval={fixed_info['eval_families']} "
          f"(output quantile {fixed_info['output_quantile']})")
    print(render_report(fixed_report, title="fixed split, held-out families"))
    print()
    print("leave-one-family-out (every document held out from its own fit)")
    print(render_report(lofo_report))
    print()
    print("per held-out family")
    for fam, rep in sorted(lofo_info["fold_reports"].items()):
        sel = rep.arm("selector", DEFAULT_RATIOS[0])
        csv = rep.arm("always:csv", DEFAULT_RATIOS[0])
        print(f"  {fam:20} r=1 selector={sel.cost_per_correct:.5f} csv={csv.cost_per_correct:.5f}"
              f"  r=50 selector={rep.arm('selector', DEFAULT_RATIOS[-1]).cost_per_correct:.5f}"
              f" csv={rep.arm('always:csv', DEFAULT_RATIOS[-1]).cost_per_correct:.5f}")
    print()
    print(f"shipped profile set: output quantile {selection['quantile']} "
          f"(chosen by inner leave-one-family-out CV on the fitting families)")
    print(f"inner CV scores: {selection['scores']}")
    print()
    print("block-local representation (input side only)")
    for n_blocks, cell in sorted(blocks["per_n_blocks"].items()):
        print(f"  n_blocks={n_blocks}: mean payload-token delta vs best single "
              f"representation = {cell['mean_payload_token_delta']:+.1f} "
              f"(median {cell['median_payload_token_delta']:+.1f}); "
              f"{cell['cases_with_mixed_representations']}/{cell['cases']} cases use more than "
              "one representation")
    return 0


if __name__ == "__main__":
    sys.exit(main())
