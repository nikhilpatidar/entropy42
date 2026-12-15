"""E3: comprehension evaluation over lossless representations.

Conditions
----------
direct          the representation is the prompt; the model answers with no tools.
assisted        the model may emit `CALL: decode` (max 2 calls); the harness runs the real
                decoder and appends the decompressed document, then the model answers.
                Every format gets the *same* tool, so the condition is fair.
decompress      the harness sends the fully decompressed minified JSON (upper bound).

What is recorded: answer, correctness, parse failure, prompt tokens (tiktoken estimate),
API-reported input/output/cached-input tokens when available, latency, and the configuration used.
Artifacts carry `"mode": "mock" | "live"`. Mock results are plumbing tests and must never be
reported as comprehension evidence; the writer enforces a distinct directory for them.

Accounting
----------

Money is spent per *attempt*, not per trial. A trial can consume several attempts -- the
tool-assisted condition always sends at least two, and a failed call is still a bill. The
trial row therefore carries the attempt count and the usage of the attempts that failed,
so the cost of a condition is what was actually spent on it. See
:mod:`entropy42.evaluators.economics` for the shared economics schema and
:func:`summarise` for the per-condition summary it produces.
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
from entropy42.evaluators.economics import (
    EVERY_TRIAL_PRICED_NOTE,
    RELATIVE_PRICING,
    Attempt,
    Pricing,
    TokenClasses,
    aggregate_attempts,
    economics_record,
)
from entropy42.evaluators.scoring import score
from entropy42.evaluators.stats import (
    bootstrap_accuracy_diff,
    holm_bonferroni,
    mcnemar,
    small_sample_caveat,
    wilson_ci,
)
from entropy42.models.base import ModelClient

RESULTS = Path(__file__).resolve().parents[3] / "results"

from entropy42.prompt import assemble_prompt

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
    # -- attempt accounting (v0.2.1). The fields above are the totals over the attempts
    # that produced an answer; the fields below are the attempts that did not.
    model: str = ""
    attempts: int = 1
    retries: int = 0
    failed_attempts: int = 0
    failed_input_tokens: int = 0
    failed_output_tokens: int = 0
    failed_cached_input_tokens: int = 0
    # False when a failed attempt burned tokens the harness never captured. The cost of
    # those attempts is unknown, so the cell is priced as a lower bound, not as zero.
    failed_usage_known: bool = True

    def trial_attempts(self) -> list[Attempt]:
        """The attempts this trial consumed, as economics attempts.

        The successful attempts are collapsed into one entry carrying their totals: the
        trial row does not keep them apart, and their sum is what was billed for them.
        """
        attempts: list[Attempt] = []
        if self.attempts - self.failed_attempts > 0:
            attempts.append(
                Attempt(
                    ok=True,
                    input_tokens=self.input_tokens,
                    output_tokens=self.output_tokens,
                    cached_input_tokens=self.cached_input_tokens,
                    usage_reported=not self.meta.get("usage_estimated", False),
                )
            )
        if self.failed_attempts:
            attempts.append(
                Attempt(
                    ok=False,
                    input_tokens=(self.failed_input_tokens if self.failed_usage_known else None),
                    output_tokens=(self.failed_output_tokens if self.failed_usage_known else None),
                    cached_input_tokens=(
                        self.failed_cached_input_tokens if self.failed_usage_known else None
                    ),
                    usage_reported=self.failed_usage_known,
                    error=self.error,
                )
            )
        return attempts

    def token_classes(self) -> TokenClasses:
        """The three priced token classes of this trial, over all of its attempts.

        A class that is genuinely unknown -- a failed attempt whose usage the harness
        never captured -- is ``None``, never ``0``.
        """
        tokens, _ = aggregate_attempts(self.trial_attempts())
        return tokens

    def economics(self, pricing: Pricing | None = None, model: str | None = None) -> dict[str, Any]:
        """The shared-schema economics record for this trial.

        The figure is on the every-trial-priced basis: the trial is charged at its own
        request, which includes a trial the harness served from its on-disk response cache
        (the cache returns the stored usage without a second call, and the trial still
        happened). That is the rankable basis; see ``docs/RESEARCH_INTEGRITY.md`` section 4.
        """
        pricing = pricing or RELATIVE_PRICING
        tokens = self.token_classes()
        record = economics_record(
            model=model if model is not None else self.model,
            pricing=pricing,
            tokens=tokens,
            correct_answers=1 if (self.correct and not self.truncated and not self.error) else 0,
            attempts=self.attempts,
            retries=self.retries,
            failed_attempts=self.failed_attempts,
            attempts_without_usage=0 if self.failed_usage_known else self.failed_attempts,
            label=self.condition,
        )
        record["basis"] = EVERY_TRIAL_PRICED_NOTE
        return record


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

        return AutoCodec(
            {
                "minjson": MinifiedJSON(),
                "compact": CompactTable(),
                "offu_v1": OffuCodec(0.85),
                "offu_v2": build_codec("offu_v2", counter),
            },
            counter=counter,
        )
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


def _usage_from_exception(exc: BaseException) -> tuple[int | None, int | None, int | None] | None:
    """The provider usage a failed attempt burned, if the client attached any.

    A request that reached the provider and then failed (a schema failure, a truncated
    body, a timeout) still costs money. The client may attach the usage it saw to the
    exception; when it does, the failed attempt is priced. When it does not, the usage is
    genuinely unknown and the trial says so rather than claiming zero.
    """
    usage = getattr(exc, "usage", None)
    if usage is None:
        response = getattr(exc, "response", None)
        usage = getattr(response, "usage", None) if response is not None else None
    if usage is None:
        return None
    if isinstance(usage, dict):
        return (
            usage.get("input_tokens"),
            usage.get("output_tokens"),
            usage.get("cached_input_tokens"),
        )
    return (
        getattr(usage, "input_tokens", None),
        getattr(usage, "output_tokens", None),
        getattr(usage, "cached_input_tokens", None),
    )


def _client_retries(client: Any) -> int:
    """How many retries the *client* has made so far.

    The transport retries live inside the adapter (``MAX_ATTEMPTS``), so the evaluator
    cannot see them directly; the client's ledger counts them, and the difference across
    one call is the number of retries this trial consumed. Those retries are separate
    bills and are attributed separately from the attempt that produced the answer.
    """
    ledger = getattr(client, "ledger", None)
    usage = getattr(ledger, "usage", None)
    try:
        return int(getattr(usage, "retries", 0) or 0)
    except (TypeError, ValueError):
        return 0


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
    # Every attempt this trial consumes is billed, so they are counted as they happen.
    attempts = 0
    failures = 0
    input_tokens = 0
    output_tokens = 0
    cached_input_tokens = 0
    failed_input = 0
    failed_output = 0
    failed_cached = 0
    failed_usage_known = True
    model = getattr(client, "name", "")
    retries_before = _client_retries(client)
    try:
        resp = client.complete(prompt, max_tokens=max_tokens)
        attempts += 1
        input_tokens += int(resp.input_tokens or 0)
        output_tokens += int(resp.output_tokens or 0)
        cached_input_tokens += int(
            (getattr(resp, "meta", {}) or {}).get("cached_input_tokens", 0) or 0
        )
        model = resp.model or model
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
            attempts += 1
            # The follow-up is a second bill: the provider charged for the whole follow
            # prompt, so its usage is added to the first call's, never replaces it.
            input_tokens += int(resp2.input_tokens or 0)
            output_tokens += int(resp2.output_tokens or 0)
            cached_input_tokens += int(
                (getattr(resp2, "meta", {}) or {}).get("cached_input_tokens", 0) or 0
            )
            model = resp2.model or model
            text = resp2.text
            prompt_tokens += counter.count(follow)
        latency = (time.perf_counter() - t0) * 1000
        s = score(q.kind, q.answer, text)
        return Trial(
            dataset=ds.name,
            condition=cond.name,
            question=q.q,
            expected=q.answer,
            kind=q.kind,
            answer_text=text[:4000],
            correct=s.correct,
            parse_failure=s.parse_failure,
            prompt_tokens=prompt_tokens,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            latency_ms=round(latency, 2),
            tool_calls=tool_calls,
            truncated=bool(getattr(resp, "meta", {}).get("truncated", False)),
            meta=dict(getattr(resp, "meta", {}) or {}),
            model=model,
            attempts=attempts,
            retries=max(0, _client_retries(client) - retries_before),
            failed_attempts=failures,
            failed_input_tokens=failed_input,
            failed_output_tokens=failed_output,
            failed_cached_input_tokens=failed_cached,
            failed_usage_known=failed_usage_known,
        )
    except Exception as exc:
        # A budget/session stop is not an observation: re-raise so the runner stops and the
        # trial is re-scheduled later, instead of writing a fake trial record.
        from entropy42.models.base import PreRequestError
        from entropy42.models.weighted import QuotaExhausted

        if isinstance(exc, (QuotaExhausted, PreRequestError)):
            raise
        # The request was sent, so the attempt is billed whatever happened next. If the
        # client did not attach the usage, it is unknown -- not zero.
        failures += 1
        attempts += 1
        usage = _usage_from_exception(exc)
        if usage is None:
            failed_usage_known = False
        else:
            failed_input, failed_output, failed_cached = usage
            failed_input = int(failed_input or 0)
            failed_output = int(failed_output or 0)
            failed_cached = int(failed_cached or 0)
        return Trial(
            dataset=ds.name,
            condition=cond.name,
            question=q.q,
            expected=q.answer,
            kind=q.kind,
            answer_text="",
            correct=False,
            parse_failure=True,
            prompt_tokens=prompt_tokens,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            tool_calls=tool_calls,
            error=f"{type(exc).__name__}: {exc}",
            meta={"exception": type(exc).__name__},
            model=model,
            attempts=attempts,
            retries=max(0, _client_retries(client) - retries_before),
            failed_attempts=failures,
            failed_input_tokens=failed_input,
            failed_output_tokens=failed_output,
            failed_cached_input_tokens=failed_cached,
            failed_usage_known=failed_usage_known,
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


def summarise(
    trials: list[Trial],
    pricing: Pricing | None = None,
) -> list[dict[str, Any]]:
    """Per (model, condition) summary: accuracy, attempts and monetary cost.

    The economic headline is ``economics.cost_per_correct_answer``: the cost of **every**
    attempt the condition made, including the ones that failed and the retries, divided by
    the number of correct answers. A failed attempt cost money even though it scored zero,
    so it stays in the numerator.

    ``cost_per_correct_prompt_tokens`` is kept as a compatibility field. It is a
    tokenizer *estimate* of the prompt, not a bill, and it is not the metric to rank on.
    """
    pricing = pricing or RELATIVE_PRICING
    out = []
    by_cond: dict[tuple[str, str], list[Trial]] = {}
    for t in trials:
        by_cond.setdefault((t.model, t.condition), []).append(t)
    for (model, cond), ts in sorted(by_cond.items()):
        n = len(ts)
        errors = [t for t in ts if t.error]
        truncated = [t for t in ts if t.truncated and not t.error]
        ok = [t for t in ts if not t.error and not t.truncated]
        k = sum(1 for t in ok if t.correct)
        pf = sum(1 for t in ok if t.parse_failure)
        lo, hi = wilson_ci(k, len(ok))
        attempts: list[Attempt] = []
        for t in ts:
            attempts.extend(t.trial_attempts())
        tokens, totals = aggregate_attempts(attempts)
        n_correct_e2e = sum(1 for t in ts if t.correct and not t.truncated and not t.error)
        record = economics_record(
            model=model,
            pricing=pricing,
            tokens=tokens,
            correct_answers=n_correct_e2e,
            attempts=totals.attempts,
            retries=totals.retries,
            failed_attempts=totals.failures,
            attempts_without_usage=totals.attempts_without_usage,
            label=cond,
        )
        # Every attempt the condition made is charged at its own request, so the summary is
        # on the every-trial-priced basis: the rankable one.
        record["basis"] = EVERY_TRIAL_PRICED_NOTE
        out.append(
            {
                "condition": cond,
                "model": model,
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
                "mean_output_tokens": round(sum(t.output_tokens for t in ts) / n, 1) if n else 0,
                "mean_output_tokens_scored": round(sum(t.output_tokens for t in ok) / len(ok), 1)
                if ok
                else 0,
                "mean_latency_ms": round(sum(t.latency_ms for t in ts) / n, 1) if n else 0,
                # Compatibility field: a tokenizer estimate of the prompt per correct
                # answer. Not a bill, and not a ranking objective.
                "cost_per_correct_prompt_tokens": round(sum(t.prompt_tokens for t in ok) / k, 1)
                if k
                else None,
                "economics": record,
            }
        )
    return out


def _end_to_end_correct(trial: Trial) -> bool:
    """A trial counts as correct only if it answered, was not truncated and did not error."""
    return bool(trial.correct) and not trial.truncated and not trial.error


def paired_report(
    trials: list[Trial],
    baseline: str = "csv",
    *,
    cluster_by: str = "dataset",
    n_boot: int = 5000,
    seed: int = 0,
) -> list[dict[str, Any]]:
    """Paired comparison against `baseline`, matched on (dataset, question).

    Two corrections to the old behaviour, both of which changed the numbers:

    * **Failed trials stay in the pairing.** The old code dropped every errored or
      truncated trial from *both* arms, so the cases where a representation made the model
      fail were removed from the comparison -- the hardest cases disappeared and the
      failing arm's accuracy went up. The primary comparison here is end-to-end: every
      attempted pair is counted, and a trial that errored or was truncated counts as *not
      correct*, because that is what the condition delivered. The conditional figure (both
      arms completed) is reported alongside it, labelled, because it is a different
      question.
    * **The bootstrap resamples cases, not questions.** Several questions about the same
      table are correlated, so treating them as independent samples makes the interval
      too narrow. The clusters are the cases (one table), as the protocol requires.

    The p-values are adjusted for multiplicity across the arms in this report (Holm), so a
    report can say which comparisons survive a family-wise correction instead of quoting
    the raw p of the luckiest arm.
    """
    per: dict[str, dict[tuple[str, str], Trial]] = {}
    for t in trials:
        per.setdefault(t.condition, {})[(t.dataset, t.question)] = t
    if baseline not in per:
        return []
    base = per[baseline]
    rows: list[dict[str, Any]] = []
    for cond, m in sorted(per.items()):
        if cond == baseline:
            continue
        keys = sorted(set(m) & set(base))
        if len(keys) < 2:
            continue
        a = [_end_to_end_correct(m[k]) for k in keys]
        b = [_end_to_end_correct(base[k]) for k in keys]
        cluster_by_key = {k: str(getattr(m[k], cluster_by, m[k].dataset)) for k in keys}
        clusters = [cluster_by_key[k] for k in keys]
        mres = mcnemar(a, b, cond, baseline)
        point, lo, hi = bootstrap_accuracy_diff(a, b, n_boot=n_boot, seed=seed, clusters=clusters)
        both_completed = [
            k
            for k in keys
            if not (m[k].error or m[k].truncated) and not (base[k].error or base[k].truncated)
        ]
        cond_point = None
        cond_ci = None
        if len(both_completed) >= 2:
            ca = [_end_to_end_correct(m[k]) for k in both_completed]
            cb = [_end_to_end_correct(base[k]) for k in both_completed]
            cond_point, clo, chi = bootstrap_accuracy_diff(
                ca, cb, n_boot=n_boot, seed=seed, clusters=[cluster_by_key[k] for k in both_completed]
            )
            cond_ci = [round(clo, 4), round(chi, 4)]
        rows.append(
            {
                "condition": cond,
                "baseline": baseline,
                "n_pairs": len(keys),
                "n_cases": len(set(clusters)),
                "n_completed_pairs": len(both_completed),
                "a_only": mres.a_only,
                "b_only": mres.b_only,
                "n_discordant": mres.n_discordant,
                "errors_a": sum(1 for k in keys if m[k].error),
                "errors_b": sum(1 for k in keys if base[k].error),
                "truncated_a": sum(1 for k in keys if m[k].truncated and not m[k].error),
                "truncated_b": sum(1 for k in keys if base[k].truncated and not base[k].error),
                "accuracy_diff": round(point, 4),
                "diff_ci95": [round(lo, 4), round(hi, 4)],
                "accuracy_diff_conditional": None if cond_point is None else round(cond_point, 4),
                "diff_ci95_conditional": cond_ci,
                "mcnemar_p": None if mres.p_value is None else round(mres.p_value, 6),
                "cluster_bootstrap": {
                    "unit": cluster_by,
                    "resamples": n_boot,
                    "seed": seed,
                },
                "caveat": small_sample_caveat(len(keys), mres.n_discordant),
            }
        )
    adjusted = holm_bonferroni([r["mcnemar_p"] for r in rows])
    for row, p_adj in zip(rows, adjusted, strict=True):
        row["mcnemar_p_holm"] = None if p_adj is None else round(p_adj, 6)
        row["n_comparisons"] = len(rows)
    return rows


def save(
    trials: list[Trial],
    summary: list[dict[str, Any]],
    paired: list[dict[str, Any]],
    config: dict[str, Any],
    mode: str,
) -> Path:
    tag = "mock" if mode == "mock" else "live"
    directory = RESULTS / tag
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{time.strftime('%Y%m%dT%H%M%S')}-e3.json"
    path.write_text(
        json.dumps(
            {
                "mode": mode,
                "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "config": config,
                "summary": summary,
                "paired": paired,
                "trials": [asdict(t) for t in trials],
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    return path
