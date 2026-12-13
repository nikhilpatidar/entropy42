"""Automatic codec selection (Milestone E, minimal version).

Given several lossless candidate codecs, encode with each, verify the round-trip, measure the
tokenized payload plus legend with the supplied counter, and keep the cheapest. The chosen
codec's name is written as a one-line header so the payload stays self-describing; that header
is counted in the cost, as it would be in a prompt.

This is the "simple offline search" the brief asks for before any evolutionary or LLM-driven
optimisation: a deterministic portfolio selector with an exact fidelity check.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.tokenizers import get_counter

NL = "\n"
MARK = "!codec="


@dataclass
class AutoCodec(Codec):
    candidates: dict[str, Codec]
    counter: Any = field(default=None)
    allow_lossy: bool = False
    name: str = "auto"
    fidelity: Fidelity = Fidelity.LOSSLESS
    log: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.counter is None:
            self.counter = get_counter("cl100k")
        bad = [k for k, c in self.candidates.items() if c.fidelity != Fidelity.LOSSLESS]
        if bad and not self.allow_lossy:
            raise ValueError(f"refusing non-lossless candidates without allow_lossy: {bad}")
        self.log = []

    def _cost(self, res: EncodeResult) -> int:
        text = f"{MARK}{self._chosen_name}{NL}{res.payload}"
        cost = self.counter.count(text)
        if res.legend:
            cost += self.counter.count(res.legend)
        return cost

    def encode(self, doc: Any) -> EncodeResult:
        best: tuple[int, str, EncodeResult] | None = None
        for name, codec in self.candidates.items():
            try:
                res = codec.encode(doc)
            except ValueError as exc:
                self.log.append({"codec": name, "skipped": f"refused: {exc}"})
                continue
            if codec.fidelity == Fidelity.LOSSLESS:
                try:
                    ok = codec.decode(res.payload) == doc
                except Exception as exc:
                    self.log.append(
                        {"codec": name, "skipped": f"decode error: {type(exc).__name__}"}
                    )
                    continue
                if not ok:
                    self.log.append({"codec": name, "skipped": "round-trip mismatch"})
                    continue
            self._chosen_name = name
            cost = self._cost(res)
            self.log.append({"codec": name, "tokens": cost})
            if best is None or cost < best[0]:
                best = (cost, name, res)
        if best is None:
            raise ValueError("no candidate could encode this document")
        cost, name, res = best
        return EncodeResult(
            payload=f"{MARK}{name}{NL}{res.payload}",
            legend=res.legend,
            meta={
                "chosen": name,
                "tokens": cost,
                "candidates": [e["codec"] for e in self.log],
                "skipped": [e for e in self.log if "skipped" in e],
            },
        )

    _chosen_name: str = ""

    def decode(self, payload: str) -> Any:
        first, _, rest = payload.partition(NL)
        if not first.startswith(MARK):
            raise ValueError("missing auto codec header")
        name = first[len(MARK) :]
        if name not in self.candidates:
            raise ValueError(f"unknown codec {name!r}")
        return self.candidates[name].decode(rest)
