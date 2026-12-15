#!/usr/bin/env python
"""Offline analysis of the published Entropy42 experimental records.

    .venv/bin/python scripts/analysis/run_analysis.py            # print the tables
    .venv/bin/python scripts/analysis/run_analysis.py --json out.json

Reads only files committed to the repository (``results/public/`` and
``datasets/``).  It makes no network call, no model call and no new
experiment, and it never writes into ``results/``.

Sections printed:

1. Inventory of the records that exist.
2. Billing reconciliation: trial store versus attempt log.
3. Correctness per experiment, model and representation.
4. Compression per experiment, model and representation.
5. Economics: the three token classes, dollars, cost per correct answer.
6. Out-of-distribution behaviour: family provenance and the family breakdown.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from analysis.analysis import (
    COMPRESSION_REFERENCE,
    FAMILY_PROVENANCE,
    OOD_REFERENCE,
    cache_split_range,
    cost_per_correct,
    economics_record,
    family_paired_difference,
    fmt,
    format_table,
    max_attempt_costs,
    paired_difference,
    paired_ratio,
    rank_by_cost,
    relative_cost_per_correct,
    summarise_by_family,
    summarise_experiment,
)
from analysis.pricing import (
    OUTPUT_RATIOS,
    RELATIVE_PRICING,
    REPOSITORY_PRICING,
)
from analysis.records import (
    EXPERIMENTS,
    AttemptLog,
    attribute_attempts,
    billing_reconciliation,
    build_prompt_index,
    build_usage_index,
    load_attempt_log,
    load_trials,
    replay_source_labels,
)

#: The price vector the printed tables use.
PRICING = REPOSITORY_PRICING

#: The canonical export uses the repository's relative regime (schema rule 10).
CANONICAL_PRICING = RELATIVE_PRICING

IN_DISTRIBUTION_EXPERIMENT = "rp-v1"
OUT_OF_DISTRIBUTION_EXPERIMENT = "ood-v1"

SCRIPT = "scripts/analysis/run_analysis.py"


def rule(title: str) -> str:
    return f"\n{'=' * 78}\n{title}\n{'=' * 78}"


def section(title: str) -> str:
    return f"\n-- {title} " + "-" * max(0, 74 - len(title))


def _models(ctx: Context, experiment: str) -> str:
    """The model ids a table covers, in the order the cells appear.

    Rule 5 of the shared schema: every aggregate table states the model ids it
    covers, so the table can be read without a second lookup.
    """
    seen: list[str] = []
    for summary in ctx.summaries_for(experiment):
        if summary.model not in seen:
            seen.append(summary.model)
    return ", ".join(seen)


class Context:
    """Everything the tables need, loaded once from the committed records."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.trials: dict[str, list] = {}
        self.logs: dict[str, AttemptLog | None] = {}
        self.indexes: dict[str, dict | None] = {}
        self.attributions: dict[str, dict | None] = {}
        self.summaries: dict[str, list] = {}
        self.replay_sources: dict[str, dict] = {}
        self.max_costs: dict[str, dict[str, float]] = {}
        self.global_max_cost: float | None = None

        for spec in EXPERIMENTS:
            rows = load_trials(spec, root)
            self.trials[spec.name] = rows
            log = load_attempt_log(root / spec.attempts if spec.attempts else None)
            self.logs[spec.name] = log
            index = build_prompt_index(spec, root)
            self.indexes[spec.name] = index
            attribution = None
            if log is not None and index is not None:
                attribution = attribute_attempts(spec, index, log, rows, root)
            self.attributions[spec.name] = attribution
            self.max_costs[spec.name] = max_attempt_costs(log, PRICING)

        usage_index = build_usage_index(self.trials)
        for spec in EXPERIMENTS:
            rows = self.trials[spec.name]
            attribution = self.attributions[spec.name]
            sources: dict[tuple[str, str], list[str]] = {}
            if attribution is not None:
                cells: dict[tuple[str, str], list] = {}
                for trial in rows:
                    cells.setdefault((trial.model, trial.representation), []).append(trial)
                for key, cell in cells.items():
                    if key in attribution:
                        # The cell was billed here; nothing to look up.
                        continue
                    labels = replay_source_labels(usage_index, cell, spec.name)
                    if labels:
                        sources[key] = labels
            self.replay_sources[spec.name] = sources
            summaries = summarise_experiment(rows, attribution, sources)
            fallback = self._fallback_cost(spec.name)
            for summary in summaries:
                summary.max_attempt_cost = self.max_costs[spec.name].get(summary.model, fallback)
                if summary.max_attempt_cost is not None:
                    summary.max_attempt_cost_source = (
                        f"the attempt log of {spec.name}"
                        if summary.model in self.max_costs[spec.name]
                        else "the largest observed single attempt in the record set"
                    )
            self.summaries[spec.name] = summaries

        every = [cost for costs in self.max_costs.values() for cost in costs.values()]
        self.global_max_cost = max(every) if every else None

    def _fallback_cost(self, experiment: str) -> float | None:
        every = [cost for costs in self.max_costs.values() for cost in costs.values()]
        return max(every) if every else None

    def summaries_for(self, experiment: str) -> list:
        return self.summaries[experiment]


def print_inventory(ctx: Context) -> None:
    print(section("1. inventory of the published records"))
    rows = []
    for spec in EXPERIMENTS:
        trials = ctx.trials[spec.name]
        rows.append(
            [
                spec.name,
                spec.title,
                len(trials),
                len({t.case for t in trials}),
                len({t.model for t in trials}),
                len({t.representation for t in trials}),
                "yes" if spec.cache_breakdown else "no",
                log_totals_text(ctx.logs[spec.name]),
            ]
        )
    print(
        format_table(
            [
                "experiment",
                "title",
                "trials",
                "cases",
                "models",
                "reps",
                "cache cls",
                "attempt log",
            ],
            rows,
        )
    )
    print("\n  cache cls  = the store records a prompt-cache breakdown for every trial")
    print("  attempt log= the published billing record exists and how many attempts it holds")
    print("  case files = the case file used to rebuild a prompt for attempt attribution")


def log_totals_text(log: AttemptLog | None) -> str:
    if log is None:
        return "none"
    return f"{log.n_attempts} attempts ({log.n_failed} failed)"


def print_reconciliation(ctx: Context) -> None:
    print(section("2. billing reconciliation: trial store versus attempt log"))
    rows = []
    for spec in EXPERIMENTS:
        billing = billing_reconciliation(spec, ctx.trials[spec.name], ctx.root)
        if billing.log_totals is None:
            rows.append(
                [
                    spec.name,
                    billing.trials,
                    "none",
                    "-",
                    fmt(billing.store_totals["input_tokens"]),
                    fmt(billing.store_totals["output_tokens"]),
                    fmt(billing.store_totals["cached_input_tokens"]),
                    "no attempt log published",
                ]
            )
            continue
        delta = billing.delta
        rows.append(
            [
                spec.name,
                billing.trials,
                billing.attempts,
                billing.failed_attempts,
                fmt(billing.store_totals["input_tokens"]),
                fmt(billing.store_totals["output_tokens"]),
                fmt(billing.store_totals["cached_input_tokens"]),
                _reconciliation_note(spec.name, delta, billing.reconciled),
            ]
        )
    print(
        format_table(
            [
                "experiment",
                "trials",
                "attempts",
                "failed",
                "store input",
                "store output",
                "store cached",
                "note",
            ],
            rows,
        )
    )
    print(
        "\n  A non-zero delta means the trial store holds rows the attempt log never billed:\n"
        "  the local response cache replayed an earlier response, so the usage is real\n"
        "  consumption but it was not spend in that experiment."
    )


def _reconciliation_note(name: str, delta: dict[str, int], reconciled: bool) -> str:
    if reconciled:
        return "reconciled"
    if name == "e24sel-v1":
        return (
            f"store exceeds log by {delta['input_tokens']:,} input / "
            f"{delta['output_tokens']:,} output: 32 'selector' trials replay a sibling arm"
        )
    if name == "rp-rrt":
        return (
            f"store exceeds log by {delta['input_tokens']:,} input / "
            f"{delta['output_tokens']:,} output: 144 trials replay rp-v1 responses"
        )
    return f"delta input {delta['input_tokens']:,} output {delta['output_tokens']:,}"


def print_correctness(ctx: Context) -> None:
    print(section("3. correctness by experiment, model and representation"))
    print(
        "  e2e = correct and not errored and not truncated (the repository's\n"
        "  end-to-end success definition).  cond = accuracy over answered, untruncated trials."
    )
    for spec in EXPERIMENTS:
        print(f"\n  {spec.name}: {spec.title}")
        rows = []
        for s in ctx.summaries_for(spec.name):
            rows.append(
                [
                    s.model,
                    s.representation,
                    s.n_trials,
                    s.n_cases,
                    fmt(s.e2e_rate, 3),
                    fmt(s.conditional_accuracy, 3),
                    s.n_errors,
                    s.n_truncated,
                    s.n_parse_failures,
                    s.n_missing_usage,
                ]
            )
        print(
            format_table(
                [
                    "model",
                    "representation",
                    "n",
                    "cases",
                    "e2e",
                    "cond",
                    "err",
                    "trunc",
                    "parse",
                    "no usage",
                ],
                rows,
            )
        )


def print_compression(ctx: Context) -> None:
    print(section("4. compression: the size of the carrier the model read"))
    print(
        "  prompt   = local cl100k estimate of the exact prompt (payload + legend + question)\n"
        "  provider = the relay's billed prompt tokens for the same request\n"
        f"  ratio    = per-case ratio against the '{COMPRESSION_REFERENCE}' arm on the same cases"
    )
    for spec in EXPERIMENTS:
        summaries = ctx.summaries_for(spec.name)
        if not summaries:
            continue
        models = sorted({s.model for s in summaries})
        print(f"\n  {spec.name}: {spec.title}")
        rows = []
        for model in models:
            cells = [s for s in summaries if s.model == model]
            reference = next((s for s in cells if s.representation == COMPRESSION_REFERENCE), None)
            for s in cells:
                ratio = ""
                payload = ""
                if reference is not None and s.representation != COMPRESSION_REFERENCE:
                    r = paired_ratio(
                        [t for t in ctx.trials[spec.name] if t.model == model],
                        COMPRESSION_REFERENCE,
                        s.representation,
                        "input_tokens",
                    )
                    ratio = f"{r['mean']:.3f}" if r["n"] else "n/a"
                if s.mean_payload_tokens is not None:
                    payload = fmt(s.mean_payload_tokens, 0)
                rows.append(
                    [
                        model,
                        s.representation,
                        fmt(s.mean_prompt_tokens, 0),
                        fmt(s.mean_input_tokens, 0),
                        payload,
                        ratio,
                    ]
                )
        print(
            format_table(
                ["model", "representation", "prompt", "provider", "payload", "ratio vs json"],
                rows,
            )
        )
    print(
        "\n  'payload' is blank where the store did not record payload tokens; the prompt\n"
        "  column is not a payload ratio - it also carries the question and the instruction."
    )


def print_economics(ctx: Context) -> None:
    print(section("5. economics: three token classes, dollars, cost per correct answer"))
    print(
        f"  pricing: {PRICING.source}\n"
        f"  observed {PRICING.observed}; unit {PRICING.unit}; currency {PRICING.currency}\n"
        f"  input_uncached {PRICING.input_uncached}  input_cached {PRICING.input_cached} "
        f"(estimated)  output {PRICING.output}\n"
        "  a class the records do not carry is null; such a cell has no point estimate and is\n"
        "  reported as a bound instead."
    )
    for spec in EXPERIMENTS:
        print(f"\n  {spec.name}: {spec.title}")
        print(
            f"    pricing observed {PRICING.observed} ({PRICING.currency}, {PRICING.unit}); "
            f"models: {_models(ctx, spec.name)}"
        )
        rows = []
        for s in ctx.summaries_for(spec.name):
            cost = cost_per_correct(s, PRICING)
            low, high = cache_split_range(s, PRICING)
            split = ""
            if s.cached_input_tokens is None and low is not None:
                split = f"{low:.4f} .. {high:.4f}"
            marker = ""
            if cost is not None and s.attempts_without_usage:
                marker = ">="
            attempts = s.attempts if s.attempts is not None else s.n_trials
            source = "log" if s.attempts is not None else ("replay" if s.replayed else "store")
            rows.append(
                [
                    s.model,
                    s.representation,
                    s.n_trials,
                    s.n_e2e,
                    fmt(s.tokens_input_uncached),
                    fmt(s.cached_input_tokens),
                    fmt(s.output_tokens),
                    f"{marker}{fmt(cost, 4)}" if cost is not None else "null",
                    split,
                    f"{attempts} ({source})",
                ]
            )
        print(
            format_table(
                [
                    "model",
                    "representation",
                    "n",
                    "correct",
                    "in uncached",
                    "in cached",
                    "output",
                    "$/correct",
                    "cache-split range",
                    "attempts",
                ],
                rows,
            )
        )
    print(
        "\n  'in uncached' is the measured uncached input where the store recorded the cache\n"
        "  split; where it did not, it is the measured total input billed at the uncached\n"
        "  rate and 'in cached' is null - the class breakdown is unavailable for those\n"
        "  records.  'cache-split range' is the cost per correct answer if every input\n"
        "  token had been cached and if every one had been uncached.  '>=' marks a figure\n"
        "  whose failed attempts reported no usage."
    )
    print_relative_sensitivity(ctx)
    print_rankings(ctx)


def print_rankings(ctx: Context) -> None:
    print("\n  ranking by cost per correct answer (the only ordering this analysis publishes)")
    print("    ties broken by correctness; combined token counts are never used")
    for spec in EXPERIMENTS:
        ranked = rank_by_cost(ctx.summaries_for(spec.name), PRICING)
        if not ranked:
            continue
        print(f"\n  {spec.name}")
        print(
            f"    pricing observed {PRICING.observed} ({PRICING.currency}, {PRICING.unit}); "
            f"models: {_models(ctx, spec.name)}"
        )
        rows = []
        for position, (summary, value) in enumerate(ranked, start=1):
            rows.append(
                [
                    position,
                    summary.model,
                    summary.representation,
                    fmt(value, 4),
                    f"{summary.n_e2e}/{summary.n_trials}",
                    fmt(summary.e2e_rate, 3),
                ]
            )
        print(
            format_table(["rank", "model", "representation", "$/correct", "correct", "e2e"], rows)
        )
    print(
        "\n  A representation with no cache breakdown cannot be ranked on a point estimate;\n"
        "  it is left out of this table rather than ranked on a combined token count."
    )


def print_relative_sensitivity(ctx: Context) -> None:
    print("\n  sensitivity: cost per correct answer in the repository's unit-price regime")
    print("    (input = 1, cached = 0.1, output = r).  Lower is better.")
    for name in (OUT_OF_DISTRIBUTION_EXPERIMENT, IN_DISTRIBUTION_EXPERIMENT):
        print(f"\n  {name}")
        print(
            f"    pricing observed {RELATIVE_PRICING.observed} ({RELATIVE_PRICING.currency}, "
            f"{RELATIVE_PRICING.unit}); models: {_models(ctx, name)}"
        )
        headers = ["model", "representation"] + [f"r={r}" for r in OUTPUT_RATIOS]
        rows = []
        for s in ctx.summaries_for(name):
            cells = [s.model, s.representation]
            for ratio in OUTPUT_RATIOS:
                value = relative_cost_per_correct(s, float(ratio))
                cells.append(fmt(value, 4) if value is not None else "null")
            rows.append(cells)
        print(format_table(headers, rows))


def print_ood(ctx: Context) -> None:
    print(section("6. out-of-distribution behaviour"))
    print("\n  6a. family provenance: what the codecs were tuned on, and evaluated on")
    seen = set()
    for spec in EXPERIMENTS:
        for trial in ctx.trials[spec.name]:
            seen.add(trial.family)
            seen.add(trial.dataset)
    rows = []
    for provenance in FAMILY_PROVENANCE:
        if provenance.family not in seen:
            continue
        rows.append(
            [
                provenance.family,
                provenance.kind,
                "yes" if provenance.payload_tuning else "no",
                "yes" if provenance.live_comprehension else "no",
                provenance.source,
            ]
        )
    for name in sorted(seen - {p.family for p in FAMILY_PROVENANCE}):
        rows.append([name, "?", "?", "?", "not in the provenance table"])
    print(
        format_table(["family", "kind", "payload tuning", "live comprehension before OOD", "source"], rows)
    )
    print(
        "\n  'payload tuning' means the codec was developed, or its size was measured, on\n"
        "  that family.  'live comprehension' means a model was asked to answer questions\n"
        "  about it before the OOD run.  A family that is neither was never seen by the\n"
        "  codec at all - that is what makes the OOD suite an OOD suite."
    )

    print("\n  6b. out-of-distribution cells, by family")
    ood_trials = ctx.trials[OUT_OF_DISTRIBUTION_EXPERIMENT]
    families = summarise_by_family(ood_trials, ctx.attributions[OUT_OF_DISTRIBUTION_EXPERIMENT])
    models = sorted({f.model for f in families})
    representations = sorted({f.representation for f in families})
    all_families = sorted({f.family for f in families})
    for model in models:
        print(f"\n  model {model}")
        rows = []
        for representation in representations:
            cells = [f for f in families if f.model == model and f.representation == representation]
            row = [representation]
            for family in all_families:
                cell = next((c for c in cells if c.family == family), None)
                if cell is None:
                    row.append("-")
                else:
                    row.append(f"{cell.summary.n_e2e}/{cell.summary.n_trials}")
            rows.append(row)
        print(format_table(["representation"] + all_families, rows))
    print(
        "\n  '-' means the representation does not exist for that family: the codec\n"
        "  refused the table (TOON refuses the mixed-type, signed-zero and real-bank\n"
        "  schemas), so the case is kept but the arm is absent."
    )

    print("\n  6c. paired end-to-end difference against typed CSV, inside each family")
    print("    (case-clustered bootstrap, 2000 resamples, seed 20260815)")
    rows = []
    for model in models:
        for family in sorted({f.family for f in families}):
            for representation in representations:
                if representation == OOD_REFERENCE:
                    continue
                diff = family_paired_difference(
                    [t for t in ood_trials if t.model == model],
                    family,
                    OOD_REFERENCE,
                    representation,
                )
                if diff["n"] == 0:
                    continue
                rows.append(
                    [
                        model,
                        family,
                        representation,
                        diff["n"],
                        f"{diff['point']:+.3f}",
                        f"[{diff['lo']:+.3f}, {diff['hi']:+.3f}]",
                    ]
                )
    print(format_table(["model", "family", "representation", "n pairs", "delta e2e", "95% CI"], rows))

    print("\n  6d. in-distribution against out-of-distribution, same policy and models")
    print("    in-distribution = rp-v1 (24 cases); out-of-distribution = ood-v1 (120 cases)")
    rows = []
    in_summaries = {
        (s.model, s.representation): s for s in ctx.summaries_for(IN_DISTRIBUTION_EXPERIMENT)
    }
    ood_summaries = {
        (s.model, s.representation): s
        for s in ctx.summaries_for(OUT_OF_DISTRIBUTION_EXPERIMENT)
    }
    for key in sorted(set(in_summaries) & set(ood_summaries)):
        inside = in_summaries[key]
        outside = ood_summaries[key]
        diff = paired_difference(
            [t for t in ctx.trials[OUT_OF_DISTRIBUTION_EXPERIMENT] if t.model == key[0]],
            OOD_REFERENCE,
            key[1],
        )
        rows.append(
            [
                key[0],
                key[1],
                inside.n_trials,
                fmt(inside.e2e_rate, 3),
                outside.n_trials,
                fmt(outside.e2e_rate, 3),
                f"{(outside.e2e_rate - inside.e2e_rate) * 100:+.1f} pp",
                f"{diff['point']:+.3f}",
            ]
        )
    print(
        format_table(
            [
                "model",
                "representation",
                "in n",
                "in e2e",
                "ood n",
                "ood e2e",
                "delta",
                "ood vs csv",
            ],
            rows,
        )
    )
    print(
        "\n  The in-distribution sample is 24 cases and sits at the accuracy ceiling, so this\n"
        "  table bounds the degradation, it does not measure it precisely."
    )


def build_json(ctx: Context) -> dict:
    """The machine-readable form of the same numbers.

    The canonical export uses the repository's relative price regime
    (``currency: "relative_units"``), so no absolute price is persisted: a USD
    figure is computed by the reader from their own prices.
    """
    records = []
    for spec in EXPERIMENTS:
        for summary in ctx.summaries_for(spec.name):
            provenance = {
                "trial_store": spec.store,
                "rows": summary.n_trials,
                "attempt_log": spec.attempts,
                "script": SCRIPT,
            }
            records.append(economics_record(summary, CANONICAL_PRICING, provenance))
    return {
        "pricing": CANONICAL_PRICING.as_dict(),
        "pricing_usd": REPOSITORY_PRICING.as_dict(),
        "records": records,
        "family_provenance": [
            {
                "family": p.family,
                "payload_tuning": p.payload_tuning,
                "live_comprehension": p.live_comprehension,
                "source": p.source,
            }
            for p in FAMILY_PROVENANCE
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", help="write the machine-readable records to this path")
    parser.add_argument("--root", help="repository root (defaults to the checkout this file is in)")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else ROOT
    ctx = Context(root)

    print("Entropy42 v0.2.1 - offline analysis of the published experimental records")
    print(f"root: {root}")
    print(
        "offline: reads only committed files, makes no network or model call, and writes\n"
        "nothing into results/"
    )

    print_inventory(ctx)
    print_reconciliation(ctx)
    print_correctness(ctx)
    print_compression(ctx)
    print_economics(ctx)
    print_ood(ctx)

    if args.json:
        payload = build_json(ctx)
        Path(args.json).write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        # The reader closed the pipe (``| head``); say nothing and exit quietly.
        raise SystemExit(0) from None
