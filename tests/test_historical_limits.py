"""Resource-exhaustion guards for the historical (v0.1.0) decoders.

A v1 OFFU V2 header sizes the table *before* any row is read: ``n=N`` builds N row dicts,
``id=a..b`` materialises ``b - a + 1`` integers, and ``X col: a-b=v`` writes every index in
``[a, b]``. Left unbounded each of those is an out-of-memory kill from a payload of a few
bytes.

Two properties are tested here:

1. The bound lives *inside* ``OffuV2.decode``, on the same ``int()`` parse it expands with.
   The pre-validator's canonical regexes deliberately skip spellings such as ``+5``,
   ``1_000`` and non-ASCII digits; the decoder must still refuse those, and the
   parametrised cases below are exactly those spellings.
2. Every refusal is fast and bounded, proved in a subprocess with a small address-space
   limit: an unbounded expansion dies with ``MemoryError`` instead of exiting 0 with a
   refusal.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from entropy42.codecs.historical import (
    MAX_CELLS,
    MAX_ROWS,
    HistoricalLimitError,
    decode_historical,
)
from entropy42.codecs.offu_v2 import (
    HISTORICAL_MAX_CELLS,
    HISTORICAL_MAX_ROWS,
)


def test_precheck_and_decoder_share_one_budget():
    """The pre-check imports the decoder's constants, so the two cannot drift apart."""
    assert MAX_ROWS == HISTORICAL_MAX_ROWS
    assert MAX_CELLS == HISTORICAL_MAX_CELLS


# --------------------------------------------------------------------------- hostile headers

_HOSTILE = {
    # Declared row count far above the cap, spelled canonically: both layers catch it.
    "huge n": f"@v2 n={MAX_ROWS + 1} cls=a=int",
    # `+5` is legal for int() but the pre-validator's id regex does not match the line.
    "signed id range": "@v2 n=2 cls=a=int\nid=+5..+999999999",
    # Underscores are legal in int() literals and invisible to the id regex.
    "underscore id range": "@v2 n=2 cls=a=int\nid=1..1_000_000_000",
    # A single X span past the table, canonical spelling: refused by the pre-check.
    "huge X span": "@v2 n=5 cls=a=int\nDEFAULT a=1\nX a: 1-999999999=9",
    # ...and the same span spelled so only the decoder's own parse sees the extent.
    "signed X span": "@v2 n=5 cls=a=int\nDEFAULT a=1\nX a: +1-+999999999=9",
    # Arabic-Indic digits parse in int(); the bound must hold on the parsed value.
    "non-ASCII X span": "@v2 n=5 cls=a=int\nDEFAULT a=1\nX a: ١-٩٩٩٩٩٩٩٩٩=9",
    # Row index 0 would otherwise write out[-1]; it is a corrupt payload.
    "zero index": "@v2 n=5 cls=a=int\nDEFAULT a=1\nX a: 0=9",
}


@pytest.mark.parametrize("payload", _HOSTILE.values(), ids=_HOSTILE.keys())
def test_hostile_declarations_are_refused(payload):
    with pytest.raises((ValueError, HistoricalLimitError)):
        decode_historical(payload)


def test_aggregate_span_writes_are_bounded():
    """Many individually legal spans cannot multiply the row limit.

    Every span here is inside ``1..n`` and passes the pre-check; only the running total of
    writes (21 * 100_000 > :data:`MAX_CELLS`) exceeds the budget.
    """
    n = MAX_ROWS
    spans = " ".join(f"1-{n}=9" for _ in range(21))
    payload = f"@v2 n={n} cls=a=int\nDEFAULT a=1\nX a: {spans}"
    with pytest.raises(ValueError, match="write more than"):
        decode_historical(payload)


def test_overlapping_spans_apply_in_order_within_budget():
    """The budget must not change behaviour: overlapping spans still apply, later wins."""
    payload = "@v2 n=4 cls=a=int\nDEFAULT a=1\nX a: 1-2=5 2-3=7"
    assert decode_historical(payload) == [{"a": 5}, {"a": 7}, {"a": 7}, {"a": 1}]


# --------------------------------------------------------------------------- bounded child

_CHILD = textwrap.dedent(
    """
    import resource
    import sys

    limit = 512 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    sys.path.insert(0, {src!r})

    from entropy42.codecs.historical import decode_historical

    payload = sys.stdin.read()
    try:
        decode_historical(payload)
    except MemoryError:
        # An expansion ran past the cap: the guard failed.
        print("OOM")
        sys.exit(2)
    except Exception as exc:  # noqa: BLE001 - any refusal is a pass
        print("REFUSED", type(exc).__name__)
    else:
        print("ACCEPTED")
    """
).format(src=str(ROOT / "src"))

_BOUNDED_CASES = dict(_HOSTILE)
_BOUNDED_CASES["aggregate span writes"] = (
    f"@v2 n={MAX_ROWS} cls=a=int\nDEFAULT a=1\nX a: "
    + " ".join(f"1-{MAX_ROWS}=9" for _ in range(21))
)


@pytest.mark.skipif(
    not hasattr(__import__("resource"), "RLIMIT_AS"),
    reason="RLIMIT_AS is not available on this platform",
)
@pytest.mark.parametrize("payload", _BOUNDED_CASES.values(), ids=_BOUNDED_CASES.keys())
def test_refusal_is_bounded_in_a_limited_subprocess(payload):
    """Under a 512 MiB address-space cap an unbounded expansion would raise MemoryError."""
    proc = subprocess.run(
        [sys.executable, "-c", _CHILD],
        input=payload,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("REFUSED"), proc.stdout + proc.stderr
