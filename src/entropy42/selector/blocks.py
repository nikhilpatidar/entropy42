"""Block-local representation: choose a representation per block of a document.

What this is
------------
A document is split into ``n_blocks`` contiguous row ranges. Each block is encoded
independently by the candidate representations, and each block gets the representation that
minimises its *predicted* cost under the given price regime. The blocks are then assembled
into one prompt, each block carrying its own header and its own legend so the prompt stays
self-describing.

What is measured and what is assumed
------------------------------------
**Measured (exact):** the input side. The assembled prompt is built offline, so its token
count is known exactly -- the same count the model would be billed against, modulo the
provider's own tokenizer. The input cost of a block-local plan is therefore a fact, not an
estimate.

**Assumed (not measured):** the output side and the accuracy side. No record in this
repository was produced with a mixed-representation prompt, so there is no measurement of how
many output tokens such a prompt causes, nor of how often the model gets such a prompt
right. The plan therefore states its assumptions explicitly:

* the output of a mixed prompt is taken as the **maximum** of the blocks' output estimates
  (the model has to do the work of the most expensive block), and
* the accuracy of a mixed prompt is taken as the **minimum** of the blocks' accuracy
  estimates.

Both are flagged ``estimated`` in the schema output. They are the conservative direction:
they can only make a block-local plan look worse than it is, never better.

What the module is for
----------------------
It is the v0.3.0 groundwork for a *measured* block-local representation: it fixes the
container format, the per-block cost model and the plan interface, so that a future run can
measure the missing output and accuracy numbers without changing the decision surface.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from entropy42.selector.candidates import candidate_names, encode_candidate
from entropy42.selector.costmodel import CostModel
from entropy42.selector.decision import payload_token_count
from entropy42.selector.pricing import Pricing, TokenCounts

__all__ = [
    "BlockChoice",
    "BlockPlan",
    "assemble_block_payload",
    "plan_blocks",
    "split_rows",
]

#: The container that wraps a block in the assembled prompt.
_BLOCK_OPEN = '<block index="{index}" rows="{first}-{last}" format="{fmt}">'
_BLOCK_CLOSE = "</block>"


def split_rows(n_rows: int, n_blocks: int) -> list[tuple[int, int]]:
    """Split ``n_rows`` rows into ``n_blocks`` contiguous ``(start, stop)`` ranges."""
    if n_rows <= 0:
        return []
    if n_blocks < 1:
        raise ValueError("n_blocks must be at least 1")
    n_blocks = min(n_blocks, n_rows)
    size = math.ceil(n_rows / n_blocks)
    out = []
    start = 0
    while start < n_rows:
        stop = min(start + size, n_rows)
        out.append((start, stop))
        start = stop
    return out


@dataclass(frozen=True)
class BlockChoice:
    """The representation chosen for one block, and the numbers behind the choice."""

    index: int
    first_row: int
    last_row: int
    n_rows: int
    representation: str
    payload: str
    legend: str
    payload_tokens: int
    predicted_tokens: TokenCounts
    predicted_cost: float
    accuracy_estimate: float
    eligible: bool = True
    reason: str = ""

    def to_schema(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "rows": [self.first_row, self.last_row],
            "representation": self.representation,
            "payload_tokens": self.payload_tokens,
            "predicted_tokens": self.predicted_tokens.to_schema(),
            "predicted_cost_usd": self.predicted_cost,
            "accuracy_estimate": self.accuracy_estimate,
            "estimated": True,
        }


@dataclass(frozen=True)
class BlockPlan:
    """A whole document split into blocks, each with its own representation."""

    blocks: tuple[BlockChoice, ...]
    payload: str
    payload_tokens: int
    container_tokens: int
    predicted_input: int
    predicted_output: int
    predicted_accuracy: float
    predicted_cost: float
    predicted_cost_per_correct: float
    pricing: Pricing
    candidate_set: str = "public"

    @property
    def n_blocks(self) -> int:
        return len(self.blocks)

    @property
    def representations(self) -> tuple[str, ...]:
        return tuple(b.representation for b in self.blocks)

    def to_schema(self) -> dict[str, Any]:
        return {
            "n_blocks": self.n_blocks,
            "blocks": [b.to_schema() for b in self.blocks],
            "payload_tokens": self.payload_tokens,
            "container_tokens": self.container_tokens,
            "predicted_tokens": {
                "input_uncached": self.predicted_input,
                "input_cached": 0,
                "output": self.predicted_output,
            },
            "predicted_cost_usd": self.predicted_cost,
            "predicted_cost_per_correct_answer": self.predicted_cost_per_correct,
            "estimated": True,
            "assumptions": [
                "output tokens of a mixed prompt are taken as the maximum over the blocks",
                "accuracy of a mixed prompt is taken as the minimum over the blocks",
            ],
        }


def assemble_block_payload(blocks: tuple[BlockChoice, ...]) -> str:
    """Render the blocks into the assembled prompt body.

    Each block is self-describing: it names its row range and its format, and carries its own
    legend, so a reader (human or model) never has to guess which format a block is in.
    """
    parts: list[str] = []
    for block in blocks:
        parts.append(
            _BLOCK_OPEN.format(
                index=block.index,
                first=block.first_row,
                last=block.last_row - 1,
                fmt=block.representation,
            )
        )
        if block.legend:
            parts.append(f"Format explanation: {block.legend}")
        parts.append(block.payload)
        parts.append(_BLOCK_CLOSE)
    return "\n".join(parts)


def plan_blocks(
    doc: Any,
    pricing: Pricing,
    model: CostModel,
    *,
    n_blocks: int = 2,
    candidate_set: str | None = None,
    model_name: str = "",
    counter: Any = None,
) -> BlockPlan:
    """Plan a block-local representation of ``doc``.

    With ``n_blocks == 1`` the plan chooses exactly the representation the single-document
    selector would choose: each block's decision uses the same payload-token count and the
    same rule, so the block-local plan with one block is the single-document selector.
    """
    if counter is None:
        from entropy42.tokenizers import get_counter

        counter = get_counter("cl100k")
    if not isinstance(doc, list):
        raise TypeError("block-local representation needs a list of row dictionaries")
    names = candidate_names(candidate_set or model.candidate_set)
    ranges = split_rows(len(doc), n_blocks)
    blocks: list[BlockChoice] = []
    for index, (start, stop) in enumerate(ranges):
        chunk = doc[start:stop]
        best: BlockChoice | None = None
        for name in names:
            enc = encode_candidate(name, chunk, counter)
            if not enc.eligible:
                continue
            n_payload = payload_token_count(enc.payload, enc.legend, counter)
            prof = model.profile(name, model_name)
            if prof is None:
                continue
            tokens = prof.predict_tokens(n_payload)
            cost = pricing.cost(tokens)
            choice = BlockChoice(
                index=index,
                first_row=start,
                last_row=stop,
                n_rows=stop - start,
                representation=name,
                payload=enc.payload,
                legend=enc.legend,
                payload_tokens=n_payload,
                predicted_tokens=tokens,
                predicted_cost=cost,
                accuracy_estimate=prof.accuracy,
            )
            if best is None or cost / max(prof.accuracy, 1e-9) < (
                best.predicted_cost / max(best.accuracy_estimate, 1e-9)
            ):
                best = choice
        if best is None:
            raise ValueError(f"no candidate could encode block {index} of the document")
        blocks.append(best)

    payload = assemble_block_payload(tuple(blocks))
    payload_tokens = sum(b.payload_tokens for b in blocks)
    container_tokens = counter.count(payload) - payload_tokens
    predicted_input = payload_tokens + container_tokens
    predicted_output = max((b.predicted_tokens.output for b in blocks), default=0)
    predicted_accuracy = min((b.accuracy_estimate for b in blocks), default=0.0)
    uncached = predicted_input
    cost = pricing.cost(TokenCounts(input_uncached=uncached, input_cached=0, output=predicted_output))
    return BlockPlan(
        blocks=tuple(blocks),
        payload=payload,
        payload_tokens=payload_tokens,
        container_tokens=container_tokens,
        predicted_input=predicted_input,
        predicted_output=predicted_output,
        predicted_accuracy=predicted_accuracy,
        predicted_cost=cost,
        predicted_cost_per_correct=cost / max(predicted_accuracy, 1e-9),
        pricing=pricing,
        candidate_set=candidate_set or model.candidate_set,
    )
