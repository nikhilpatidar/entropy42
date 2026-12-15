"""The computations behind the offline analysis.

Three families of number are produced:

*Correctness* - end-to-end success (correct, not errored, not truncated) and
conditional accuracy, per model and per representation, never pooled across
models.

*Compression* - the size of the carrier the model actually read: the local
cl100k prompt estimate, the provider-billed input tokens, and the payload
tokens where the store recorded them.  The ratio is always against a named
reference representation on the same cases; no representation is ever ranked by
a combined token count.

*Cost per correct answer* - the dollar cost of every billed attempt in a
group divided by the number of correct answers, with the three token classes
priced separately.  A token class the records do not carry is ``None``, and
the cost of that group is then reported as a bound, never as a guess.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from .pricing import Pricing
from .records import EXPERIMENTS_BY_NAME, UNATTRIBUTED, AttemptAttribution, AttemptLog, Trial

#: Bootstrap settings. Fixed so every run of the analysis prints the same numbers.
BOOTSTRAP_SEED = 20260815
BOOTSTRAP_RESAMPLES = 2000

#: The representation every compression ratio is measured against.
COMPRESSION_REFERENCE = "json"

#: The reference every out-of-distribution accuracy difference is measured against.
OOD_REFERENCE = "csv"


# --------------------------------------------------------------------------- summaries


@dataclass
class GroupSummary:
    """Everything measured for one (experiment, model, representation) cell."""

    experiment: str
    model: str
    representation: str
    n_trials: int = 0
    n_cases: int = 0
    n_e2e: int = 0
    n_answered: int = 0
    n_correct_answered: int = 0
    n_errors: int = 0
    n_truncated: int = 0
    n_parse_failures: int = 0
    n_missing_usage: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int | None = None
    prompt_tokens: int = 0
    payload_tokens: int | None = None
    attempts: int | None = None
    failed_attempts: int | None = None
    billed_input_tokens: int | None = None
    billed_output_tokens: int | None = None
    billed_cached_input_tokens: int | None = None
    unattributed_attempts: int = 0
    families: tuple[str, ...] = ()
    #: The cell's rows were replayed from another cell instead of billed here.
    replayed: bool = False
    #: Where the replayed rows came from, e.g. ``"rp-v1/csv"``.
    replay_sources: tuple[str, ...] = ()
    #: The largest observed per-attempt cost for this model in this experiment.
    max_attempt_cost: float | None = None
    max_attempt_cost_source: str = ""

    # ------------------------------------------------------------------ derived

    @property
    def e2e_rate(self) -> float:
        return self.n_e2e / self.n_trials if self.n_trials else float("nan")

    @property
    def conditional_accuracy(self) -> float:
        if not self.n_answered:
            return float("nan")
        return self.n_correct_answered / self.n_answered

    @property
    def input_uncached(self) -> int | None:
        """Uncached input tokens, or ``None`` when the split is not recorded."""
        if self.cached_input_tokens is None:
            return None
        return self.input_tokens - self.cached_input_tokens

    @property
    def tokens_input_uncached(self) -> int | None:
        """The ``tokens.input_uncached`` field of the economics record.

        When the store recorded the cache split this is the measured uncached
        component.  When it did not, the shared schema's rule 11 applies: the
        field carries the measured *total* input, billed at the uncached rate,
        and the record says so in its notes.  It is never a guess at a split.
        """
        if self.cached_input_tokens is None:
            return self.input_tokens if self.n_trials else None
        return self.input_tokens - self.cached_input_tokens

    @property
    def attempts_without_usage(self) -> int:
        """Attempts whose token usage the records do not carry.

        A failed attempt is billed with zero usage by the relay, so its true
        consumption is unknown; it is counted here rather than treated as free.
        """
        if self.attempts is None:
            return self.n_missing_usage
        return self.failed_attempts or 0

    @property
    def usage_complete(self) -> bool:
        """True only when every attempt reports all three token classes."""
        return self.attempts_without_usage == 0

    @property
    def mean_prompt_tokens(self) -> float:
        return self.prompt_tokens / self.n_trials if self.n_trials else float("nan")

    @property
    def mean_input_tokens(self) -> float:
        return self.input_tokens / self.n_trials if self.n_trials else float("nan")

    @property
    def mean_output_tokens(self) -> float:
        return self.output_tokens / self.n_trials if self.n_trials else float("nan")

    @property
    def mean_payload_tokens(self) -> float | None:
        if self.payload_tokens is None or not self.n_trials:
            return None
        return self.payload_tokens / self.n_trials

    @property
    def unbilled_trials(self) -> int | None:
        """Trials whose usage was not separately billed (replayed rows)."""
        if self.attempts is None:
            return None
        return max(0, self.n_trials - self.attempts)


def summarise(
    trials: Sequence[Trial],
    attribution: dict[tuple[str, str], AttemptAttribution] | None = None,
    replay_sources: Sequence[str] = (),
) -> GroupSummary:
    """Summarise one (experiment, model, representation) cell."""
    first = trials[0]
    summary = GroupSummary(
        experiment=first.experiment,
        model=first.model,
        representation=first.representation,
        n_trials=len(trials),
        n_cases=len({t.case for t in trials}),
        replay_sources=tuple(replay_sources),
    )
    for trial in trials:
        if trial.e2e:
            summary.n_e2e += 1
        if trial.answered:
            summary.n_answered += 1
            if trial.correct:
                summary.n_correct_answered += 1
        if trial.error:
            summary.n_errors += 1
        if trial.truncated:
            summary.n_truncated += 1
        if trial.parse_failure:
            summary.n_parse_failures += 1
        if not trial.usage_reported:
            summary.n_missing_usage += 1
        summary.input_tokens += trial.input_tokens or 0
        summary.output_tokens += trial.output_tokens or 0
        summary.prompt_tokens += trial.prompt_tokens or 0
        if trial.cached_input_tokens is None:
            summary.cached_input_tokens = None
        else:
            if summary.cached_input_tokens is None:
                summary.cached_input_tokens = 0
            summary.cached_input_tokens += trial.cached_input_tokens
        if trial.payload_tokens is None:
            summary.payload_tokens = None
        else:
            if summary.payload_tokens is None:
                summary.payload_tokens = 0
            summary.payload_tokens += trial.payload_tokens
    summary.families = tuple(sorted({t.family for t in trials if t.family}))
    if attribution is not None:
        entry = attribution.get((first.model, first.representation))
        if entry is not None:
            summary.attempts = entry.attempts
            summary.failed_attempts = entry.failed_attempts
            summary.billed_input_tokens = entry.input_tokens
            summary.billed_output_tokens = entry.output_tokens
            summary.billed_cached_input_tokens = entry.cached_input_tokens
        else:
            # The cell has rows but nothing was billed for it: the rows replay
            # another cell's response.
            summary.replayed = True
        unknown = attribution.get((first.model, UNATTRIBUTED))
        if unknown is not None:
            summary.unattributed_attempts = unknown.attempts
    return summary


def summarise_experiment(
    trials: Sequence[Trial],
    attribution: dict[tuple[str, str], AttemptAttribution] | None = None,
    replay_sources: dict[tuple[str, str], Sequence[str]] | None = None,
) -> list[GroupSummary]:
    """Summarise every (model, representation) cell of one experiment."""
    buckets: dict[tuple[str, str], list[Trial]] = {}
    for trial in trials:
        buckets.setdefault((trial.model, trial.representation), []).append(trial)
    out = []
    for key in sorted(buckets):
        sources: Sequence[str] = ()
        if replay_sources is not None:
            sources = replay_sources.get(key, ())
        out.append(summarise(buckets[key], attribution, sources))
    return out


# --------------------------------------------------------------------------- economics


def _provenance(summary: GroupSummary) -> dict[str, Any]:
    """Where the record came from: the trial store, its attempt log, the script.

    Rule 12 of the shared schema: any record derived from trial JSONL cites its
    source file and row count, and any aggregate is reproducible by a
    checked-in script.
    """
    spec = EXPERIMENTS_BY_NAME.get(summary.experiment)
    return {
        "trial_store": spec.store if spec else None,
        "rows": summary.n_trials,
        "attempt_log": spec.attempts if spec else None,
        "script": "scripts/analysis/run_analysis.py",
    }


def economics_record(
    summary: GroupSummary,
    pricing: Pricing,
    provenance: dict[str, object] | None = None,
) -> dict[str, Any]:
    """One economics record in the shared v0.2.1 schema.

    The record follows ``agent-briefs/shared-economics-schema.md``: the three
    token classes, the per-class and total dollars, the price regime with its
    observed date, the number of correct answers, the number of attempts and
    the cost per correct answer.

    The rules that shape it:

    * A class the records do not carry is ``None`` (never ``0``).  When the
      store recorded no prompt-cache breakdown the cached class is genuinely
      unknown, so ``tokens.input_cached`` is ``None`` and ``tokens.input_uncached``
      carries the measured *total* input billed at the uncached rate (rule 11).
      ``derived.total_tokens`` and ``cost_usd.total`` are then ``None`` too.
    * ``cost_per_correct_answer`` is the total cost of every billed attempt,
      failed and retried ones included, divided by the correct answers.
    * A point figure is only exact when every attempt reported all three token
      classes.  Otherwise the record carries ``bounds`` and the figure is
      flagged as a lower bound.
    * Nothing is ranked by ``derived.total_tokens``.
    """
    tokens = {
        "input_uncached": summary.tokens_input_uncached,
        "input_cached": summary.cached_input_tokens,
        "output": summary.output_tokens if summary.n_trials else None,
    }
    total_tokens = None if any(v is None for v in tokens.values()) else sum(tokens.values())
    prices = {
        "input_uncached": pricing.input_uncached,
        "input_cached": pricing.input_cached,
        "output": pricing.output,
    }
    cost = {
        cls: (None if tokens[cls] is None else tokens[cls] * prices[cls] / 1e6)
        for cls in ("input_uncached", "input_cached", "output")
    }
    total_cost = None if any(v is None for v in cost.values()) else sum(cost.values())
    correct = summary.n_e2e
    attempts = summary.attempts if summary.attempts is not None else summary.n_trials
    if summary.replayed:
        attempts_source = "replayed"
    elif summary.attempts is not None:
        attempts_source = "attempt_log"
    else:
        attempts_source = "trial_store"

    notes: list[str] = []
    if summary.cached_input_tokens is None:
        notes.append(
            "the store records no prompt-cache breakdown: tokens.input_cached is null "
            "because the cached/uncached split is unavailable for this record, and "
            "tokens.input_uncached carries the measured total input billed at the "
            "uncached rate"
        )
    if summary.attempts_without_usage:
        notes.append(
            f"{summary.attempts_without_usage} attempt(s) reported no usage: their "
            "consumption is unknown, so the point cost is a lower bound and "
            "bounds.upper adds the largest observed per-attempt cost for each of them"
        )
    if summary.replayed:
        source = ", ".join(summary.replay_sources) or "another cell"
        notes.append(
            f"these rows replay the response of {source}; the attempt that produced them "
            "was billed there, not in this experiment"
        )
    if summary.unattributed_attempts:
        notes.append(
            f"{summary.unattributed_attempts} billed attempt(s) could not be attributed "
            "to a representation and are not charged to any cell here"
        )

    bounds = _bounds(summary, pricing, cost, correct)
    point = None if total_cost is None or correct == 0 else total_cost / correct
    estimated = bool(bounds["estimated"]) or bool(summary.attempts_without_usage)

    record: dict[str, Any] = {
        "model": summary.model,
        "experiment": summary.experiment,
        "representation": summary.representation,
        "pricing": pricing.as_dict(),
        "tokens": tokens,
        "derived": {"total_tokens": total_tokens},
        "cost_usd": {**cost, "total": total_cost},
        "bounds": bounds,
        "usage_complete": summary.usage_complete,
        "attempts_without_usage": summary.attempts_without_usage,
        "correct": correct,
        "attempts": attempts,
        "attempts_source": attempts_source,
        "cost_per_correct_answer": point,
        "cost_per_correct_answer_marker": (
            None if point is None else (">=" if summary.attempts_without_usage else "=")
        ),
        "estimated": estimated,
        "notes": notes,
    }
    if provenance is None:
        provenance = _provenance(summary)
    record["provenance"] = provenance
    return record


def _bounds(
    summary: GroupSummary,
    pricing: Pricing,
    cost: dict[str, float | None],
    correct: int,
) -> dict[str, Any]:
    """The mandatory bounds for a cell whose cost is not an exact measurement.

    ``lower`` is the measured spend only.  ``upper`` adds, for each attempt with
    unknown usage, the largest observed per-attempt cost for the same model and
    experiment (the largest observed single attempt in the record set when none
    matches).  The upper bound is an assumption and is labelled as one.
    """
    measured = sum(
        v for v in (cost["input_uncached"], cost["input_cached"], cost["output"]) if v is not None
    )
    missing = summary.attempts_without_usage
    upper = measured
    if missing and summary.max_attempt_cost:
        upper = measured + missing * summary.max_attempt_cost
    applies = (
        cost["input_cached"] is None
        or missing > 0
        or correct == 0
        or summary.replayed
    )
    basis = (
        "lower = measured spend only: the measured input and output tokens priced at the "
        "price vector. Where tokens.input_cached is null the cached split is unmeasured, "
        "so every measured input token is priced at the uncached rate; the true spend for "
        "this cell may be lower by the cache discount on whichever input was cached, and "
        "that second unknown is not folded into this bound. "
        "upper = lower plus, for each attempt with unknown usage, the largest observed "
        "per-attempt cost for the same model and experiment. The upper bound is an "
        "assumption, not a measurement."
    )
    if not applies:
        basis = (
            "not applicable: every attempt reported all three token classes and the "
            "cache split is recorded, so the measurement is exact"
        )
    if summary.max_attempt_cost_source:
        basis += f"; per-attempt maximum from {summary.max_attempt_cost_source}"
    return {
        "cost_usd": {"lower": measured, "upper": upper},
        "cost_per_correct_answer": {
            "lower": (measured / correct) if correct else None,
            "upper": (upper / correct) if correct else None,
        },
        "applies": applies,
        "basis": basis,
        "estimated": True,
    }


def cost_per_correct(summary: GroupSummary, pricing: Pricing) -> float | None:
    """Dollar cost per correct answer for one cell, or ``None`` if unknowable.

    A cell whose store carries no prompt-cache breakdown has no point estimate:
    the cached class is unknown, so the cost is reported as a bound instead.
    """
    if summary.cached_input_tokens is None:
        return None
    uncached = summary.input_uncached or 0
    cost = (
        uncached * pricing.input_uncached
        + summary.cached_input_tokens * pricing.input_cached
        + summary.output_tokens * pricing.output
    ) / 1e6
    return cost / summary.n_e2e if summary.n_e2e else None


def cache_split_range(
    summary: GroupSummary, pricing: Pricing
) -> tuple[float | None, float | None]:
    """The cost per correct answer across the unknown cache-hit fraction.

    The lower end prices every input token as cached, the upper end prices every
    input token as uncached.  It is the range a cell without a prompt-cache
    breakdown can occupy; it is not the schema's ``bounds``.
    """
    if summary.n_e2e == 0:
        return (None, None)
    output_cost = summary.output_tokens * pricing.output / 1e6
    warm = (summary.input_tokens * pricing.input_cached + output_cost) / 1e6
    cold = (summary.input_tokens * pricing.input_uncached + output_cost) / 1e6
    return (warm / summary.n_e2e, cold / summary.n_e2e)


def max_attempt_costs(log: AttemptLog | None, pricing: Pricing) -> dict[str, float]:
    """The largest observed single-attempt cost per model, from an attempt log.

    Used as the assumption in a cost bound: what one attempt with unknown
    usage could have cost.
    """
    out: dict[str, float] = {}
    if log is None:
        return out
    for attempt in log.attempts:
        model = str(attempt.get("model", ""))
        outcome = log.outcomes.get(str(attempt.get("attempt_id")))
        if outcome is None:
            continue
        cached = int(outcome.get("cached_input_tokens") or 0)
        cost = pricing.cost(
            int(outcome.get("input_tokens") or 0) - cached,
            cached,
            int(outcome.get("output_tokens") or 0),
        )
        if model not in out or cost > out[model]:
            out[model] = cost
    return out


def relative_cost_per_correct(summary: GroupSummary, output_ratio: float) -> float | None:
    """Cost per correct answer in the repository's unit-price regime.

    Input = 1 unit per Mtok, cached input = 0.1, output = ``output_ratio``.
    """
    if summary.cached_input_tokens is None:
        return None
    uncached = summary.input_uncached or 0
    cost = (
        uncached * 1.0
        + summary.cached_input_tokens * 0.1
        + summary.output_tokens * output_ratio
    ) / 1e6
    return cost / summary.n_e2e if summary.n_e2e else None


def rank_by_cost(
    summaries: Sequence[GroupSummary], pricing: Pricing
) -> list[tuple[GroupSummary, float]]:
    """Rank cells by cost per correct answer, then by correctness.

    This is the only ordering the analysis publishes.  It never uses
    ``derived.total_tokens``: a representation that is cheap to send but wrong
    often is expensive per correct answer, and a representation that makes the
    model reason at length pays in output tokens, which are the expensive class.
    """
    scored = []
    for summary in summaries:
        value = cost_per_correct(summary, pricing)
        if value is None:
            continue
        scored.append((summary, value))
    scored.sort(key=lambda item: (item[1], -item[0].n_e2e, item[0].representation))
    return scored


# ------------------------------------------------------------------------ compression


def paired_ratio(
    trials: Sequence[Trial], reference: str, other: str, field: str
) -> dict[str, float]:
    """Per-case ratio of ``other`` to ``reference`` on one token field.

    Only cases present under both representations are used, so the ratio is
    always measured on the same table and question.
    """
    by_case: dict[str, dict[str, Trial]] = {}
    for trial in trials:
        if trial.representation in (reference, other):
            by_case.setdefault(trial.case, {})[trial.representation] = trial
    ratios: dict[str, float] = {}
    for case, arms in by_case.items():
        ref = arms.get(reference)
        alt = arms.get(other)
        if ref is None or alt is None:
            continue
        ref_value = getattr(ref, field) or 0
        alt_value = getattr(alt, field) or 0
        if ref_value <= 0:
            continue
        ratios[case] = alt_value / ref_value
    if not ratios:
        return {"n": 0, "mean": float("nan"), "median": float("nan")}
    values = list(ratios.values())
    return {
        "n": len(values),
        "mean": statistics.mean(values),
        "median": statistics.median(values),
    }


def paired_difference(
    trials: Sequence[Trial], reference: str, other: str
) -> dict[str, float]:
    """Paired end-to-end difference ``other - reference``, clustered by case.

    The bootstrap resamples cases, not trials, because a case carries several
    representations and the trials inside one case are not independent.
    """
    by_case: dict[str, dict[str, Trial]] = {}
    for trial in trials:
        by_case.setdefault(trial.case, {})[trial.representation] = trial
    diffs: dict[str, float] = {}
    for case, arms in by_case.items():
        ref = arms.get(reference)
        alt = arms.get(other)
        if ref is None or alt is None:
            continue
        diffs[case] = int(alt.e2e) - int(ref.e2e)
    return bootstrap_mean(diffs)


def bootstrap_mean(values: dict[str, float]) -> dict[str, float]:
    """Point estimate and case-clustered 95% bootstrap interval of a mean."""
    keys = list(values)
    n = len(keys)
    if n == 0:
        return {"n": 0, "point": float("nan"), "lo": float("nan"), "hi": float("nan")}
    point = statistics.mean(values[k] for k in keys)
    if n == 1:
        return {"n": 1, "point": point, "lo": point, "hi": point}
    rng = random.Random(BOOTSTRAP_SEED)
    samples = sorted(
        statistics.mean(values[rng.choice(keys)] for _ in keys) for _ in range(BOOTSTRAP_RESAMPLES)
    )
    lo = samples[int(0.025 * BOOTSTRAP_RESAMPLES)]
    hi = samples[int(0.975 * BOOTSTRAP_RESAMPLES) - 1]
    return {"n": n, "point": point, "lo": lo, "hi": hi}


# ------------------------------------------------------------------- family breakdown


@dataclass
class FamilySummary:
    """One (experiment, model, representation, family) cell."""

    experiment: str
    model: str
    representation: str
    family: str
    summary: GroupSummary

    @property
    def e2e_rate(self) -> float:
        return self.summary.e2e_rate


def summarise_by_family(
    trials: Sequence[Trial],
    attribution: dict[tuple[str, str], AttemptAttribution] | None = None,
) -> list[FamilySummary]:
    """Summarise every (model, representation, family) cell of one experiment."""
    buckets: dict[tuple[str, str, str], list[Trial]] = {}
    for trial in trials:
        buckets.setdefault((trial.model, trial.representation, trial.family), []).append(trial)
    out: list[FamilySummary] = []
    for key in sorted(buckets):
        model, representation, family = key
        out.append(
            FamilySummary(
                experiment=buckets[key][0].experiment,
                model=model,
                representation=representation,
                family=family,
                summary=summarise(buckets[key], attribution),
            )
        )
    return out


def family_paired_difference(
    trials: Sequence[Trial], family: str, reference: str, other: str
) -> dict[str, float]:
    """Paired end-to-end difference inside one family, ``other - reference``."""
    subset = [t for t in trials if t.family == family]
    return paired_difference(subset, reference, other)


# ------------------------------------------------------------------- family provenance


@dataclass(frozen=True)
class FamilyProvenance:
    """What a family is, and whether the codecs were tuned or evaluated on it."""

    family: str
    kind: str
    payload_tuning: bool
    live_comprehension: bool
    source: str


#: What the repository's own record says about each family.  ``payload_tuning``
#: is "the codec was developed, or its size was measured, on this family";
#: ``live_comprehension`` is "a live model was asked to answer questions about
#: this family before the out-of-distribution run".
#:
#: ``kind`` separates the two axes the records use.  A *table* family is a
#: data-generating family (the thing a codec encodes).  A *structural* family
#: is the shape the E24-B/E24-Selection suites gave a table (dict, seq, delta),
#: which is not a table family at all and was never a tuning target.
FAMILY_PROVENANCE: tuple[FamilyProvenance, ...] = (
    FamilyProvenance(
        "users_defaults",
        "table",
        True,
        True,
        "E1/E9/E17 token benchmarks; E20/E23/E24-A/E21 comprehension",
    ),
    FamilyProvenance("event_log", "table", True, True, "E1/E9/E17 token benchmarks; E20/E23 comprehension"),
    FamilyProvenance("cat_lookup", "table", True, True, "E1/E17 token benchmarks; E20/E23/E24-A comprehension"),
    FamilyProvenance(
        "numeric_grid", "table", True, True, "E1/E17 token benchmarks; E20/E23/E24-A comprehension"
    ),
    FamilyProvenance(
        "agent_state", "table", True, True, "E1/E17 token benchmarks; E20/E23/E24-A comprehension"
    ),
    FamilyProvenance(
        "incompressible", "table", True, True, "E1/E17 token benchmarks; E25 (rp-v1) comprehension"
    ),
    FamilyProvenance(
        "users",
        "table",
        True,
        True,
        "the users_defaults family under its E21 scaling label",
    ),
    FamilyProvenance(
        "bank_marketing",
        "table",
        True,
        False,
        "E7/E9/E17 token benchmarks (UCI Bank Marketing); no live comprehension run",
    ),
    FamilyProvenance(
        "uci_bank_marketing",
        "table",
        True,
        False,
        "UCI Bank Marketing under its OOD label: a payload-tuning family (E7/E9/E17), "
        "never a live-comprehension family",
    ),
    FamilyProvenance(
        "real_uci",
        "table",
        True,
        False,
        "UCI Bank Marketing under its OOD family label: a payload-tuning family "
        "(E7/E9/E17), never a live-comprehension family",
    ),
    FamilyProvenance(
        "synthetic_linear_walk",
        "table",
        False,
        True,
        "E24-B/E24-Selection/E25 comprehension; never a payload-tuning family",
    ),
    FamilyProvenance(
        "corr_covary", "table", False, False, "OOD suite, written in scripts/build_ood_suite.py"
    ),
    FamilyProvenance(
        "irreg_shift", "table", False, False, "OOD suite, written in scripts/build_ood_suite.py"
    ),
    FamilyProvenance(
        "nullable_mixed", "table", False, False, "OOD suite, written in scripts/build_ood_suite.py"
    ),
    FamilyProvenance(
        "sparse_exc", "table", False, False, "OOD suite, written in scripts/build_ood_suite.py"
    ),
    FamilyProvenance(
        "numeric_vals", "table", False, False, "OOD suite, written in scripts/build_ood_suite.py"
    ),
    FamilyProvenance(
        "incompressible_neg",
        "table",
        False,
        False,
        "OOD suite, written in scripts/build_ood_suite.py",
    ),
    FamilyProvenance(
        "dict", "structural", False, True, "E24-B/E25: the table's structure, not its data"
    ),
    FamilyProvenance(
        "seq", "structural", False, True, "E24-B/E25: the table's structure, not its data"
    ),
    FamilyProvenance(
        "delta", "structural", False, True, "E24-B/E25: the table's structure, not its data"
    ),
    FamilyProvenance(
        "default", "structural", False, True, "E24-Selection: the table's structure, not its data"
    ),
    FamilyProvenance(
        "linear", "structural", False, True, "E24-Selection: the table's structure, not its data"
    ),
    FamilyProvenance(
        "sequential", "structural", False, True, "E24-Selection: the table's structure, not its data"
    ),
    FamilyProvenance(
        "synthetic_ood", "suite label", False, False, "the six synthetic OOD families as one group"
    ),
)

PROVENANCE_BY_FAMILY = {p.family: p for p in FAMILY_PROVENANCE}


# ---------------------------------------------------------------------- table helpers


def format_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    """Render a fixed-width table.  Deterministic and dependency-free."""
    body = [[("" if cell is None else str(cell)) for cell in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in body:
        for i, cell in enumerate(row):
            if i < len(widths):
                widths[i] = max(widths[i], len(cell))
    out = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(headers))]
    out.append("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in body:
        out.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)))
    return "\n".join(out)


def fmt(value: float | int | None, digits: int = 4) -> str:
    """Format a number for a table, keeping ``None`` visible."""
    if value is None:
        return "null"
    if isinstance(value, int):
        return f"{value:,}"
    if value != value:  # NaN
        return "n/a"
    return f"{value:,.{digits}f}"
