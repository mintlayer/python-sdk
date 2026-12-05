"""Shared JSON-RPC 2.0 transport for the node and wallet clients.

Mirrors the (duplicated) transports in go-sdk/node/client.go and
go-sdk/wallet/client.go:

* one HTTP POST per call, no batching, params are always a JSON object
  (``{}`` for no-arg methods),
* monotonically increasing integer request IDs starting at 1,
* HTTP Basic Auth applied only when a username is set (and never sourced
  from the environment — ``.netrc`` lookup is suppressed for sessions the
  client creates itself; caller-supplied sessions keep their own
  ``trust_env`` behavior),
* no per-call cancellation: timeouts are configured on the client
  (Go's per-call ``context`` has no direct requests equivalent),
* redirects are never followed: the daemon endpoint is pinned by configuration
  (credentials are sent to it), so a 3xx answer is a hard error;
* otherwise the HTTP status code is not inspected — a JSON-RPC ``error`` object
  in the body is the error contract,
* JSON ``null`` results signal "not found" for pointer-returning methods.
"""

from __future__ import annotations

import threading
from typing import Any
from urllib.parse import urlsplit

import requests

from ._util import _short_repr

__all__ = ["JSONRPCError", "RPCError", "JSONRPCClient"]

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class _NoAuth(requests.auth.AuthBase):
    """Explicit no-auth marker; prevents requests' .netrc environment fallback."""

    def __call__(self, r: requests.PreparedRequest) -> requests.PreparedRequest:
        return r


class JSONRPCError(Exception):
    """Transport or codec failure (not a JSON-RPC error object)."""


class RPCError(Exception):
    """JSON-RPC error returned by the daemon."""

    def __init__(self, code: int, message: str) -> None:
        # self.message keeps the daemon's message verbatim for callers that
        # match on it; only the rendered exception text is capped, so a huge
        # (or null) daemon message cannot flood the error.
        super().__init__(f"RPC error {code}: {_short_repr(message)}")
        self.code = code
        self.message = message


def _assert_credential_safety(endpoint: str) -> None:
    """Refuse basic-auth credentials over cleartext http to non-loopback hosts.

    The node/wallet daemons hold wallet-signing credentials; a misconfigured
    remote ``http://`` URL would transmit them in cleartext. Loopback http is
    allowed (local daemons with auth enabled).
    """
    parsed = urlsplit(endpoint)
    if parsed.scheme != "http":
        return
    host = (parsed.hostname or "").lower()
    if host in _LOOPBACK_HOSTS:
        return
    raise ValueError(
        f"refusing to send basic-auth credentials over cleartext http:// to "
        f"non-loopback host {host!r}; use https:// or a loopback address"
    )


class JSONRPCClient:
    """Minimal JSON-RPC 2.0 over HTTP POST client."""

    def __init__(
        self,
        endpoint: str,
        username: str = "",
        password: str = "",
        timeout: float = 30.0,
        session: requests.Session | None = None,
    ) -> None:
        if username:
            _assert_credential_safety(endpoint)
        self.endpoint = endpoint
        self.username = username
        self.password = password
        self.timeout = timeout
        self._owns_session = session is None
        self._session = session if session is not None else requests.Session()
        self._lock = threading.Lock()
        self._id = 0

    def call(self, method: str, params: Any) -> Any:
        """Execute a JSON-RPC call and return the parsed result.

        ``params`` must be a JSON-serialisable object (dict); no-arg methods
        pass ``{}``. A JSON-RPC error object raises :class:`RPCError`.

        Thread-safety: the id counter and per-call flow are synchronised, and
        the daemons are cookie-less, so concurrent calls share the session's
        connection pool safely (urllib3 pool is thread-safe). Sessions carry
        no per-call state here; a caller-supplied session that mutates state
        (cookies, hooks) is the caller's responsibility to synchronise.
        """
        with self._lock:
            self._id += 1
            request_id = self._id
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        if self.username:
            auth: requests.auth.AuthBase | tuple[str, str] | None = (self.username, self.password)
        elif self._owns_session:
            auth = _NoAuth()
        else:
            auth = None
        try:
            resp = self._session.post(
                self.endpoint,
                json=payload,
                timeout=self.timeout,
                auth=auth,
                headers={"Content-Type": "application/json"},
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise JSONRPCError(f"http request: {exc}") from exc
        if resp.is_redirect or 300 <= resp.status_code < 400:
            # Silently following a 3xx would re-post authenticated JSON-RPC
            # calls to whatever host the Location header names; the daemon
            # endpoint is pinned deliberately and must not move mid-session.
            raise JSONRPCError(f"http redirect rejected: {resp.status_code}")
        try:
            body = resp.json()
        except (ValueError, RecursionError, OverflowError) as exc:
            raise JSONRPCError(f"decode response: {_short_repr(exc)}") from exc
        if not isinstance(body, dict):
            raise JSONRPCError("decode response: unexpected JSON-RPC response shape")
        # The daemon must echo the request id. JSON-RPC 2.0 reserves a null id
        # for server-side error notifications; a success payload with a null
        # or mismatched id cannot be attributed to this call — fail loudly.
        resp_id = body.get("id")
        if resp_id != request_id:
            raise JSONRPCError(
                f"response id mismatch: expected {request_id}, got {_short_repr(resp_id)}"
            )
        error = body.get("error")
        if error is not None:
            if not isinstance(error, dict):
                raise JSONRPCError("decode response: JSON-RPC error object has unexpected shape")
            raise RPCError(error.get("code", 0), error.get("message", ""))
        return body.get("result")

    def close(self) -> None:
        """Close the HTTP session (only if the client created it)."""
        if self._owns_session:
            self._session.close()


class BaseJSONRPCClient:
    """Mixin base shared by the node and wallet clients.

    Both clients wrap a :class:`JSONRPCClient` as ``self._rpc`` and share the
    raw-call and session-lifecycle helpers below. Typed result decoding stays
    in each package's ``_core`` module (mirroring the separate Go node/wallet
    packages).
    """

    _rpc: JSONRPCClient

    def _call(self, method: str, params: Any) -> Any:
        """Call and return the decoded JSON result (None for JSON null)."""
        return self._rpc.call(method, params)

    def _call_ignore(self, method: str, params: Any) -> None:
        """Call and discard the result (void methods)."""
        self._rpc.call(method, params)

    def close(self) -> None:
        """Close the underlying HTTP session."""
        self._rpc.close()
