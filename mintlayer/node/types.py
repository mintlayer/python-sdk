"""Types for the node JSON-RPC client (mirrors go-sdk/node/types.go).

Amounts are decimal atom strings (1 ML = 1e11 atoms) — never JSON numbers.
Tagged unions (``OutpointSourceID``, ``TokenInfo``) keep their ``content`` as
raw decoded JSON. Custom wire shapes (``FeeRatePoint``, ``BannedPeer``) use
tuple encodings decoded in ``from_json``.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass
from typing import Any

from mintlayer._util import _short_repr


class TrustPolicy(str, enum.Enum):
    """Mempool submission trust policy."""

    TRUSTED = "Trusted"
    UNTRUSTED = "Untrusted"


def policy_value(trust_policy: TrustPolicy | str) -> str:
    """Normalise a TrustPolicy enum or plain string to its wire value."""
    if isinstance(trust_policy, TrustPolicy):
        return trust_policy.value
    return TrustPolicy(trust_policy).value


@dataclass(frozen=True)
class Amount:
    """A coin or token quantity as a decimal atom string."""

    atoms: str

    @classmethod
    def from_json(cls, data: Any) -> Amount:
        # Atoms are an unsigned decimal atom count: a JSON number would
        # silently corrupt round-trips (the wire contract is strings only),
        # an empty or fractional/signed/whitespace string is not an atom
        # count, and non-ASCII digits never appear on the wire. ``decimal``,
        # when the daemon includes it, must be a non-empty string too.
        if not isinstance(data, dict):
            raise ValueError(f"invalid amount payload: {_short_repr(data)}")
        atoms = data.get("atoms")
        if not isinstance(atoms, str) or not _ASCII_DIGITS.fullmatch(atoms):
            raise ValueError(f"invalid amount payload: {_short_repr(data)}")
        decimal = data.get("decimal")
        if decimal is not None and (not isinstance(decimal, str) or not decimal):
            raise ValueError(f"invalid amount payload: {_short_repr(data)}")
        return cls(atoms=atoms)

    def to_json(self) -> dict:
        return {"atoms": self.atoms}


# Amount atoms and similar counters are ASCII decimal strings on the wire;
# ``\d`` would also match non-ASCII Unicode digits.
_ASCII_DIGITS = re.compile(r"[0-9]+")


def _require_int(value: Any, field: str) -> int:
    """Reject bool/float/str where the daemon wire contract says integer."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"invalid {field}: {_short_repr(value)}")
    return value


def _require_nonempty_str(data: dict, key: str, type_name: str) -> str:
    """Required identifier fields (block/transaction ids, statuses) must be
    non-empty strings: a JSON null would str()-launder to the garbage id
    ``"None"``, and an empty string cannot name any on-chain object.
    (Mirrors wallet/types.py:_require_nonempty_str.)"""
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{type_name}: invalid {key}: {_short_repr(value)}")
    return value


@dataclass(frozen=True)
class Timestamp:
    """Unix seconds."""

    timestamp: int

    @classmethod
    def from_json(cls, data: Any) -> Timestamp:
        return cls(timestamp=_require_int(data["timestamp"], "timestamp"))


@dataclass(frozen=True)
class ChainstateInfo:
    best_block_height: int
    best_block_id: str
    best_block_timestamp: Timestamp
    median_time: Timestamp
    is_initial_block_download: bool

    @classmethod
    def from_json(cls, data: dict) -> ChainstateInfo:
        return cls(
            best_block_height=_require_int(data["best_block_height"], "best_block_height"),
            best_block_id=_require_nonempty_str(data, "best_block_id", "ChainstateInfo"),
            best_block_timestamp=Timestamp.from_json(data["best_block_timestamp"]),
            median_time=Timestamp.from_json(data["median_time"]),
            is_initial_block_download=data["is_initial_block_download"],
        )


@dataclass
class OutpointSourceID:
    """Tagged union: ``type`` is ``"Transaction"`` or ``"BlockReward"``.

    ``content`` is raw JSON: ``{"tx_id": "<hex>"}`` or ``{"block_id": "<hex>"}``
    (see :func:`tx_source_content` / :func:`block_source_content`). Mirrors the
    Go struct's missing ``omitempty``: an unset content serialises as ``null``.
    """

    type: str
    content: Any = None

    def to_json(self) -> dict:
        return {"type": self.type, "content": self.content}

    @classmethod
    def from_json(cls, data: dict) -> OutpointSourceID:
        return cls(type=data["type"], content=data.get("content"))


def tx_source_content(tx_id: str) -> dict:
    """Content payload for a transaction outpoint source."""
    return {"tx_id": tx_id}


def block_source_content(block_id: str) -> dict:
    """Content payload for a block-reward outpoint source."""
    return {"block_id": block_id}


@dataclass(frozen=True)
class Outpoint:
    source_id: OutpointSourceID
    index: int

    def to_json(self) -> dict:
        return {"source_id": self.source_id.to_json(), "index": self.index}


@dataclass
class TokenInfo:
    """Tagged union: ``type`` is ``"FungibleToken"`` or ``"NonFungibleToken"``.

    ``content`` is left as raw decoded JSON.
    """

    type: str
    content: Any = None

    @classmethod
    def from_json(cls, data: dict) -> TokenInfo:
        return cls(type=data["type"], content=data.get("content"))


@dataclass
class OrderInfo:
    """Node-side order info.

    Note: ``nonce`` is ``None`` for active orders (the daemon sends ``null``),
    fixing a known Go SDK incompatibility.
    """

    conclude_key: str
    initially_asked: Any
    initially_given: Any
    ask_balance: Amount
    give_balance: Amount
    nonce: int | None
    is_frozen: bool

    @classmethod
    def from_json(cls, data: dict) -> OrderInfo:
        return cls(
            conclude_key=data["conclude_key"],
            initially_asked=data.get("initially_asked"),
            initially_given=data.get("initially_given"),
            ask_balance=Amount.from_json(data["ask_balance"]),
            give_balance=Amount.from_json(data["give_balance"]),
            nonce=data.get("nonce"),
            is_frozen=data["is_frozen"],
        )


@dataclass(frozen=True)
class Currency:
    """Tagged union query parameter: ``"Coin"`` or ``"Token"``.

    ``content`` carries the bech32 token ID for tokens and is omitted for coins
    (mirrors the Go struct's ``omitempty``).
    """

    type: str
    content: str | None = None

    def to_json(self) -> dict:
        out: dict = {"type": self.type}
        if self.content is not None:
            out["content"] = self.content
        return out

    @classmethod
    def coin(cls) -> Currency:
        return cls(type="Coin")

    @classmethod
    def token(cls, token_id: str) -> Currency:
        return cls(type="Token", content=token_id)


@dataclass(frozen=True)
class MempoolTx:
    id: str
    status: str
    transaction: str

    @classmethod
    def from_json(cls, data: dict) -> MempoolTx:
        return cls(
            id=_require_nonempty_str(data, "id", "MempoolTx"),
            status=_require_nonempty_str(data, "status", "MempoolTx"),
            transaction=_require_nonempty_str(data, "transaction", "MempoolTx"),
        )


@dataclass(frozen=True)
class FeeRate:
    """Atoms per kilobyte."""

    amount_per_kb: Amount

    @classmethod
    def from_json(cls, data: dict) -> FeeRate:
        return cls(amount_per_kb=Amount.from_json(data["amount_per_kb"]))


@dataclass(frozen=True)
class FeeRatePoint:
    """Wire shape: ``[size, {"amount_per_kb": {...}}]``."""

    size: int
    rate: FeeRate

    @classmethod
    def from_json(cls, data: Any) -> FeeRatePoint:
        size, rate = data
        # A fractional or numeric-string size would corrupt fee-estimate
        # arithmetic; the wire contract is a JSON integer.
        return cls(size=_require_int(size, "size"), rate=FeeRate.from_json(rate))


@dataclass(frozen=True)
class PeerInfo:
    peer_id: int
    address: str
    peer_role: str
    ban_score: int
    user_agent: str
    software_version: str
    ping_wait: int | None = None
    ping_last: int | None = None
    ping_min: int | None = None
    last_tip_block_time: int | None = None

    @classmethod
    def from_json(cls, data: dict) -> PeerInfo:
        ping_wait = data.get("ping_wait")
        ping_last = data.get("ping_last")
        ping_min = data.get("ping_min")
        last_tip_block_time = data.get("last_tip_block_time")
        return cls(
            peer_id=_require_int(data["peer_id"], "peer_id"),
            address=data["address"],
            peer_role=data["peer_role"],
            # A non-integer ban score would silently corrupt the peer's
            # reputation arithmetic; the wire contract is JSON integers.
            ban_score=_require_int(data["ban_score"], "ban_score"),
            user_agent=data["user_agent"],
            software_version=data["software_version"],
            ping_wait=None if ping_wait is None else _require_int(ping_wait, "ping_wait"),
            ping_last=None if ping_last is None else _require_int(ping_last, "ping_last"),
            ping_min=None if ping_min is None else _require_int(ping_min, "ping_min"),
            last_tip_block_time=(
                None
                if last_tip_block_time is None
                else _require_int(last_tip_block_time, "last_tip_block_time")
            ),
        )


@dataclass(frozen=True)
class BannedPeer:
    """Wire shape: ``["<ip>", {"time": [secs, nanos]}]``."""

    address: str
    ban_time: tuple[int, int]

    @classmethod
    def from_json(cls, data: Any) -> BannedPeer:
        address, payload = data
        secs, nanos = payload["time"]
        # The expiry pair is integers on the wire; a float or string element
        # would corrupt the ban expiry arithmetic downstream.
        return cls(
            address=address,
            ban_time=(_require_int(secs, "ban_time"), _require_int(nanos, "ban_time")),
        )
