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
from entropy42.registry import AUTO_CANDIDATES, FORMATS, FormatSpec, get_spec
from entropy42.tokenizers import TokenCounter, get_counter

DEFAULT_TOKENIZER = "cl100k"

#: Detected v0.1.0 grammar -> the public format name whose historical decoder handles it.
_V1_GRAMMAR_FORMATS = {"csv-v1": "csv", "offu_v2-v1": "offu_v2"}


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
    legend_tokens:
        Token count of the legend alone (``0`` for every tabular codec; kept explicit so
        callers never have to subtract).
    full_prompt_tokens:
        The complete model-ready prompt including its legend, whichever ``question`` was
        supplied. This is the only count comparable across representations: the selector
        minimises it.
    measured:
        ``False`` when the counts came from the conservative surrogate tokenizer rather
        than a real encoding; a surrogate count must never be reported as measured.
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
    legend_tokens: int = 0
    full_prompt_tokens: int = 0
    measured: bool = True
    question: str | None = field(default=None, compare=False)

    def to_dict(self) -> dict[str, Any]:
        """Machine-readable form (used by the CLI ``--json`` mode)."""
        return {
            "format": self.format,
            "payload": self.payload,
            "legend": self.legend,
            "input_tokens": self.input_tokens,
            "payload_tokens": self.payload_tokens,
            "legend_tokens": self.legend_tokens,
            "full_prompt_tokens": self.full_prompt_tokens,
            "measured": self.measured,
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
    except Exception as exc:
        import os

        if os.environ.get("ENTROPY42_ALLOW_SURROGATE") == "1":
            # Explicit opt-in (browser sandbox): the counts are labelled surrogate.
            from entropy42.tokenizers import surrogate_counter

            return surrogate_counter(tokenizer)
        raise UnsupportedInputError(
            f"tokenizer {tokenizer!r} is not available (tiktoken could not load it): {exc}. "
            "Install it with `pip install 'entropy42[tokens]'`, or set "
            "ENTROPY42_ALLOW_SURROGATE=1 to use the labelled character heuristic instead."
        ) from exc


def _resolve_or_none(tokenizer: str) -> TokenCounter | None:
    """The counter, or ``None`` when tiktoken and no surrogate opt-in is available."""
    try:
        return get_counter(tokenizer)
    except Exception:
        import os

        if os.environ.get("ENTROPY42_ALLOW_SURROGATE") == "1":
            from entropy42.tokenizers import surrogate_counter

            return surrogate_counter(tokenizer)
        return None


def _validate_source(data: Any) -> Any:
    """Reject input that is not JSON-serialisable, with a clear message.

    Non-finite floats are refused explicitly: ``json.dumps`` accepts ``NaN``/``Infinity`` by
    default and no representation here promises to round-trip them.
    """
    _reject_non_finite(data)
    try:
        json.dumps(data, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise UnsupportedInputError(
            f"input is not JSON-serialisable ({exc}); Entropy42 encodes JSON-compatible "
            "data (flat tables of dict rows, or JSON-serialisable objects)"
        ) from exc
    _reject_non_string_keys(data)
    return data


def _reject_non_finite(data: Any, path: str = "data") -> None:
    """Refuse NaN and +/-infinity anywhere in the document, before any codec sees it."""
    import math as _math

    if isinstance(data, float) and not _math.isfinite(data):
        raise UnsupportedInputError(
            f"{path} is {data!r}; non-finite numbers are not supported because no lossless "
            "representation here promises to round-trip them"
        )
    if isinstance(data, dict):
        for k, v in data.items():
            _reject_non_finite(v, f"{path}[{k!r}]")
    elif isinstance(data, list):
        for i, v in enumerate(data):
            _reject_non_finite(v, f"{path}[{i}]")


def _reject_non_string_keys(data: Any, path: str = "data") -> None:
    """Reject objects with non-string keys.

    JSON object keys are always strings, so a payload like ``{1: "a"}`` would silently
    decode as ``{"1": "a"}`` -- a lossy transform. Entropy42 refuses such input instead of
    returning something that does not round-trip.
    """
    if isinstance(data, dict):
        for key, value in data.items():
            if not isinstance(key, str):
                raise UnsupportedInputError(
                    f"{path} has a non-string key {key!r} ({type(key).__name__}); JSON object "
                    "keys are always strings, so this input cannot round-trip exactly. "
                    "Convert the keys to strings first."
                )
            _reject_non_string_keys(value, f"{path}[{key!r}]")
    elif isinstance(data, list):
        for i, value in enumerate(data):
            _reject_non_string_keys(value, f"{path}[{i}]")


def _check_experimental(spec: FormatSpec, allow_experimental: bool) -> None:
    """Refuse an experimental format unless the caller explicitly opted in."""
    if spec.experimental and not allow_experimental:
        raise FormatError(
            f"format {spec.name!r} is experimental (a research artifact, not a stable "
            "public format); pass allow_experimental=True to use it"
        )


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
    """True iff decoding ``encoded.payload`` reproduces ``data`` with identical types.

    Uses :func:`entropy42.exact.strict_equal`, not ``==``: ``True == 1`` and ``1 == 1.0``,
    so plain equality cannot certify a lossless transform.
    """
    from entropy42.exact import strict_equal

    try:
        return strict_equal(codec.decode(encoded.payload), data)
    except Exception:
        return False


def _require_round_trip(codec: Codec, data: Any, encoded: EncodeResult, name: str) -> None:
    """Refuse to return a payload that does not reconstruct the input exactly."""
    from entropy42.exact import first_difference

    try:
        decoded = codec.decode(encoded.payload)
    except Exception as exc:
        raise DecodeError(f"{name}: cannot decode its own payload ({exc})") from exc
    if not _round_trips(codec, data, encoded):
        raise DecodeError(
            f"{name} does not reconstruct the input exactly: {first_difference(decoded, data)}"
        )


def _prompt_tokens(counter: TokenCounter, payload: str, legend: str, question: str | None) -> int:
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
    allow_experimental: bool = False,
) -> Result:
    """Encode ``data`` with an explicit codec and measure its prompt cost.

    Parameters
    ----------
    data:
        A flat table (``list[dict]``) or any JSON-serialisable object.
    format:
        Public format name. ``"csv"``, ``"offu_v2"``, ``"json"`` are stable; ``"cic"``,
        ``"offu_v3"``, ``"delta"``, ``"dict"``, ``"rle"``, ``"compact"`` are experimental
        research artifacts and need ``allow_experimental=True``.
    tokenizer:
        tiktoken encoding alias (default ``"cl100k"``).
    question:
        Optional question. When given, ``input_tokens`` counts the full assembled research
        prompt so the figure matches what a model would be billed.
    allow_experimental:
        Opt in to the experimental formats. Without it, asking for one raises
        ``FormatError`` rather than silently producing a research artifact.

    Raises
    ------
    UnsupportedInputError
        If ``data`` is not JSON-serialisable, or the format cannot represent it.
    FormatError
        If ``format`` is not an exposed format name, or is experimental and
        ``allow_experimental`` is false.
    """
    _validate_source(data)

    try:
        spec = get_spec(format)
    except ValueError as exc:
        raise FormatError(str(exc)) from exc

    _check_experimental(spec, allow_experimental)

    if not is_flat_table(data):
        # Non-tabular input can only go to a JSON-capable format.
        if spec.name != "json":
            raise UnsupportedInputError(
                f"format {spec.name!r} requires a flat table of dict rows; only format='json' "
                "accepts nested or non-tabular documents"
            )

    # Encode and verify *before* a tokenizer is needed: decoding an existing payload must
    # not require a tokenizer, so an encode that cannot be priced still yields a valid,
    # verified payload and an explicit "token counts unavailable" result.
    codec = _make_codec(spec, None)
    try:
        encoded = codec.encode(data)
    except ValueError as exc:
        raise UnsupportedInputError(
            f"format {spec.name!r} cannot encode this input: {exc}"
        ) from exc
    _require_round_trip(codec, data, encoded, spec.name)
    counter = _resolve_or_none(tokenizer)
    selection = _single_selection(spec, encoded, counter, question)
    return _build_result(
        spec=spec,
        data=data,
        encoded=encoded,
        counter=counter,
        tokenizer=tokenizer,
        question=question,
        selection=selection,
    )


def decompress(payload: str, *, format: str | None = None) -> Any:
    """Decode a payload produced by :func:`compress` (or the CLI) back to its source.

    ``format=None`` auto-detects from the payload's header, including the v0.1.0 grammars
    (``@v2 ...`` and ``col:type`` typed CSV), so payloads written by older releases still
    decode. An explicit ``format`` names the grammar to decode as; a payload that is a
    v0.1.0 document of that same grammar (``csv`` or ``offu_v2``) is decoded with its
    historical decoder rather than refused. A payload of a *different* grammar is left to
    that grammar's decoder, which reports the mismatch itself.

    Experimental formats are accepted here: the format is named explicitly by the caller,
    and decoding an existing payload selects nothing on the caller's behalf.

    Raises
    ------
    FormatError
        If ``format`` is not an exposed format name.
    DecodeError
        If the payload is malformed for ``format`` and cannot be reconstructed.
    """
    from entropy42.codecs import historical

    if not isinstance(payload, str):
        raise DecodeError(f"payload must be a string, got {type(payload).__name__}")

    detected = historical.detect_format(payload)
    # The v0.1.0 grammars are decoded by their historical decoders whether the format was
    # detected or named: an explicit ``format="csv"`` / ``format="offu_v2"`` must accept a
    # payload an older release wrote for that same grammar.
    v1_format = _V1_GRAMMAR_FORMATS.get(detected)
    if v1_format is not None and format in (None, v1_format):
        try:
            return historical.decode_historical(payload.rstrip("\n"))
        except Exception as exc:
            raise DecodeError(f"could not decode a v0.1.0 payload: {exc}") from exc
    if format is None:
        if detected == "csv-v2":
            format = "csv"
        elif detected == "offu_v2-v2":
            format = "offu_v2"
        elif detected == "json":
            format = "json"
        else:
            raise FormatError(
                "could not detect this payload's format from its header; "
                "pass format= explicitly"
            )

    try:
        spec = get_spec(format)
    except ValueError as exc:
        raise FormatError(str(exc)) from exc

    # Decoding never needs a tokenizer: the codecs' decode paths take no counter.
    codec = _make_codec(spec, None)
    try:
        return codec.decode(payload.rstrip("\n"))
    except Exception as exc:
        raise DecodeError(f"could not decode payload as {spec.name!r}: {exc}") from exc


def optimize(
    data: Any,
    *,
    format: str = "auto",
    tokenizer: str = DEFAULT_TOKENIZER,
    question: str | None = None,
    allow_experimental: bool = False,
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
        If ``format`` is not ``"auto"`` or an exposed format name, or is experimental and
        ``allow_experimental`` is false.
    """
    counter = _resolve_counter(tokenizer)
    _validate_source(data)

    if format != "auto":
        return compress(
            data,
            format=format,
            tokenizer=tokenizer,
            question=question,
            allow_experimental=allow_experimental,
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
                {"format": name, "available": False, "reason": "codec refused this input"}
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
            "refuses to return a lossy representation"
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
        raise UnsupportedInputError("compare requires a flat table of dict rows")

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
    counter: TokenCounter | None,
    question: str | None,
) -> dict[str, Any]:
    if counter is None:
        cells = {"format": spec.name, "available": True, "tokens": "unavailable"}
    else:
        cells = {
            "format": spec.name,
            "available": True,
            "payload_tokens": counter.count(encoded.payload),
            "prompt_tokens": _prompt_tokens(counter, encoded.payload, encoded.legend, question),
        }
    return {
        "strategy": "explicit",
        "question": question,
        "candidates": [cells],
        "winner": spec.name,
        "reason": f"explicit format {spec.name!r} requested",
    }


def _build_result(
    *,
    spec: FormatSpec,
    data: Any,
    encoded: EncodeResult,
    counter: TokenCounter | None,
    tokenizer: str,
    question: str | None,
    selection: dict[str, Any],
    source_tokens: int | None = None,
) -> Result:
    if counter is None:
        payload_tokens = legend_tokens = input_tokens = 0
        source_tokens = 0
        ratio = 0.0
        measured = False
    else:
        payload_tokens = counter.count(encoded.payload)
        legend_tokens = counter.count(encoded.legend) if encoded.legend else 0
        input_tokens = _prompt_tokens(counter, encoded.payload, encoded.legend, question)
        if source_tokens is None:
            source_tokens = counter.count(MinifiedJSON().encode(data).payload)
        ratio = source_tokens / input_tokens if input_tokens else 0.0
        measured = getattr(counter, "measured", True)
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
        legend_tokens=legend_tokens,
        full_prompt_tokens=input_tokens,
        measured=measured,
        question=question,
    )
