"""Registry of formats the public SDK exposes.

A format maps a short public name to (codec factory, whether it is experimental). The
codec is instantiated lazily so importing ``entropy42`` stays light: the public path never
imports evaluators or model modules.

Public (stable) formats:
    ``csv``      typed CSV  -- CSV with a per-column type header, lossless.
    ``offu_v2``  OFFU V2    -- token-aware defaults-and-exceptions table format.
    ``json``     minified JSON -- the ubiquitous baseline, lossless.

Experimental (research artifacts, exposed behind an explicit name):
    ``cic``      Compositional Information Codec (per-column mode selection).
    ``offu_v3``  OFFU V3    -- OFFU V2 with explicit per-row identifiers.
    ``delta``    delta coding of monotone integer columns.
    ``dict``     symbol substitution for repeated strings.
    ``rle``      run-length coding of consecutive identical rows.
    ``compact``  pipe-delimited, header-tagged table.

The hybrid and numerical variants studied in the E24-B experiment are intentionally NOT
exposed here; they are research artifacts, not part of the public contract.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from entropy42.codecs.base import Codec
from entropy42.codecs.cic import CIC
from entropy42.codecs.lossless_codecs import DeltaCodec, DictCodec, RLECodec
from entropy42.codecs.offu_v3 import OffuV3
from entropy42.codecs.tabular_codecs import CompactTable, MinifiedJSON


@dataclass(frozen=True)
class FormatSpec:
    """Description of one exposed format."""

    name: str
    experimental: bool
    description: str
    factory: Callable[[Any], Codec]


def _typed_csv(_: Any) -> Codec:
    # Grammar v2: strict types and quoted column names. The historical TypedCSV stays
    # importable for the E20-E24 artifacts but is not a public format.
    from entropy42.codecs.tabular_v2 import TypedCSVv2

    return TypedCSVv2()


def _minified_json(_: Any) -> Codec:
    return MinifiedJSON()


def _offu_v2(counter: Any) -> Codec:
    # Grammar v2: OffuV2Strict prices its defaulting with a real tokenizer, so hand it the
    # counter the caller selected. The historical OffuV2 remains for the E20-E24 artifacts.
    from entropy42.codecs.tabular_v2 import OffuV2Strict

    return OffuV2Strict(counter=counter)


def _offu_v3(counter: Any) -> Codec:
    return OffuV3(counter=counter)


def _cic(counter: Any) -> Codec:
    return CIC(counter=counter)


def _compact(_: Any) -> Codec:
    return CompactTable()


def _delta(_: Any) -> Codec:
    return DeltaCodec()


def _dict(codec_counter: Any) -> Codec:
    return DictCodec(counter=codec_counter)


def _rle(_: Any) -> Codec:
    return RLECodec()


# Ordered: the auto selector evaluates the public formats in this order (first wins ties).
FORMATS: dict[str, FormatSpec] = {
    spec.name: spec
    for spec in (
        FormatSpec("csv", False, "typed CSV (per-column type header)", _typed_csv),
        FormatSpec("offu_v2", False, "OFFU V2 (defaults-and-exceptions table)", _offu_v2),
        FormatSpec("json", False, "minified JSON (baseline)", _minified_json),
        FormatSpec("cic", True, "CIC (per-column mode selection) [experimental]", _cic),
        FormatSpec("offu_v3", True, "OFFU V3 (explicit row ids) [experimental]", _offu_v3),
        FormatSpec(
            "delta", True, "delta coding of monotone integer columns [experimental]", _delta
        ),
        FormatSpec("dict", True, "symbol substitution for repeated strings [experimental]", _dict),
        FormatSpec("rle", True, "run-length coding of identical rows [experimental]", _rle),
        FormatSpec("compact", True, "pipe-delimited header-tagged table [experimental]", _compact),
    )
}

# The formats the auto selector evaluates: stable, exact-round-trip candidates.
AUTO_CANDIDATES: tuple[str, ...] = ("csv", "offu_v2", "json")


def get_spec(name: str) -> FormatSpec:
    """Look up a format spec by public name.

    Raises ``FormatError`` for unknown names. Aliases are accepted case-insensitively and
    a few common spellings map onto the canonical names.
    """
    key = name.strip().lower()
    aliases = {
        "typed_csv": "csv",
        "typedcsv": "csv",
        "minjson": "json",
        "minified_json": "json",
        "minifiedjson": "json",
        "raw_json": "json",
        "offu2": "offu_v2",
        "offuv2": "offu_v2",
        "offu3": "offu_v3",
        "offuv3": "offu_v3",
    }
    key = aliases.get(key, key)
    if key not in FORMATS:
        known = ", ".join(sorted(FORMATS))
        raise ValueError(f"unknown format {name!r}; known formats: {known}")
    return FORMATS[key]


def public_names() -> list[str]:
    return [name for name, spec in FORMATS.items() if not spec.experimental]


def experimental_names() -> list[str]:
    return [name for name, spec in FORMATS.items() if spec.experimental]
