"""Loading and normalising the published Entropy42 experimental records.

Everything this module reads is committed to the repository:

* ``results/public/trial_stores/*.trials.jsonl`` - the per-trial records.
* ``results/public/attempt_logs/*.attempts.jsonl`` - the billing records.
* ``datasets/*.json`` - the case files, used to rebuild a prompt so that an
  attempt can be attributed to the representation that produced it.

The published stores use three different shapes, so each one is described by an
:class:`ExperimentSpec` and normalised into a common :class:`Trial`.

Two properties of the published records drive most of the analysis and are
therefore modelled explicitly rather than smoothed over:

*Some stores carry no prompt-cache breakdown.*  ``e20``, ``e21``, ``e22`` and
``e23`` were written by runners that did not persist the relay's cached-token
field.  For those stores the cached class is genuinely unknown and is reported
as ``None``, never as ``0``.

*Two stores contain replayed rows.*  ``e24sel-v1`` and ``rp-rrt`` include
trials whose usage was copied from an earlier run by the local response cache
(``entropy42.models.openai_compat``); the corresponding attempts were never
billed.  :func:`billing_reconciliation` makes the difference visible instead of
letting the trial-store totals be read as spend.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

#: The bucket an attempt lands in when its prompt cannot be rebuilt from the
#: case file, so it cannot be attributed to a representation.
UNATTRIBUTED = "?"


# --------------------------------------------------------------------------- specs


@dataclass(frozen=True)
class ExperimentSpec:
    """How one published experiment is stored and how to read it."""

    name: str
    title: str
    store: str
    attempts: str | None
    representation_field: str
    cache_breakdown: bool
    case_file: str | None = None
    policy: str | None = None
    notes: str = ""


EXPERIMENTS: tuple[ExperimentSpec, ...] = (
    ExperimentSpec(
        name="e20-main-v1",
        title="E20 comprehension (in-distribution, 5 synthetic families)",
        store="results/public/trial_stores/e20-main-v1.trials.jsonl",
        attempts=None,
        representation_field="condition",
        cache_breakdown=False,
        notes="No attempt log was published; no cache breakdown was recorded.",
    ),
    ExperimentSpec(
        name="e21-v1",
        title="E21 scaling (in-distribution)",
        store="results/public/trial_stores/e21-v1.trials.jsonl",
        attempts=None,
        representation_field="condition",
        cache_breakdown=False,
        notes="No attempt log was published; no cache breakdown was recorded.",
    ),
    ExperimentSpec(
        name="e22-v1",
        title="E22 interventions (explicit vs implicit, CIC only)",
        store="results/public/trial_stores/e22-v1.trials.jsonl",
        attempts=None,
        representation_field="trial_id_suffix",
        cache_breakdown=False,
        notes="Every trial is the 'cic' condition; the arm is the trial_id suffix.",
    ),
    ExperimentSpec(
        name="e23-v1",
        title="E23 replication (in-distribution, fresh seeds)",
        store="results/public/trial_stores/e23-v1.trials.jsonl",
        attempts=None,
        representation_field="condition",
        cache_breakdown=False,
        notes="No attempt log was published; no cache breakdown was recorded.",
    ),
    ExperimentSpec(
        name="e24a-v1",
        title="E24-A row-alignment layouts",
        store="results/public/trial_stores/e24a-v1.trials.jsonl",
        attempts="results/public/attempt_logs/e24a-v1.attempts.jsonl",
        representation_field="condition",
        cache_breakdown=True,
        case_file="datasets/e24a_cases.json",
        policy="historical-prompt",
    ),
    ExperimentSpec(
        name="e24b-v1",
        title="E24-B primitive variants",
        store="results/public/trial_stores/e24b-v1.trials.jsonl",
        attempts="results/public/attempt_logs/e24b-v1.attempts.jsonl",
        representation_field="condition",
        cache_breakdown=True,
        case_file="datasets/e24b_cases.json",
        policy="historical-prompt",
    ),
    ExperimentSpec(
        name="e24sel-v1",
        title="E24-Selection frozen selector",
        store="results/public/trial_stores/e24sel-v1.trials.jsonl",
        attempts="results/public/attempt_logs/e24sel-v1.attempts.jsonl",
        representation_field="condition",
        cache_breakdown=True,
        case_file="datasets/e24_selector_cases.json",
        policy="historical-prompt",
        notes="The 32 'selector' trials replay a sibling arm's response from the "
        "local response cache; they were not separately billed.",
    ),
    ExperimentSpec(
        name="ood-v1",
        title="OOD-V1 frozen codecs on out-of-distribution schemas",
        store="results/public/trial_stores/ood-v1.trials.jsonl",
        attempts="results/public/attempt_logs/ood-v1.attempts.jsonl",
        representation_field="representation",
        cache_breakdown=True,
        case_file="datasets/ood_cases.json",
        policy="p1-answer-only",
    ),
    ExperimentSpec(
        name="rp-v1",
        title="E25 response policy p1-answer-only (in-distribution)",
        store="results/public/trial_stores/rp-v1.trials.jsonl",
        attempts="results/public/attempt_logs/rp-v1.attempts.jsonl",
        representation_field="representation",
        cache_breakdown=True,
        case_file="datasets/comprehension_cases.json",
        policy="p1-answer-only",
    ),
    ExperimentSpec(
        name="rp-v1-p0",
        title="E25 response policy p0-historical (in-distribution)",
        store="results/public/trial_stores/rp-v1-p0.trials.jsonl",
        attempts="results/public/attempt_logs/rp-v1-p0.attempts.jsonl",
        representation_field="representation",
        cache_breakdown=True,
        case_file="datasets/comprehension_cases.json",
        policy="p0-historical",
    ),
    ExperimentSpec(
        name="rp-rrt",
        title="E25 readable row-template variant",
        store="results/public/trial_stores/rp-rrt.trials.jsonl",
        attempts="results/public/attempt_logs/rp-rrt.attempts.jsonl",
        representation_field="representation",
        cache_breakdown=True,
        case_file="datasets/comprehension_cases_v2.json",
        policy="p1-answer-only",
        notes="Only the 'row_template_readable' arm was billed; the other three arms "
        "replay rp-v1 responses from the local response cache.",
    ),
)

EXPERIMENTS_BY_NAME = {spec.name: spec for spec in EXPERIMENTS}


# --------------------------------------------------------------------------- trials


@dataclass(frozen=True)
class Trial:
    """One normalised trial record."""

    experiment: str
    trial_id: str
    model: str
    case: str
    representation: str
    family: str
    dataset: str
    category: str
    correct: bool
    error: str
    truncated: bool
    parse_failure: bool
    usage_reported: bool
    prompt_tokens: int | None
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None
    payload_tokens: int | None

    @property
    def e2e(self) -> bool:
        """End-to-end success: correct and neither errored nor truncated."""
        return bool(self.correct) and not self.error and not self.truncated

    @property
    def answered(self) -> bool:
        """Answered without a provider error and without truncation."""
        return not self.error and not self.truncated


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _representation(row: dict[str, Any], field_name: str) -> str:
    if field_name == "trial_id_suffix":
        return str(row.get("trial_id", "")).rsplit("|", 1)[-1]
    return str(row.get(field_name, ""))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSON-lines file, skipping blank lines."""
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_trials(spec: ExperimentSpec, root: Path = ROOT) -> list[Trial]:
    """Load and normalise one published trial store."""
    rows = load_jsonl(root / spec.store)
    out: list[Trial] = []
    for row in rows:
        trial_id = str(row.get("trial_id", ""))
        parts = trial_id.split("|")
        case = str(row.get("case") or (parts[1] if len(parts) > 1 else trial_id))
        cached = _as_int(row.get("cached_input_tokens")) if spec.cache_breakdown else None
        out.append(
            Trial(
                experiment=spec.name,
                trial_id=trial_id,
                model=str(row.get("model", "")),
                case=case,
                representation=_representation(row, spec.representation_field),
                family=str(row.get("family") or ""),
                dataset=str(row.get("dataset") or ""),
                category=str(row.get("category") or ""),
                correct=bool(row.get("correct")),
                error=str(row.get("error") or ""),
                truncated=bool(row.get("truncated")),
                parse_failure=bool(row.get("parse_failure")),
                usage_reported=bool(row.get("usage_reported", False)),
                prompt_tokens=_as_int(row.get("prompt_tokens")),
                input_tokens=_as_int(row.get("input_tokens")),
                output_tokens=_as_int(row.get("output_tokens")),
                cached_input_tokens=cached,
                payload_tokens=_as_int(row.get("payload_tokens")),
            )
        )
    return out


def load_all_trials(root: Path = ROOT) -> dict[str, list[Trial]]:
    """Load every published trial store, keyed by experiment name."""
    return {spec.name: load_trials(spec, root) for spec in EXPERIMENTS}


# ---------------------------------------------------------------------- attempt logs


@dataclass(frozen=True)
class AttemptLog:
    """One published attempt log: the billing record."""

    attempts: list[dict[str, Any]] = field(default_factory=list)
    outcomes: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def n_attempts(self) -> int:
        return len(self.attempts)

    @property
    def n_failed(self) -> int:
        return sum(1 for o in self.outcomes.values() if not o.get("ok"))

    def totals(self) -> dict[str, int]:
        """Billed token totals over every outcome in the log."""
        return {
            "input_tokens": sum(int(o.get("input_tokens") or 0) for o in self.outcomes.values()),
            "output_tokens": sum(int(o.get("output_tokens") or 0) for o in self.outcomes.values()),
            "cached_input_tokens": sum(
                int(o.get("cached_input_tokens") or 0) for o in self.outcomes.values()
            ),
        }


def load_attempt_log(path: Path | None) -> AttemptLog | None:
    """Load a published attempt log, or ``None`` when the experiment has none."""
    if path is None:
        return None
    rows = load_jsonl(path)
    attempts = [r for r in rows if r.get("kind") == "attempt"]
    outcomes = {
        str(r["attempt_id"]): r for r in rows if r.get("kind") == "outcome" and r.get("attempt_id")
    }
    return AttemptLog(attempts=attempts, outcomes=outcomes)


@dataclass(frozen=True)
class Billing:
    """How an experiment's trial store relates to its billing record."""

    experiment: str
    trials: int
    attempts: int | None
    failed_attempts: int | None
    store_totals: dict[str, int]
    log_totals: dict[str, int] | None

    @property
    def log_available(self) -> bool:
        return self.log_totals is not None

    @property
    def reconciled(self) -> bool:
        """True when the trial store accounts for exactly the billed usage."""
        if self.log_totals is None:
            return False
        return self.store_totals == self.log_totals

    @property
    def delta(self) -> dict[str, int]:
        if self.log_totals is None:
            return {}
        return {
            key: self.store_totals[key] - self.log_totals[key]
            for key in ("input_tokens", "output_tokens", "cached_input_tokens")
        }


def billing_reconciliation(
    spec: ExperimentSpec, trials: list[Trial], root: Path = ROOT
) -> Billing:
    """Compare one experiment's trial-store totals with its attempt-log totals."""
    store_totals = {
        "input_tokens": sum(t.input_tokens or 0 for t in trials),
        "output_tokens": sum(t.output_tokens or 0 for t in trials),
        "cached_input_tokens": sum(t.cached_input_tokens or 0 for t in trials),
    }
    log = load_attempt_log(root / spec.attempts if spec.attempts else None)
    if log is None:
        return Billing(
            experiment=spec.name,
            trials=len(trials),
            attempts=None,
            failed_attempts=None,
            store_totals=store_totals,
            log_totals=None,
        )
    return Billing(
        experiment=spec.name,
        trials=len(trials),
        attempts=log.n_attempts,
        failed_attempts=log.n_failed,
        store_totals=store_totals,
        log_totals=log.totals(),
    )


# ------------------------------------------------------------------ prompt attribution


def _render_prompt(policy: str, payload: str, legend: str, question: str) -> str:
    """Rebuild the exact prompt a trial was sent, so its attempt can be found."""
    if policy == "historical-prompt":
        from entropy42.prompt import assemble_prompt

        return assemble_prompt(payload, legend, question)
    from entropy42.protocol import render

    return render(policy, payload, legend, question)


def build_prompt_index(
    spec: ExperimentSpec, root: Path = ROOT
) -> dict[str, tuple[str, str]] | None:
    """Map ``prompt_sha256`` to ``(case, representation)`` for one experiment.

    The published attempt logs key each attempt by the SHA-256 of the prompt
    (``entropy42.models.weighted``).  The case files hold the byte-exact
    payload and legend of every representation, so the prompt can be rebuilt
    offline and hashed the same way.  The result attributes every billed
    attempt - including failed and retried ones - to the representation that
    produced it.

    Returns ``None`` when the experiment has no attempt log or no case file.
    """
    if not spec.attempts or not spec.case_file or not spec.policy:
        return None
    cases_path = root / spec.case_file
    if not cases_path.exists():
        return None
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    index: dict[str, tuple[str, str]] = {}
    for case in cases:
        for rep, payload in (case.get("payloads") or {}).items():
            prompt = _render_prompt(
                spec.policy, payload.get("text", ""), payload.get("legend", ""), case["question"]
            )
            digest = hashlib.sha256(prompt.encode()).hexdigest()
            index.setdefault(digest, (str(case["id"]), str(rep)))
    return index


@dataclass(frozen=True)
class AttemptAttribution:
    """Billed attempts attributed to one (experiment, model, representation)."""

    attempts: int
    failed_attempts: int
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    unattributed_attempts: int


def attribute_attempts(
    spec: ExperimentSpec,
    index: dict[str, tuple[str, str]] | None,
    log: AttemptLog | None,
    trials: Sequence[Trial] = (),
    root: Path = ROOT,
) -> dict[tuple[str, str], AttemptAttribution] | None:
    """Attribute every billed attempt to its (model, representation).

    Two passes, both driven by the records:

    1. The prompt SHA-256 of the attempt is looked up in the prompt index,
       which is built by rebuilding the exact prompt from the stored payload.
    2. An attempt whose prompt cannot be rebuilt - the E24-B OFFU V2 runs that
       went out without their legend - is matched to the one store trial that
       carries the same billed usage for the same model.

    An attempt that neither pass resolves stays unattributed and is counted,
    not dropped.

    ``None`` when the experiment has no attempt log or no prompt index.
    """
    if log is None or index is None:
        return None
    usage_index: dict[tuple[Any, ...], list[Trial]] = {}
    for trial in trials:
        key = (
            trial.model,
            trial.input_tokens,
            trial.output_tokens,
            trial.cached_input_tokens,
        )
        usage_index.setdefault(key, []).append(trial)
    consumed: set[str] = set()

    out: dict[tuple[str, str], AttemptAttribution] = {}

    def bump(key: tuple[str, str], outcome: dict[str, Any] | None, unattributed: bool) -> None:
        entry = out.get(key)
        if entry is None:
            entry = AttemptAttribution(0, 0, 0, 0, 0, 0)
        ok = bool(outcome.get("ok")) if outcome else False
        out[key] = AttemptAttribution(
            entry.attempts + 1,
            entry.failed_attempts + (0 if ok else 1),
            entry.input_tokens + int((outcome or {}).get("input_tokens") or 0),
            entry.output_tokens + int((outcome or {}).get("output_tokens") or 0),
            entry.cached_input_tokens + int((outcome or {}).get("cached_input_tokens") or 0),
            entry.unattributed_attempts + (1 if unattributed else 0),
        )

    for attempt in log.attempts:
        model = str(attempt.get("model", ""))
        digest = str(attempt.get("prompt_sha256") or "")
        outcome = log.outcomes.get(str(attempt.get("attempt_id")))
        target = index.get(digest)
        if target is not None:
            bump((model, target[1]), outcome, False)
            continue
        key = (
            model,
            (outcome or {}).get("input_tokens") or 0,
            (outcome or {}).get("output_tokens") or 0,
            (outcome or {}).get("cached_input_tokens") or 0,
        )
        candidates = [t for t in usage_index.get(key, ()) if t.trial_id not in consumed]
        if len(candidates) == 1:
            trial = candidates[0]
            consumed.add(trial.trial_id)
            bump((model, trial.representation), outcome, False)
            continue
        bump((model, UNATTRIBUTED), outcome, True)
    return out


def group_by(items: Iterable[Trial], *keys: str) -> dict[tuple[Any, ...], list[Trial]]:
    """Group trials by the given attribute names, in first-seen order."""
    out: dict[tuple[Any, ...], list[Trial]] = {}
    for item in items:
        out.setdefault(tuple(getattr(item, k) for k in keys), []).append(item)
    return out


# ------------------------------------------------------------------- replay detection


def build_usage_index(
    trials_by_experiment: dict[str, Sequence[Trial]],
) -> dict[tuple[Any, ...], set[tuple[str, str, str]]]:
    """Map a billed-usage tuple to the cells that carry it.

    The local response cache copies the usage of the response it replays, so two
    rows with the same (model, input, output, cached) tuple are the same billed
    request seen twice.  This is how a replayed row is told apart from a row that
    was separately billed.
    """
    index: dict[tuple[Any, ...], set[tuple[str, str, str]]] = {}
    for name, trials in trials_by_experiment.items():
        for trial in trials:
            key = (
                trial.model,
                trial.input_tokens,
                trial.output_tokens,
                trial.cached_input_tokens,
            )
            index.setdefault(key, set()).add((name, trial.model, trial.representation))
    return index


def replay_source_labels(
    usage_index: dict[tuple[Any, ...], set[tuple[str, str, str]]],
    trials: Sequence[Trial],
    experiment: str,
) -> list[str]:
    """Label the cells whose rows this cell's rows replay.

    Returns ``["<experiment>/<representation>", ...]``.  An empty list means the
    rows are not a replay of anything else in the record set.
    """
    labels: set[str] = set()
    for trial in trials:
        key = (
            trial.model,
            trial.input_tokens,
            trial.output_tokens,
            trial.cached_input_tokens,
        )
        for name, _model, representation in usage_index.get(key, ()):
            if name == experiment and representation == trial.representation:
                continue
            labels.add(f"{name}/{representation}")
    return sorted(labels)
