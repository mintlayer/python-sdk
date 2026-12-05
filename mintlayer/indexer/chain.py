"""Chain endpoints (mirrors go-sdk/indexer/chain.go)."""

from __future__ import annotations

from mintlayer._util import _short_repr

from ._http import IndexerError, IndexerHTTP, _seg
from .types import ChainTip, GenesisInfo


class ChainMixin(IndexerHTTP):
    def get_tip(self) -> ChainTip:
        """Return the current chain tip."""
        return ChainTip.from_json(self.get("/chain/tip"))

    def get_genesis(self) -> GenesisInfo:
        """Return genesis block info."""
        return GenesisInfo.from_json(self.get("/chain/genesis"))

    def get_block_id_at_height(self, height: int) -> str | None:
        """Return the block ID at ``height``.

        ``None`` when the indexer responds with JSON null (rare: the endpoint
        normally raises HTTPError 404 for unknown heights).
        """
        result = self.get(f"/chain/{_seg(height)}")
        if result is None:
            return None
        if not isinstance(result, str) or not result:
            # A block id is a non-empty string; coercing a dict/list/number
            # with str() would return garbage silently (the node client makes
            # the same contract strict).
            raise IndexerError(
                f"get_block_id_at_height: expected block id string, got {_short_repr(result)}"
            )
        return result
