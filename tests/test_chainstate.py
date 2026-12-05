"""Tests for the chainstate module methods.

Mirrors the "chainstate module" section of go-sdk/node/client_test.go, plus
the order-info tests covering the deliberate Go-bug fix (``nonce: null``).
"""

from __future__ import annotations

from typing import Any

import pytest

from mintlayer.node import (
    Amount,
    ChainstateInfo,
    Client,
    Currency,
    JSONRPCError,
    OrderInfo,
    Outpoint,
    OutpointSourceID,
    Timestamp,
    tx_source_content,
)


def test_chainstate_info(rpc_server) -> None:
    result = {
        "best_block_height": 123456,
        "best_block_id": "aabbccdd",
        "best_block_timestamp": {"timestamp": 1700000000},
        "median_time": {"timestamp": 1699999500},
        "is_initial_block_download": False,
    }
    srv = rpc_server(result=result)
    client = Client(srv.url)
    info = client.chainstate_info()
    assert isinstance(info, ChainstateInfo)
    assert info.best_block_height == 123456
    assert info.best_block_id == "aabbccdd"
    assert info.best_block_timestamp == Timestamp(timestamp=1700000000)
    assert info.median_time == Timestamp(timestamp=1699999500)
    assert info.is_initial_block_download is False
    assert srv.capture.method == "chainstate_info"
    client.close()


def test_best_block_id(rpc_server) -> None:
    srv = rpc_server(result="deadbeef01020304")
    client = Client(srv.url)
    assert client.best_block_id() == "deadbeef01020304"
    assert srv.capture.method == "chainstate_best_block_id"
    client.close()


def test_best_block_id_null_result_raises(rpc_server) -> None:
    """A JSON null result for a non-optional str method raises JSONRPCError.

    The null guard must raise a type error mentioning "expected non-empty
    string result" rather than silently returning the string "None".
    """
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="expected non-empty string result") as excinfo:
        client.best_block_id()
    # The null convention in messages is "null", never the Python "None".
    assert "got null" in str(excinfo.value)
    client.close()


def test_best_block_height(rpc_server) -> None:
    srv = rpc_server(result=999)
    client = Client(srv.url)
    assert client.best_block_height() == 999
    assert srv.capture.method == "chainstate_best_block_height"
    client.close()


def test_block_id_at_height_null(rpc_server) -> None:
    """A JSON null result maps to None (unknown height)."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.block_id_at_height(9999999) is None
    assert srv.capture.method == "chainstate_block_id_at_height"
    assert srv.capture.params == {"height": 9999999}
    client.close()


def test_block_id_at_height_non_string_result_raises(rpc_server) -> None:
    """A non-string, non-null result raises instead of being str()-coerced.

    Coercing a JSON number/dict to str would return garbage silently; the
    optional-string decoder must surface it as the JSONRPCError contract.
    """
    srv = rpc_server(result=123456)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="chainstate_block_id_at_height: expected non-empty string result"
    ):
        client.block_id_at_height(7)
    client.close()


def test_block_id_at_height_empty_string_result_raises(rpc_server) -> None:
    """An empty string cannot name a block; the optional-string decoder must
    reject it just like any other garbage result."""
    srv = rpc_server(result="")
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="chainstate_block_id_at_height: expected non-empty string result"
    ):
        client.block_id_at_height(7)
    client.close()


def test_stake_pool_balance(rpc_server) -> None:
    srv = rpc_server(result={"atoms": "100000000000"})
    client = Client(srv.url)
    balance = client.stake_pool_balance("mpool1abc")
    assert balance == Amount(atoms="100000000000")
    assert balance.atoms == "100000000000"
    assert srv.capture.method == "chainstate_stake_pool_balance"
    assert srv.capture.params == {"pool_address": "mpool1abc"}
    client.close()


def test_stake_pool_balance_not_found(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.stake_pool_balance("mpool1missing") is None
    client.close()


def test_get_utxo_serializes_outpoint(rpc_server) -> None:
    """The Outpoint serialises to the daemon's tagged-union wire shape."""
    tx_id = "beefcafe01"
    outpoint = Outpoint(
        source_id=OutpointSourceID(type="Transaction", content=tx_source_content(tx_id)),
        index=0,
    )
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.get_utxo(outpoint) is None  # not found -> None
    assert srv.capture.method == "chainstate_get_utxo"
    assert srv.capture.params == {
        "outpoint": {
            "source_id": {"type": "Transaction", "content": {"tx_id": tx_id}},
            "index": 0,
        }
    }
    client.close()


def _order_payload(nonce: Any) -> dict[str, Any]:
    return {
        "conclude_key": "tql1conclude",
        "initially_asked": {"Coin": {"amount": {"atoms": "100"}}},
        "initially_given": {"Token": {"token_id": "tok1", "amount": {"atoms": "200"}}},
        "ask_balance": {"atoms": "900"},
        "give_balance": {"atoms": "700"},
        "nonce": nonce,
        "is_frozen": False,
    }


def test_order_info_nonce_null(rpc_server) -> None:
    """The daemon sends ``nonce: null`` for active orders -> None (Go SDK bug fix)."""
    srv = rpc_server(result=_order_payload(nonce=None))
    client = Client(srv.url)
    info = client.order_info("ord1xyz")
    assert info is not None
    assert info.nonce is None
    assert info.conclude_key == "tql1conclude"
    assert info.ask_balance == Amount(atoms="900")
    assert info.give_balance == Amount(atoms="700")
    assert info.is_frozen is False
    # Tagged-union payloads pass through as raw decoded JSON.
    assert info.initially_asked == {"Coin": {"amount": {"atoms": "100"}}}
    assert info.initially_given == {"Token": {"token_id": "tok1", "amount": {"atoms": "200"}}}
    client.close()


def test_order_info_nonce_present(rpc_server) -> None:
    srv = rpc_server(result=_order_payload(nonce=7))
    client = Client(srv.url)
    info = client.order_info("ord1xyz")
    assert isinstance(info, OrderInfo)
    assert info.nonce == 7
    client.close()


def test_order_info_not_found(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    assert client.order_info("ord1missing") is None
    client.close()


def test_orders_info_by_currencies_none_filters(rpc_server) -> None:
    """Both filter keys are always sent, as JSON null, when filters are None."""
    srv = rpc_server(result={})
    client = Client(srv.url)
    assert client.orders_info_by_currencies(None, None) == {}
    assert srv.capture.method == "chainstate_orders_info_by_currencies"
    assert srv.capture.params == {"ask_currency": None, "give_currency": None}
    client.close()


def test_orders_info_by_currencies_non_object_result_raises(rpc_server) -> None:
    """A list result cannot decode as the order-id -> order-info mapping;
    the outer shape is validated before any entry is decoded."""
    srv = rpc_server(result=["order-a"])
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="chainstate_orders_info_by_currencies: expected object result"
    ):
        client.orders_info_by_currencies(None, None)
    client.close()


def test_orders_info_by_currencies_null_result_raises(rpc_server) -> None:
    """A null result is a protocol violation, not an empty mapping."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="chainstate_orders_info_by_currencies: expected object result"
    ):
        client.orders_info_by_currencies(None, None)
    client.close()


def test_orders_info_by_currencies_with_filters(rpc_server) -> None:
    srv = rpc_server(result={"ord1": _order_payload(nonce=None)})
    client = Client(srv.url)
    orders = client.orders_info_by_currencies(Currency.coin(), Currency.token("tok1"))
    assert set(orders) == {"ord1"}
    assert isinstance(orders["ord1"], OrderInfo)
    assert orders["ord1"].nonce is None
    # Coin omits content; Token carries the token id.
    assert srv.capture.params == {
        "ask_currency": {"type": "Coin"},
        "give_currency": {"type": "Token", "content": "tok1"},
    }
    client.close()


def test_amount_from_json_valid_string() -> None:
    """A decimal atom string is the only accepted wire shape."""
    assert Amount.from_json({"atoms": "100"}) == Amount(atoms="100")


# ── strict integer decoding (node wire contract) ─────────────────────────────


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(1.9, id="float"),
        pytest.param("123", id="numeric-string"),
        pytest.param(True, id="bool"),
    ],
)
def test_timestamp_from_json_rejects_non_int(bad: object) -> None:
    """Timestamp seconds must be a JSON integer, not float/str/bool."""
    with pytest.raises(ValueError, match="invalid timestamp"):
        Timestamp.from_json({"timestamp": bad})  # type: ignore[dict-item]


def test_chainstate_info_best_block_height_rejects_non_int(rpc_server) -> None:
    """A float ``best_block_height`` is rejected instead of truncated."""
    payload = {
        "best_block_height": 100.5,
        "best_block_id": "aabbccdd",
        "best_block_timestamp": {"timestamp": 1700000000},
        "median_time": {"timestamp": 1699999500},
        "is_initial_block_download": False,
    }
    srv = rpc_server(result=payload)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="invalid best_block_height"):
        client.chainstate_info()
    client.close()


def test_chainstate_info_valid_int_payload_still_decodes(rpc_server) -> None:
    """Real integer payloads keep decoding unchanged (no over-tightening)."""
    payload = {
        "best_block_height": 123456,
        "best_block_id": "aabbccdd",
        "best_block_timestamp": {"timestamp": 1700000000},
        "median_time": {"timestamp": 1699999500},
        "is_initial_block_download": False,
    }
    srv = rpc_server(result=payload)
    client = Client(srv.url)
    info = client.chainstate_info()
    assert info.best_block_height == 123456
    assert info.best_block_timestamp == Timestamp(timestamp=1700000000)
    client.close()


def test_timestamp_from_json_valid_int() -> None:
    """A genuine JSON int still decodes (bool is excluded by isinstance checks)."""
    assert Timestamp.from_json({"timestamp": 1700000000}) == Timestamp(timestamp=1700000000)
    assert Timestamp.from_json({"timestamp": 0}) == Timestamp(timestamp=0)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"atoms": 100}, id="atoms-int"),
        pytest.param({"atoms": None}, id="atoms-null"),
        pytest.param("notadict", id="non-dict-payload"),
    ],
)
def test_amount_from_json_invalid_raises(payload: object) -> None:
    """A JSON number (or any non-string atoms / non-dict payload) is rejected.

    Amounts are decimal atom strings on the wire; accepting a JSON number
    would silently corrupt round-trips.
    """
    with pytest.raises(ValueError, match="invalid amount payload"):
        Amount.from_json(payload)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "atoms",
    [
        pytest.param("", id="empty"),
        pytest.param("12.5", id="fractional"),
        pytest.param("-5", id="negative"),
        pytest.param(" 1", id="whitespace"),
        pytest.param("１２", id="non-ascii-digits"),
    ],
)
def test_amount_atoms_must_be_ascii_decimal_string(atoms: str) -> None:
    """Atoms are unsigned ASCII decimal atom counts; a fractional/signed/blank
    or non-ASCII-digit string is not an atom count (wallet parity)."""
    with pytest.raises(ValueError, match="invalid amount payload"):
        Amount.from_json({"atoms": atoms})


def test_chainstate_info_empty_best_block_id_raises(rpc_server) -> None:
    """An empty string cannot name a block; the identifier guard fires
    through the decode wrapper as the JSONRPCError contract."""
    payload = {
        "best_block_height": 123456,
        "best_block_id": "",
        "best_block_timestamp": {"timestamp": 1700000000},
        "median_time": {"timestamp": 1699999500},
        "is_initial_block_download": False,
    }
    srv = rpc_server(result=payload)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError,
        match="chainstate_info: malformed result.*ChainstateInfo: invalid best_block_id",
    ):
        client.chainstate_info()
    client.close()


# ── block submission result validation ───────────────────────────────────────


def test_submit_block_id_result_accepted(rpc_server) -> None:
    """The daemon's block-id string answer satisfies the submission contract."""
    srv = rpc_server(result="block0102")
    client = Client(srv.url)
    assert client.submit_block("c0ffee") is None
    assert srv.capture.method == "chainstate_submit_block"
    client.close()


@pytest.mark.parametrize(
    "result",
    [
        pytest.param({"id": "block0102"}, id="dict"),
        pytest.param(["block0102"], id="list"),
        pytest.param(7, id="number"),
        pytest.param(True, id="bool"),
        pytest.param("", id="empty-string"),
    ],
)
def test_submit_block_garbage_result_raises(rpc_server, result: object) -> None:
    """A block submission must answer the block id string (or JSON null on
    routes that report no id); a dict/list/number payload cannot name a block
    and must fail loudly instead of decoding to success."""
    srv = rpc_server(result=result)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="submission rejected"):
        client.submit_block("c0ffee")
    client.close()
