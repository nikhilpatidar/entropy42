"""Held-out evaluation of the selector against always-choosing-one-representation.

The protocol
------------
The corpus is the OOD evaluation suite (``datasets/ood_cases.json`` and
``results/live/ood-v1.trials.jsonl``): 120 documents in 7 document families, each answered
by two served models under 5-6 representations, with the provider's input, cached-input and
output token counts recorded per trial.

Two splits are supported and both are family-disjoint, so an evaluated document is always
from a family the fitted model has never seen:

``leave_one_family_out``
    Fit on six families, evaluate on the seventh, repeat. Every document in the corpus is
    evaluated exactly once, under a model that did not see its family.
``fixed``
    Fit on a named list of families, evaluate on the rest. This is the split reported in
    ``docs/SELECTOR_DESIGN.md``.

Inside the fitting families the output quantile -- the model's only free knob -- is chosen
by an inner leave-one-family-out cross-validation, so the outer families influence neither
the coefficients nor the hyper-parameter.

The metric is **cost per correct answer**: the total billed cost of every attempt
(including the failed ones) divided by the number of correct answers. It is never a combined
token count.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from entropy42.selector.candidates import candidate_names
from entropy42.selector.costmodel import CostModel, choose_output_quantile, fit_cost_model
from entropy42.selector.decision import decide_with_token_counts
from entropy42.selector.pricing import Pricing, TokenCounts, relative_regime
from entropy42.selector.records import TrialRecord

__all__ = [
    "ArmResult",
    "EvaluationReport",
    "evaluate_selector",
    "leave_one_family_out",
    "fixed_split",
    "render_report",
    "split_by_family_index",
]


@dataclass(frozen=True)
class ArmResult:
    """One arm (the selector, or "always use representation X") over a set of cells."""

    name: str
    n_cells: int
    correct: int
    total_cost: float
    total_input_uncached: int
    total_input_cached: int
    total_output: int

    @property
    def accuracy(self) -> float:
        return self.correct / self.n_cells if self.n_cells else 0.0

    @property
    def cost_per_correct(self) -> float:
        return self.total_cost / self.correct if self.correct else float("inf")

    @property
    def mean_cost(self) -> float:
        return self.total_cost / self.n_cells if self.n_cells else 0.0

    def to_schema(self) -> dict[str, Any]:
        return {
            "arm": self.name,
            "cells": self.n_cells,
            "correct": self.correct,
            "accuracy": self.accuracy,
            "total_cost_usd": self.total_cost,
            "cost_per_correct_answer": self.cost_per_correct,
            "tokens": {
                "input_uncached": self.total_input_uncached,
                "input_cached": self.total_input_cached,
                "output": self.total_output,
            },
        }


@dataclass(frozen=True)
class EvaluationReport:
    """The arms over a set of price ratios."""

    arms: dict[str, dict[float, ArmResult]]
    price_ratios: tuple[float, ...]
    candidate_set: str
    notes: tuple[str, ...] = ()

    def arm(self, name: str, ratio: float) -> ArmResult | None:
        return self.arms.get(name, {}).get(ratio)

    def to_schema(self) -> dict[str, Any]:
        return {
            "candidate_set": self.candidate_set,
            "price_ratios": list(self.price_ratios),
            "arms": {
                arm: {str(r): res.to_schema() for r, res in sorted(cells.items())}
                for arm, cells in sorted(self.arms.items())
            },
            "notes": list(self.notes),
        }


def _price(ratio: float, cache_ratio: float) -> Pricing:
    return relative_regime(ratio, cache_ratio=cache_ratio)


def evaluate_selector(
    model: CostModel,
    records: Iterable[TrialRecord],
    *,
    price_ratios: Sequence[float] = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0),
    candidate_set: str = "public",
    include_baselines: bool = True,
    include_min_prompt: bool = True,
    include_oracle: bool = True,
    include_oracle_output: bool = True,
    cache_ratio: float = 0.1,
) -> EvaluationReport:
    """Price the selector's choices, and the always-X baselines, on ``records``.

    Every cell is one (case, served model) pair. The cells and their arms are identical for
    every price ratio and for every arm, so the arms are directly comparable.

    Four reference arms are reported next to the selector:

    ``selector:min-prompt``
        the frozen E24 rule -- pick the candidate with the fewest payload tokens. It is the
        rule this selector replaces, and it ignores the price of output tokens entirely.
    ``selector:oracle-output``
        the same rule, but with the *measured* output tokens of each candidate instead of the
        predicted ones. It is not achievable -- it needs to have already sent the request --
        but it measures exactly how much a better output predictor would be worth.
    ``oracle``
        per-case hindsight: the arm with the best *measured* cost per correct answer in each
        cell. It is an upper bound on what any selector could achieve on this corpus, not an
        achievable policy.
    ``always:<representation>``
        the single-codec baselines.
    """
    recs = list(records)
    names = candidate_names(candidate_set)
    cells: dict[tuple[str, str], dict[str, TrialRecord]] = {}
    for rec in recs:
        if rec.representation not in names:
            continue
        cells.setdefault((rec.case, rec.model), {})[rec.representation] = rec

    arms: dict[str, dict[float, ArmResult]] = {}

    def add(arm: str, ratio: float, recs_used: list[TrialRecord]) -> None:
        pricing = _price(ratio, cache_ratio)
        total = 0.0
        correct = 0
        unc = cac = out = 0
        for rec in recs_used:
            total += pricing.cost(_token_counts(rec))
            correct += 1 if rec.correct else 0
            unc += rec.input_uncached_tokens
            cac += rec.cached_input_tokens
            out += rec.output_tokens
        arms.setdefault(arm, {})[ratio] = ArmResult(
            name=arm,
            n_cells=len(recs_used),
            correct=correct,
            total_cost=total,
            total_input_uncached=unc,
            total_input_cached=cac,
            total_output=out,
        )

    for ratio in price_ratios:
        chosen_recs: list[TrialRecord] = []
        min_prompt_recs: list[TrialRecord] = []
        oracle_recs: list[TrialRecord] = []
        oracle_output_recs: list[TrialRecord] = []
        if include_oracle:
            oracle_recs = _oracle_selection(cells, ratio, cache_ratio)
        for (case, served_model), cell in sorted(cells.items()):
            counts = {rep: rec.payload_tokens for rep, rec in cell.items()}
            decision = decide_with_token_counts(
                counts,
                _price(ratio, cache_ratio),
                model,
                candidate_set=candidate_set,
                model_name=served_model,
            )
            if decision.chosen in cell:
                chosen_recs.append(cell[decision.chosen])
            if include_min_prompt and counts:
                # Fewest payload tokens; ties broken by name, like the frozen E24 rule.
                fewest = min(counts, key=lambda k: (counts[k], k))
                if fewest in cell:
                    min_prompt_recs.append(cell[fewest])
            if include_oracle_output and counts:
                pick = _oracle_output_pick(cell, model, served_model, ratio, cache_ratio)
                if pick is not None:
                    oracle_output_recs.append(pick)
        add("selector", ratio, chosen_recs)
        if include_min_prompt:
            add("selector:min-prompt", ratio, min_prompt_recs)
        if include_oracle_output:
            add("selector:oracle-output", ratio, oracle_output_recs)
        if include_oracle:
            add("oracle", ratio, oracle_recs)
        if include_baselines:
            for rep in names:
                used = [cell[rep] for cell in cells.values() if rep in cell]
                if used:
                    add(f"always:{rep}", ratio, used)

    return EvaluationReport(
        arms=arms,
        price_ratios=tuple(price_ratios),
        candidate_set=candidate_set,
        notes=(
            "arms are evaluated on identical (case, model) cells",
            "oracle is per-case hindsight and is an upper bound, not an achievable policy",
            "selector:oracle-output needs the measured output tokens and is not achievable",
            "pricing is a relative regime: uncached input = 1, cached input = "
            f"{cache_ratio:g}, output = r; no vendor price is claimed",
            "models covered: " + ", ".join(sorted({r.model for r in recs})),
        ),
    )


def _oracle_output_pick(
    cell: dict[str, TrialRecord],
    model: CostModel,
    served_model: str,
    ratio: float,
    cache_ratio: float,
) -> TrialRecord | None:
    """The choice the rule would make if the output tokens were known in advance.

    The input side and the accuracy estimate still come from the fitted model; only the
    output estimate is replaced by the measured output tokens of the candidate. The arm is
    not achievable -- it needs the request to have been sent already -- but it measures
    exactly what a better output predictor would be worth.
    """
    pricing = _price(ratio, cache_ratio)
    best: tuple[float, str] | None = None
    for rep, rec in sorted(cell.items()):
        prof = model.profile(rep, served_model)
        if prof is None:
            continue
        tokens = prof.predict_tokens(rec.payload_tokens)
        measured = TokenCounts(
            input_uncached=rec.input_uncached_tokens,
            input_cached=rec.cached_input_tokens,
            output=rec.output_tokens,
        )
        cost = pricing.cost(measured)
        score = cost / max(prof.accuracy, 1e-9)
        if best is None or score < best[0]:
            best = (score, rep)
    if best is None:
        return None
    return cell[best[1]]


def _token_counts(rec: TrialRecord):
    from entropy42.selector.pricing import TokenCounts

    return TokenCounts(
        input_uncached=rec.input_uncached_tokens,
        input_cached=rec.cached_input_tokens,
        output=rec.output_tokens,
    )


def _oracle_selection(
    cells: dict[tuple[str, str], dict[str, TrialRecord]],
    ratio: float,
    cache_ratio: float,
) -> list[TrialRecord]:
    """The hindsight choice for every cell, maximising correct answers per dollar overall.

    The oracle maximises the *aggregate* number of correct answers per dollar, not each
    cell's own ratio: for a ratio of sums the per-cell greedy choice is not optimal,
    because a cell's cheap-but-wronger option shifts weight onto a better cell.
    Dinkelbach's method gives the exact optimum -- at the optimal rate ``lambda`` each
    cell independently maximises ``correct - lambda * cost``.
    """
    pricing = _price(ratio, cache_ratio)
    options: list[list[tuple[int, float, TrialRecord]]] = []
    for _key, cell in sorted(cells.items()):
        options.append(
            [
                (1 if rec.correct else 0, pricing.cost(_token_counts(rec)), rec)
                for _rep, rec in sorted(cell.items())
            ]
        )
    if not options:
        return []
    lam = 0.0
    picked = options[0]
    for _ in range(200):
        picked = [max(o, key=lambda t: (t[0] - lam * t[1], -t[1])) for o in options]
        total_correct = sum(p[0] for p in picked)
        total_cost = sum(p[1] for p in picked)
        if total_cost <= 0:
            break
        new_lam = total_correct / total_cost
        if abs(new_lam - lam) < 1e-15:
            break
        lam = new_lam
    return [p[2] for p in picked]


def split_by_family_index(families: Sequence[str]) -> tuple[list[str], list[str]]:
    """The named fixed split: even-indexed families fit, odd-indexed families evaluate.

    The rule is positional, not result-driven: sort the family names, take the even indices
    as the fitting families and the odd indices as the evaluation families.
    """
    ordered = sorted(families)
    fit = [f for i, f in enumerate(ordered) if i % 2 == 0]
    evaluate = [f for i, f in enumerate(ordered) if i % 2 == 1]
    return fit, evaluate


def _fit_and_evaluate(
    fit_records: list[TrialRecord],
    eval_records: list[TrialRecord],
    *,
    candidate_set: str,
    price_ratios: Sequence[float],
    output_quantile: float | None,
    cache_ratio: float,
    fitted_on: str,
) -> tuple[EvaluationReport, dict[str, Any]]:
    """Fit on ``fit_records`` (choosing the output quantile inside them) and price the rest."""
    if output_quantile is None:
        chosen = choose_output_quantile(
            fit_records, candidate_set=candidate_set, price_ratios=price_ratios
        )
        q = float(chosen["quantile"])
        selection = chosen
    else:
        q = float(output_quantile)
        selection = {"quantile": q, "scores": {}}
    model = fit_cost_model(
        fit_records,
        candidate_set=candidate_set,
        output_quantile=q,
        fitted_on=fitted_on,
    )
    report = evaluate_selector(
        model,
        eval_records,
        price_ratios=price_ratios,
        candidate_set=candidate_set,
        cache_ratio=cache_ratio,
    )
    return report, {"output_quantile": q, "selection": selection, "model": model}


def leave_one_family_out(
    records: Iterable[TrialRecord],
    *,
    candidate_set: str = "public",
    price_ratios: Sequence[float] = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0),
    output_quantile: float | None = None,
    cache_ratio: float = 0.1,
) -> tuple[EvaluationReport, dict[str, Any]]:
    """Fit on every family but one, evaluate on the held-out one, and pool the results."""
    recs = list(records)
    families = sorted({r.family for r in recs})
    pooled: dict[str, dict[float, ArmResult]] = {}
    folds: list[dict[str, Any]] = []
    fold_reports: dict[str, EvaluationReport] = {}
    for held in families:
        fit_records = [r for r in recs if r.family != held]
        eval_records = [r for r in recs if r.family == held]
        if not fit_records or not eval_records:
            continue
        report, info = _fit_and_evaluate(
            fit_records,
            eval_records,
            candidate_set=candidate_set,
            price_ratios=price_ratios,
            output_quantile=output_quantile,
            cache_ratio=cache_ratio,
            fitted_on=f"leave-one-family-out: all families except {held}",
        )
        folds.append({"held_out_family": held, **info})
        fold_reports[held] = report
        for arm, cells in report.arms.items():
            for ratio, res in cells.items():
                acc = pooled.setdefault(arm, {}).get(ratio)
                if acc is None:
                    pooled[arm][ratio] = res
                else:
                    pooled[arm][ratio] = ArmResult(
                        name=acc.name,
                        n_cells=acc.n_cells + res.n_cells,
                        correct=acc.correct + res.correct,
                        total_cost=acc.total_cost + res.total_cost,
                        total_input_uncached=acc.total_input_uncached + res.total_input_uncached,
                        total_input_cached=acc.total_input_cached + res.total_input_cached,
                        total_output=acc.total_output + res.total_output,
                    )
    merged = EvaluationReport(
        arms=pooled,
        price_ratios=tuple(price_ratios),
        candidate_set=candidate_set,
        notes=(
            "leave-one-family-out: every document is evaluated by a model fitted on the other "
            "families only",
        ),
    )
    return merged, {"folds": folds, "fold_reports": fold_reports}


def fixed_split(
    records: Iterable[TrialRecord],
    fit_families: Sequence[str],
    *,
    candidate_set: str = "public",
    price_ratios: Sequence[float] = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0),
    output_quantile: float | None = None,
    cache_ratio: float = 0.1,
) -> tuple[EvaluationReport, dict[str, Any]]:
    """Fit on ``fit_families`` and evaluate on everything else."""
    recs = list(records)
    fit_records = [r for r in recs if r.family in set(fit_families)]
    eval_records = [r for r in recs if r.family not in set(fit_families)]
    report, info = _fit_and_evaluate(
        fit_records,
        eval_records,
        candidate_set=candidate_set,
        price_ratios=price_ratios,
        output_quantile=output_quantile,
        cache_ratio=cache_ratio,
        fitted_on=f"fixed split: fit on {sorted(fit_families)}",
    )
    info["fit_families"] = sorted(fit_families)
    info["eval_families"] = sorted({r.family for r in eval_records})
    return report, info


def render_report(report: EvaluationReport, *, title: str = "") -> str:
    """A markdown table of every arm over every price ratio."""
    lines: list[str] = []
    if title:
        lines.append(f"### {title}")
        lines.append("")
    header = "| arm | " + " | ".join(f"r={r:g}" for r in report.price_ratios) + " |"
    lines.append(header)
    lines.append("|" + "---|" * (len(report.price_ratios) + 1))
    order = sorted(
        report.arms,
        key=lambda a: (
            report.arms[a][report.price_ratios[0]].cost_per_correct
            if report.arms[a]
            else float("inf")
        ),
    )
    for arm in order:
        cells = report.arms[arm]
        row = [arm]
        for ratio in report.price_ratios:
            res = cells.get(ratio)
            row.append("n/a" if res is None else f"{res.cost_per_correct:.5f}")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    lines.append(
        "| arm | cells | correct | accuracy | mean cost | input tok | cached tok | output tok |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")
    for arm in order:
        res = report.arms[arm].get(report.price_ratios[0])
        if res is None:
            continue
        lines.append(
            f"| {arm} | {res.n_cells} | {res.correct} | {res.accuracy:.3f} | "
            f"{res.mean_cost:.6f} | {res.total_input_uncached} | {res.total_input_cached} | "
            f"{res.total_output} |"
        )
    if report.notes:
        lines.append("")
        for note in report.notes:
            lines.append(f"> {note}")
    return "\n".join(lines)


def median(values: Sequence[float]) -> float:
    """Median helper (kept here so the evaluation module has no extra dependency)."""
    return statistics.median(values) if values else 0.0
