"""Client for the configured model endpoint, with hard budget enforcement.

The endpoint is discovered by querying `/v1/models` (authenticated, no tokens generated) and
reading `supported_endpoint_types`. Relays commonly expose Anthropic models only through the
OpenAI-compatible `/v1/chat/completions` route, so both protocols are implemented.

Credential handling: values are read from the environment at call time, never stored on the
instance, never logged, never included in exceptions or artefacts.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from entropy42.models.base import (
    Budget,
    BudgetExceeded,
    Ledger,
    Response,
    cache_key,
    cached_response,
    read_env,
    store_response,
)
from entropy42.tokenizers import TiktokenCounter, get_counter

API_VERSION = "2023-06-01"
# tiktoken is a proxy for the provider's tokenizer; inflate estimates before reserving budget
# so the caps bind before any overspend rather than after.
TOKEN_SAFETY = 1.3
MAX_ATTEMPTS = 3
_ACCESS_NOTICE_MARKERS = (
    "subscription has expired",
    "api key status",
    "quota exceeded",
    "insufficient balance",
    "insufficient quota",
)


def _looks_like_access_notice(text: str) -> bool:
    low = (text or "").lower()
    return any(marker in low for marker in _ACCESS_NOTICE_MARKERS)


@dataclass
class AnthropicClient:
    budget: Budget
    estimate_counter: TiktokenCounter | None = None
    _ledger: Ledger | None = None
    _protocol: str | None = None
    _model_checked: bool = False

    def __post_init__(self) -> None:
        self.name = f"relay:{self.budget.model}"
        self._ledger = Ledger(self.budget)
        self.estimate_counter = self.estimate_counter or get_counter("cl100k")
        self._model_checked = False

    @property
    def ledger(self) -> Ledger:
        assert self._ledger is not None
        return self._ledger

    # ------------------------------------------------------------------ transport
    def _headers(self) -> dict[str, str]:
        headers = {"content-type": "application/json", "anthropic-version": API_VERSION}
        token = read_env("ANTHROPIC_AUTH_TOKEN")
        key = read_env("ANTHROPIC_API_KEY")
        if token:
            headers["authorization"] = f"Bearer {token}"
        elif key:
            headers["x-api-key"] = key
        else:
            raise BudgetExceeded("no credential in the environment")
        return headers

    def _base(self) -> str:
        return (read_env("ANTHROPIC_BASE_URL") or "https://api.anthropic.com").rstrip("/")

    def protocol(self) -> str:
        """Which API the configured model speaks. Verified once, then cached on the instance."""
        if self._protocol is not None:
            return self._protocol
        try:
            req = urllib.request.Request(f"{self._base()}/v1/models", headers=self._headers())
            with urllib.request.urlopen(req, timeout=30) as fh:
                models = json.loads(fh.read().decode()).get("data", [])
        except Exception as exc:
            self._protocol = "anthropic"
            self._model_checked = False
            self._model_error = type(exc).__name__
            return self._protocol
        for m in models:
            if m.get("id") == self.budget.model:
                types = m.get("supported_endpoint_types") or []
                # Prefer the model's own declaration; default to the Anthropic schema.
                self._protocol = "openai" if types == ["openai"] else "anthropic"
                self._model_checked = True
                return self._protocol
        # Model not listed: assume the Anthropic schema and let the first call report a 4xx.
        self._protocol = "anthropic"
        self._model_checked = False
        return self._protocol

    def _build(self, prompt: str, max_tokens: int, temperature: float) -> tuple[str, bytes]:
        proto = self.protocol()
        if proto == "openai":
            body = {
                "model": self.budget.model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
            return f"{self._base()}/v1/chat/completions", json.dumps(body).encode()
        body = {
            "model": self.budget.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        return f"{self._base()}/v1/messages", json.dumps(body).encode()

    @staticmethod
    def _parse(payload: dict, proto: str) -> tuple[str, dict]:
        if proto == "openai":
            choices = payload.get("choices") or [{}]
            msg = choices[0].get("message") or {}
            text = msg.get("content") or ""
            usage = payload.get("usage") or {}
            return text, {
                "input_tokens": usage.get("prompt_tokens"),
                "output_tokens": usage.get("completion_tokens"),
                "stop_reason": choices[0].get("finish_reason"),
            }
        text = "".join(
            b.get("text", "") for b in payload.get("content", []) if b.get("type") == "text"
        )
        usage = payload.get("usage") or {}
        return text, {
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "stop_reason": payload.get("stop_reason"),
        }

    # ------------------------------------------------------------------ call
    def complete(self, prompt: str, max_tokens: int = 64, temperature: float = 0.0) -> Response:
        model = self.budget.model
        key = cache_key(f"{model}", prompt, max_tokens, temperature)
        hit = cached_response(key)
        if hit is not None:
            return hit

        assert self.estimate_counter is not None
        est_input = self.estimate_counter.count(prompt)
        reserved_input = int(est_input * TOKEN_SAFETY) + 1
        url, body = self._build(prompt, max_tokens, temperature)
        headers = self._headers()
        proto = self.protocol()

        last_error = ""
        for attempt in range(MAX_ATTEMPTS):
            # Reservation happens per attempt: retries consume the request budget too.
            self.ledger.check(reserved_input, max_tokens)
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            start = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=180) as fh:
                    payload = json.loads(fh.read().decode())
            except urllib.error.HTTPError as exc:
                self.ledger.record_failure()
                detail = ""
                try:
                    detail = (
                        json.loads(exc.read().decode()).get("error", {}).get("message", "")[:200]
                    )
                except Exception:
                    pass
                last_error = f"HTTP {exc.code}" + (f": {detail}" if detail else "")
                if exc.code in (400, 401, 403, 404, 422):
                    raise RuntimeError(f"{last_error} (not retried)") from None
                time.sleep(0.5 * (2**attempt))
                continue
            except (urllib.error.URLError, TimeoutError) as exc:
                self.ledger.record_failure()
                last_error = f"network error: {type(exc).__name__}"
                time.sleep(0.5 * (2**attempt))
                continue

            latency = (time.perf_counter() - start) * 1000
            text, usage = self._parse(payload, proto)
            # Some relays serve quota/credential notices as a 200 with the notice as content.
            # Never store or count such text as a model answer.
            if _looks_like_access_notice(text) or payload.get("error"):
                self.ledger.record_failure()
                notice = (text or str(payload.get("error")))[:160].replace("\n", " ")
                raise RuntimeError(f"endpoint rejected the request: {notice}")
            estimated = usage["input_tokens"] is None
            resp = Response(
                text=text,
                input_tokens=int(usage["input_tokens"] or reserved_input),
                output_tokens=int(usage["output_tokens"] or (max_tokens // 2)),
                model=model,
                latency_ms=latency,
                meta={
                    "stop_reason": usage["stop_reason"],
                    "protocol": proto,
                    "usage_estimated": estimated,
                    "model_listed": self._model_checked,
                },
            )
            store_response(key, resp)
            self.ledger.record(resp)
            return resp

        raise RuntimeError(f"model call failed after {MAX_ATTEMPTS} attempts ({last_error})")
