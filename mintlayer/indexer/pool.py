"""Pool endpoints (mirrors go-sdk/indexer/pool.go)."""

from __future__ import annotations

from datetime import datetime

from mintlayer._util import _short_repr

from ._http import IndexerError, IndexerHTTP, _seg
from .number import parse_uint64
from .types import Pool, PoolDelegation, PoolListOpts


class PoolMixin(IndexerHTTP):
    def list_pools(self, opts: PoolListOpts | None = None) -> list[Pool]:
        """List staking pools with pagination and optional sort."""
        data = self.get("/pool", (opts or PoolListOpts()).query())
        return [Pool.from_json(p) for p in data or []]

    def get_pool(self, pool_id: str) -> Pool:
        """Return a staking pool by ID."""
        return Pool.from_json(self.get(f"/pool/{_seg(pool_id)}"))

    def get_pool_block_stats(self, pool_id: str, from_time: datetime, to_time: datetime) -> int:
        """Return the block count produced in the half-open interval [from, to).

        Naive datetimes are interpreted in the system's local timezone
        (standard ``datetime.timestamp()`` semantics); pass tz-aware
        datetimes for unambiguous absolute times.
        """
        data = self.get(
            f"/pool/{_seg(pool_id)}/block-stats",
            {"from": int(from_time.timestamp()), "to": int(to_time.timestamp())},
        )
        if not isinstance(data, dict) or "block_count" not in data:
            raise IndexerError(f"get_pool_block_stats: unexpected response {_short_repr(data)}")
        # Block counts are uint64 values; parse_uint64 rejects floats,
        # negatives and numeric garbage that int() would coerce.
        return parse_uint64(data["block_count"])

    def get_pool_delegations(self, pool_id: str) -> list[PoolDelegation]:
        """Return the delegations to a pool."""
        data = self.get(f"/pool/{_seg(pool_id)}/delegations")
        return [PoolDelegation.from_json(d) for d in data or []]
