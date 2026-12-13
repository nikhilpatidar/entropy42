"""Exception types for the public Entropy42 SDK and CLI.

Every failure that a caller can reasonably anticipate raises an
``Entropy42Error`` subclass, so the CLI (and any embedder) can catch one base class and
turn it into a readable message. Codecs raise plain ``ValueError`` internally; the SDK
wraps those into ``DecodeError`` / ``UnsupportedInputError`` at the boundary so the public
surface has a single, stable error contract.
"""

from __future__ import annotations


class Entropy42Error(Exception):
    """Base class for all Entropy42 public errors."""


class UnsupportedInputError(Entropy42Error):
    """The input is not a representation Entropy42 can encode.

    Raised when ``data`` is not JSON-serialisable, or is not a flat table of ``dict``
    rows when a tabular codec (or the auto selector) requires one. The SDK never
    silently coerces or falls back on unsupported input.
    """


class DecodeError(Entropy42Error):
    """A payload could not be decoded back to its source.

    Raised by ``decompress`` on malformed input: a payload that is not valid for the
    requested format, is truncated, or whose declared structure does not reconstruct.
    """


class FormatError(Entropy42Error):
    """The requested format name is unknown or unavailable.

    Raised when a caller asks for a format Entropy42 does not expose, or for an
    experimental format that has not been enabled.
    """
