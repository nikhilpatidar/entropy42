"""Shared fixtures for the selector tests.

The selector tests need three things: a deterministic stand-in for a tokenizer, a small
synthetic corpus with a *known* generating process, and a way to fit a cost model on it.
Keeping them here means the decision, cost-model, block and evaluation tests all agree on
the same numbers instead of each inventing their own.
"""

from __future__ import annotations

from entropy42.selector.costmodel import fit_cost_model
from entropy42.selector.records import TrialRecord

__all__ = [
    "FakeCounter",
    "families",
    "make_doc",
    "records_for",
    "synthetic_corpus",
    "fit",
]


class FakeCounter:
    """A deterministic stand-in for a tokenizer: one token per whitespace-separated word."""

    family = "fake"
    measured = True

    def count(self, text: str) -> int:
        return len(text.split())

    def count_many(self, texts):
        return [self.count(t) for t in texts]


def make_doc(n_rows: int = 6) -> list[dict]:
    """A small, typed table: three columns, two of them typed as text and integer."""
    return [
        {
            "id": i,
            "status": "ok" if i % 3 else "retry",
            "amount": i * 3,
        }
        for i in range(n_rows)
    ]


def families() -> tuple[str, ...]:
    """The families of the synthetic corpus."""
    return ("fam_a", "fam_b", "fam_c")


def records_for(
    representation: str,
    *,
    payload_base: int,
    payload_step: int,
    input_slope: float = 2.0,
    input_intercept: float = 50.0,
    output_tokens: int = 10,
    family: str = "f",
    correct: bool = True,
    n: int = 6,
) -> list[TrialRecord]:
    """Records whose generating process is known: input = slope * payload + intercept."""
    out: list[TrialRecord] = []
    for i in range(n):
        payload = payload_base + payload_step * i
        out.append(
            TrialRecord(
                case=f"c{i}",
                family=family,
                model="m",
                representation=representation,
                payload_tokens=payload,
                input_tokens=int(input_slope * payload + input_intercept),
                cached_input_tokens=0,
                output_tokens=output_tokens,
                correct=correct,
            )
        )
    return out


def synthetic_corpus() -> list[TrialRecord]:
    """A three-family corpus with two representations and two served models.

    Generating process:

    * provider input tokens = 1.5 * payload tokens + 400 (the same frame for every
      candidate, so the intercept is the instruction and the question);
    * ``csv`` emits 100 output tokens and always answers correctly;
    * ``offu_v2`` emits 400 output tokens -- it is cheaper on the input side and far more
      expensive on the output side -- and gets one case per family wrong;
    * ``offu_v2`` also has a shorter payload, so the frozen min-prompt rule always picks it.
    """
    out: list[TrialRecord] = []
    for family in families():
        for case_no in range(4):
            for model in ("m1", "m2"):
                payload = 1000 + 100 * case_no
                out.append(
                    TrialRecord(
                        case=f"{family}-{case_no}",
                        family=family,
                        model=model,
                        representation="csv",
                        payload_tokens=payload,
                        input_tokens=int(1.5 * payload + 400),
                        cached_input_tokens=int(0.25 * payload),
                        output_tokens=100,
                        correct=True,
                    )
                )
                offu_payload = int(0.6 * payload)
                out.append(
                    TrialRecord(
                        case=f"{family}-{case_no}",
                        family=family,
                        model=model,
                        representation="offu_v2",
                        payload_tokens=offu_payload,
                        input_tokens=int(1.5 * offu_payload + 400),
                        cached_input_tokens=int(0.25 * offu_payload),
                        output_tokens=400,
                        correct=not (family == "fam_b" and case_no == 0 and model == "m1"),
                    )
                )
    return out


def fit(records, candidate_set: str = "public", quantile: float = 0.9):
    """Fit a cost model on ``records``."""
    return fit_cost_model(
        records, candidate_set=candidate_set, output_quantile=quantile, fitted_on="unit test"
    )
