"""Model client interface, budgets and response cache.

Rules enforced here (from the project brief):
* No external call happens unless an explicit budget config authorises it.
* Budgets are checked *before* each call and hard-fail on entry.
* Responses are cached on disk, keyed by model + request params, so reruns are free.
* Credentials are read from the environment at call time and never logged, echoed or
  written to artefacts.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass
class Response:
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    latency_ms: float
    cached: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


class ModelClient(Protocol):
    name: str

    def complete(self, prompt: str, max_tokens: int = 64, temperature: float = 0.0) -> Response: ...


class BudgetExceeded(RuntimeError):
    pass


class PreRequestError(RuntimeError):
    """A call failed before any bytes reached the provider.

    Missing credentials, a malformed ledger or a budget check that refuses the attempt are
    not experimental observations: no request was sent, so no usage was consumed and no
    answer exists. Callers must let this propagate so the trial is re-scheduled rather than
    recorded as an erroneous trial. It is deliberately distinct from an HTTP/schema failure,
    which *does* consume an attempt and is recorded as such.
    """


@dataclass
class Budget:
    """Explicit authorisation to spend. Every field must be positive."""

    model: str
    max_requests: int
    max_input_tokens: int
    max_output_tokens: int
    max_spend_usd: float
    price_per_mtok_input: float
    price_per_mtok_output: float
    confirmed_by_user: bool = False
    note: str = ""

    def __post_init__(self) -> None:
        if not self.confirmed_by_user:
            raise BudgetExceeded("budget config is not confirmed_by_user")
        for name in (
            "max_requests",
            "max_input_tokens",
            "max_output_tokens",
            "max_spend_usd",
            "price_per_mtok_input",
            "price_per_mtok_output",
        ):
            if getattr(self, name) <= 0:
                raise BudgetExceeded(
                    f"budget field {name} must be positive (got {getattr(self, name)!r})"
                )
        if not self.model:
            raise BudgetExceeded("budget config has no model")

    @classmethod
    def from_file(cls, path: str | Path) -> Budget:
        data = json.loads(Path(path).read_text())
        allowed = set(cls.__dataclass_fields__)
        unknown = set(data) - allowed
        if unknown:
            raise BudgetExceeded(f"unknown budget fields: {sorted(unknown)}")
        return cls(**data)


class Ledger:
    """Tracks spend in-memory; deliberately not persisted, so a crash cannot under-report.

    `check()` *reserves* a request before it is attempted, so failed and retried calls count
    against `max_requests` exactly like successful ones. Token and spend figures use the
    caller's estimate, which the adapter inflates by a safety factor.
    """

    def __init__(self, budget: Budget) -> None:
        self.budget = budget
        self.requests = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.failures = 0

    @property
    def spend(self) -> float:
        return (
            self.input_tokens / 1e6 * self.budget.price_per_mtok_input
            + self.output_tokens / 1e6 * self.budget.price_per_mtok_output
        )

    def check(self, est_input_tokens: int, max_output_tokens: int) -> None:
        b = self.budget
        if self.requests + 1 > b.max_requests:
            raise BudgetExceeded(
                f"request cap reached ({b.max_requests}); {self.failures} prior attempts failed"
            )
        if self.input_tokens + est_input_tokens > b.max_input_tokens:
            raise BudgetExceeded(f"input token cap reached ({b.max_input_tokens})")
        if self.output_tokens + max_output_tokens > b.max_output_tokens:
            raise BudgetExceeded(f"output token cap reached ({b.max_output_tokens})")
        projected = (self.input_tokens + est_input_tokens) / 1e6 * b.price_per_mtok_input + (
            self.output_tokens + max_output_tokens
        ) / 1e6 * b.price_per_mtok_output
        if projected > b.max_spend_usd:
            raise BudgetExceeded(
                f"spend cap would be exceeded ({projected:.4f} > {b.max_spend_usd})"
            )
        self.requests += 1  # reservation: counts even if the call then fails

    def record(self, resp: Response) -> None:
        self.input_tokens += resp.input_tokens
        self.output_tokens += resp.output_tokens

    def record_failure(self) -> None:
        self.failures += 1

    def summary(self) -> dict[str, Any]:
        return {
            "requests_attempted": self.requests,
            "failures": self.failures,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "spend_usd": round(self.spend, 6),
            "caps": {
                "max_requests": self.budget.max_requests,
                "max_input_tokens": self.budget.max_input_tokens,
                "max_output_tokens": self.budget.max_output_tokens,
                "max_spend_usd": self.budget.max_spend_usd,
            },
        }


CACHE_DIR = Path(__file__).resolve().parents[3] / "results" / "api_cache"


def cache_key(model: str, prompt: str, max_tokens: int, temperature: float) -> str:
    h = hashlib.sha256()
    h.update(model.encode())
    h.update(b"\0")
    h.update(str(max_tokens).encode())
    h.update(b"\0")
    h.update(str(temperature).encode())
    h.update(b"\0")
    h.update(prompt.encode())
    return h.hexdigest()


def cached_response(key: str) -> Response | None:
    p = CACHE_DIR / f"{key}.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    return Response(**{**d, "cached": True})


def store_response(key: str, resp: Response) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    d = {k: v for k, v in resp.__dict__.items() if k != "cached"}
    (CACHE_DIR / f"{key}.json").write_text(json.dumps(d))


def read_env(name: str) -> str | None:
    v = os.environ.get(name)
    return v if v else None


def utc_stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%S")
