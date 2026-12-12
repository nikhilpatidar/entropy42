"""Public Entropy42 SDK: compress a structured dataset and measure its prompt cost.

``optimize`` chooses, for a flat table, the representation among {typed CSV, OFFU V2,
minified JSON} whose *full prompt* costs the fewest ``cl100k`` tokens while still
round-tripping exactly. ``compress`` encodes with an explicit codec; ``decompress``
decodes.

Token accounting
----------------
Two counts are reported per result:

* ``payload_tokens`` -- tokens of the payload alone (the codec's ``EncodeResult.payload``).
* ``prompt_tokens`` -- the count that matters. With a ``question`` it is the token count of
  the exact research prompt (:func:`entropy42.prompt.assemble_prompt`); without one it is
  ``payload + "\\n" + legend``. ``Result.input_tokens`` is whichever applies.

The selector **only** minimises prompt tokens. It has no reliability or accuracy model:
it cannot predict how well a model answers from a given representation, only how many
tokens that representation's prompt consumes. The docs and README say so plainly.

Determinism: given the same input, ``optimize`` always returns the same format, payload
and ``selection`` rationale. All codecs here are deterministic; ties are broken by the
stable candidate order (csv, offu_v2, json).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from entropy42.codecs.base import Codec, EncodeResult
from entropy42.codecs.tabular import is_flat_table
from entropy42.codecs.tabular_codecs import MinifiedJSON
from entropy42.errors import DecodeError, FormatError, UnsupportedInputError
from entropy42.prompt import assemble_prompt
from entropy42.registry import AUTO_CANDIDATES, FormatSpec, FORMATS, get_spec
from entropy42.tokenizers import TokenCounter, get_counter

DEFAULT_TOKENIZER = "cl100k"


@dataclass(frozen=True)
class Result:
    """The outcome of a compress/optimize call.

    Attributes
    ----------
    format:
        Public format name that produced ``payload`` (e.g. ``"offu_v2"``).
    payload:
        The self-contained representation, ready to place in a prompt.
    legend:
        Optional human-readable format explanation (empty for most tabular codecs).
    input_tokens:
        Prompt token count of this representation. With a ``question`` this is the token
        count of the assembled research prompt; otherwise ``payload + "\\n" + legend``.
    payload_tokens:
        Token count of ``payload`` alone.
    source_tokens:
        Token count of the minified JSON of the original data -- the fair baseline every
        ratio is measured against.
    ratio:
        ``source_tokens / input_tokens`` (``> 1`` means the representation is cheaper than
        the JSON baseline).
    selection:
        Per-candidate token counts and the reason the winner was chosen. Populated by
        ``optimize`` and ``compare``; for an explicit ``compress`` it records the single
        candidate that was encoded.
    experimental:
        ``True`` when ``format`` is a research artifact exposed behind an explicit name.
    tokenizer:
        The tokenizer alias used for every count in this result.
    """

    format: str
    payload: str
    legend: str
    input_tokens: int
    payload_tokens: int
    source_tokens: int
    ratio: float
    selection: dict[str, Any]
    experimental: bool
    tokenizer: str
    question: str | None = field(default=None, compare=False)

    def to_dict(self) -> dict[str, Any]:
        """Machine-readable form (used by the CLI ``--json`` mode)."""
        return {
            "format": self.format,
            "payload": self.payload,
            "legend": self.legend,
            "input_tokens": self.input_tokens,
            "payload_tokens": self.payload_tokens,
            "source_tokens": self.source_tokens,
            "ratio": self.ratio,
            "selection": self.selection,
            "experimental": self.experimental,
            "tokenizer": self.tokenizer,
            "question": self.question,
        }


# --------------------------------------------------------------------------- helpers


def _resolve_counter(tokenizer: str) -> TokenCounter:
    try:
        return get_counter(tokenizer)
    except Exception as exc:  # noqa: BLE001 -- surface a clean message, not a stack trace
        raise UnsupportedInputError(
            f"tokenizer {tokenizer!r} is not available (tiktoken could not load it): {exc}"
        ) from exc


def _validate_source(data: Any) -> Any:
    """Reject input that is not JSON-serialisable, with a clear message."""
    try:
        json.dumps(data, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise UnsupportedInputError(
            f"input is not JSON-serialisable ({exc}); Entropy42 encodes JSON-compatible "
            "data (flat tables of dict rows, or JSON-serialisable objects)"
        ) from exc
    return data


def _require_flat_table(data: Any) -> list[dict[str, Any]]:
    """Validate that ``data`` is a flat table of dict rows.

    A flat table is a non-empty ``list[dict]`` where every row has the same keys and every
    value is a JSON scalar. Nested rows (a dict whose values are lists/dicts) and non-dict
    documents are rejected: the tabular codecs cannot represent them and the selector would
    have to guess.
    """
    if not is_flat_table(data):
        raise UnsupportedInputError(
            "tabular formats require a flat table: a non-empty list of dict rows whose "
            "values are JSON scalars (str/int/float/bool/null) and whose rows share the "
            "same keys. Use format='json' for nested or non-tabular documents."
        )
    rows = data
    assert isinstance(rows, list)
    return rows


def _make_codec(spec: FormatSpec, counter: TokenCounter) -> Codec:
    # Codec factories that price themselves with a tokenizer receive the counter; ones
    # that do not ignore it.
    return spec.factory(counter)


def _encode(spec: FormatSpec, data: Any, counter: TokenCounter) -> EncodeResult:
    codec = _make_codec(spec, counter)
    try:
        return codec.encode(data)
    except ValueError as exc:
        # Codec refusals (e.g. OFFU V2 on mixed columns) become a typed SDK error.
        raise UnsupportedInputError(
            f"format {spec.name!r} cannot encode this input: {exc}"
        ) from exc


def _round_trips(codec: Codec, data: Any, encoded: EncodeResult) -> bool:
    """True iff decoding ``encoded.payload`` reproduces ``data`` exactly."""
    try:
        return codec.decode(encoded.payload) == data
    except Exception:  # noqa: BLE001 -- any decode failure means "not an exact round-trip"
        return False


def _prompt_tokens(
    counter: TokenCounter, payload: str, legend: str, question: str | None
) -> int:
    if question is not None:
        return counter.count(assemble_prompt(payload, legend, question))
    # No question: count the payload plus its legend, joined the way a prompt would place
    # them. This matches how a representation is presented once per prompt.
    if legend:
        return counter.count(payload + "\n" + legend)
    return counter.count(payload)


# --------------------------------------------------------------------------- public API


def compress(
    data: Any,
    *,
    format: str = "csv",
    tokenizer: str = DEFAULT_TOKENIZER,
    question: str | None = None,
    allow_experimental: bool = True,
) -> Result:
    """Encode ``data`` with an explicit codec and measure its prompt cost.

    Parameters
    ----------
    data:
        A flat table (``list[dict]``) or any JSON-serialisable object.
    format:
        Public format name. ``"csv"``, ``"offu_v2"``, ``"json"`` are stable; ``"cic"``,
        ``"offu_v3"``, ``"delta"``, ``"dict"``, ``"rle"``, ``"compact"`` are experimental
        and marked ``experimental=True`` on the result.
    tokenizer:
        tiktoken encoding alias (default ``"cl100k"``).
    question:
        Optional question. When given, ``input_tokens`` counts the full assembled research
        prompt so the figure matches what a model would be billed.
    allow_experimental:
        Present for symmetry with :func:`optimize`; experimental formats are always
        reachable by explicit name here.

    Raises
    ------
    UnsupportedInputError
        If ``data`` is not JSON-serialisable, or the format cannot represent it.
    FormatError
        If ``format`` is not an exposed format name.
    """
    counter = _resolve_counter(tokenizer)
    _validate_source(data)

    try:
        spec = get_spec(format)
    except ValueError as exc:
        raise FormatError(str(exc)) from exc

    if not is_flat_table(data):
        # Non-tabular input can only go to a JSON-capable format.
        if spec.name != "json":
            raise UnsupportedInputError(
                f"format {spec.name!r} requires a flat table of dict rows; only format='json' "
                "accepts nested or non-tabular documents"
            )

    encoded = _encode(spec, data, counter)
    return _build_result(
        spec=spec,
        data=data,
        encoded=encoded,
        counter=counter,
        tokenizer=tokenizer,
        question=question,
        selection=_single_selection(spec, encoded, counter, question),
    )


def decompress(payload: str, *, format: str) -> Any:
    """Decode a payload produced by :func:`compress` (or the CLI) back to its source.

    Raises
    ------
    FormatError
        If ``format`` is not an exposed format name.
    DecodeError
        If the payload is malformed for ``format`` and cannot be reconstructed.
    """
    try:
        spec = get_spec(format)
    except ValueError as exc:
        raise FormatError(str(exc)) from exc

    if not isinstance(payload, str):
        raise DecodeError(f"payload must be a string, got {type(payload).__name__}")

    codec = _make_codec(spec, get_counter(DEFAULT_TOKENIZER))
    try:
        return codec.decode(payload)
    except Exception as exc:  # noqa: BLE001 -- wrap any codec failure as a DecodeError
        raise DecodeError(
            f"could not decode payload as {spec.name!r}: {exc}"
        ) from exc


def optimize(
    data: Any,
    *,
    format: str = "auto",
    tokenizer: str = DEFAULT_TOKENIZER,
    question: str | None = None,
) -> Result:
    """Choose the representation whose full prompt costs the fewest tokens.

    With ``format="auto"`` (the default) the selector evaluates the stable candidates
    {typed CSV, OFFU V2, minified JSON}, keeps those that round-trip ``data`` exactly, and
    picks the one whose prompt token count (see :func:`_prompt_tokens`) is lowest. Ties
    break in the stable candidate order. An explicit ``format`` behaves like :func:`compress`
    and is recorded in ``selection``.

    The selector **only** minimises prompt tokens. It has no reliability or accuracy model
    and makes no claim about how well a model answers from the chosen representation.

    Raises
    ------
    UnsupportedInputError
        If ``data`` is not JSON-serialisable, or (for a flat-table candidate set) cannot be
        represented at all.
    FormatError
        If ``format`` is not ``"auto"`` or an exposed format name.
    """
    counter = _resolve_counter(tokenizer)
    _validate_source(data)

    if format != "auto":
        return compress(
            data,
            format=format,
            tokenizer=tokenizer,
            question=question,
        )

    if not is_flat_table(data):
        raise UnsupportedInputError(
            "the auto selector requires a flat table of dict rows (a non-empty list of "
            "dict rows with JSON-scalar values sharing the same keys). For nested or "
            "non-tabular documents, call optimize(data, format='json')."
        )

    source_tokens = counter.count(MinifiedJSON().encode(data).payload)

    candidates: list[dict[str, Any]] = []
    best: tuple[int, str, FormatSpec, EncodeResult] | None = None

    for name in AUTO_CANDIDATES:
        spec = FORMATS[name]
        codec = _make_codec(spec, counter)
        try:
            encoded = _encode(spec, data, counter)
        except UnsupportedInputError:
            candidates.append(
                {"format": name, "available": False,
                 "reason": "codec refused this input"}
            )
            continue

        exact = _round_trips(codec, data, encoded)
        payload_tokens = counter.count(encoded.payload)
        prompt_tokens = _prompt_tokens(counter, encoded.payload, encoded.legend, question)
        entry: dict[str, Any] = {
            "format": name,
            "available": True,
            "exact_round_trip": exact,
            "payload_tokens": payload_tokens,
            "prompt_tokens": prompt_tokens,
        }
        candidates.append(entry)
        if not exact:
            continue
        # Lowest prompt tokens wins; ties keep the earlier candidate (stable order).
        if best is None or prompt_tokens < best[0]:
            best = (prompt_tokens, name, spec, encoded)

    if best is None:
        raise UnsupportedInputError(
            "no candidate representation round-trips this input exactly; the auto selector "
            "refuses to return a lossy representation. Consider a specific format."
        )

    _prompt, winner_name, winner_spec, winner_encoded = best

    # Build a reason string from the ordered candidates that actually round-tripped.
    exact_candidates = [c for c in candidates if c.get("exact_round_trip")]
    ranked = sorted(exact_candidates, key=lambda c: c["prompt_tokens"])
    reason = (
        f"selected {winner_name}: lowest prompt tokens "
        f"({best[0]}) among {len(exact_candidates)} exact-round-trip candidates"
    )
    if len(ranked) > 1 and ranked[0]["prompt_tokens"] == ranked[1]["prompt_tokens"]:
        reason += " (tie broken by candidate order)"

    selection = {
        "strategy": "min-prompt-tokens-with-exact-round-trip",
        "question": question,
        "candidates": candidates,
        "winner": winner_name,
        "reason": reason,
        "note": (
            "The selector minimises prompt tokens only; it has no reliability/accuracy "
            "model and does not predict answer quality."
        ),
    }

    return _build_result(
        spec=winner_spec,
        data=data,
        encoded=winner_encoded,
        counter=counter,
        tokenizer=tokenizer,
        question=question,
        selection=selection,
        source_tokens=source_tokens,
    )


def compare(
    data: Any,
    *,
    tokenizer: str = DEFAULT_TOKENIZER,
    question: str | None = None,
) -> list[Result]:
    """Encode ``data`` with every stable candidate and return one :class:`Result` each.

    Useful for a side-by-side table. Results are returned in candidate order
    (csv, offu_v2, json); each carries its own token counts and round-trip status in
    ``selection``.
    """
    counter = _resolve_counter(tokenizer)
    _validate_source(data)
    if not is_flat_table(data):
        raise UnsupportedInputError(
            "compare requires a flat table of dict rows"
        )

    source_tokens = counter.count(MinifiedJSON().encode(data).payload)
    results: list[Result] = []
    for name in AUTO_CANDIDATES:
        spec = FORMATS[name]
        codec = _make_codec(spec, counter)
        try:
            encoded = _encode(spec, data, counter)
        except UnsupportedInputError as exc:
            # Record the failure inline rather than aborting the whole comparison.
            results.append(
                Result(
                    format=name,
                    payload="",
                    legend="",
                    input_tokens=0,
                    payload_tokens=0,
                    source_tokens=source_tokens,
                    ratio=0.0,
                    selection={
                        "format": name,
                        "available": False,
                        "reason": str(exc),
                    },
                    experimental=False,
                    tokenizer=tokenizer,
                    question=question,
                )
            )
            continue
        exact = _round_trips(codec, data, encoded)
        results.append(
            _build_result(
                spec=spec,
                data=data,
                encoded=encoded,
                counter=counter,
                tokenizer=tokenizer,
                question=question,
                selection={
                    "format": name,
                    "exact_round_trip": exact,
                    "reason": "round-trip exact" if exact else "round-trip NOT exact",
                },
                source_tokens=source_tokens,
            )
        )
    return results


# --------------------------------------------------------------------------- internals


def _single_selection(
    spec: FormatSpec,
    encoded: EncodeResult,
    counter: TokenCounter,
    question: str | None,
) -> dict[str, Any]:
    return {
        "strategy": "explicit",
        "question": question,
        "candidates": [
            {
                "format": spec.name,
                "available": True,
                "payload_tokens": counter.count(encoded.payload),
                "prompt_tokens": _prompt_tokens(
                    counter, encoded.payload, encoded.legend, question
                ),
            }
        ],
        "winner": spec.name,
        "reason": f"explicit format {spec.name!r} requested",
    }


def _build_result(
    *,
    spec: FormatSpec,
    data: Any,
    encoded: EncodeResult,
    counter: TokenCounter,
    tokenizer: str,
    question: str | None,
    selection: dict[str, Any],
    source_tokens: int | None = None,
) -> Result:
    payload_tokens = counter.count(encoded.payload)
    input_tokens = _prompt_tokens(counter, encoded.payload, encoded.legend, question)
    if source_tokens is None:
        source_tokens = counter.count(MinifiedJSON().encode(data).payload)
    ratio = source_tokens / input_tokens if input_tokens else 0.0
    return Result(
        format=spec.name,
        payload=encoded.payload,
        legend=encoded.legend,
        input_tokens=input_tokens,
        payload_tokens=payload_tokens,
        source_tokens=source_tokens,
        ratio=ratio,
        selection=selection,
        experimental=spec.experimental,
        tokenizer=tokenizer,
        question=question,
    )