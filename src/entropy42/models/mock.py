"""Deterministic mock client for harness validation.

It is NOT a language model and its outputs are never comprehension evidence. It exists to
test prompt assembly, scoring, budgeting, caching and the tool loop without spending anything.

Behaviour: answers correctly only when the *expected* answer appears verbatim in a hidden
mapping the runner supplies; otherwise returns a plausible wrong answer. This deliberately
produces partial accuracy so the scoring path is exercised.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from entropy42.models.base import Response


@dataclass
class MockClient:
    name: str = "mock"
    # prompt substring -> answer to return. The runner seeds this with a few known answers.
    rules: dict[str, str] = field(default_factory=dict)
    wrong_answer: str = "unknown"
    latency_ms: float = 1.0
    calls: int = 0

    def complete(self, prompt: str, max_tokens: int = 64, temperature: float = 0.0) -> Response:
        self.calls += 1
        answer = self.wrong_answer
        for needle, value in self.rules.items():
            if needle in prompt:
                answer = value
                break
        text = f"reasoning omitted (mock)\nANSWER: {answer}"
        return Response(
            text=text,
            input_tokens=len(prompt.split()),
            output_tokens=len(text.split()),
            model="mock",
            latency_ms=self.latency_ms,
            meta={"mock": True},
        )