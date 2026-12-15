"""Offline re-accounting of recorded experiment stores.

Everything here reads files that already exist under ``results/`` and computes new
numbers from them. It never calls a model and never writes to a store.

Why it exists
--------------

The published cost tables were computed from the trial stores alone. A trial store records
one row per *trial*, but money is spent per *attempt*, and the two differ:

* a trial that failed after the provider had already answered still cost money, and the
  archived rows record ``input_tokens: 0`` for it -- the usage was in the provider's
  response and the harness discarded it;
* an attempt that was retried is a second bill for the same trial, and its usage is
  either folded into the successful row or missing entirely;
* a trial served from the response cache made no request at all, so the usage copied into
  its row is *nominal*, not billed.

This module rebuilds the accounting from the trial store plus the attempt log, prices the
three token classes separately, and states the bounds that the missing usage implies
instead of pretending the missing usage was zero.

Nothing here rewrites a recorded result. The stored rows stay exactly as they are; this
module produces a *second, corrected* view of them.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from entropy42.evaluators.economics import (
    Pricing,
    TokenClasses,
    cost_per_correct_answer,
    cost_usd,
    economics_record,
)

#: Stores written before the harness started capturing a provider cache breakdown. Their
#: cached-input class is genuinely unknown: "no cache report" is not "no caching".
STORES_WITHOUT_CACHE_BREAKDOWN = ("e20", "e21", "e22", "e23")

#: One sentence naming which figure is the headline and which is not. Every consumer of an
#: economics record reads this before it prints a cost or sorts by one.
BASIS_NOTE = (
    "cost_per_correct_answer prices every trial at its own request and is the only "
    "rankable figure; billed_cost_per_correct_answer is the measured spend of the "
    "requests actually made, answers what the run cost, and must not be used to rank."
)

#: The short labels for a cell whose cost cannot be computed. A null cell renders with one
#: of these and never with a blank or a zero. The keys are stable identifiers for the
#: export and the UI; the values are the strings to display.
NULL_CAUSE_LABELS = {
    "cached_class_absent": "Cached class not recorded",
    "usage_discarded": "Failed or retried usage discarded",
    "attempt_not_in_store": "Attempt billed, not in store",
    "no_correct_answer": "No correct answer",
}

#: The adapter reports "call failed after N attempts" when it gave up on a trial.
_ATTEMPTS_RE = re.compile(r"after (\d+) attempts")


def load_trials(path: str | Path) -> list[dict[str, Any]]:
    """Read a JSON-lines trial store."""
    text = Path(path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def load_attempts(path: str | Path) -> list[dict[str, Any]]:
    """Read a JSON-lines attempt log (empty when the file does not exist)."""
    p = Path(path)
    if not p.exists():
        return []
    text = p.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def arm_of(record: Mapping[str, Any]) -> str:
    """The experimental arm a trial belongs to.

    The trial id ends with the arm for every store; the response-policy stores prefix it
    with the policy, and the OOD store carries both fields explicitly.
    """
    parts = str(record.get("trial_id", "")).split("|")
    last = parts[-1] if parts else ""
    if record.get("policy"):
        return f"{record['policy']}|{last}"
    return last or str(record.get("condition"))


def is_end_to_end_success(record: Mapping[str, Any]) -> bool:
    """Correct, not truncated, not errored -- the protocol's success definition."""
    return bool(record.get("correct")) and not record.get("truncated") and not record.get("error")


def request_signature(record: Mapping[str, Any]) -> tuple[Any, ...]:
    """The fingerprint of the request a trial row came from.

    Two rows with the same signature are the same request: the response cache served the
    second one, so the second row's usage is *nominal* -- it was never billed twice.
    """
    return (
        record.get("model"),
        record.get("prompt_tokens"),
        record.get("input_tokens"),
        record.get("output_tokens"),
        record.get("cached_input_tokens"),
    )


def failed_attempts_of(record: Mapping[str, Any]) -> int:
    """How many provider attempts a failed trial consumed.

    The adapter gives up on a trial after ``MAX_ATTEMPTS`` transport failures and says so
    ("call failed after 3 attempts"); a schema failure is raised on the first response.
    """
    err = str(record.get("error") or "")
    match = _ATTEMPTS_RE.search(err)
    if match:
        return max(1, int(match.group(1)))
    return 1


@dataclass
class CellAccounting:
    """The corrected accounting of one (model, arm) cell."""

    model: str
    arm: str
    n_trials: int = 0
    n_correct: int = 0
    n_error: int = 0
    n_truncated: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    # None means the harness never captured a provider cache breakdown for this store, so
    # the cached-input class is unknown rather than zero.
    cached_input_tokens: int | None = 0
    # The same totals with the response-cache repeats included. A repeat was served from
    # the harness's on-disk cache and was never billed, but it *was* a trial, and pricing
    # it as if it had been requested is the "every trial priced as if freshly asked"
    # convention the published tables use.
    nominal_input_tokens: int = 0
    nominal_output_tokens: int = 0
    nominal_cached_input_tokens: int | None = 0
    # Failed attempts attributed to this cell whose usage was never captured. Their tokens
    # are a real cost that the archived rows do not show.
    attempts_without_usage: int = 0
    # Upper bound on the output tokens those attempts could have consumed.
    max_unrecorded_output_tokens: int = 0
    # Upper bound on the input tokens those attempts could have consumed.
    max_unrecorded_input_tokens: int = 0
    # Attempts billed but absent from the store entirely (a crashed attempt, a duplicated
    # call). Their usage is unknown too.
    unattributed_attempts: int = 0

    @property
    def input_uncached(self) -> int | None:
        if self.cached_input_tokens is None:
            return None
        return max(0, self.input_tokens - self.cached_input_tokens)

    @property
    def nominal_input_uncached(self) -> int | None:
        if self.nominal_cached_input_tokens is None:
            return None
        return max(0, self.nominal_input_tokens - self.nominal_cached_input_tokens)

    def token_classes(self, *, strict: bool = True, nominal: bool = False) -> TokenClasses:
        """The three token classes of the cell.

        ``strict=True`` (the schema default) reports a class as ``None`` when it is not
        fully known. ``strict=False`` reports the measured sum and marks the cell
        incomplete, which is what a *lower bound* on the spend is.

        ``nominal=True`` switches to the "every trial priced as if freshly asked"
        convention: the response-cache repeats are charged as if they had been requested.
        """
        cached = self.nominal_cached_input_tokens if nominal else self.cached_input_tokens
        uncached = self.nominal_input_uncached if nominal else self.input_uncached
        output = self.nominal_output_tokens if nominal else self.output_tokens
        if strict:
            return TokenClasses(
                input_uncached=uncached,
                input_cached=cached,
                output=output if self.attempts_without_usage == 0 else None,
                complete=self.attempts_without_usage == 0,
            )
        return TokenClasses(
            input_uncached=uncached,
            input_cached=cached,
            output=output,
            complete=False,
        )

    def cost_bounds(self, pricing: Pricing, *, nominal: bool = False) -> tuple[float | None, float | None]:
        """(lower, upper) bounds on the cell's total spend, in USD.

        Two things widen the interval:

        * an unknown cached-input class -- every input token could have been cached
          (lower bound) or none of it (upper bound);
        * attempts whose usage was never captured -- the measured output is a floor, and
          the length cap the harness asked for is the ceiling.

        ``nominal=True`` prices the response-cache repeats as if they had been requested.
        """
        low = 0.0
        high = 0.0
        low_terms: list[float] = []
        high_terms: list[float] = []
        total_input = self.nominal_input_tokens if nominal else self.input_tokens
        total_output = self.nominal_output_tokens if nominal else self.output_tokens
        cached = self.nominal_cached_input_tokens if nominal else self.cached_input_tokens
        if cached is None:
            low_terms.append(total_input * pricing.input_cached / 1e6)
            high_terms.append(total_input * pricing.input_uncached / 1e6)
        else:
            low_terms.append(cached * pricing.input_cached / 1e6)
            high_terms.append(cached * pricing.input_cached / 1e6)
            uncached = max(0, total_input - cached)
            low_terms.append(uncached * pricing.input_uncached / 1e6)
            high_terms.append(uncached * pricing.input_uncached / 1e6)
        low_terms.append(total_output * pricing.output / 1e6)
        high_terms.append((total_output + self.max_unrecorded_output_tokens) * pricing.output / 1e6)
        # fsum for the same reason as in ``economics.cost_usd``: the export must not depend
        # on which Python version ran it.
        low = math.fsum(low_terms)
        high = math.fsum(high_terms)
        return (low, high)

    def cost_per_correct_bounds(
        self, pricing: Pricing, *, nominal: bool = False
    ) -> tuple[float | None, float | None]:
        low, high = self.cost_bounds(pricing, nominal=nominal)
        return (
            cost_per_correct_answer(low, self.n_correct),
            cost_per_correct_answer(high, self.n_correct),
        )

    def null_causes(self) -> list[str]:
        """Why this cell's cost is not a plain point estimate, in display order.

        Empty when the cell has a computable cost per correct answer. A cell can fail for
        more than one reason; the first entry is the one that makes the headline undefined
        altogether, and the rest are reasons the figure is a bound rather than a measurement.
        The keys index ``NULL_CAUSE_LABELS``.
        """
        causes: list[str] = []
        if self.n_correct == 0:
            causes.append("no_correct_answer")
        if self.cached_input_tokens is None:
            causes.append("cached_class_absent")
        if self.attempts_without_usage:
            causes.append("usage_discarded")
        if self.unattributed_attempts:
            causes.append("attempt_not_in_store")
        return causes

    @property
    def null_cause(self) -> str | None:
        """The primary reason this cell has no computable cost per correct answer."""
        causes = self.null_causes()
        return causes[0] if causes else None

    def to_record(self, pricing: Pricing, *, strict: bool = True) -> dict[str, Any]:
        """The shared-schema economics record for this cell.

        The record is strict: a token class whose total is not fully known is ``null``, and
        so are the cost and the cost per correct answer that depend on it. The additive
        ``bounds`` block says how far off the truth could be, and ``usage_complete`` /
        ``attempts_without_usage`` say *why* it is unknown and how much is missing.

        The upper end of the interval is an **assumption**, not a bill: it assumes every
        attempt whose usage was discarded ran into the length cap the harness requested.

        **Precedence.** The record's headline ``cost_per_correct_answer`` is the
        every-trial-priced figure -- the ``nominal`` block is its source -- and it is the
        only one that may be used to rank arms, because the harness's on-disk response
        cache landed unevenly across arms. ``billed_cost_per_correct_answer`` is the
        measured spend of the requests that were actually made; it answers "what did this
        run cost", and it must not be used for ranking.
        """
        nominal_tokens = self.token_classes(strict=strict, nominal=True)
        nominal_low, nominal_high = self.cost_bounds(pricing, nominal=True)
        nominal_low_cpc, nominal_high_cpc = self.cost_per_correct_bounds(pricing, nominal=True)
        billed_tokens = self.token_classes(strict=strict)
        billed_low, billed_high = self.cost_bounds(pricing)
        billed_low_cpc, billed_high_cpc = self.cost_per_correct_bounds(pricing)
        record = economics_record(
            model=self.model,
            pricing=pricing,
            tokens=nominal_tokens,
            correct_answers=self.n_correct,
            attempts=self.n_trials + self.attempts_without_usage + self.unattributed_attempts,
            failed_attempts=self.n_error + self.attempts_without_usage,
            attempts_without_usage=self.attempts_without_usage + self.unattributed_attempts,
            label=self.arm,
            bounds={
                "basis": (
                    "the measured (billed) spend, not the headline: bounds.lower is what "
                    "was actually charged and bounds.upper is the max_tokens assumption on "
                    "the attempts whose usage was discarded"
                ),
                "figure": "billed_cost_per_correct_answer",
                "cost_usd": {"lower": billed_low, "upper": billed_high},
                "cost_per_correct_answer": {
                    "lower": billed_low_cpc,
                    "upper": billed_high_cpc,
                },
                "upper_end_assumption": (
                    "the attempts whose usage was discarded each ran into the length cap "
                    "the harness requested; the interval's upper end is that assumption, "
                    "not a provider bill"
                ),
            },
        )
        record["basis"] = BASIS_NOTE
        # The input volume is known even when its cached/uncached split is not. Report the
        # total the provider charged and label the unknown split, so a null cached class is
        # never read as "no uncached input" or folded into the uncached class.
        record["input_tokens_total"] = {
            "nominal": nominal_tokens.known_total_input(self.nominal_input_tokens),
            "billed": billed_tokens.known_total_input(self.input_tokens),
            "split_known": nominal_tokens.split_known() and billed_tokens.split_known(),
            "note": (
                "provider-reported input tokens (cached + uncached); when split_known is "
                "false the cached class was not recorded and the priced classes stay null, "
                "with bounds.cost_usd giving the interval across every split"
            ),
        }
        causes = self.null_causes()
        record["null_cause"] = causes[0] if causes else None
        record["null_causes"] = [NULL_CAUSE_LABELS[c] for c in causes]
        record["billed_cost_per_correct_answer"] = cost_per_correct_answer(
            cost_usd(billed_tokens, pricing)["total"], self.n_correct
        )
        record["billed"] = {
            "basis": (
                "the spend of the requests that were actually made: the trials the harness "
                "served from its on-disk response cache were charged nothing and are "
                "excluded. This is the measured figure and the source of ``bounds``; it is "
                "not a like-for-like comparison of arms and must not be used for ranking."
            ),
            "is_measured_spend": True,
            "tokens": billed_tokens.to_dict(),
            "cost_usd": cost_usd(billed_tokens, pricing),
            "cost_per_correct_answer": record["billed_cost_per_correct_answer"],
            "bounds": {
                "cost_usd": {"lower": billed_low, "upper": billed_high},
                "cost_per_correct_answer": {
                    "lower": billed_low_cpc,
                    "upper": billed_high_cpc,
                },
            },
        }
        record["nominal"] = {
            "basis": (
                "every trial priced at its own request, including the trials the harness "
                "served from its on-disk response cache. This is the source of the "
                "headline ``cost_per_correct_answer``, the published convention, and the "
                "basis every ranking uses."
            ),
            "is_headline_basis": True,
            "tokens": nominal_tokens.to_dict(),
            "cost_usd": cost_usd(nominal_tokens, pricing),
            "cost_per_correct_answer": record["cost_per_correct_answer"],
            "bounds": {
                "cost_usd": {"lower": nominal_low, "upper": nominal_high},
                "cost_per_correct_answer": {
                    "lower": nominal_low_cpc,
                    "upper": nominal_high_cpc,
                },
            },
        }
        return record


@dataclass
class StoreAccounting:
    """The corrected accounting of a whole trial store."""

    name: str
    cells: list[CellAccounting] = field(default_factory=list)
    attempts: int = 0
    ok_attempts: int = 0
    failed_attempts: int = 0
    retries: int = 0
    crashed_attempts: int = 0
    billed_input_tokens: int = 0
    billed_output_tokens: int = 0
    billed_cached_input_tokens: int = 0
    # The measured spend: the store's token totals with the cache-hit rows removed.
    store_input_tokens: int = 0
    store_output_tokens: int = 0
    store_cached_input_tokens: int | None = None
    # The store's raw totals, cache-hit rows included. These are the figures the
    # published tables were computed from, and they overstate the bill.
    store_nominal_input_tokens: int = 0
    store_nominal_output_tokens: int = 0
    store_nominal_cached_input_tokens: int | None = None
    trials: int = 0
    unattributed_attempts: int = 0
    max_output_cap: int = 0
    has_attempt_log: bool = False
    cache_hit_trials: int = 0
    unlogged_trials: int = 0
    cache_hit_input_tokens: int = 0
    cache_hit_output_tokens: int = 0
    cache_hit_cached_input_tokens: int = 0

    @property
    def store_cached_known(self) -> bool:
        """Whether the store carries a provider cache breakdown at all."""
        return self.store_cached_input_tokens is not None

    def summary(self) -> dict[str, Any]:
        """A JSON-ready summary of the store's accounting.

        The ``billed_*`` figures are ``None`` when the store has no attempt log: without
        one the bill cannot be reconstructed from disk, and a zero would be a lie.

        ``store_*`` are the measured spend -- the store's totals with the cache-hit rows
        removed. ``store_nominal_*`` are the store's raw totals, cache-hit rows included:
        they are the figures the published tables were built from, and they overstate the
        bill by exactly the cache-hit rows.
        """
        return {
            "store": self.name,
            "trials": self.trials,
            "has_attempt_log": self.has_attempt_log,
            "attempts_billed": self.attempts if self.has_attempt_log else None,
            "attempts_ok": self.ok_attempts if self.has_attempt_log else None,
            "attempts_failed": self.failed_attempts if self.has_attempt_log else None,
            "attempts_retried": self.retries if self.has_attempt_log else None,
            "attempts_without_outcome": self.crashed_attempts if self.has_attempt_log else None,
            "cache_hit_trials": self.cache_hit_trials,
            "unlogged_trials": self.unlogged_trials if self.has_attempt_log else None,
            "billed_input_tokens": self.billed_input_tokens if self.has_attempt_log else None,
            "billed_output_tokens": self.billed_output_tokens if self.has_attempt_log else None,
            "billed_cached_input_tokens": (
                self.billed_cached_input_tokens if self.has_attempt_log else None
            ),
            "store_input_tokens": self.store_input_tokens,
            "store_output_tokens": self.store_output_tokens,
            "store_cached_input_tokens": self.store_cached_input_tokens,
            "store_nominal_input_tokens": self.store_nominal_input_tokens,
            "store_nominal_output_tokens": self.store_nominal_output_tokens,
            "store_nominal_cached_input_tokens": self.store_nominal_cached_input_tokens,
            "cache_hit_input_tokens": self.cache_hit_input_tokens,
            "cache_hit_output_tokens": self.cache_hit_output_tokens,
            "cache_hit_cached_input_tokens": self.cache_hit_cached_input_tokens,
            "unattributed_attempts": self.unattributed_attempts,
        }


def account_store(
    trial_path: str | Path,
    attempt_path: str | Path | None = None,
    *,
    cache_breakdown_captured: bool | None = None,
) -> StoreAccounting:
    """Rebuild the accounting of one recorded experiment.

    ``cache_breakdown_captured`` says whether the store carries a provider cache
    breakdown. It defaults to "yes" unless the file name marks one of the stores that
    predate the capture.
    """
    trial_path = Path(trial_path)
    records = load_trials(trial_path)
    name = trial_path.name
    if cache_breakdown_captured is None:
        cache_breakdown_captured = not name.startswith(STORES_WITHOUT_CACHE_BREAKDOWN)

    acc = StoreAccounting(name=name)
    acc.store_cached_input_tokens = 0 if cache_breakdown_captured else None
    acc.store_nominal_cached_input_tokens = 0 if cache_breakdown_captured else None
    cells: dict[tuple[str, str], CellAccounting] = {}

    # Trials whose response came from the on-disk response cache: their row repeats the
    # usage of an earlier row for the same request, so the usage is nominal, not billed
    # twice. The store's totals therefore overstate the bill by exactly these rows.
    # They are found first, so that no cell ever counts a cached row's usage as spend.
    seen_signatures: dict[tuple[Any, ...], Mapping[str, Any]] = {}
    cache_hit_rows: set[int] = set()
    for index, rec in enumerate(records):
        signature = request_signature(rec)
        if signature in seen_signatures:
            cache_hit_rows.add(index)
            acc.cache_hit_trials += 1
            acc.cache_hit_input_tokens += int(rec.get("input_tokens") or 0)
            acc.cache_hit_output_tokens += int(rec.get("output_tokens") or 0)
            acc.cache_hit_cached_input_tokens += int(rec.get("cached_input_tokens") or 0)
        else:
            seen_signatures[signature] = rec

    for index, rec in enumerate(records):
        model = str(rec.get("model", ""))
        arm = arm_of(rec)
        cell = cells.setdefault(
            (model, arm),
            CellAccounting(
                model=model,
                arm=arm,
                cached_input_tokens=0 if cache_breakdown_captured else None,
                nominal_cached_input_tokens=0 if cache_breakdown_captured else None,
            ),
        )
        cell.n_trials += 1
        acc.trials += 1
        if rec.get("error"):
            cell.n_error += 1
        if rec.get("truncated"):
            cell.n_truncated += 1
        if is_end_to_end_success(rec):
            cell.n_correct += 1
        inp = int(rec.get("input_tokens") or 0)
        out = int(rec.get("output_tokens") or 0)
        cached = int(rec.get("cached_input_tokens") or 0)
        cell.nominal_input_tokens += inp
        cell.nominal_output_tokens += out
        if cell.nominal_cached_input_tokens is not None:
            cell.nominal_cached_input_tokens += cached
        acc.store_nominal_input_tokens += inp
        acc.store_nominal_output_tokens += out
        if acc.store_nominal_cached_input_tokens is not None:
            acc.store_nominal_cached_input_tokens += cached
        if index in cache_hit_rows:
            # The usage in this row is nominal: the request was served from the cache and
            # was not billed a second time.
            continue
        cell.input_tokens += inp
        cell.output_tokens += out
        acc.store_input_tokens += inp
        acc.store_output_tokens += out
        if cache_breakdown_captured:
            if cell.cached_input_tokens is not None:
                cell.cached_input_tokens += cached
            if acc.store_cached_input_tokens is not None:
                acc.store_cached_input_tokens += cached
        if rec.get("error"):
            # The provider billed for this attempt; the harness never captured the usage.
            n_failed = failed_attempts_of(rec)
            cell.attempts_without_usage += n_failed
            cell.max_unrecorded_input_tokens += int(rec.get("prompt_tokens") or 0) * n_failed
            cell.max_unrecorded_output_tokens += acc.max_output_cap * n_failed

    attempts = load_attempts(attempt_path) if attempt_path else []
    acc.has_attempt_log = bool(attempts)
    outcomes: dict[str, dict[str, Any]] = {}
    seen_attempts: set[str] = set()
    for rec in attempts:
        if rec.get("kind") == "attempt":
            seen_attempts.add(rec["attempt_id"])
            acc.attempts += 1
            if rec.get("retry"):
                acc.retries += 1
            cap = int(rec.get("max_tokens") or 0)
            acc.max_output_cap = max(acc.max_output_cap, cap)
        elif rec.get("kind") == "outcome":
            outcomes[rec["attempt_id"]] = rec
            if rec.get("ok"):
                acc.ok_attempts += 1
                acc.billed_input_tokens += int(rec.get("input_tokens") or 0)
                acc.billed_output_tokens += int(rec.get("output_tokens") or 0)
                acc.billed_cached_input_tokens += int(rec.get("cached_input_tokens") or 0)
            else:
                acc.failed_attempts += 1
    acc.crashed_attempts = len(seen_attempts - set(outcomes))

    # The output cap is only known once the attempt log has been read; apply it now.
    for cell in cells.values():
        if cell.n_error:
            n_failed = cell.attempts_without_usage
            cell.max_unrecorded_output_tokens = acc.max_output_cap * n_failed

    # Failed attempts that are not attached to an error trial: a retry that failed and was
    # then retried successfully, and the attempts that never produced an outcome at all.
    attributed = sum(c.attempts_without_usage for c in cells.values())
    acc.unattributed_attempts = max(0, (acc.failed_attempts + acc.crashed_attempts) - attributed)

    if acc.has_attempt_log:
        error_trials = sum(c.n_error for c in cells.values())
        # Rows the published attempt log does not cover at all: the log is partial, and
        # the requests behind those rows cannot be audited from disk.
        acc.unlogged_trials = max(
            0, acc.trials - acc.ok_attempts - error_trials - acc.cache_hit_trials
        )

    acc.cells = [cells[key] for key in sorted(cells)]
    if acc.unattributed_attempts:
        acc.cells.append(
            CellAccounting(
                model="(unattributed)",
                arm="(unattributed)",
                attempts_without_usage=acc.unattributed_attempts,
                max_unrecorded_output_tokens=acc.max_output_cap * acc.unattributed_attempts,
                unattributed_attempts=acc.unattributed_attempts,
                cached_input_tokens=None if not cache_breakdown_captured else 0,
                nominal_cached_input_tokens=None if not cache_breakdown_captured else 0,
            )
        )
    return acc
