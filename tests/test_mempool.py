"""Tests for the mempool module methods.

Mirrors the "mempool module" section of go-sdk/node/client_test.go.
"""

from __future__ import annotations

import pytest

from mintlayer.node import (
    Amount,
    Client,
    FeeRate,
    FeeRatePoint,
    JSONRPCError,
    MempoolTx,
    TrustPolicy,
)

_FEE_RATE_POINTS_WIRE = (
    '[[1024,{"amount_per_kb":{"atoms":"500"}}],[2048,{"amount_per_kb":{"atoms":"750"}}]]'
)


def test_contains_tx(rpc_server) -> None:
    srv = rpc_server(result=True)
    client = Client(srv.url)
    assert client.contains_tx("aabb1234") is True
    assert srv.capture.method == "mempool_contains_tx"
    assert srv.capture.params == {"tx_id": "aabb1234"}
    client.close()


def test_contains_orphan_tx(rpc_server) -> None:
    srv = rpc_server(result=False)
    client = Client(srv.url)
    assert client.contains_orphan_tx("aabb1234") is False
    assert srv.capture.method == "mempool_contains_orphan_tx"
    assert srv.capture.params == {"tx_id": "aabb1234"}
    client.close()


def test_get_transaction_found(rpc_server) -> None:
    srv = rpc_server(result={"id": "aabb1234", "status": "InMempool", "transaction": "cafebabe"})
    client = Client(srv.url)
    tx = client.get_transaction("aabb1234")
    assert tx == MempoolTx(id="aabb1234", status="InMempool", transaction="cafebabe")
    assert tx is not None
    assert tx.status == "InMempool"
    assert srv.capture.method == "mempool_get_transaction"
    assert srv.capture.params == {"tx_id": "aabb1234"}
    client.close()


def test_get_transaction_not_found(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.get_transaction("deadbeef") is None
    client.close()


def test_mempool_submit_transaction_untrusted(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.mempool_submit_transaction("cafebabe", TrustPolicy.UNTRUSTED) is None
    assert srv.capture.method == "mempool_submit_transaction"
    assert srv.capture.params == {
        "tx": "cafebabe",
        "options": {"trust_policy": "Untrusted"},
    }
    client.close()


def test_mempool_submit_transaction_trusted(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    client.mempool_submit_transaction("cafebabe", TrustPolicy.TRUSTED)
    assert srv.capture.params == {
        "tx": "cafebabe",
        "options": {"trust_policy": "Trusted"},
    }
    client.close()


def test_mempool_submit_transaction_accepts_plain_string(rpc_server) -> None:
    """A plain "Untrusted" string is normalised to the enum's wire value."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.mempool_submit_transaction("cafebabe", "Untrusted") is None
    assert srv.capture.method == "mempool_submit_transaction"
    assert srv.capture.params == {
        "tx": "cafebabe",
        "options": {"trust_policy": "Untrusted"},
    }
    client.close()


def test_mempool_submit_transaction_rejects_invalid_string(rpc_server) -> None:
    """An invalid policy string raises ValueError before any request is sent."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(ValueError):
        client.mempool_submit_transaction("cafebabe", "Bogus")
    assert srv.capture.request_count == 0
    client.close()


def test_mempool_submit_transaction_id_result_accepted(rpc_server) -> None:
    """The daemon's tx-id string answer satisfies the submission contract."""
    srv = rpc_server(result="submitted01")
    client = Client(srv.url)
    assert client.mempool_submit_transaction("cafebabe", TrustPolicy.UNTRUSTED) is None
    client.close()


@pytest.mark.parametrize(
    "result",
    [
        pytest.param({"tx_id": "submitted01"}, id="dict"),
        pytest.param(["submitted01"], id="list"),
        pytest.param(5, id="number"),
        pytest.param(True, id="bool"),
        pytest.param("", id="empty-string"),
    ],
)
def test_mempool_submit_transaction_garbage_result_raises(rpc_server, result: object) -> None:
    """A mempool submission must answer the tx id string, or JSON null (the
    success shape pinned by the fixtures above); a dict/list/number payload
    cannot name a transaction and must fail loudly instead of decoding to
    success."""
    srv = rpc_server(result=result)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="mempool_submit_transaction: submission rejected"):
        client.mempool_submit_transaction("cafebabe", TrustPolicy.UNTRUSTED)
    client.close()


def test_get_fee_rate(rpc_server) -> None:
    srv = rpc_server(result={"amount_per_kb": {"atoms": "1000"}})
    client = Client(srv.url)
    rate = client.get_fee_rate(5)
    assert rate == FeeRate(amount_per_kb=Amount(atoms="1000"))
    assert rate is not None
    assert rate.amount_per_kb.atoms == "1000"
    assert srv.capture.method == "mempool_get_fee_rate"
    assert srv.capture.params == {"in_top_x_mb": 5}
    client.close()


def test_get_fee_rate_not_found(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.get_fee_rate(5) is None
    client.close()


def test_get_fee_rate_points(rpc_server) -> None:
    """Wire format: array of [size, feeRate] pairs (raw JSON result)."""
    srv = rpc_server(raw=_FEE_RATE_POINTS_WIRE)
    client = Client(srv.url)
    points = client.get_fee_rate_points()
    assert points == [
        FeeRatePoint(size=1024, rate=FeeRate(amount_per_kb=Amount(atoms="500"))),
        FeeRatePoint(size=2048, rate=FeeRate(amount_per_kb=Amount(atoms="750"))),
    ]
    assert points[0].size == 1024
    assert points[0].rate.amount_per_kb.atoms == "500"
    assert points[1].rate.amount_per_kb.atoms == "750"
    assert srv.capture.method == "mempool_get_fee_rate_points"
    client.close()


def test_memory_usage(rpc_server) -> None:
    srv = rpc_server(result=4096)
    client = Client(srv.url)
    assert client.memory_usage() == 4096
    assert srv.capture.method == "mempool_memory_usage"
    client.close()


# ── MempoolTx and FeeRatePoint field strictness ──────────────────────────────


@pytest.mark.parametrize(
    "field",
    ["id", "status", "transaction"],
)
def test_mempool_tx_empty_identifier_raises(rpc_server, field: str) -> None:
    """An empty id/status/transaction cannot name or describe a mempool
    transaction; the guard fires through the decode wrapper."""
    payload = {
        "id": "tx0102",
        "status": "accepted",
        "transaction": "cafebabe01020304",
    }
    payload[field] = ""
    srv = rpc_server(result=payload)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match=f"mempool_get_transaction: malformed result.*MempoolTx: invalid {field}"
    ):
        client.get_transaction("tx0102")
    client.close()


def test_mempool_tx_null_status_raises(rpc_server) -> None:
    srv = rpc_server(result={"id": "tx0102", "status": None, "transaction": "cafebabe"})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="MempoolTx: invalid status"):
        client.get_transaction("tx0102")
    client.close()


@pytest.mark.parametrize(
    "size",
    [
        pytest.param("1024", id="numeric-string"),
        pytest.param(1024.5, id="float"),
        pytest.param(True, id="bool"),
        pytest.param(None, id="null"),
    ],
)
def test_fee_rate_point_size_must_be_int(size: object) -> None:
    """The histogram entry [size, rate] carries a JSON integer size; a float
    or numeric string would corrupt fee-estimate arithmetic."""
    with pytest.raises(ValueError, match="invalid size"):
        FeeRatePoint.from_json([size, {"amount_per_kb": {"atoms": "500"}}])


def test_fee_rate_point_valid_unchanged() -> None:
    got = FeeRatePoint.from_json([1024, {"amount_per_kb": {"atoms": "500"}}])
    assert got.size == 1024
    assert got.rate == FeeRate(amount_per_kb=Amount(atoms="500"))


def test_hostile_result_does_not_flood_error_message(rpc_server) -> None:
    """A hostile multi-kilobyte result must produce a bounded error message
    (the shared repr-capping helper), never a megabyte-long exception."""
    huge = {"unexpected": "x" * 5000}
    srv = rpc_server(result=huge)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="mempool_contains_tx: expected boolean result"
    ) as excinfo:
        client.contains_tx("aabb1234")
    assert len(str(excinfo.value)) < 300
    assert "...<truncated>" in str(excinfo.value)
    client.close()
