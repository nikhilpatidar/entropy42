"""Entropy42: measure how lossless structured representations affect prompt cost.

The public surface is small on purpose:

* :func:`optimize` chooses, for a flat table, the representation among typed CSV, OFFU V2
  and minified JSON whose full prompt costs the fewest tokens with an exact round-trip.
* :func:`compress` / :func:`decompress` encode and decode with an explicit format.
* :class:`Result` carries the payload and its measured token counts.

The selector minimises prompt tokens only; it has no reliability or accuracy model. See
the README and docs for the research context and the limits of these claims.
"""

from __future__ import annotations

from entropy42.codecs.base import (
    Codec,
    EncodeResult,
    Fidelity,
    NotDecodable,
    canonical_json,
    digest,
)
from entropy42.errors import (
    DecodeError,
    Entropy42Error,
    FormatError,
    UnsupportedInputError,
)
from entropy42.optimize import Result, compare, compress, decompress, optimize

try:  # single source of truth: the installed package metadata
    from importlib.metadata import version as _dist_version

    __version__ = _dist_version("entropy42")
except Exception:  # a source checkout that was never installed
    __version__ = "0.2.0"

__all__ = [
    # public SDK
    "optimize",
    "compress",
    "decompress",
    "compare",
    "Result",
    "Entropy42Error",
    "UnsupportedInputError",
    "DecodeError",
    "FormatError",
    # codec primitives (re-exported for advanced use)
    "Codec",
    "EncodeResult",
    "Fidelity",
    "NotDecodable",
    "canonical_json",
    "digest",
    "__version__",
]
