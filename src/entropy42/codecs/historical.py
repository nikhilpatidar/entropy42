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
A v1 OFFU V2 header sizes the table: ``@v2 n=N`` builds ``N`` row dicts, an
``id=a..b`` line materialises ``b - a + 1`` integers, and each ``X col: a-b=v`` span writes
every index in ``[a, b]`` -- all before any body row is read. Two independent layers bound
that work:

* ``OffuV2.decode`` enforces :data:`MAX_ROWS` / :data:`MAX_CELLS` itself, using the very
  ``int()`` parse it is about to expand with, so no spelling a pre-parser happens to skip
  can make it allocate past the cap. This is the guarantee.
* :func:`_check_declared_extent` is a fast refusal in front of it: it reads the declarations
  with canonical-pattern matches and rejects an oversized one before the decoder is called,
  so a hostile payload fails before any decoding starts.

Because the decoder enforces the bound on its own parse, the two layers cannot disagree in
a way that permits over-allocation: a token the pre-check does not recognise is still
bounded when the decoder expands it.
"""

from __future__ import annotations

import re
from typing import Any

from entropy42.codecs.offu_v2 import (
    HISTORICAL_MAX_CELLS,
    HISTORICAL_MAX_ROWS,
    OffuV2,
)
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
MAX_ROWS = HISTORICAL_MAX_ROWS
#: Column and aggregate-cell caps, matching :class:`entropy42.codecs.tabular_v2.Limits`. The
#: v1 decoder allocates a dict per declared row and keeps every declared column in it, so
#: ``n=100000`` with 1,000 ``cls=`` columns is a 100-million-cell table even though the
#: payload is a few hundred bytes.
MAX_COLS = 1_000
MAX_CELLS = HISTORICAL_MAX_CELLS
#: Payload cap in characters, matching ``tabular_v2.Limits.max_payload_chars``.
MAX_PAYLOAD_CHARS = 64_000_000
#: A single ``X`` line may not name more spans than this (matching the strict codec).
MAX_EXCEPTION_SPANS = 100_000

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


#: A canonical, non-negative span key: ``7`` or ``3-9``. Anything else is left for the
#: decoder to reject with its own message; this pattern only extracts safe numeric bounds.
_X_SPAN = re.compile(r"^(0|[1-9][0-9]*)(?:-(0|[1-9][0-9]*))?$")


def _check_exception_line(line: str, rows: int | None) -> None:
    """Bound one ``X col: a-b=v ...`` line without parsing or expanding it.

    The v1 decoder applies every span by looping ``range(a, b + 1)``, so a span that ends far
    past the table is wasted work, and past ``rows`` it is an ``IndexError`` rather than a
    clean refusal. Spans are inspected for their numeric bounds only; malformed tokens are
    left for the decoder to reject with its own message.
    """
    _col, _, rest = line[2:].partition(":")
    parts = rest.split()
    if len(parts) > MAX_EXCEPTION_SPANS:
        raise HistoricalLimitError(
            f"v1 payload declares {len(parts)} exception spans, above the "
            f"{MAX_EXCEPTION_SPANS} limit"
        )
    for part in parts:
        rng = part.partition("=")[0]
        match = _X_SPAN.match(rng)
        if not match:
            continue
        lo = int(match.group(1))
        hi = int(match.group(2)) if match.group(2) is not None else lo
        if hi < lo:
            raise ValueError(f"v1 exception range {rng!r} is not ascending")
        if hi > MAX_ROWS:
            raise HistoricalLimitError(
                f"v1 exception range {rng!r} ends past the {MAX_ROWS}-row limit"
            )
        if rows is not None and hi > rows:
            raise ValueError(f"v1 exception range {rng!r} is out of bounds for {rows} rows")


def _check_declared_extent(payload: str) -> None:
    """Refuse a v1 OFFU V2 payload whose declared extents would allocate too much.

    ``OffuV2.decode`` trusts its header in three places: ``n=N`` becomes N row dicts,
    ``id=a..b`` becomes ``b - a + 1`` integers, and each ``X col: a-b=v`` span is applied by
    looping over every index in ``[a, b]``. All three are expanded from the header alone, so a
    hostile or corrupt payload has to be refused on its declared extents *before* the decoder
    is called. This is what turns ``@v2 n=100000000`` (or an ``X`` span ending at 10^12) from
    an out-of-memory kill into a refusal.

    The caps mirror :class:`entropy42.codecs.tabular_v2.Limits`, so the v1 and v2 decoders
    agree on what counts as a prompt-sized table.
    """
    if len(payload) > MAX_PAYLOAD_CHARS:
        raise HistoricalLimitError(
            f"v1 payload is {len(payload)} characters, above the {MAX_PAYLOAD_CHARS} limit"
        )
    lines = payload.split("\n")
    n: int | None = None
    n_cols = 0
    for part in lines[0][len(_V1_MARK) :].split(" "):
        if part.startswith("n="):
            try:
                n = int(part[2:])
            except ValueError:
                raise HistoricalLimitError(
                    f"v1 payload declares a non-numeric row count {part[2:]!r}"
                ) from None
            _check_rows(n, "rows")
        elif part.startswith("cls="):
            n_cols += len([spec for spec in part[4:].split(",") if spec])
    # `id=a..b` can declare the row count when the header omits `n=`; keep the largest
    # extent seen so the cell budget covers either spelling.
    extent = n
    for line in lines[1:]:
        if line.startswith("id="):
            match = _ID_RANGE.match(line)
            if match:
                low, high = int(match.group(1)), int(match.group(2))
                count = abs(high - low) + 1
                _check_rows(count, "values in an id range")
                extent = count if extent is None else max(extent, count)
        elif line.startswith("EXPLICIT "):
            n_cols += len([p for p in line[9:].split(",") if p])
        elif line.startswith("X "):
            _check_exception_line(line, extent)
    if n_cols > MAX_COLS:
        raise HistoricalLimitError(
            f"v1 payload declares {n_cols} columns, above the {MAX_COLS} limit"
        )
    if extent is not None and extent * n_cols > MAX_CELLS:
        raise HistoricalLimitError(
            f"v1 payload decodes to {extent * n_cols} cells ({extent} rows x "
            f"{n_cols} columns), above the {MAX_CELLS} limit"
        )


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
