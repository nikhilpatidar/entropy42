"""Real tokenizer measurement shared by all codecs and experiments.

We only report *token* counts from tokenizers that are actually available. tiktoken
encodings cover the OpenAI families (gpt2/p50k/cl100k/o200k) and, per tiktoken's own
documentation, are used by some other open models. For other families (e.g. Llama 3,
Qwen, Mistral) we require an explicit tokenizer file; without one we return an
``estimate`` clearly flagged as such, computed with a conservative heuristic and never
mixed with measured counts in the same table without a marker.
"""
from __future__ import annotations

import functools
import os
from dataclasses import dataclass
from typing import Protocol


class TokenCounter(Protocol):
    family: str
    measured: bool

    def count(self, text: str) -> int: ...
    def count_many(self, texts: list[str]) -> list[int]: ...


@dataclass
class TiktokenCounter:
    family: str
    _enc: object
    measured: bool = True

    def count(self, text: str) -> int:
        if not text:
            return 0
        return len(self._enc.encode(text, disallowed_special=()))  # type: ignore[attr-defined]

    def count_many(self, texts: list[str]) -> list[int]:
        return [self.count(t) for t in texts]


# Named encodings -> model families. We name the *encoding*, not the vendor model, to
# avoid implying support we did not measure. "approx_surrogate" variants are used to
# probe robustness to tokenizer choice (same tokenizer family, different merges).
ENCODING_ALIASES = {
    "gpt2": "gpt2",
    "p50k": "p50k_base",
    "cl100k": "cl100k_base",
    "o200k": "o200k_base",
    "o200k_harmony": "o200k_harmony",
    "r50k": "r50k_base",
}


@functools.lru_cache(maxsize=16)
def get_counter(alias: str) -> TiktokenCounter:
    import tiktoken  # imported lazily so offline tests can skip

    encoding_name = ENCODING_ALIASES.get(alias, alias)
    enc = tiktoken.get_encoding(encoding_name)
    return TiktokenCounter(family=alias, _enc=enc)


def available_counter_aliases() -> list[str]:
    out = []
    for alias in ENCODING_ALIASES:
        try:
            get_counter(alias)
            out.append(alias)
        except Exception:  # noqa: BLE001
            continue
    return out


def tokenizer_cache_dir() -> str | None:
    return os.environ.get("TIKTOKEN_CACHE_DIR")