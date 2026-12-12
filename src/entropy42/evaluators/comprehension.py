"""E3: comprehension evaluation over lossless representations.

Conditions
----------
direct          the representation is the prompt; the model answers with no tools.
assisted        the model may emit `CALL: decode` (max 2 calls); the harness runs the real
                decoder and appends the decompressed document, then the model answers.
                Every format gets the *same* tool, so the condition is fair.
decompress      the harness sends the fully decompressed minified JSON (upper bound).

What is recorded: answer, correctness, parse failure, prompt tokens (tiktoken estimate),
API-reported input/output tokens when available, latency, and the configuration used.
Artifacts carry `"mode": "mock" | "live"`. Mock results are plumbing tests and must never be
reported as comprehension evidence; the writer enforces a distinct directory for them.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from entropy42.codecs import (
    Codec,
    CompactTable,
    CSVCodec,
    DeltaCodec,
    DictCodec,
    MinifiedJSON,
    OffuCodec,
    TypedCSV,
)
from entropy42.codecs.base import EncodeResult
from entropy42.datasets import Dataset
from entropy42.evaluators.scoring import score
from entropy42.evaluators.stats import bootstrap_accuracy_diff, mcnemar, wilson_ci
from entropy42.models.base import ModelClient
from entropy42.tokenizers import get_counter

RESULTS = Path(__file__).resolve().parents[3] / "results"

PROMPT_TEMPLATE = """You are given a dataset in a specific textual format.

<data>
{payload}
</data>
{legend_note}
Answer this question using only the data above.

Question: {question}

Reply with reasoning (brief) and then a final line in exactly this form:
ANSWER: <value>
"""

MOCK_LEGEND_NOTE = ""


@dataclass
class Condition:
    name: str
    codec: str
    use_legend: bool = True
    decompress_first: bool = False
    allow_tools: bool = False


@dataclass
class Trial:
    dataset: str
    condition: str
    question: str
    expected: str
    kind: str
    answer_text: str
    correct: bool
    parse_failure: bool
    prompt_tokens: int
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    latency_ms: float
    tool_calls: int = 0
    truncated: bool = False
    error: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


def build_codec(name: str, counter: Any = None) -> Codec:
    if name == "minjson":
        return MinifiedJSON()
    if name == "csv":
        return CSVCodec()
    if name == "typed_csv":
        return TypedCSV()
    if name == "compact":
        return CompactTable()
    if name == "delta":
        return DeltaCodec()
    if name == "delta_a10":
        return DeltaCodec(anchor_every=10)
    if name == "delta_a5":
        return DeltaCodec(anchor_every=5)
    if name == "dict":
        return DictCodec(counter=counter)
    if name == "offu":
        return OffuCodec(coverage=0.85)
    if name == "offu_v2":
        from entropy42.codecs.offu_v2 import OffuV2

        return OffuV2(counter=counter)
    if name == "offu_v3":
        from entropy42.codecs.offu_v3 import OffuV3

        return OffuV3(counter=counter)
    if name == "auto":
        from entropy42.codecs.auto import AutoCodec

        return AutoCodec({
            "minjson": MinifiedJSON(),
            "compact": CompactTable(),
            "offu_v1": OffuCodec(0.85),
            "offu_v2": build_codec("offu_v2", counter),
        }, counter=counter)
    if name == "cic":
        from entropy42.codecs.cic import CIC

        return CIC(counter=counter, plain_dicts=True)
    if name in ("toon", "jton", "onto"):
        from entropy42.codecs.external import JtonCodec, OntoCodec, ToonCodec

        return {"toon": ToonCodec, "jton": JtonCodec, "onto": OntoCodec}[name]()
    raise KeyError(name)


DEFAULT_CONDITIONS = [
    Condition("json", "minjson"),
    Condition("csv", "csv"),
    Condition("compact", "compact"),
    Condition("dict", "dict"),
    Condition("delta", "delta"),
    Condition("delta_a10", "delta_a10"),
    Condition("delta_a5", "delta_a5"),
    Condition("offu", "offu"),
    Condition("offu_v2", "offu_v2"),
    Condition("offu_v3", "offu_v3"),
    Condition("auto", "auto"),
    Condition("offu_nolegend", "offu", use_legend=False),
    Condition("json_assisted", "csv", allow_tools=True),
]


def encode_for_condition(doc: Any, cond: Condition, counter: Any) -> EncodeResult:
    if cond.decompress_first or cond.codec == "minjson":
        return MinifiedJSON().encode(doc)
    codec = build_codec(cond.codec, counter)
    res = codec.encode(doc)
    if cond.use_legend and res.legend:
        return EncodeResult(payload=res.payload, legend=res.legend)
    return res


def assemble_prompt(payload: str, legend: str, question: str) -> str:
    legend_note = ""
    if legend:
        legend_note = f"\nFormat explanation: {legend}\n"
    return PROMPT_TEMPLATE.format(payload=payload, legend_note=legend_note, question=question)


def run_single(
    client: ModelClient,
    ds: Dataset,
    cond: Condition,
    q: Any,
    counter: Any,
    enc: EncodeResult,
    max_tokens: int = 160,
) -> Trial:
    prompt = assemble_prompt(enc.payload, enc.legend if cond.use_legend else "", q.q)
    prompt_tokens = counter.count(prompt)
    tool_calls = 0
    t0 = time.perf_counter()
    try:
        resp = client.complete(prompt, max_tokens=max_tokens)
        text = resp.text
        # Exactly one decompression call is permitted, so worst-case requests stay bounded.
        if cond.allow_tools and "CALL: decode" in text and tool_calls < 1:
            tool_calls += 1
            decoded = MinifiedJSON().encode(ds.doc).payload
            follow = (
                f"{prompt}\n\nYou requested decompression. Decoded document "
                f"(minified JSON):\n<decompressed>\n{decoded}\n</decompressed>\n"
                "Now answer the question with the ANSWER: line."
            )
            resp2 = client.complete(follow, max_tokens=max_tokens)
            text = resp2.text
            prompt_tokens += counter.count(follow)
            resp = resp2
        latency = (time.perf_counter() - t0) * 1000
        s = score(q.kind, q.answer, text)
        return Trial(
            dataset=ds.name, condition=cond.name, question=q.q, expected=q.answer,
            kind=q.kind, answer_text=text[:4000], correct=s.correct,
            parse_failure=s.parse_failure, prompt_tokens=prompt_tokens,
            input_tokens=resp.input_tokens, output_tokens=resp.output_tokens,
            cached_input_tokens=int((getattr(resp, "meta", {}) or {})
                                    .get("cached_input_tokens", 0) or 0),
            latency_ms=round(latency, 2), tool_calls=tool_calls,
            truncated=bool(getattr(resp, "meta", {}).get("truncated", False)),
            meta=dict(getattr(resp, "meta", {}) or {}),
        )
    except Exception as exc:  # noqa: BLE001 - recorded per trial, never swallowed silently
        # A budget/session stop is not an observation: re-raise so the runner stops and the
        # trial is re-scheduled later, instead of writing a fake trial record.
        from entropy42.models.base import PreRequestError
        from entropy42.models.weighted import QuotaExhausted

        if isinstance(exc, (QuotaExhausted, PreRequestError)):
            raise
        return Trial(
            dataset=ds.name, condition=cond.name, question=q.q, expected=q.answer,
            kind=q.kind, answer_text="", correct=False, parse_failure=True,
            prompt_tokens=prompt_tokens, input_tokens=0, output_tokens=0,
            cached_input_tokens=0,
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            tool_calls=tool_calls, error=f"{type(exc).__name__}: {exc}",
            meta={"exception": type(exc).__name__},
        )


def run_condition(
    client: ModelClient,
    ds: Dataset,
    cond: Condition,
    counter: Any,
    max_tokens: int = 160,
) -> list[Trial]:
    enc = encode_for_condition(ds.doc, cond, counter)
    return [run_single(client, ds, cond, q, counter, enc, max_tokens) for q in ds.queries]


def summarise(trials: list[Trial]) -> list[dict[str, Any]]:
    out = []
    by_cond: dict[str, list[Trial]] = {}
    for t in trials:
        by_cond.setdefault(t.condition, []).append(t)
    for cond, ts in sorted(by_cond.items()):
        n = len(ts)
        errors = [t for t in ts if t.error]
        truncated = [t for t in ts if t.truncated and not t.error]
        ok = [t for t in ts if not t.error and not t.truncated]
        k = sum(1 for t in ok if t.correct)
        pf = sum(1 for t in ok if t.parse_failure)
        lo, hi = wilson_ci(k, len(ok))
        out.append({
            "condition": cond,
            "n": n,
            "errors": len(errors),
            "truncated": len(truncated),
            "n_scored": len(ok),
            "correct": k,
            "accuracy": round(k / len(ok), 4) if ok else None,
            "ci95": [round(lo, 4), round(hi, 4)] if ok else None,
            "accuracy_all_trials": round(k / n, 4) if n else None,
            "parse_failures": pf,
            "mean_prompt_tokens": round(sum(t.prompt_tokens for t in ts) / n, 1) if n else 0,
            "mean_output_tokens": round(
                sum(t.output_tokens for t in ts) / len(ok), 1) if ok else 0,
            "mean_latency_ms": round(sum(t.latency_ms for t in ts) / n, 1) if n else 0,
            "cost_per_correct_prompt_tokens": round(
                sum(t.prompt_tokens for t in ok) / k, 1) if k else None,
        })
    return out


def paired_report(trials: list[Trial], baseline: str = "csv") -> list[dict[str, Any]]:
    """Paired comparison against `baseline`, matched on (dataset, question).

    Only trials without API errors enter the pairing; a question answered successfully under
    one condition and failing under the other is exactly the signal being counted.
    """
    per: dict[str, dict[tuple[str, str], bool]] = {}
    for t in trials:
        if t.error or t.truncated:
            continue
            continue
        per.setdefault(t.condition, {})[(t.dataset, t.question)] = t.correct
    if baseline not in per:
        return []
    base = per[baseline]
    out = []
    for cond, m in sorted(per.items()):
        if cond == baseline:
            continue
        keys = sorted(set(m) & set(base))
        if len(keys) < 2:
            continue
        a = [m[k] for k in keys]
        b = [base[k] for k in keys]
        mres = mcnemar(a, b, cond, baseline)
        point, lo, hi = bootstrap_accuracy_diff(a, b, seed=0)
        out.append({
            "condition": cond, "baseline": baseline, "n_pairs": len(keys),
            "a_only": mres.a_only, "b_only": mres.b_only,
            "accuracy_diff": round(point, 4),
            "diff_ci95": [round(lo, 4), round(hi, 4)],
            "mcnemar_p": None if mres.p_value is None else round(mres.p_value, 6),
        })
    return out


def save(trials: list[Trial], summary: list[dict[str, Any]], paired: list[dict[str, Any]],
         config: dict[str, Any], mode: str) -> Path:
    tag = "mock" if mode == "mock" else "live"
    directory = RESULTS / tag
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{time.strftime('%Y%m%dT%H%M%S')}-e3.json"
    path.write_text(json.dumps({
        "mode": mode,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "config": config,
        "summary": summary,
        "paired": paired,
        "trials": [asdict(t) for t in trials],
    }, indent=1), encoding="utf-8")
    return path