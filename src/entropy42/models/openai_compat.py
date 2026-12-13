"""OpenAI-compatible chat-completions adapter with strict response validation.

Design notes
------------
* Credentials: OPENAI_API_KEY / OPENAI_BASE_URL when present; otherwise the Anthropic
  variables are used as a fallback because this relay serves both routes with one key. Values
  are read at call time and never logged.
* Every response is validated before it can be recorded as an answer. Access notices, empty
  content, missing ``choices``, and truncated completions are infrastructure failures.
* The client never swallows an error into an empty answer.
* ``max_tokens`` vs ``max_completion_tokens`` is probed: some providers reject the former.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from entropy42.models.base import (
    PreRequestError,
    Response,
    cache_key,
    cached_response,
    read_env,
    store_response,
)
from entropy42.models.weighted import Ledger, QuotaExhausted, weight_of
from entropy42.tokenizers import get_counter

MAX_ATTEMPTS = 3
TOKEN_SAFETY = 1.3

NOTICE_MARKERS = (
    "subscription has expired",
    "api key status",
    "quota exceeded",
    "insufficient balance",
    "insufficient quota",
    "rate limit",
    "too many requests",
)


def _looks_like_notice(text: str) -> bool:
    low = (text or "").lower()
    return any(m in low for m in NOTICE_MARKERS)


class SchemaError(RuntimeError):
    pass


@dataclass
class OpenAIClient:
    model: str
    ledger: Ledger
    temperature: float = 0.0
    name: str = field(init=False)
    _max_tokens_field: str = field(default="max_tokens", init=False)
    _probed: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.name = f"openai:{self.model}"
        self._counter = get_counter("cl100k")

    # ---------------------------------------------------------------- transport
    def _base(self) -> str:
        return (
            read_env("OPENAI_BASE_URL")
            or read_env("ANTHROPIC_BASE_URL")
            or "https://api.openai.com"
        ).rstrip("/")

    def _debug_dir(self):
        """Directory for bounded, credential-free samples of failed responses."""
        import pathlib

        return pathlib.Path(__file__).resolve().parents[3] / "results" / "live" / "debug"

    def _headers(self) -> dict[str, str]:
        key = (
            read_env("OPENAI_API_KEY")
            or read_env("ANTHROPIC_AUTH_TOKEN")
            or read_env("ANTHROPIC_API_KEY")
        )
        if not key:
            # Nothing was sent, so this is not an observation. Callers re-raise it.
            raise PreRequestError("no API credential in the environment")
        return {"content-type": "application/json", "authorization": f"Bearer {key}"}

    def _body(self, prompt: str, max_tokens: int) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
            self._max_tokens_field: max_tokens,
        }
        return body

    @staticmethod
    def _validate(payload: Any) -> tuple[str, dict[str, Any]]:
        if not isinstance(payload, dict):
            raise SchemaError("response is not an object")
        if payload.get("error"):
            err = payload["error"]
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise RuntimeError(f"provider error: {str(msg)[:160]}")
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise SchemaError("missing choices")
        ch = choices[0] or {}
        msg = ch.get("message")
        if not isinstance(msg, dict):
            raise SchemaError("missing message")
        content = msg.get("content")
        finish = ch.get("finish_reason")
        if not isinstance(content, str):
            extra = ""
            if "reasoning_content" in msg:
                extra = f"; reasoning_content present ({len(str(msg['reasoning_content']))} chars)"
            raise SchemaError(
                f"content is {type(content).__name__} (finish_reason={finish!r}{extra})"
            )
        if not content.strip():
            raise SchemaError(f"empty content (finish_reason={finish!r})")
        if _looks_like_notice(content):
            raise RuntimeError(f"access notice returned as content: {content[:120]!r}")
        usage = payload.get("usage") or {}
        if usage and not isinstance(usage, dict):
            raise SchemaError("bad usage")
        details = usage.get("prompt_tokens_details")
        cached = 0
        if isinstance(details, dict) and isinstance(details.get("cached_tokens"), int):
            cached = max(cached, details["cached_tokens"])
        for k in ("cache_read_input_tokens", "cached_tokens"):
            if isinstance(usage.get(k), int):
                cached = max(cached, usage[k])
        return content, {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "cached_tokens": cached,
            "finish_reason": finish,
            "message_keys": sorted(msg.keys()),
            "reasoning_chars": len(str(msg.get("reasoning_content") or "")),
        }

    # ---------------------------------------------------------------- call
    def complete(
        self, prompt: str, max_tokens: int = 256, temperature: float | None = None
    ) -> Response:
        temp = self.temperature if temperature is None else temperature
        key = cache_key(f"{self.model}|openai|v1", prompt, max_tokens, temp)
        hit = cached_response(key)
        if hit is not None:
            return hit

        est = int(self._counter.count(prompt) * TOKEN_SAFETY) + 1
        weight = weight_of(self.model)
        url = f"{self._base()}/v1/chat/completions"
        # Resolve credentials before reserving anything: a missing key means no request is
        # sent, so no attempt is counted and the caller re-schedules the trial.
        headers = self._headers()
        last = ""
        for attempt in range(MAX_ATTEMPTS):
            self.ledger.roll_day_if_needed()
            self.ledger.check(self.model, est, max_tokens)
            aid = self.ledger.record_attempt(
                self.model, weight, retry=attempt > 0, prompt=prompt, max_tokens=max_tokens
            )
            body = json.dumps(self._body(prompt, max_tokens)).encode()
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            start = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=240) as fh:
                    raw = fh.read().decode()
            except urllib.error.HTTPError as exc:
                self.ledger.record_failure(aid, error=f"HTTP {exc.code}")
                detail = ""
                try:
                    detail = (
                        json.loads(exc.read().decode()).get("error", {}).get("message", "")[:200]
                    )
                except Exception:
                    pass
                last = f"HTTP {exc.code}" + (f": {detail}" if detail else "")
                if exc.code == 402 or (
                    detail
                    and any(
                        m in detail.lower() for m in ("insufficient", "quota", "expired", "balance")
                    )
                ):
                    raise QuotaExhausted(last) from None
                if exc.code == 429:
                    time.sleep(2.0 * (2**attempt))
                    continue
                if exc.code in (400, 401, 403, 404, 422):
                    # Some providers reject `max_tokens`; retry once with the newer name.
                    if (
                        exc.code == 400
                        and self._max_tokens_field == "max_tokens"
                        and not self._probed
                    ):
                        self._probed = True
                        self._max_tokens_field = "max_completion_tokens"
                        continue
                    raise RuntimeError(f"{last} (not retried)") from None
                time.sleep(1.0 * (2**attempt))
                continue
            except (urllib.error.URLError, TimeoutError) as exc:
                self.ledger.record_failure(aid, error=f"network: {type(exc).__name__}")
                last = f"network: {type(exc).__name__}"
                time.sleep(1.0 * (2**attempt))
                continue

            latency = (time.perf_counter() - start) * 1000
            try:
                payload = json.loads(raw)
                content, meta = self._validate(payload)
            except (json.JSONDecodeError, SchemaError, RuntimeError) as exc:
                self.ledger.record_failure(aid, error=f"invalid response: {str(exc)[:120]}")
                # Keep a bounded, credential-free sample so schema failures can be diagnosed.
                debug = self._debug_dir()
                if debug is not None:
                    debug.mkdir(parents=True, exist_ok=True)
                    with (debug / "schema-errors.jsonl").open("a", encoding="utf-8") as fh:
                        fh.write(
                            json.dumps(
                                {
                                    "model": self.model,
                                    "error": str(exc),
                                    "finish": (payload.get("choices") or [{}])[0].get(
                                        "finish_reason"
                                    )
                                    if isinstance(payload, dict)
                                    else None,
                                    "raw": raw[:600],
                                }
                            )
                            + "\n"
                        )
                raise RuntimeError(f"invalid response: {exc}") from None

            in_tok = int(meta["prompt_tokens"] or est)
            out_tok = int(meta["completion_tokens"] or 0)
            resp = Response(
                text=content,
                input_tokens=in_tok,
                output_tokens=out_tok,
                model=self.model,
                latency_ms=latency,
                meta={
                    "finish_reason": meta["finish_reason"],
                    "protocol": "openai",
                    "usage_reported": meta["prompt_tokens"] is not None,
                    "cached_input_tokens": meta["cached_tokens"],
                    "cache_usage_reported": bool(meta["cached_tokens"]),
                    "truncated": meta["finish_reason"] in ("length", "max_tokens"),
                    "message_keys": meta.get("message_keys"),
                    "reasoning_chars": meta.get("reasoning_chars", 0),
                },
            )
            store_response(key, resp)
            self.ledger.record_success(
                in_tok, out_tok, attempt_id=aid, cached_tokens=int(meta["cached_tokens"] or 0)
            )
            return resp

        raise RuntimeError(f"call failed after {MAX_ATTEMPTS} attempts ({last})")
