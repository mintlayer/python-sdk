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


def _require_nonempty_str(data: dict, key: str, type_name: str) -> str:
    """Required identifier fields (block/transaction/token/order ids,
    statuses) must decode to non-empty strings: a JSON null would
    str()-launder to the garbage id ``"None"``, and an empty string cannot
    name any on-chain object."""
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{type_name}: invalid {key}: {_short_repr(value)}")
    return value


def _decode_model(method: str, factory: Any, data: Any, err_cls: Any) -> Any:
    """Run a ``from_json`` decoder, converting malformed payloads into the
    client's documented error contract. Shared by the node and wallet
    clients, which raise the same exception tuple.
    """
    try:
        return factory(data)
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
        RecursionError,
        OverflowError,
    ) as exc:
        raise err_cls(f"{method}: malformed result ({_short_repr(exc)})") from exc
