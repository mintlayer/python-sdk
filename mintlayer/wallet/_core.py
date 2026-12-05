"""Shared result-decoding helpers for the wallet client mixins."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from mintlayer._jsonrpc import BaseJSONRPCClient, JSONRPCError, RPCError
from mintlayer._util import _short_repr

_T = TypeVar("_T")


def _decode_model(method: str, factory: Callable[[Any], _T], data: Any) -> _T:
    """Run a ``from_json`` decoder, converting malformed payloads into the
    documented JSONRPCError contract (mirrors node/_core.py::_decode_model).
    """
    try:
        return factory(data)
    except (JSONRPCError, RPCError):
        raise
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
        RecursionError,
        OverflowError,
    ) as exc:
        raise JSONRPCError(f"{method}: malformed result ({_short_repr(exc)})") from exc


class _WalletCore(BaseJSONRPCClient):
    """Wallet-specific typed result helpers over the shared JSON-RPC base."""

    def _call_model(self, method: str, params: Any, cls: type[_T]) -> _T:
        data = self._rpc.call(method, params)
        if data is None:
            raise JSONRPCError(f"{method}: expected object result, got null")
        return _decode_model(method, cls.from_json, data)  # type: ignore[attr-defined]

    def _call_model_list(self, method: str, params: Any, cls: type[_T]) -> list[_T]:
        data = self._rpc.call(method, params)
        if data is None:
            # A null result where the daemon contract says list is a protocol
            # violation, not an empty list: returning [] would misread a
            # broken response as "nothing found".
            raise JSONRPCError(f"{method}: expected list result, got null")
        if not isinstance(data, list):
            raise JSONRPCError(f"{method}: expected list result, got {_short_repr(data)}")
        return [
            _decode_model(method, cls.from_json, item)  # type: ignore[attr-defined]
            for item in data
        ]
