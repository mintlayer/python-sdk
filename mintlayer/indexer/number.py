"""Lenient numeric decoding for indexer payloads (mirrors go-sdk/indexer/number.go).

The indexer documents several fields as integers/floats but the server
sometimes serialises them as strings (and even with a trailing ``%``).
"""

from __future__ import annotations

import math
import re
from typing import Any

from mintlayer._util import _short_repr

from ._http import IndexerError

# Decimal digits are ASCII on the wire; ``\d`` would also match non-ASCII
# Unicode digits that int() would silently accept.
_DIGITS = re.compile(r"[0-9]+")

_MAX_UINT64 = 18_446_744_073_709_551_615

__all__ = ["parse_uint64", "parse_per_thousand"]


def parse_uint64(data: Any) -> int:
    """Accept a bare JSON number or a decimal string; return an int."""
    if isinstance(data, bool):
        raise IndexerError(f"Uint64: invalid value {_short_repr(data)}")
    if isinstance(data, int):
        if data.bit_length() > 64:
            # Magnitude gate before any repr(): converting an int with
            # >=4301 digits to a string raises a bare ValueError on Python
            # >=3.11, which would escape through this error path itself.
            raise IndexerError(
                f"Uint64: value out of range ({data.bit_length()}-bit integer)"
            )
        if data < 0:
            raise IndexerError(f"Uint64: negative value {_short_repr(data)}")
        if data > _MAX_UINT64:
            # Belt and braces: unreachable after the bit_length gate above;
            # kept as defense in depth against future edits to the gate.
            # Values beyond uint64 cannot come from a compliant daemon; an
            # unsanitised int would corrupt block heights and counts.
            raise IndexerError(f"Uint64: value out of range {_short_repr(data)}")
        return data
    if isinstance(data, str):
        if not _DIGITS.fullmatch(data):
            raise IndexerError(f"Uint64: invalid value {_short_repr(data)}")
        if len(data) > 20 or (len(data) == 20 and data > "18446744073709551615"):
            # Cannot be a uint64 (max 18446744073709551615, 20 digits). Also
            # avoids the 3.11+ int-to-str digit limit raising a bare ValueError
            # for hostile oversized payloads.
            raise IndexerError(f"Uint64: value out of range {_short_repr(data)}")
        return int(data, 10)
    raise IndexerError(f"Uint64: invalid value {_short_repr(data)}")


def parse_per_thousand(data: Any) -> float:
    """Accept a bare number, a decimal string, or a string with a trailing %."""
    if isinstance(data, bool):
        raise IndexerError(f"PerThousand: invalid value {_short_repr(data)}")
    if isinstance(data, (int, float)):
        if isinstance(data, int) and data.bit_length() > 64:
            # Magnitude gate before any repr()/float(): same int-to-str
            # digit limit as parse_uint64, and the conversion would raise
            # OverflowError anyway.
            raise IndexerError(
                f"PerThousand: value out of range ({data.bit_length()}-bit integer)"
            )
        try:
            value = float(data)
        except OverflowError as exc:
            # float(10**400) raises OverflowError, not ValueError.
            raise IndexerError(f"PerThousand: value out of range {_short_repr(data)}") from exc
        if not math.isfinite(value):
            raise IndexerError(f"PerThousand: non-finite value {_short_repr(data)}")
        return value
    if isinstance(data, str):
        stripped = data.strip('"')
        if stripped.endswith("%"):
            stripped = stripped[:-1]
        try:
            value = float(stripped)
        except ValueError as exc:
            raise IndexerError(f"PerThousand: invalid value {_short_repr(data)}") from exc
    else:
        raise IndexerError(f"PerThousand: invalid value {_short_repr(data)}")
    if not math.isfinite(value):
        raise IndexerError(f"PerThousand: non-finite value {_short_repr(data)}")
    return value
