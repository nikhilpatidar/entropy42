"""Backward-compatible decoding of v0.1.0 payloads (grammar v1).

v0.1.0 exposed three public formats -- typed CSV (:class:`~entropy42.codecs.tabular_codecs.TypedCSV`),
OFFU V2 (:class:`~entropy42.codecs.offu_v2.OffuV2`) and minified JSON. Grammar v2 replaced the
first two with strict, quoted, pipe-delimited equivalents marked ``@e42csv v=2`` and
``@e42v2 v=2``. A payload written by v0.1.0 is still on disk somewhere, and it must still
decode, so this module reads those payloads using the *historical* decoder implementations,
which are unchanged since v0.1.0.

Nothing here re-implements a v1 decoder: :func:`decode_historical` delegates to
``TypedCSV.decode`` and ``OffuV2.decode`` so that a v1 payload decodes exactly as it did
when it was written, including their quirks.

Grammar detection
-----------------
The header line alone decides::

    @v2 n=... cls=...        -> offu_v2-v1   (historical OFFU V2)
    @e42csv v=2 / @e42v2 v=2 -> csv-v2 / offu_v2-v2   (current grammar; refused here)
    {"a": 1} / [{"a": 1}]    -> json
    id:int,status:str        -> csv-v1 or offu_v2-v1   (see below)
    anything else            -> unknown

The bare ``col:type`` header is ambiguous, because v0.1.0's OFFU V2 encoder falls back to
:class:`~entropy42.codecs.tabular_codecs.CompactTable` whenever no column's defaulting pays
for itself -- which is the common case for small tables. CompactTable writes a *comma*-separated
type header over *pipe*-separated rows, so its first line is indistinguishable from a TypedCSV
header until the rows are read. :func:`detect_format` therefore disambiguates on the first body
row, which is cheap and exact: a TypedCSV row splits into exactly one cell per column on ``,``
while a CompactTable row splits on ``|``. Both spellings of a CompactTable table are reported
as ``offu_v2-v1``, because in v0.1.0 that is where they came from (the experimental ``compact``
format emits the same bytes and decodes identically).

Resource limits
---------------
The historical OFFU V2 decoder trusts its header: ``@v2 n=N`` makes it build ``N`` row dicts,
and an ``id=a..b`` line makes it materialise ``b - a + 1`` integers -- both before any row has
been read. A hostile or corrupt payload therefore has to be refused on its declared extents
*before* the decoder is called, which is what :func:`_check_declared_extent` does.
"""

from __future__ import annotations

import re
from typing import Any

from entropy42.codecs.offu_v2 import OffuV2
from entropy42.codecs.tabular import parse_typed_header_flags, split_row
from entropy42.codecs.tabular_codecs import TypedCSV
from entropy42.errors import Entropy42Error

__all__ = [
    "MAX_ROWS",
    "CSV_V1",
    "OFFU_V2_V1",
    "CSV_V2",
    "OFFU_V2_V2",
    "JSON",
    "UNKNOWN",
    "HISTORICAL_FORMATS",
    "NotHistoricalError",
    "HistoricalLimitError",
    "detect_format",
    "decode_historical",
]

# --------------------------------------------------------------------------- format names
CSV_V1 = "csv-v1"
OFFU_V2_V1 = "offu_v2-v1"
CSV_V2 = "csv-v2"
OFFU_V2_V2 = "offu_v2-v2"
JSON = "json"
UNKNOWN = "unknown"

#: Formats :func:`decode_historical` can read. The ``-v2`` names are the *current* grammar
#: and are refused here -- decode those with :func:`entropy42.decompress`.
HISTORICAL_FORMATS = frozenset({CSV_V1, OFFU_V2_V1})

# --------------------------------------------------------------------------- limits
#: Same cap as ``entropy42.codecs.tabular_v2.Limits.max_rows``: generous for prompt-sized
#: tables, tiny next to what a hostile header could ask for.
MAX_ROWS = 100_000

# --------------------------------------------------------------------------- markers
_V1_MARK = "@v2 "
_V2_MARKERS = {
    "@e42csv v=2 ": CSV_V2,
    "@e42v2 v=2 ": OFFU_V2_V2,
    "@e42row v=2 ": CSV_V2,
}
_ID_RANGE = re.compile(r"^id=(-?\d+)\.\.(-?\d+)$")


class NotHistoricalError(Entropy42Error):
    """The payload is not a v0.1.0 payload, so there is nothing to decode retroactively.

    Raised when the header names the current grammar (``@e42csv``/``@e42v2``), when it names
    something this module does not know, or when the payload is JSON -- which the caller
    decodes through the normal public path instead.
    """


class HistoricalLimitError(Entropy42Error):
    """A v1 payload declares more rows than :data:`MAX_ROWS` allows.

    Raised *before* the historical decoder is called, because that decoder allocates a row
    per declared row (and materialises the whole ``id=a..b`` range) without checking.
    """


# --------------------------------------------------------------------------- detection
def _split_typed_header(line: str, delim: str) -> int | None:
    """Number of columns the first line declares under ``delim``, or None if it is not one.

    Reuses the historical header parser, so what counts as a valid header is exactly what
    ``TypedCSV`` would accept -- no second opinion of the grammar lives here.
    """
    try:
        cols, _types, _flags = parse_typed_header_flags(line, delim)
    except ValueError:
        return None
    return len(cols) if cols else None


def _first_body_row(payload: str) -> str | None:
    lines = payload.split("\n")
    for line in lines[1:]:
        if line:
            return line
    return None


def _classify_bare_header(payload: str) -> str | None:
    """Typed-CSV vs. compact table, decided on the first body row.

    Returns None when the header is not a bare ``col:type`` list at all.
    """
    lines = payload.split("\n")
    head = lines[0]
    n_cols = _split_typed_header(head, ",")
    if n_cols is None:
        return None
    row = _first_body_row(payload)
    if row is None:
        # A header with no body is a valid empty TypedCSV payload; nothing contradicts it.
        return CSV_V1
    # A TypedCSV row has exactly one comma-separated cell per column. A CompactTable row
    # does not (its cells are pipe-separated), so this single test separates the two.
    if len(split_row(row, ",")) == n_cols:
        return CSV_V1
    return OFFU_V2_V1


def detect_format(payload: str) -> str:
    """Name the grammar ``payload`` is written in, without decoding it.

    Returns one of :data:`CSV_V1`, :data:`OFFU_V2_V1`, :data:`CSV_V2`, :data:`OFFU_V2_V2`,
    :data:`JSON` or :data:`UNKNOWN`. Detection is header-driven and never raises: an
    unrecognisable payload is :data:`UNKNOWN` rather than an error, so a caller can use this
    to route a payload and let the decoder produce the real failure.
    """
    if not isinstance(payload, str):
        return UNKNOWN
    stripped = payload.lstrip("\ufeff \t\r\n")
    if not stripped:
        return UNKNOWN

    for marker, name in _V2_MARKERS.items():
        if stripped.startswith(marker):
            return name
    if stripped.startswith(_V1_MARK):
        return OFFU_V2_V1
    # Minified JSON is the third v0.1.0 public format; it opens with a JSON container.
    if stripped[0] in "{[":
        return JSON

    head = stripped.split("\n", 1)[0]
    if head.startswith("@"):
        # A labelled compact table (`@name|col:type,...`) joins the label with `|` but keeps
        # the column list comma-separated, so the part after the label is still a comma header.
        if "|" in head and _split_typed_header(head.partition("|")[2], ",") is not None:
            return OFFU_V2_V1
        return UNKNOWN
    return _classify_bare_header(payload) or UNKNOWN


# --------------------------------------------------------------------------- limits
def _check_rows(n: int, source: str) -> None:
    if n > MAX_ROWS:
        raise HistoricalLimitError(
            f"v1 payload declares {n} {source}, above the {MAX_ROWS} limit; refusing before "
            "the historical decoder allocates a row per declared row"
        )


def _check_declared_extent(payload: str) -> None:
    """Refuse a v1 OFFU V2 payload whose declared extents would allocate too much.

    ``OffuV2.decode`` expands ``n=N`` into N row dicts and ``id=a..b`` into ``b - a + 1``
    integers, both from the header alone. Checking here is what makes ``@v2 n=100000000``
    a refusal instead of an out-of-memory kill.
    """
    lines = payload.split("\n")
    for part in lines[0][len(_V1_MARK) :].split(" "):
        if part.startswith("n="):
            _check_rows(int(part[2:]), "rows")
    for line in lines[1:]:
        if not line.startswith("id="):
            continue
        match = _ID_RANGE.match(line)
        if match:
            low, high = int(match.group(1)), int(match.group(2))
            _check_rows(abs(high - low) + 1, "values in an id range")


# --------------------------------------------------------------------------- decoding
def decode_historical(payload: str) -> Any:
    """Decode a v0.1.0 payload back to its source, using the historical v1 decoders.

    Parameters
    ----------
    payload:
        A payload as written by v0.1.0's ``compress``/``decompress``, with or without a
        trailing newline.

    Returns
    -------
    Any
        The reconstructed table (``list[dict]``) or JSON document.

    Raises
    ------
    NotHistoricalError
        The payload is not v1: it uses grammar v2, is JSON, or is unrecognisable.
    HistoricalLimitError
        The payload declares more than :data:`MAX_ROWS` rows or id-range values.
    ValueError
        The payload is v1 but malformed -- the historical decoder's own verdict.

    Notes
    -----
    Values come back exactly as v0.1.0 returned them, quirks included, because the v1
    decoders are unchanged: a ``null`` cell in a ``str`` column reads back as the *string*
    ``"null"``, and a ``float`` column reads back through ``repr``. This module does not
    "fix" those; correcting them would break payloads that already round-tripped.
    """
    if not isinstance(payload, str):
        raise NotHistoricalError(
            f"payload must be a string, got {type(payload).__name__}"
        )
    body = payload.rstrip("\n")
    fmt = detect_format(body)
    if fmt == CSV_V2 or fmt == OFFU_V2_V2:
        raise NotHistoricalError(
            f"{body.splitlines()[0][:24]!r}... is grammar v2, not a v0.1.0 payload; "
            "decode it with entropy42.decompress(payload, format=...)"
        )
    if fmt not in HISTORICAL_FORMATS:
        raise NotHistoricalError(
            f"payload does not look like a v0.1.0 payload (detected {fmt!r}); "
            "v1 covers typed CSV, OFFU V2 and minified JSON"
        )
    if fmt == OFFU_V2_V1:
        # The @v2 grammar trusts its header; the compact fallback does not expand anything.
        if body.startswith(_V1_MARK):
            _check_declared_extent(body)
    # OffuV2.decode already routes a non-@v2 payload to its compact-table fallback, so one
    # call covers both v1 OFFU V2 spellings with the historical implementation.
    codec = TypedCSV() if fmt == CSV_V1 else OffuV2()
    return codec.decode(body)
