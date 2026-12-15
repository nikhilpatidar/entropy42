"""Reading the existing trial records into the flat table the cost model is fitted on.

The selector is fitted on records that already exist in this repository (the OOD evaluation
store ``results/live/ood-v1.trials.jsonl`` and the case file ``datasets/ood_cases.json``).
Nothing here calls a model; the records are read from disk.

Each record carries the three billing classes separately, as the shared economics schema
requires:

* ``input_tokens`` -- the provider-reported prompt tokens of the request;
* ``cached_input_tokens`` -- the subset of them the provider served from its cache;
* ``output_tokens`` -- the billed completion tokens.

``payload_tokens`` is the local (``cl100k``) count of the representation's payload plus its
legend. It is the quantity the selector can compute offline for any document, so it is what
the provider-side calibration is fitted against.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "RecordTable",
    "TrialRecord",
    "load_cases",
    "load_trials",
    "payload_token_counts",
]


@dataclass(frozen=True)
class TrialRecord:
    """One measured request: what was sent, what it cost, and whether it was right."""

    case: str
    family: str
    model: str
    representation: str
    payload_tokens: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    correct: bool
    truncated: bool = False
    error: str = ""

    @property
    def input_uncached_tokens(self) -> int:
        """The part of the prompt billed at the uncached input price."""
        return max(self.input_tokens - self.cached_input_tokens, 0)

    @property
    def e2e(self) -> bool:
        """Correct *and* neither truncated nor errored -- the project-wide end-to-end rule."""
        return self.correct and not self.truncated and not self.error


def payload_token_counts(
    cases: dict[str, dict[str, Any]],
    counter: Any,
) -> dict[tuple[str, str], int]:
    """Local token count of ``payload + legend`` for every (case, representation).

    The convention matches the frozen E24 selector (``scripts/select_rep.py``): the legend is
    appended after a newline when present, because that is how the legend reaches the model.
    """
    out: dict[tuple[str, str], int] = {}
    for case_id, case in cases.items():
        for rep, payload in (case.get("payloads") or {}).items():
            legend = payload.get("legend") or ""
            text = payload["text"] + (("\n" + legend) if legend else "")
            out[(case_id, rep)] = counter.count(text)
    return out


def load_cases(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load a case file (the OOD suite format) keyed by case id."""
    data = json.loads(Path(path).read_text())
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a list of cases")
    return {case["id"]: case for case in data}


def load_trials(
    trials_path: str | Path,
    cases: dict[str, dict[str, Any]],
    counter: Any,
) -> list[TrialRecord]:
    """Read a ``*.trials.jsonl`` store into :class:`TrialRecord` objects.

    Records for a case or representation that the case file does not carry are skipped: the
    store may name a representation the suite could not encode for that case.
    """
    token_counts = payload_token_counts(cases, counter)
    out: list[TrialRecord] = []
    for line in Path(trials_path).read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        raw = json.loads(line)
        case_id = raw.get("case")
        rep = raw.get("representation") or raw.get("condition")
        if case_id is None or rep is None:
            continue
        key = (case_id, rep)
        if key not in token_counts:
            continue
        out.append(
            TrialRecord(
                case=case_id,
                family=raw.get("family") or (cases.get(case_id) or {}).get("family", ""),
                model=raw.get("model", ""),
                representation=rep,
                payload_tokens=token_counts[key],
                input_tokens=int(raw.get("input_tokens") or 0),
                cached_input_tokens=int(raw.get("cached_input_tokens") or 0),
                output_tokens=int(raw.get("output_tokens") or 0),
                correct=bool(raw.get("correct")),
                truncated=bool(raw.get("truncated")),
                error=str(raw.get("error") or ""),
            )
        )
    return out


class RecordTable:
    """The records, indexed the ways the evaluation needs them."""

    def __init__(self, records: Iterable[TrialRecord]) -> None:
        self.records: list[TrialRecord] = list(records)

    def __len__(self) -> int:
        return len(self.records)

    def __iter__(self) -> Iterator[TrialRecord]:
        return iter(self.records)

    @property
    def families(self) -> list[str]:
        return sorted({r.family for r in self.records})

    @property
    def models(self) -> list[str]:
        return sorted({r.model for r in self.records})

    @property
    def representations(self) -> list[str]:
        return sorted({r.representation for r in self.records})

    @property
    def cases(self) -> list[str]:
        return sorted({r.case for r in self.records})

    def select(self, **filters: str | Sequence[str]) -> list[TrialRecord]:
        """Records matching every ``field=value`` filter (a sequence means "any of")."""
        out = []
        for rec in self.records:
            ok = True
            for field, want in filters.items():
                have = getattr(rec, field)
                if isinstance(want, (list, tuple, set, frozenset)):
                    if have not in want:
                        ok = False
                        break
                elif have != want:
                    ok = False
                    break
            if ok:
                out.append(rec)
        return out

    def by_case_model(self) -> dict[tuple[str, str], dict[str, TrialRecord]]:
        """``(case, model) -> {representation: record}`` -- one table cell per arm."""
        out: dict[tuple[str, str], dict[str, TrialRecord]] = {}
        for rec in self.records:
            out.setdefault((rec.case, rec.model), {})[rec.representation] = rec
        return out
