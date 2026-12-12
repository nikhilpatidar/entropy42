"""Weighted-request budget accounting for the Phase IV relay.

Two budgets coexist and must not be confused:

* ``Budget`` (models.base) — monetary caps for a priced API.
* ``WeightedBudget`` (here) — request *weights* for a prepaid request pack. One request to a
  weight-3 model consumes three weighted requests.

Accounting separates what the brief asks to separate:
  attempts        every HTTP request sent, including retries and failures
  successes       responses that passed validation (never access notices)
  failures        infrastructure failures (HTTP errors, bad schema, quota notices)
  retries         attempts that were resubmissions of an earlier attempt
  weighted        sum of weights over *attempts* (conservative: a retry costs again)
  input/output    usage tokens, only from validated responses

Persistent checkpoints live under ``results/live/checkpoints`` keyed by experiment id, so a
run can resume after interruption without re-spending. Nothing resumes automatically after a
UTC reset; ``resume()`` requires explicit authorisation in the checkpoint file.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

RESULTS = Path(__file__).resolve().parents[3] / "results"
CKPT_DIR = RESULTS / "live" / "checkpoints"

# Weight 3: flagship models. Weight 2: everything listed as weight 2.
WEIGHTS: dict[str, int] = {
    "claude-fable-5-1": 3,
    "claude-opus-5-5": 3,
    "gpt-6-sol": 3,
    "claude-sonnet-5-5": 2,
    "deepseek-v4-flash-0731": 2,
    "deepseek-v4-pro-0813": 2,
    "deepseek-v4.1-flash": 2,
    "doubao-seed-2.1-lite": 2,
    "doubao-seed-2.1-pro": 2,
    "glm-5.2": 2,
    "glm-5.3": 2,
    "glm-5.3-flash": 2,
    "kimi-k3": 2,
    "kimi-k3.1-pro": 2,
    "kimi-k3.1-pro-highspeed": 2,
    "minimax-m3": 2,
    "MiniMax-M3.1-Flash": 2,
    "MiniMax-M4": 2,
    "qwen3.8-flash": 2,
    "qwen3.8-max": 2,
    "qwen3.8-max-0902": 2,
    "qwen4-max-preview": 2,
}
DEFAULT_WEIGHT = 3  # unlisted models must never be assumed cheap


def weight_of(model: str) -> int:
    return WEIGHTS.get(model, DEFAULT_WEIGHT)


def utc_day() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


class QuotaExhausted(RuntimeError):
    pass


class LedgerIntegrityError(RuntimeError):
    """A usage record is not a valid accounting object.

    Raised *before* any request so a malformed ledger can never be discovered mid-run. The
    historical failure this guards against: a rebuilt checkpoint held ``weighted: None``, so
    ``None + w`` raised ``TypeError`` inside the budget check and every trial for that model
    was written as an erroneous observation instead of being re-scheduled.
    """


def _require_nonneg_int(name: str, value: Any) -> int:
    # bool is an int subclass; `True` in a token count is a bug, not data.
    if isinstance(value, bool) or not isinstance(value, int):
        raise LedgerIntegrityError(f"usage field {name!r} must be an int, got {value!r}")
    if value < 0:
        raise LedgerIntegrityError(f"usage field {name!r} must be >= 0, got {value!r}")
    return value


def _validate_usage_dict(d: dict[str, Any]) -> None:
    ints = (
        "attempts",
        "successes",
        "failures",
        "retries",
        "weighted",
        "input_tokens",
        "output_tokens",
        "cached_input_tokens",
    )
    for k in ints:
        if k in d:
            _require_nonneg_int(k, d[k])
    by_model = d.get("by_model", {})
    if not isinstance(by_model, dict):
        raise LedgerIntegrityError(f"by_model must be a dict, got {type(by_model).__name__}")
    for m, w in by_model.items():
        if not isinstance(m, str):
            raise LedgerIntegrityError(f"by_model key must be a str, got {m!r}")
        _require_nonneg_int(f"by_model[{m}]", w)
        if w % weight_of(m):
            raise LedgerIntegrityError(
                f"by_model[{m}] = {w} is not a multiple of that model's weight "
                f"{weight_of(m)}; the record is probably hand-edited"
            )
    hist = d.get("history", [])
    if not isinstance(hist, list):
        raise LedgerIntegrityError("history must be a list")
    for i, h in enumerate(hist):
        if not isinstance(h, dict):
            raise LedgerIntegrityError(f"history[{i}] must be an object")
        for k in ("attempts", "weighted"):
            if k not in h:
                raise LedgerIntegrityError(f"history[{i}] missing {k!r}")
            if h[k] is None:
                raise LedgerIntegrityError(
                    f"history[{i}].{k} is null; a null weighted total is the exact defect that "
                    f"turned every budget check into a TypeError. Repair the checkpoint by "
                    f"reconstructing from the attempt ledger (scripts/reconstruct_ledger.py)."
                )
            _require_nonneg_int(f"history[{i}].{k}", h[k])


@dataclass
class WeightedBudget:
    """Hard caps for one session. All values are upper bounds."""

    max_attempts: int
    max_weighted: int
    max_input_tokens: int
    max_output_tokens: int
    reserve_weighted: int = 0
    confirmed_by_user: bool = False
    note: str = ""
    account_remaining_weighted: int | None = None
    # Explicitly authorized prepaid research mode (Phase VIII section 1): no manually
    # supplied remaining quota, no reserve, no hypothetical dollar caps. The provider's
    # account limits remain the real ceiling. The session caps below act only as a runaway
    # safety net so a single experiment can never fan out unboundedly.
    prepaid_research: bool = False

    def __post_init__(self) -> None:
        if not self.confirmed_by_user:
            raise QuotaExhausted("weighted budget not confirmed by the user")

    @property
    def effective_weighted_cap(self) -> int:
        """Session ceiling for weighted requests.

        In prepaid research mode the provider's account is the real ceiling, so the only
        session limit is ``max_weighted`` (a runaway safety net); no remaining-quota value
        and no reserve are consulted.
        """
        if self.prepaid_research:
            return self.max_weighted
        if self.account_remaining_weighted is None:
            return self.max_weighted
        return min(
            self.max_weighted, max(0, self.account_remaining_weighted - self.reserve_weighted)
        )

    @classmethod
    def from_file(cls, path: str | Path) -> WeightedBudget:
        data = json.loads(Path(path).read_text())
        allowed = set(cls.__dataclass_fields__)
        unknown = set(data) - allowed
        if unknown:
            raise QuotaExhausted(f"unknown budget fields: {sorted(unknown)}")
        return cls(**data)


@dataclass
class Usage:
    attempts: int = 0
    successes: int = 0
    failures: int = 0
    retries: int = 0
    weighted: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    # Cached prompt tokens are a *subset* of input_tokens, priced at the cache rate. They are
    # tracked separately so cost_per_correct can subtract them without double counting.
    cached_input_tokens: int = 0
    by_model: dict[str, int] = field(default_factory=dict)
    day: str = field(default_factory=utc_day)
    history: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        data = asdict(self)
        data.pop("budget", None)
        _validate_usage_dict(data)
        if not isinstance(self.day, str) or not self.day:
            raise LedgerIntegrityError(f"usage day must be a date string, got {self.day!r}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Ledger:
    """Weighted ledger with hard checks *before* each attempt."""

    def __init__(
        self,
        budget: WeightedBudget,
        usage: Usage | None = None,
        ckpt: Path | None = None,
        attempt_log: AttemptLog | None = None,
        exp_id: str | None = None,
    ) -> None:
        self.budget = budget
        self.usage = usage or Usage()
        # A usage loaded from disk is validated again here: an invalid object must stop the
        # run before a single request, not surface as a TypeError inside the budget check.
        _validate_usage_dict(self.usage.to_dict())
        self.ckpt = ckpt
        self.attempt_log = attempt_log
        self.exp_id = exp_id
        self._seq = 0
        self.consecutive_failures = 0

    # -- checks
    def check(self, model: str, est_input: int, max_output: int) -> int:
        w = weight_of(model)
        u = self.usage
        if u.attempts + 1 > self.budget.max_attempts:
            raise QuotaExhausted(f"attempt cap reached ({self.budget.max_attempts})")
        if u.weighted + w > self.budget.effective_weighted_cap:
            raise QuotaExhausted(
                f"weighted cap: {u.weighted}+{w} > {self.budget.effective_weighted_cap} "
                f"(session max {self.budget.max_weighted}, account "
                f"{self.budget.account_remaining_weighted}, reserve {self.budget.reserve_weighted})"
            )
        if self.budget.prepaid_research:
            # Token caps are not enforced in prepaid mode (provider limits apply); a circuit
            # breaker stops the run if the endpoint keeps failing so quota is not hammered.
            if self.consecutive_failures >= 5:
                raise QuotaExhausted(
                    f"circuit breaker: {self.consecutive_failures} consecutive failures"
                )
            return w
        if u.input_tokens + est_input > self.budget.max_input_tokens:
            raise QuotaExhausted("input token cap reached")
        if u.output_tokens + max_output > self.budget.max_output_tokens:
            raise QuotaExhausted("output token cap reached")
        return w

    # -- recording (attempt is reserved by check(); these record outcomes)
    def record_attempt(
        self,
        model: str,
        weight: int,
        retry: bool = False,
        prompt: str | None = None,
        max_tokens: int | None = None,
    ) -> str | None:
        """Record one HTTP attempt. Returns the attempt id when an attempt log is attached.

        The log is written *before* the request is sent, so an attempt that then crashes the
        process is still accounted for. Every attempt — including retries and duplicates
        produced by a second runner — is kept verbatim; the log is never deduplicated.
        """
        _require_nonneg_int("weight", weight)
        u = self.usage
        u.attempts += 1
        u.weighted += weight
        u.by_model[model] = u.by_model.get(model, 0) + weight
        if retry:
            u.retries += 1
        aid = None
        if self.attempt_log is not None:
            self._seq += 1
            aid = f"{self.exp_id or 'exp'}:{os.getpid()}:{self._seq}:{uuid.uuid4().hex[:8]}"
            self.attempt_log.append(
                {
                    "kind": "attempt",
                    "attempt_id": aid,
                    "ts": time.time(),
                    "exp_id": self.exp_id,
                    "model": model,
                    "weight": weight,
                    "retry": bool(retry),
                    "seq": self._seq,
                    "pid": os.getpid(),
                    "prompt_sha256": hashlib.sha256((prompt or "").encode()).hexdigest(),
                    "max_tokens": max_tokens,
                }
            )
        self.save()
        return aid

    def record_outcome(
        self,
        attempt_id: str | None,
        *,
        ok: bool,
        input_tokens: int = 0,
        output_tokens: int = 0,
        error: str | None = None,
        cached_tokens: int = 0,
    ) -> None:
        """Append the outcome of an attempt to the immutable attempt log, if one is attached.

        Kept separate from ``record_success``/``record_failure`` so the log records the
        *billed* outcome of every attempt (a retry that fails after a success still shows up)
        while the in-memory counters keep their documented meaning.
        """
        if self.attempt_log is None or attempt_id is None:
            return
        self.attempt_log.append(
            {
                "kind": "outcome",
                "attempt_id": attempt_id,
                "ts": time.time(),
                "ok": bool(ok),
                "input_tokens": int(input_tokens),
                "output_tokens": int(output_tokens),
                "cached_input_tokens": int(cached_tokens),
                "error": error,
            }
        )

    def record_success(
        self,
        input_tokens: int,
        output_tokens: int,
        attempt_id: str | None = None,
        cached_tokens: int = 0,
    ) -> None:
        self.usage.successes += 1
        self.usage.input_tokens += input_tokens
        self.usage.output_tokens += output_tokens
        if cached_tokens:
            # A provider must never claim more cached tokens than it billed input for.
            if cached_tokens > input_tokens:
                raise LedgerIntegrityError(
                    f"cached_tokens {cached_tokens} exceeds input_tokens {input_tokens}"
                )
            self.usage.cached_input_tokens += cached_tokens
        self.consecutive_failures = 0
        self.record_outcome(
            attempt_id,
            ok=True,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
        )
        self.save()

    def record_failure(self, attempt_id: str | None = None, error: str | None = None) -> None:
        self.usage.failures += 1
        self.consecutive_failures += 1
        self.record_outcome(attempt_id, ok=False, error=error)
        self.save()

    def roll_day_if_needed(self) -> None:
        today = utc_day()
        if self.budget.prepaid_research:
            # Cumulative counters are the scientific record across days; a UTC roll must not
            # erase them. Provider daily limits are enforced by the provider itself.
            if self.usage.day != today:
                self.usage.history.append(
                    {
                        "day": self.usage.day,
                        "attempts": self.usage.attempts,
                        "weighted": self.usage.weighted,
                    }
                )
                self.usage.day = today
                self.save()
            return
        if self.usage.day != today:
            # Counters are per-day on the provider side; keep history, reset session totals.
            self.usage.history.append(
                {
                    "day": self.usage.day,
                    "attempts": self.usage.attempts,
                    "weighted": self.usage.weighted,
                }
            )
            self.usage.day = today
            self.usage.attempts = self.usage.successes = self.usage.failures = 0
            self.usage.retries = self.usage.weighted = 0
            self.usage.input_tokens = self.usage.output_tokens = 0
            self.save()

    def save(self) -> None:
        if self.ckpt is None:
            return
        self.ckpt.parent.mkdir(parents=True, exist_ok=True)
        self.ckpt.write_text(
            json.dumps({"usage": self.usage.to_dict(), "budget": asdict(self.budget)}, indent=1)
        )

    def summary(self) -> dict[str, Any]:
        return {
            **self.usage.to_dict(),
            "caps": {
                "attempts": self.budget.max_attempts,
                "weighted_effective": self.budget.effective_weighted_cap,
                "input_tokens": self.budget.max_input_tokens,
                "output_tokens": self.budget.max_output_tokens,
            },
        }


def checkpoint_path(experiment_id: str) -> Path:
    return CKPT_DIR / f"{experiment_id}.json"


ATTEMPT_DIR = RESULTS / "live" / "attempts"


def attempt_log_path(experiment_id: str) -> Path:
    return ATTEMPT_DIR / f"{experiment_id}.attempts.jsonl"


def load_usage(experiment_id: str) -> Usage | None:
    p = checkpoint_path(experiment_id)
    if not p.exists():
        return None
    data = json.loads(p.read_text())
    u = data["usage"]
    _validate_usage_dict(u)
    return Usage(**{k: v for k, v in u.items() if k in Usage.__dataclass_fields__})


@dataclass
class AttemptLog:
    """Immutable, append-only record of every HTTP attempt, independent of the trial store.

    One line per attempt is written before the request; one outcome line is appended after.
    Duplicates and retries are preserved, never merged: this is the accounting truth even
    when the observation store has been deduplicated for analysis. ``reconstruct`` rebuilds
    the counters from scratch, which is the only supported way to recover a damaged ledger.

    Layout::

        {"kind": "attempt",  "attempt_id": "...", "model": "...", "weight": 2, ...}
        {"kind": "outcome",  "attempt_id": "...", "ok": true, "input_tokens": 1234, ...}
    """

    path: Path

    def append(self, rec: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]

    def reconstruct(self, day: str | None = None) -> Usage:
        attempts: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        outcomes: dict[str, dict[str, Any]] = {}
        for r in self.records():
            if r.get("kind") == "attempt":
                aid = r.get("attempt_id")
                if not isinstance(aid, str):
                    raise LedgerIntegrityError(f"attempt record without id: {r!r}")
                attempts[aid] = r
                order.append(aid)
            elif r.get("kind") == "outcome":
                outcomes[r.get("attempt_id")] = r
            else:
                raise LedgerIntegrityError(f"unknown attempt-log record kind: {r.get('kind')!r}")
        u = Usage(day=day or utc_day())
        for aid in order:
            a = attempts[aid]
            w = _require_nonneg_int("weight", a.get("weight"))
            m = a.get("model")
            if not isinstance(m, str):
                raise LedgerIntegrityError(f"attempt {aid} has no model")
            u.attempts += 1
            u.weighted += w
            u.by_model[m] = u.by_model.get(m, 0) + w
            if a.get("retry"):
                u.retries += 1
            o = outcomes.get(aid)
            if o is None:
                u.failures += 1  # sent but no outcome recorded: a crash, not a success
                continue
            if o.get("ok"):
                u.successes += 1
                u.input_tokens += int(o.get("input_tokens") or 0)
                u.output_tokens += int(o.get("output_tokens") or 0)
                u.cached_input_tokens += int(o.get("cached_input_tokens") or 0)
            else:
                u.failures += 1
        return u


class SingleWriterLock:
    """Exclusive lock for one experiment's store.

    Append-only stores do not deduplicate, so two runners against the same file silently
    produce duplicate trial records (E23 lost 119 records to exactly this). The lock is an
    ``O_CREAT|O_EXCL`` file holding the pid; ``release`` unlinks it. It is advisory: a stale
    lock left by a killed process must be removed by hand after confirming no runner is live.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.acquired = False

    def acquire(self, pid: int | None = None) -> SingleWriterLock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            holder = ""
            try:
                holder = self.path.read_text().strip()
            except OSError:
                pass
            raise QuotaExhausted(
                f"refusing: {self.path} exists (pid {holder or 'unknown'}); another runner "
                f"may be live. Delete it only after confirming no run process is active."
            ) from None
        with os.fdopen(fd, "w") as fh:
            fh.write(str(pid if pid is not None else os.getpid()))
        self.acquired = True
        return self

    def release(self) -> None:
        if self.acquired:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            self.acquired = False

    def __enter__(self) -> SingleWriterLock:
        return self.acquire()

    def __exit__(self, *exc: Any) -> None:
        self.release()


@dataclass
class TrialStore:
    """Append-only record of completed trials, so a resumed run never repeats paid work."""

    path: Path

    def load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        out = {}
        for line in self.path.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["trial_id"]] = rec
        return out

    def append(self, rec: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def truncate(self) -> None:
        if self.path.exists():
            self.path.unlink()
