"""Tests for the p2p module methods.

Mirrors the "p2p module" section of go-sdk/node/client_test.go.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from mintlayer.node import BannedPeer, Client, JSONRPCError, PeerInfo, TrustPolicy
from mintlayer.node.p2p import _duration_to_wire

_LIST_BANNED_WIRE = '[["1.2.3.4",{"time":[1700000000,0]}]]'


def test_get_peer_count(rpc_server) -> None:
    srv = rpc_server(result=7)
    client = Client(srv.url)
    assert client.get_peer_count() == 7
    assert srv.capture.method == "p2p_get_peer_count"
    client.close()


def test_get_connected_peers(rpc_server) -> None:
    """PeerInfo decodes with a null ping_wait (optional fields absent/null)."""
    srv = rpc_server(
        result=[
            {
                "peer_id": 42,
                "address": "1.2.3.4:3031",
                "peer_role": "OutboundFullRelay",
                "ban_score": 0,
                "user_agent": "mintlayer-node/1.3.0",
                "software_version": "1.3.0",
                "ping_wait": None,
            }
        ]
    )
    client = Client(srv.url)
    peers = client.get_connected_peers()
    assert peers == [
        PeerInfo(
            peer_id=42,
            address="1.2.3.4:3031",
            peer_role="OutboundFullRelay",
            ban_score=0,
            user_agent="mintlayer-node/1.3.0",
            software_version="1.3.0",
            ping_wait=None,
        )
    ]
    assert len(peers) == 1
    assert peers[0].peer_id == 42
    assert peers[0].ping_wait is None
    assert srv.capture.method == "p2p_get_connected_peers"
    client.close()


def test_get_connected_peers_non_int_ban_score_raises(rpc_server) -> None:
    """A dict ban_score is a protocol violation, not a silently stored blob:
    the score feeds peer-reputation arithmetic and must be an integer."""
    payload = [
        {
            "peer_id": 42,
            "address": "1.2.3.4:3031",
            "peer_role": "OutboundFullRelay",
            "ban_score": {"score": 1},
            "user_agent": "mintlayer-node/1.3.0",
            "software_version": "1.3.0",
        }
    ]
    srv = rpc_server(result=payload)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="p2p_get_connected_peers: malformed result.*invalid ban_score"
    ):
        client.get_connected_peers()
    client.close()


def test_get_connected_peers_non_int_peer_id_raises(rpc_server) -> None:
    """A string peer_id is rejected instead of being stored as garbage."""
    payload = [
        {
            "peer_id": "42",
            "address": "1.2.3.4:3031",
            "peer_role": "OutboundFullRelay",
            "ban_score": 0,
            "user_agent": "mintlayer-node/1.3.0",
            "software_version": "1.3.0",
        }
    ]
    srv = rpc_server(result=payload)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="p2p_get_connected_peers: malformed result.*invalid peer_id"
    ):
        client.get_connected_peers()
    client.close()


def test_list_banned(rpc_server) -> None:
    """Wire format: [["addr", {"time": [secs, nanos]}], ...] (raw JSON result)."""
    srv = rpc_server(raw=_LIST_BANNED_WIRE)
    client = Client(srv.url)
    banned = client.list_banned()
    assert banned == [BannedPeer(address="1.2.3.4", ban_time=(1700000000, 0))]
    assert banned[0].address == "1.2.3.4"
    assert banned[0].ban_time == (1700000000, 0)
    assert banned[0].ban_time[0] == 1700000000
    assert srv.capture.method == "p2p_list_banned"
    client.close()


def test_list_banned_garbage_entry_raises(rpc_server) -> None:
    """A ["addr", "payload"] entry (string where the time object belongs)
    surfaces as the JSONRPCError contract, not a raw TypeError."""
    srv = rpc_server(raw='[["1.2.3.4","notanobject"]]')
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="p2p_list_banned: malformed result"):
        client.list_banned()
    client.close()


def test_list_banned_non_int_expiry_raises(rpc_server) -> None:
    """A float/string element in the [seconds, nanoseconds] expiry pair is
    rejected instead of corrupting the ban expiry arithmetic."""
    srv = rpc_server(raw='[["1.2.3.4",{"time":[1700000000.5,0]}]]')
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="p2p_list_banned: malformed result.*invalid ban_time"):
        client.list_banned()
    client.close()


def test_ban_duration_wire_format(rpc_server) -> None:
    """Durations are sent as the daemon's two-element [seconds, nanos] array."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.ban("5.6.7.8", timedelta(hours=24)) is None
    assert srv.capture.method == "p2p_ban"
    duration = srv.capture.params["duration"]
    assert isinstance(duration, list)
    assert len(duration) == 2
    assert srv.capture.params == {"address": "5.6.7.8", "duration": [86400, 0]}
    client.close()


def test_ban_sub_second_duration(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    client.ban("5.6.7.8", timedelta(seconds=1, microseconds=500_000))
    assert srv.capture.params == {"address": "5.6.7.8", "duration": [1, 500000000]}
    client.close()


def test_duration_to_wire_rejects_negative_durations() -> None:
    """Negative durations fail closed before they can corrupt the wire form.

    Python normalises ``timedelta(seconds=-1)`` to ``(days=-1, seconds=86399)``;
    encoding that naively would send [86399, 0] (~a 24h ban) instead of -1s.
    """
    with pytest.raises(ValueError, match="must not be negative"):
        _duration_to_wire(timedelta(seconds=-1))
    with pytest.raises(ValueError, match="must not be negative"):
        _duration_to_wire(timedelta(days=-2))


@pytest.mark.parametrize(
    ("duration", "wire"),
    [
        pytest.param(timedelta(days=1), [86_400, 0], id="one_day"),
        pytest.param(timedelta(seconds=1), [1, 0], id="one_second"),
        pytest.param(timedelta(microseconds=1500), [0, 1_500_000], id="sub_second"),
    ],
)
def test_duration_to_wire_positive_durations(duration: timedelta, wire: list[int]) -> None:
    """Positive durations split into the daemon's [seconds, nanoseconds] pair."""
    assert _duration_to_wire(duration) == wire


def test_p2p_submit_transaction(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.p2p_submit_transaction("cafebabe", TrustPolicy.UNTRUSTED) is None
    assert srv.capture.method == "p2p_submit_transaction"
    assert srv.capture.params == {
        "tx": "cafebabe",
        "options": {"trust_policy": "Untrusted"},
    }
    client.close()


def test_p2p_submit_transaction_id_result_accepted(rpc_server) -> None:
    """The daemon's tx-id string answer satisfies the submission contract."""
    srv = rpc_server(result="submitted01")
    client = Client(srv.url)
    assert client.p2p_submit_transaction("cafebabe", TrustPolicy.UNTRUSTED) is None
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
def test_p2p_submit_transaction_garbage_result_raises(rpc_server, result: object) -> None:
    """A p2p submission must answer the tx id string, or JSON null (the
    success shape pinned by the fixtures above); a dict/list/number payload
    cannot name a transaction and must fail loudly."""
    srv = rpc_server(result=result)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="p2p_submit_transaction: submission rejected"):
        client.p2p_submit_transaction("cafebabe", TrustPolicy.UNTRUSTED)
    client.close()
