"""Shared result-decoding helpers for the node client mixins."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from mintlayer._jsonrpc import BaseJSONRPCClient, JSONRPCError
from mintlayer._util import _decode_model as _decode_model_shared
from mintlayer._util import _short_repr

from .types import Amount

_T = TypeVar("_T")


def _decode_model(method: str, factory: Callable[[Any], _T], data: Any) -> _T:
    """Run a ``from_json`` decoder, converting malformed payloads to the
    documented JSONRPCError contract (shared with wallet/_core.py via
    mintlayer._util).
    """
    return _decode_model_shared(method, factory, data, JSONRPCError)


class _NodeCore(BaseJSONRPCClient):
    """Node-specific typed result helpers over the shared JSON-RPC base."""

    def _call_str(self, method: str, params: Any) -> str:
        result = self._rpc.call(method, params)
        if not isinstance(result, str) or not result:
            # An empty string cannot name a block, transaction or version, and
            # a JSON null must not surface as the string "None".
            raise JSONRPCError(
                f"{method}: expected non-empty string result, got {_short_repr(result)}"
            )
        return result

    def _call_opt_str(self, method: str, params: Any) -> str | None:
        result = self._rpc.call(method, params)
        if result is None:
            return None
        if not isinstance(result, str) or not result:
            # Coercing a dict/number to str would return garbage silently, and
            # an empty string cannot name a block or transaction either.
            raise JSONRPCError(
                f"{method}: expected non-empty string result, got {_short_repr(result)}"
            )
        return result

    def _call_int(self, method: str, params: Any) -> int:
        result = self._rpc.call(method, params)
        if isinstance(result, bool) or not isinstance(result, int):
            raise JSONRPCError(f"{method}: expected integer result, got {_short_repr(result)}")
        return result

    def _call_opt_int(self, method: str, params: Any) -> int | None:
        result = self._rpc.call(method, params)
        if result is None:
            return None
        if isinstance(result, bool) or not isinstance(result, int):
            raise JSONRPCError(f"{method}: expected integer result, got {_short_repr(result)}")
        return result

    def _call_bool(self, method: str, params: Any) -> bool:
        result = self._rpc.call(method, params)
        if not isinstance(result, bool):
            raise JSONRPCError(f"{method}: expected boolean result, got {_short_repr(result)}")
        return result

    def _call_str_list(self, method: str, params: Any) -> list[str]:
        result = self._rpc.call(method, params)
        if result is None:
            return []
        if not isinstance(result, list) or not all(isinstance(item, str) for item in result):
            raise JSONRPCError(f"{method}: expected list of strings, got {_short_repr(result)}")
        return result

    def _call_submission(self, method: str, params: Any) -> None:
        """Call a block/transaction submission route and validate the result.

        The daemon answers with the accepted id string, or JSON ``null`` on
        routes that report no id. A dict/list/number payload cannot name a
        block or transaction, so it means the submission was not accepted as
        sent and must fail loudly instead of decoding to success.
        """
        result = self._rpc.call(method, params)
        if result is None or (isinstance(result, str) and result):
            return
        raise JSONRPCError(
            f"{method}: submission rejected: unexpected result (got {_short_repr(result)})"
        )

    def _call_opt_amount(self, method: str, params: Any) -> Amount | None:
        result = self._rpc.call(method, params)
        if result is None:
            return None
        # Amount.from_json raises bare ValueError/KeyError; decoding failures
        # must surface as the documented JSONRPCError contract.
        return _decode_model(method, Amount.from_json, result)
