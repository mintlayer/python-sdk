"""Statistics endpoints (mirrors go-sdk/indexer/statistics.go)."""

from __future__ import annotations

from mintlayer._util import _short_repr

from ._http import IndexerError, IndexerHTTP, _seg
from .types import CoinStats


class StatisticsMixin(IndexerHTTP):
    def get_coin_statistics(self) -> CoinStats:
        """Return circulating/preminted/burned/staked coin totals."""
        return CoinStats.from_json(self.get("/statistics/coin"))

    def get_token_statistics(self, token_id: str) -> CoinStats:
        """Return the same statistics for a token."""
        return CoinStats.from_json(self.get(f"/statistics/token/{_seg(token_id)}"))

    def get_fee_rate(self, in_top_x_mb: int = 0) -> str:
        """Return the fee rate (atoms per KB) as a decimal string.

        ``in_top_x_mb`` is omitted when zero, using the server default (5 MB).
        """
        query = {"in_top_x_mb": in_top_x_mb} if in_top_x_mb > 0 else None
        result = self.get("/feerate", query)
        if not isinstance(result, str) or not result:
            # A fee rate is a decimal string; a JSON null is not an empty rate,
            # and "" cannot stand in for one either.
            raise IndexerError(f"get_fee_rate: expected fee rate string, got {_short_repr(result)}")
        return result
