"""Tiny helpers shared by the node, wallet and indexer clients."""

from __future__ import annotations

from typing import Any


def _short_repr(value: Any, limit: int = 120) -> str:
    """Render a decoded payload for an error message.

    JSON ``null`` renders as ``null`` — the single convention used across all
    client error messages — and every other value uses ``repr``, which keeps
    string boundaries and types visible (``''`` vs ``null`` vs ``0``). A
    rendering longer than ``limit`` characters is cut off, so a hostile
    daemon payload cannot flood the exception message.
    """
    if value is None:
        return "null"
    try:
        text = repr(value)
    except Exception:
        # repr() itself can raise for exotic inputs (e.g. the int-to-str
        # digit limit on Python >=3.11); the error message must never
        # become a new uncaught failure.
        return "<unrepresentable value>"
    if len(text) > limit:
        text = text[:limit] + "...<truncated>"
    return text
