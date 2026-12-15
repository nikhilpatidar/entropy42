"""The canonical economics record for Entropy42 (shared economics schema, v0.2.1).

This module is the single implementation of the economics contract that the site export
(Agent 5) and the offline analysis reports (Agent 6) read. It lives in
``entropy42.evaluators`` because the scoring path owns it: every number it produces comes
from the same code that decides whether an answer was correct.

The contract, in one place
---------------------------

* An *attempt* is one request sent to a provider. An attempt that failed, timed out or was
  retried still cost money, so attempts -- not trials -- are the unit of cost.
* Tokens are kept in three separate classes because they are priced differently:
  ``input_uncached``, ``input_cached`` and ``output``. A combined count is never the unit
  of account: ``derived.total_tokens`` exists only for reporting and is never a sort key.
* A token class that is genuinely unknown is ``None`` (serialised as ``null``), never ``0``.
* ``cost_per_correct_answer`` is the total cost of **all** attempts in the cell divided by
  the number of correct answers in that cell. A cell with no correct answer has no
  cost-per-correct-answer; that is ``None``, not ``0`` and not infinity.
* Missing data is reported as missing. When some attempts in a cell did not report their
  usage, the measured sum is a **lower bound** on the true spend, and the record says so
  (``usage_complete: false`` and ``attempts_without_usage``) instead of hiding it.

Prices
------

:data:`RELATIVE_PRICING` is the convention the project's published reports use (input = 1,
cached input = 0.1x input, output = 5x input, per million tokens). These are **relative
prices, not vendor quotes**: they exist so that two representations can be compared, and
they do not claim what any provider actually charges. A record that uses real vendor
prices must say so in ``pricing.source`` and ``pricing.observed``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import math
from typing import Any

#: The three priced token classes, in the order they appear in every record.
TOKEN_CLASSES = ("input_uncached", "input_cached", "output")


class EconomicsError(ValueError):
    """Raised when a pricing or usage object is internally inconsistent."""


# --------------------------------------------------------------------------- pricing


@dataclass(frozen=True)
class Pricing:
    """Per-million-token prices for the three token classes.

    The three prices are independent on purpose: uncached input, cached input and output
    are billed at different rates, and collapsing them into one number is what makes a
    "cheapest representation" claim wrong.
    """

    input_uncached: float
    input_cached: float
    output: float
    observed: str = ""
    source: str = ""
    currency: str = "USD"
    unit: str = "per_million_tokens"
    #: How the vector was derived (ratios, a quote, an assumption), carried into the
    #: record's pricing block so a reader never has to infer it from the numbers.
    basis: str = ""

    def __post_init__(self) -> None:
        for name in TOKEN_CLASSES:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise EconomicsError(f"price {name!r} must be a number, got {value!r}")
            if value < 0:
                raise EconomicsError(f"price {name!r} must be >= 0, got {value!r}")
            if float(value) != value:
                raise EconomicsError(f"price {name!r} must be a whole number of dollars")
        if not any(float(getattr(self, n)) > 0 for n in TOKEN_CLASSES):
            raise EconomicsError("at least one token class must have a positive price")
        if self.unit != "per_million_tokens":
            raise EconomicsError(f"unsupported price unit {self.unit!r}")
        if not self.source:
            raise EconomicsError("a price vector must name its source")

    def price_of(self, token_class: str) -> float:
        if token_class not in TOKEN_CLASSES:
            raise EconomicsError(f"unknown token class {token_class!r}")
        return float(getattr(self, token_class))

    def to_dict(self) -> dict[str, Any]:
        return {
            "observed": self.observed,
            "source": self.source,
            "currency": self.currency,
            "unit": self.unit,
            "input_uncached": float(self.input_uncached),
            "input_cached": float(self.input_cached),
            "output": float(self.output),
            "basis": self.basis,
        }


#: The project's published relative price vector (Phase IX cost model, 2026-12-13).
#: Ratios, not vendor quotes: output is 5x input and cached input is 0.1x input. The
#: currency is ``relative_units`` because these numbers are not dollars -- a deployment
#: that wants dollars must price the same token counts at its provider's own rates.
RELATIVE_PRICING = Pricing(
    input_uncached=1.0,
    input_cached=0.1,
    output=5.0,
    observed="2026-12-13",
    currency="relative_units",
    source=(
        "project relative price vector (input=1, cached input=0.1x input, output=5x input, "
        "per million tokens); ratios for comparison only, no vendor price is claimed"
    ),
    basis="ratios only; input_uncached = 1.0 by definition",
)

#: The basis marker for a record that carries one cost figure. No cost figure renders
#: without it: a consumer must be able to tell which convention produced the number.
EVERY_TRIAL_PRICED_NOTE = (
    "cost_per_correct_answer prices this trial at its own request -- the every-trial-priced "
    "basis, the only basis that may be used to rank arms; the billed basis answers what a "
    "recorded run cost and never ranks"
)


# --------------------------------------------------------------------------- usage


@dataclass(frozen=True)
class TokenClasses:
    """Token counts split into the three priced classes.

    ``None`` means *genuinely unknown* -- it is never a synonym for zero. ``complete`` is
    False when some attempt in scope did not report its usage, in which case the counts are
    a lower bound on the true spend. ``estimated`` marks counts that came from a tokenizer
    estimate rather than from the provider's own usage report.
    """

    input_uncached: int | None = None
    input_cached: int | None = None
    output: int | None = None
    complete: bool = True
    estimated: bool = False

    def __post_init__(self) -> None:
        for name in TOKEN_CLASSES:
            value = getattr(self, name)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int):
                raise EconomicsError(f"token class {name!r} must be an int or None, got {value!r}")
            if value < 0:
                raise EconomicsError(f"token class {name!r} must be >= 0, got {value!r}")

    @classmethod
    def from_api(
        cls,
        input_tokens: int | None,
        output_tokens: int | None,
        cached_input_tokens: int | None = 0,
        usage_reported: bool = True,
    ) -> TokenClasses:
        """Split a provider usage report into the three priced classes.

        ``cached_input_tokens`` is a *subset* of ``input_tokens``: the cached part is priced
        at the cache rate and the rest at the uncached rate, so the two are never counted
        twice. ``usage_reported=False`` means the numbers are estimates (the provider did
        not report usage), which makes the cell incomplete but not unknown.
        """
        if input_tokens is None:
            return cls(None, None, None, complete=False)
        cached = 0 if cached_input_tokens is None else int(cached_input_tokens)
        if cached < 0:
            raise EconomicsError(f"cached_input_tokens must be >= 0, got {cached}")
        if cached > input_tokens:
            raise EconomicsError(
                f"cached_input_tokens {cached} exceeds input_tokens {input_tokens}; the cached "
                "part is a subset of the input, so this usage report is inconsistent"
            )
        out = 0 if output_tokens is None else int(output_tokens)
        if not usage_reported:
            return cls(input_tokens - cached, cached, out, complete=False, estimated=True)
        return cls(input_tokens - cached, cached, out, complete=True)

    @property
    def total(self) -> int | None:
        """Sum of the three classes, or ``None`` if any class is unknown."""
        values = [getattr(self, name) for name in TOKEN_CLASSES]
        if any(v is None for v in values):
            return None
        return sum(values)  # type: ignore[arg-type]

    def __add__(self, other: TokenClasses) -> TokenClasses:
        if not isinstance(other, TokenClasses):
            return NotImplemented
        summed: dict[str, int | None] = {}
        for name in TOKEN_CLASSES:
            a = getattr(self, name)
            b = getattr(other, name)
            # An unknown class stays unknown: adding a known count to an unknown one does
            # not make the sum known.
            summed[name] = None if a is None or b is None else a + b
        return TokenClasses(
            input_uncached=summed["input_uncached"],
            input_cached=summed["input_cached"],
            output=summed["output"],
            complete=self.complete and other.complete,
            estimated=self.estimated or other.estimated,
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {name: getattr(self, name) for name in TOKEN_CLASSES}
        if self.estimated:
            out["estimated"] = True
        return out

    def known_total_input(self, reported_input_tokens: int | None) -> int | None:
        """The amount of input the provider reported, whether or not its split is known.

        ``input_uncached`` is ``None`` when the cached class was never recorded. That is a
        statement about the *split*, not about the volume: the provider still reported how
        many input tokens it charged. Callers pass that reported total here and get it back
        unchanged, so an unknown breakdown is labelled as unknown instead of being merged
        into (or dropped from) the separately priced classes.
        """
        return reported_input_tokens

    def split_known(self) -> bool:
        """False when the input total is known but where it landed (cached or not) is not."""
        return self.input_uncached is not None and self.input_cached is not None


@dataclass
class Attempt:
    """One provider request. Attempts -- not trials -- are what cost money.

    A failed attempt is still an attempt: ``ok=False`` says the answer never arrived, it
    does not say the request was free. ``usage_reported`` distinguishes a provider that
    told us what it billed from one that did not.
    """

    ok: bool
    retry: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    usage_reported: bool = True
    error: str = ""

    def token_classes(self) -> TokenClasses:
        return TokenClasses.from_api(
            self.input_tokens,
            self.output_tokens,
            self.cached_input_tokens,
            usage_reported=self.usage_reported,
        )


@dataclass
class AttemptTotals:
    """How many attempts a cell consumed, split the way the accounting needs them."""

    attempts: int = 0
    retries: int = 0
    failures: int = 0
    attempts_without_usage: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "attempts": self.attempts,
            "retries": self.retries,
            "failed_attempts": self.failures,
            "attempts_without_usage": self.attempts_without_usage,
        }


def aggregate_attempts(attempts: Iterable[Attempt]) -> tuple[TokenClasses, AttemptTotals]:
    """Total the usage and the attempt counts of every attempt in ``attempts``.

    The returned :class:`TokenClasses` covers *all* attempts, including the failed and the
    retried ones, so a cell's cost is what was actually spent on it. When an attempt did not
    report its usage the cell is marked incomplete and the counts are a lower bound.
    """
    tokens = TokenClasses(0, 0, 0, complete=True)
    totals = AttemptTotals()
    for attempt in attempts:
        totals.attempts += 1
        if attempt.retry:
            totals.retries += 1
        if not attempt.ok:
            totals.failures += 1
        classes = attempt.token_classes()
        if not classes.complete:
            totals.attempts_without_usage += 1
        tokens = tokens + classes
    return tokens, totals


# --------------------------------------------------------------------------- cost


def cost_usd(tokens: TokenClasses, pricing: Pricing) -> dict[str, float | None]:
    """Cost of ``tokens`` at ``pricing``, per class and in total.

    Each class is priced on its own rate. A class whose count is unknown yields ``None``
    for that class and for the total -- an unknown cost is never reported as zero.
    """
    per_class: dict[str, float | None] = {}
    for name in TOKEN_CLASSES:
        count = getattr(tokens, name)
        per_class[name] = None if count is None else count * pricing.price_of(name) / 1e6
    if any(v is None for v in per_class.values()):
        per_class["total"] = None
    else:
        # fsum, not sum: the built-in is version-dependent on floats (3.12 made plain
        # summation accurate), and the published export must be identical on every
        # interpreter the CI matrix runs.
        per_class["total"] = math.fsum(v for v in per_class.values() if v is not None)
    return per_class


def cost_per_correct_answer(total_cost: float | None, correct_answers: int) -> float | None:
    """Total cost of every attempt divided by the number of correct answers.

    ``None`` when the cost is unknown or when nothing was answered correctly: a cell with
    no correct answer has no cost per correct answer, and saying ``0`` would rank it
    cheapest of all.
    """
    if total_cost is None or correct_answers <= 0:
        return None
    return total_cost / correct_answers


# --------------------------------------------------------------------------- records


def economics_record(
    *,
    model: str,
    pricing: Pricing,
    tokens: TokenClasses,
    correct_answers: int = 0,
    attempts: int = 1,
    retries: int = 0,
    failed_attempts: int = 0,
    attempts_without_usage: int = 0,
    total_cost_usd: float | None = None,
    label: str | None = None,
    bounds: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one economics record in the shared schema.

    The schema fields are ``model``, ``pricing``, ``tokens``, ``derived``, ``cost_usd``,
    ``correct``, ``attempts`` and ``cost_per_correct_answer``. The four extra fields
    (``retries``, ``failed_attempts``, ``attempts_without_usage``, ``usage_complete``)
    exist because rule 3 of the contract -- failed and retried attempts are paid for --
    is only checkable if the record says how many of them there were.

    ``bounds`` is an optional additive block that carries the interval the missing data
    implies::

        {"cost_usd": {"lower": x, "upper": y},
         "cost_per_correct_answer": {"lower": x, "upper": y}}

    It is the honest answer for a cell whose spend is bounded but not known: the record
    itself says ``null`` (rule 2) and the interval says how far off it could be.
    """
    cost = cost_usd(tokens, pricing)
    total = cost["total"] if total_cost_usd is None else total_cost_usd
    record: dict[str, Any] = {
        "model": model,
        "pricing": pricing.to_dict(),
        "tokens": tokens.to_dict(),
        "derived": {"total_tokens": tokens.total},
        "cost_usd": cost,
        "correct": correct_answers > 0,
        "attempts": attempts,
        "cost_per_correct_answer": cost_per_correct_answer(total, correct_answers),
        # Additive, explicitly-labelled completeness fields.
        "retries": retries,
        "failed_attempts": failed_attempts,
        "attempts_without_usage": attempts_without_usage,
        "usage_complete": tokens.complete and attempts_without_usage == 0,
    }
    if label is not None:
        record["label"] = label
    if bounds is not None:
        record["bounds"] = dict(bounds)
    return record


def rank_by_cost_per_correct(records: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Order economics records by cost per correct answer, cheapest first.

    The sort key is ``cost_per_correct_answer`` -- the every-trial-priced headline. It is
    the only rankable figure, because it is the only one that compares arms on equal
    footing: a record's ``billed_cost_per_correct_answer`` is the measured spend of the
    requests that were actually made, and it rewards an arm whose prompts happened to be
    served from the harness's response cache. **The billed basis must not be used for
    ranking.** A record that carries only a billed figure has no rankable cost and sorts
    last.

    Ties are broken by correctness and then by model id, so the order is stable. Records
    whose cost per correct answer is unknown sort last: a missing number is not a cheap one.

    The combined token count is deliberately **not** a sort key. A representation that
    spends many tokens on wrong answers can be cheaper per correct answer than one that
    spends fewer tokens on right answers, and only the second number is the economic one.
    """
    records = list(records)

    def key(record: Mapping[str, Any]) -> tuple[Any, ...]:
        cpc = record.get("cost_per_correct_answer")
        known = cpc is not None
        return (
            not known,
            float(cpc) if known else 0.0,
            not bool(record.get("correct", False)),
            str(record.get("model", "")),
            str(record.get("label", "")),
        )

    return sorted(records, key=key)
