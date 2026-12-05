"""Hostile-response regression tests for the wallet decode contract.

Every wallet call must surface a malformed daemon payload as the documented
JSONRPCError contract — never a raw KeyError/TypeError/AttributeError, a
str()-laundered field, or a null result decoded as a zero value. Direct
``from_json`` tests pin the ValueError semantics that the decode wrapper
converts; the client-level tests pin the JSONRPCError the caller actually
sees.
"""

from __future__ import annotations

import pytest

from mintlayer.wallet import (
    ActiveOrder,
    AddressWithUsage,
    Amount,
    Client,
    ComposedTx,
    ComposeParams,
    CreateWalletParams,
    CreateWalletResult,
    JSONRPCError,
    OrderCreated,
    Outpoint,
    OutpointSourceID,
    OwnOrder,
    RevealPublicKeyResult,
    SendParams,
    SendResult,
    SignedTx,
    SubmitResult,
    Timestamp,
    TxInspection,
    TxStats,
    WalletInfo,
    WalletTx,
)
from mintlayer.wallet.types import (
    AccountInfo,
    BestBlock,
    DelegationInfo,
    MnemonicContent,
    MnemonicResult,
    OwnedPool,
    WalletExtraInfo,
)


def _send_payload(**overrides: object) -> dict:
    payload: dict = {
        "tx_id": "tx01",
        "fees": {"coins": {"atoms": "10000"}, "tokens": {}},
        "broadcasted": True,
    }
    payload.update(overrides)
    return payload


# ── decode wrapper: malformed payloads become JSONRPCError ───────────────────


def test_wallet_info_string_result_raises_jsonrpc_error(rpc_server) -> None:
    """A bare string result cannot decode as WalletInfo and must surface as
    the documented JSONRPCError, never a raw TypeError."""
    srv = rpc_server(result="ok")
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="wallet_info: malformed result"):
        client.get_wallet_info()
    client.close()


def test_get_balance_int_coins_raises_jsonrpc_error(rpc_server) -> None:
    """``coins`` as a bare JSON number is a protocol violation: amounts are
    decimal atom strings on the wire."""
    srv = rpc_server(result={"coins": 123})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="account_balance: malformed result"):
        client.get_balance(0)
    client.close()


def test_staking_list_pools_scalar_item_raises_jsonrpc_error(rpc_server) -> None:
    """A list of bare numbers cannot decode as OwnedPool entries."""
    srv = rpc_server(result=[5])
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="staking_list_pools: malformed result"):
        client.list_owned_pools(0)
    client.close()


def test_transaction_list_by_address_dict_result_raises(rpc_server) -> None:
    """A dict result cannot decode as a transaction list."""
    srv = rpc_server(result={"k": 1})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="transaction_list_by_address: expected list result"):
        client.list_transactions_by_address(0, None, 20)
    client.close()


def test_transaction_list_by_address_bad_item_raises(rpc_server) -> None:
    """A dict entry inside the list surfaces as JSONRPCError, never a raw
    KeyError from the decoder."""
    srv = rpc_server(result=[{"k": 1}])
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="transaction_list_by_address: malformed result"):
        client.list_transactions_by_address(0, None, 20)
    client.close()


def test_send_result_empty_coins_object_raises_jsonrpc_error(rpc_server) -> None:
    """A fee ``coins`` payload without its atoms key cannot decode to the
    zero amount: that would silently hide the real fee."""
    srv = rpc_server(result=_send_payload(fees={"coins": {}, "tokens": {}}))
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="address_send: malformed result.*invalid amount payload"
    ):
        client.address_send(
            SendParams(account=0, address="tmltool1dest", amount=Amount(decimal="1"))
        )
    client.close()


# ── null results are protocol violations, not zero values ────────────────────


def test_get_balance_null_result_raises(rpc_server) -> None:
    """A null result is a protocol violation, not a zero balance."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="account_balance: expected object result, got null"):
        client.get_balance(0)
    client.close()


def test_wallet_create_null_result_raises(rpc_server) -> None:
    """A null wallet_create result cannot decode to "no mnemonic"."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="wallet_create: expected object result, got null"):
        client.create_wallet(CreateWalletParams(path="/tmp/test.db", store_seed_phrase=True))
    client.close()


def test_staking_pool_balance_null_result_raises(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="staking_pool_balance: expected object result, got null"
    ):
        client.get_pool_balance(0, "pool1abc")
    client.close()


def test_staking_pool_balance_null_balance_raises(rpc_server) -> None:
    """A null balance would decode to a zero amount and silently misreport
    pool funds; the daemon must send the amount object."""
    srv = rpc_server(result={"balance": None})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="staking_pool_balance: expected balance object"):
        client.get_pool_balance(0, "pool1abc")
    client.close()


def test_staking_pool_balance_missing_balance_raises(rpc_server) -> None:
    srv = rpc_server(result={})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="staking_pool_balance: expected balance object"):
        client.get_pool_balance(0, "pool1abc")
    client.close()


def test_staking_pool_balance_string_balance_raises(rpc_server) -> None:
    srv = rpc_server(result={"balance": "5"})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="staking_pool_balance: malformed result"):
        client.get_pool_balance(0, "pool1abc")
    client.close()


def test_staking_pool_balance_valid_amount_still_decodes(rpc_server) -> None:
    srv = rpc_server(result={"balance": {"atoms": "50000000000000", "decimal": "500000.0"}})
    client = Client(srv.url)
    assert client.get_pool_balance(0, "pool1abc") == Amount(
        atoms="50000000000000", decimal="500000.0"
    )
    client.close()


def test_order_list_own_null_result_raises(rpc_server) -> None:
    """A null list result is a protocol violation, not an empty list."""
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="order_list_own: expected list result, got null"):
        client.list_own_orders(0)
    client.close()


def test_order_list_own_empty_list_still_decodes(rpc_server) -> None:
    """A real (empty) JSON list from the daemon keeps decoding to []."""
    srv = rpc_server(result=[])
    client = Client(srv.url)
    assert client.list_own_orders(0) == []
    client.close()


def test_delegation_list_ids_null_result_raises(rpc_server) -> None:
    srv = rpc_server(result=None)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="delegation_list_ids: expected list result, got null"):
        client.list_delegations(0)
    client.close()


# ── scalar/type strictness in the wallet decoders ────────────────────────────


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"atoms": 123}, id="atoms-int"),
        pytest.param({"atoms": None}, id="atoms-null"),
        pytest.param({}, id="atoms-missing"),
        pytest.param("100", id="non-dict-payload"),
        pytest.param({"atoms": "1", "decimal": 5}, id="decimal-int"),
    ],
)
def test_amount_from_json_invalid_raises(payload: object) -> None:
    """Amounts are decimal atom strings on the wire; a JSON number would
    silently corrupt round-trips (node/types.py semantics)."""
    with pytest.raises(ValueError, match="invalid amount payload"):
        Amount.from_json(payload)  # type: ignore[arg-type]


def test_amount_from_json_valid_payloads_unchanged() -> None:
    """Well-formed amounts (decimal optional) keep decoding unchanged."""
    assert Amount.from_json({"atoms": "100"}) == Amount(atoms="100")
    assert Amount.from_json({"atoms": "1", "decimal": "0.1"}) == Amount(atoms="1", decimal="0.1")
    assert Amount.from_json({"atoms": "0"}) == Amount(atoms="0")
    assert Amount.from_json({"atoms": "18446744073709551615"}).atoms == "18446744073709551615"


@pytest.mark.parametrize(
    "atoms",
    [
        pytest.param("", id="empty"),
        pytest.param("12.5", id="fractional"),
        pytest.param("-5", id="negative"),
        pytest.param("+5", id="signed"),
        pytest.param(" 1", id="leading-space"),
        pytest.param("1 ", id="trailing-space"),
        pytest.param("１２", id="non-ascii-digits"),
    ],
)
def test_amount_atoms_must_be_ascii_decimal_string(atoms: str) -> None:
    """Atoms are unsigned ASCII decimal atom counts: fractional/signed/blank
    or non-ASCII-digit strings are not amounts and would corrupt round-trips
    (mirrors node/types.py Amount.from_json)."""
    with pytest.raises(ValueError, match="invalid amount payload"):
        Amount.from_json({"atoms": atoms})


@pytest.mark.parametrize(
    "decimal",
    [
        pytest.param("", id="empty"),
        pytest.param(1.5, id="float"),
    ],
)
def test_amount_decimal_when_present_must_be_nonempty_str(decimal: object) -> None:
    with pytest.raises(ValueError, match="invalid amount payload"):
        Amount.from_json({"atoms": "1", "decimal": decimal})


@pytest.mark.parametrize(
    "decimal",
    [
        pytest.param(None, id="null"),
    ],
)
def test_amount_decimal_null_decodes_as_absent(decimal: object) -> None:
    """decimal is omitempty and Go leaves plain strings unchanged on JSON
    null, so an explicit null decodes like an absent key (the codebase-wide
    pointer convention, e.g. MnemonicResult.content)."""
    assert Amount.from_json({"atoms": "1", "decimal": decimal}).decimal == ""


def test_amount_decimal_absent_decodes_to_empty() -> None:
    """decimal is omitempty: an absent key decodes to the empty default."""
    assert Amount.from_json({"atoms": "7"}).decimal == ""


# ── identifier and string-field strictness ──────────────────────────────


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(1.9, id="float"),
        pytest.param("1700000000", id="numeric-string"),
        pytest.param(True, id="bool"),
    ],
)
def test_timestamp_from_json_rejects_non_int(bad: object) -> None:
    """Timestamp seconds must be a JSON integer; a float would be truncated
    by int() coercion."""
    with pytest.raises(ValueError, match="invalid timestamp"):
        Timestamp.from_json({"timestamp": bad})  # type: ignore[dict-item]


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param("false", id="string-false"),
        pytest.param(0, id="number-zero"),
        pytest.param(None, id="null"),
    ],
)
def test_send_result_broadcasted_non_bool_raises(bad: object) -> None:
    """The string "false" (or 0/null) must never coerce to False."""
    with pytest.raises(ValueError, match="invalid broadcasted"):
        SendResult.from_json(_send_payload(broadcasted=bad))


def test_send_result_broadcasted_string_raises_jsonrpc_error(rpc_server) -> None:
    """The same malformed broadcasted surfaces as JSONRPCError via the client."""
    srv = rpc_server(result=_send_payload(broadcasted="false"))
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="address_send: malformed result.*invalid broadcasted"):
        client.address_send(
            SendParams(account=0, address="tmltool1dest", amount=Amount(decimal="1"))
        )
    client.close()


def test_address_used_non_bool_raises() -> None:
    """``used`` is a JSON boolean; 1/0 or "true" is a protocol violation."""
    with pytest.raises(ValueError, match="invalid used"):
        AddressWithUsage.from_json({"address": "tmltool1abc", "used": 1, "coins": {"atoms": "0"}})


def test_active_order_is_own_non_bool_raises() -> None:
    with pytest.raises(ValueError, match="invalid is_own"):
        ActiveOrder.from_json(
            {
                "order_id": "ord1",
                "initially_asked": {"type": "Coin", "content": {"amount": {"atoms": "1"}}},
                "initially_given": {"type": "Coin", "content": {"amount": {"atoms": "2"}}},
                "ask_balance": {"atoms": "1"},
                "give_balance": {"atoms": "2"},
                "is_own": "true",
            }
        )


def test_own_order_frozen_flags_non_bool_raise() -> None:
    payload = {
        "order_id": "ord1",
        "initially_asked": {"type": "Coin", "content": {"amount": {"atoms": "1"}}},
        "initially_given": {"type": "Coin", "content": {"amount": {"atoms": "2"}}},
        "existing_order_data": None,
        "is_marked_as_frozen_in_wallet": "false",
        "is_marked_as_concluded_in_wallet": True,
    }
    with pytest.raises(ValueError, match="invalid is_marked_as_frozen_in_wallet"):
        OwnOrder.from_json(payload)


def test_order_state_is_frozen_non_bool_raises() -> None:
    payload = {
        "ask_balance": {"atoms": "1"},
        "give_balance": {"atoms": "2"},
        "is_frozen": "false",
        "creation_timestamp": {"timestamp": 1700000000},
    }
    with pytest.raises(ValueError, match="invalid is_frozen"):
        OwnOrder.from_json(
            {
                "order_id": "ord1",
                "initially_asked": {"type": "Coin", "content": {"amount": {"atoms": "1"}}},
                "initially_given": {"type": "Coin", "content": {"amount": {"atoms": "2"}}},
                "existing_order_data": payload,
                "is_marked_as_frozen_in_wallet": True,
                "is_marked_as_concluded_in_wallet": True,
            }
        )


def test_wallet_tx_string_height_raises() -> None:
    """``height: "42000"`` is a protocol violation, never int()-coerced."""
    with pytest.raises(ValueError, match="invalid height"):
        WalletTx.from_json({"id": "tx1", "height": "42000", "timestamp": {"timestamp": 1700000000}})


def test_wallet_tx_string_height_raises_jsonrpc_error(rpc_server) -> None:
    srv = rpc_server(
        result=[{"id": "tx1", "height": "42000", "timestamp": {"timestamp": 1700000000}}]
    )
    client = Client(srv.url)
    with pytest.raises(
        JSONRPCError, match="transaction_list_by_address: malformed result.*invalid height"
    ):
        client.list_transactions_by_address(0, None, 20)
    client.close()


def test_best_block_string_height_raises_jsonrpc_error(rpc_server) -> None:
    srv = rpc_server(result={"height": "42000", "id": "deadbeef"})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="wallet_best_block: malformed result.*invalid height"):
        client.best_block()
    client.close()


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(1.5, id="float"),
        pytest.param("2", id="numeric-string"),
    ],
)
def test_tx_stats_non_int_raises(bad: object) -> None:
    """Input/signature counts must be JSON integers (no int() coercion)."""
    with pytest.raises(ValueError, match="invalid num_inputs"):
        TxStats.from_json({"num_inputs": bad, "total_signatures": 2})


def test_composed_tx_invalid_hex_raises() -> None:
    """ComposedTx.hex is the encoded partial transaction; an empty or null
    hex cannot be signed or submitted."""
    fees = {"coins": {"atoms": "10"}, "tokens": {}}
    with pytest.raises(ValueError, match="ComposedTx: invalid hex"):
        ComposedTx.from_json({"hex": "", "fees": fees})
    with pytest.raises(ValueError, match="ComposedTx: invalid hex"):
        ComposedTx.from_json({"hex": None, "fees": fees})


@pytest.mark.parametrize(
    "tx_id",
    [
        pytest.param("", id="empty"),
        pytest.param(None, id="null"),
        pytest.param(5, id="number"),
    ],
)
def test_wallet_tx_invalid_id_raises(tx_id: object) -> None:
    with pytest.raises(ValueError, match="WalletTx: invalid id"):
        WalletTx.from_json({"id": tx_id, "height": 1, "timestamp": {"timestamp": 1700000000}})


def test_wallet_info_invalid_wallet_id_raises() -> None:
    with pytest.raises(ValueError, match="WalletInfo: invalid wallet_id"):
        WalletInfo.from_json(
            {
                "wallet_id": "",
                "account_names": [],
                "extra_info": {"type": "SoftwareWallet"},
            }
        )


@pytest.mark.parametrize(
    "names",
    [
        pytest.param("Main", id="bare-string"),
        pytest.param(["Main", 5], id="number-entry"),
        pytest.param(["Main", None], id="null-entry"),
        pytest.param({"Main": 1}, id="dict"),
    ],
)
def test_wallet_info_account_names_must_be_list_of_str(names: object) -> None:
    with pytest.raises(ValueError, match="WalletInfo: invalid account_names"):
        WalletInfo.from_json(
            {
                "wallet_id": "aabb1234",
                "account_names": names,
                "extra_info": {"type": "SoftwareWallet"},
            }
        )


@pytest.mark.parametrize(
    "names",
    [
        pytest.param(None, id="null"),
        pytest.param([], id="empty-list"),
    ],
)
def test_wallet_info_account_names_absent_or_null_decode_to_empty(names: object) -> None:
    """Go decodes a null JSON array into a nil slice; absent/null means no
    names, exactly like the tokens-null→{} daemon behaviour."""
    info = WalletInfo.from_json(
        {
            "wallet_id": "aabb1234",
            "account_names": names,
            "extra_info": {"type": "SoftwareWallet"},
        }
    )
    assert info.account_names == []


def test_wallet_extra_info_invalid_type_raises() -> None:
    with pytest.raises(ValueError, match="WalletExtraInfo: invalid type"):
        WalletExtraInfo.from_json({"type": ""})
    with pytest.raises(ValueError, match="WalletExtraInfo: invalid type"):
        WalletExtraInfo.from_json({"type": None})


@pytest.mark.parametrize(
    "block_id",
    [
        pytest.param("", id="empty"),
        pytest.param(None, id="null"),
        pytest.param(5, id="number"),
    ],
)
def test_best_block_invalid_id_raises(block_id: object) -> None:
    with pytest.raises(ValueError, match="BestBlock: invalid id"):
        BestBlock.from_json({"height": 42000, "id": block_id})


@pytest.mark.parametrize(
    ("account", "name"),
    [
        pytest.param("1", "Savings", id="account-string"),
        pytest.param(1.5, "Savings", id="account-float"),
        pytest.param(True, "Savings", id="account-bool"),
        pytest.param(1, 5, id="name-number"),
    ],
)
def test_account_info_invalid_fields_raise(account: object, name: object) -> None:
    """``account`` stays type-checked and ``name`` accepts only str/null:
    a non-string name is a protocol violation."""
    with pytest.raises(ValueError, match="invalid account|invalid name"):
        AccountInfo.from_json({"account": account, "name": name})


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        pytest.param(None, "", id="name-null"),
        pytest.param("", "", id="name-empty"),
        pytest.param("Savings", "Savings", id="named"),
    ],
)
def test_account_info_optional_name_decodes(name: object, expected: str) -> None:
    """``name`` is optional on the wire: rename_account removes a name by
    sending JSON null, so an unnamed account decodes with name=""."""
    assert AccountInfo.from_json({"account": 0, "name": name}) == AccountInfo(
        account=0, name=expected
    )


@pytest.mark.parametrize(
    "pool_id",
    [
        pytest.param("", id="empty"),
        pytest.param(None, id="null"),
    ],
)
def test_owned_pool_invalid_pool_id_raises(pool_id: object) -> None:
    payload = {
        "pool_id": pool_id,
        "pledge": {"atoms": "1"},
        "balance": {"atoms": "1"},
        "margin_ratio_per_thousand": "1000",
        "cost_per_block": {"atoms": "1"},
    }
    with pytest.raises(ValueError, match="OwnedPool: invalid pool_id"):
        OwnedPool.from_json(payload)


@pytest.mark.parametrize(
    "field",
    [
        pytest.param("delegation_id", id="delegation-id"),
        pytest.param("pool_id", id="pool-id"),
    ],
)
def test_delegation_info_invalid_ids_raise(field: str) -> None:
    payload = {"delegation_id": "del1", "pool_id": "pool1", "balance": {"atoms": "1"}}
    payload[field] = ""
    with pytest.raises(ValueError, match=f"DelegationInfo: invalid {field}"):
        DelegationInfo.from_json(payload)


def test_address_with_usage_invalid_address_raises() -> None:
    with pytest.raises(ValueError, match="AddressWithUsage: invalid address"):
        AddressWithUsage.from_json({"address": "", "used": False, "coins": {"atoms": "0"}})
    with pytest.raises(ValueError, match="AddressWithUsage: invalid address"):
        AddressWithUsage.from_json({"address": None, "used": False, "coins": {"atoms": "0"}})


@pytest.mark.parametrize(
    "field",
    [
        pytest.param("public_key_hex", id="hex"),
        pytest.param("public_key_address", id="address"),
    ],
)
def test_reveal_public_key_result_invalid_fields_raise(field: str) -> None:
    payload = {"public_key_hex": "02aabbccdd", "public_key_address": "tmltool1pubkey"}
    payload[field] = None
    with pytest.raises(ValueError, match=f"RevealPublicKeyResult: invalid {field}"):
        RevealPublicKeyResult.from_json(payload)
    payload[field] = ""
    with pytest.raises(ValueError, match=f"RevealPublicKeyResult: invalid {field}"):
        RevealPublicKeyResult.from_json(payload)


def test_reveal_public_key_result_valid_unchanged() -> None:
    got = RevealPublicKeyResult.from_json(
        {"public_key_hex": "02aabbccdd", "public_key_address": "tmltool1pubkey"}
    )
    assert got.public_key_hex == "02aabbccdd"
    assert got.public_key_address == "tmltool1pubkey"


@pytest.mark.parametrize(
    "index",
    [
        pytest.param("0", id="numeric-string"),
        pytest.param(1.0, id="float"),
        pytest.param(True, id="bool"),
        pytest.param(None, id="null"),
    ],
)
def test_outpoint_index_must_be_int(index: object) -> None:
    """An outpoint index is a JSON integer; int() coercion of "0"/1.0/True
    would silently accept garbage from the daemon."""
    with pytest.raises(ValueError, match="invalid index"):
        Outpoint.from_json(
            {
                "source_id": {"type": "Transaction", "content": {"tx_id": "tx01"}},
                "index": index,
            }
        )


def test_outpoint_valid_unchanged() -> None:
    got = Outpoint.from_json(
        {
            "source_id": {"type": "Transaction", "content": {"tx_id": "tx01"}},
            "index": 0,
        }
    )
    assert got == Outpoint(
        source_id=OutpointSourceID(type="Transaction", content={"tx_id": "tx01"}), index=0
    )


@pytest.mark.parametrize(
    "tx_id",
    [
        pytest.param("", id="empty"),
        pytest.param(None, id="null"),
        pytest.param(5, id="number"),
        pytest.param({}, id="dict"),
    ],
)
def test_send_result_invalid_tx_id_raises(tx_id: object) -> None:
    """A null tx_id must raise, not launder into the garbage id "None"."""
    with pytest.raises(ValueError, match="SendResult: invalid tx_id"):
        SendResult.from_json(_send_payload(tx_id=tx_id))


@pytest.mark.parametrize(
    "tx_id",
    [
        pytest.param("", id="empty"),
        pytest.param(None, id="null"),
        pytest.param(5, id="number"),
    ],
)
def test_submit_result_invalid_tx_id_raises(tx_id: object) -> None:
    with pytest.raises(ValueError, match="SubmitResult: invalid tx_id"):
        SubmitResult.from_json({"tx_id": tx_id})


def test_submit_transaction_null_tx_id_raises_jsonrpc_error(rpc_server) -> None:
    """A null tx_id in the daemon's submission answer surfaces as
    JSONRPCError via the decode wrapper."""
    srv = rpc_server(result={"tx_id": None})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="node_submit_transaction: malformed result"):
        client.submit_transaction("cafebabe01020304")
    client.close()


def test_signed_tx_empty_hex_raises() -> None:
    with pytest.raises(ValueError, match="SignedTx: invalid hex"):
        SignedTx.from_json({"hex": ""})


def test_order_created_invalid_ids_raise() -> None:
    with pytest.raises(ValueError, match="OrderCreated: invalid order_id"):
        OrderCreated.from_json({"order_id": "", "tx_id": "tx1", "broadcasted": True})
    with pytest.raises(ValueError, match="OrderCreated: invalid tx_id"):
        OrderCreated.from_json({"order_id": "ord1", "tx_id": None, "broadcasted": True})


def test_own_order_empty_id_raises() -> None:
    with pytest.raises(ValueError, match="OwnOrder: invalid order_id"):
        OwnOrder.from_json(
            {
                "order_id": "",
                "initially_asked": {"type": "Coin", "content": {"amount": {"atoms": "1"}}},
                "initially_given": {"type": "Coin", "content": {"amount": {"atoms": "2"}}},
                "existing_order_data": None,
                "is_marked_as_frozen_in_wallet": False,
                "is_marked_as_concluded_in_wallet": False,
            }
        )


def test_new_address_null_field_raises(rpc_server) -> None:
    """A null address must raise, not decode to the string "None"."""
    srv = rpc_server(result={"address": None})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="address_new: invalid address"):
        client.new_address(0)
    client.close()


def test_new_address_missing_field_raises(rpc_server) -> None:
    srv = rpc_server(result={})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="address_new: invalid address"):
        client.new_address(0)
    client.close()


def test_reveal_public_key_null_field_raises(rpc_server) -> None:
    srv = rpc_server(result={"public_key_hex": None, "public_key_address": "tmltool1pubkey"})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="address_reveal_public_key: invalid public_key_hex"):
        client.reveal_public_key(0, "tmltool1abc")
    client.close()


@pytest.mark.parametrize(
    "result",
    [
        pytest.param("abcdef", id="bare-string"),
        pytest.param(None, id="null"),
        pytest.param({"tx": "x"}, id="dict"),
        pytest.param(["tx1", None], id="null-entry"),
        pytest.param(["tx1", 5], id="number-entry"),
        pytest.param(["tx1", ""], id="empty-entry"),
    ],
)
def test_list_pending_transactions_invalid_result_raises(rpc_server, result: object) -> None:
    """Pending ids must be a list of non-empty strings; anything else is a
    protocol violation instead of str()-coerced garbage entries."""
    srv = rpc_server(result=result)
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="transaction_list_pending"):
        client.list_pending_transactions(0)
    client.close()


def test_list_pending_transactions_valid_unchanged(rpc_server) -> None:
    srv = rpc_server(result=["tx1", "tx2"])
    client = Client(srv.url)
    assert client.list_pending_transactions(0) == ["tx1", "tx2"]
    client.close()


# ── pointer fields distinguish null from empty objects ───────────────────────


def test_tx_inspection_empty_fees_object_raises() -> None:
    """An empty fees object is not "no fees": it is a malformed breakdown
    (KeyError on its required keys; the decode wrapper converts it to the
    JSONRPCError contract). Pointer semantics are ``is not None``, never
    truthiness, so an empty object cannot silently decode to "fees absent"."""
    with pytest.raises(KeyError):
        TxInspection.from_json({"stats": {"num_inputs": 1, "total_signatures": 1}, "fees": {}})


def test_tx_inspection_null_fees_decodes_to_none() -> None:
    got = TxInspection.from_json({"stats": {"num_inputs": 1, "total_signatures": 1}, "fees": None})
    assert got.fees is None


def test_tx_inspection_real_fees_still_decode() -> None:
    got = TxInspection.from_json(
        {
            "stats": {"num_inputs": 2, "total_signatures": 2},
            "fees": {"coins": {"atoms": "10000"}, "tokens": {}},
        }
    )
    assert got.fees is not None
    assert got.fees.coins.atoms == "10000"


def test_own_order_empty_existing_order_data_raises() -> None:
    """``existing_order_data`` is a pointer: null means "no prior state", but
    an empty object is a malformed order state (KeyError on its required
    keys; the decode wrapper converts it to the JSONRPCError contract)."""
    payload = {
        "order_id": "ord1",
        "initially_asked": {"type": "Coin", "content": {"amount": {"atoms": "1"}}},
        "initially_given": {"type": "Coin", "content": {"amount": {"atoms": "2"}}},
        "existing_order_data": {},
        "is_marked_as_frozen_in_wallet": False,
        "is_marked_as_concluded_in_wallet": False,
    }
    with pytest.raises(KeyError):
        OwnOrder.from_json(payload)


def test_own_order_null_existing_order_data_decodes_to_none() -> None:
    payload = {
        "order_id": "ord1",
        "initially_asked": {"type": "Coin", "content": {"amount": {"atoms": "1"}}},
        "initially_given": {"type": "Coin", "content": {"amount": {"atoms": "2"}}},
        "existing_order_data": None,
        "is_marked_as_frozen_in_wallet": False,
        "is_marked_as_concluded_in_wallet": False,
    }
    assert OwnOrder.from_json(payload).existing_order_data is None


# ── seed phrase payload validation ───────────────────────────────────────────


def test_create_wallet_result_non_dict_mnemonic_raises() -> None:
    """A non-object mnemonic payload cannot decode; the seed phrase must
    never be silently dropped from the one place the caller reads it."""
    with pytest.raises(ValueError, match="CreateWalletResult: invalid mnemonic"):
        CreateWalletResult.from_json({"mnemonic": "ok"})


def test_create_wallet_result_null_mnemonic_still_absent() -> None:
    """An explicit JSON null mnemonic decodes to "absent" (Go nil pointer)."""
    assert CreateWalletResult.from_json({"mnemonic": None}).mnemonic is None


@pytest.mark.parametrize(
    "content",
    [
        pytest.param({"mnemonic": ""}, id="empty"),
        pytest.param({"mnemonic": "   "}, id="whitespace-only"),
        pytest.param({"mnemonic": None}, id="null"),
        pytest.param({"mnemonic": 5}, id="number"),
        pytest.param({}, id="key-missing"),
    ],
)
def test_mnemonic_content_invalid_seed_raises(content: dict) -> None:
    """A seed phrase is the wallet's root secret: empty or whitespace-only
    strings are malformed payloads, never valid phrases."""
    with pytest.raises(ValueError):
        MnemonicContent.from_json(content)


@pytest.mark.parametrize(
    "seed_type",
    [
        pytest.param(None, id="null"),
        pytest.param("", id="empty"),
        pytest.param(5, id="number"),
    ],
)
def test_mnemonic_result_invalid_type_raises(seed_type: object) -> None:
    with pytest.raises(ValueError, match="MnemonicResult: invalid type"):
        MnemonicResult.from_json({"type": seed_type, "content": None})


def test_mnemonic_result_missing_type_raises() -> None:
    with pytest.raises(ValueError, match="MnemonicResult: invalid type"):
        MnemonicResult.from_json({"content": {"mnemonic": "word1 word2"}})


def test_create_wallet_non_dict_mnemonic_raises_jsonrpc_error(rpc_server) -> None:
    srv = rpc_server(result={"mnemonic": "ok"})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="wallet_create: malformed result"):
        client.create_wallet(CreateWalletParams(path="/tmp/test.db", store_seed_phrase=True))
    client.close()


def test_create_wallet_empty_seed_raises_jsonrpc_error(rpc_server) -> None:
    srv = rpc_server(result={"mnemonic": {"type": "NewlyGenerated", "content": {"mnemonic": "  "}}})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="wallet_create: malformed result"):
        client.create_wallet(CreateWalletParams(path="/tmp/test.db", store_seed_phrase=True))
    client.close()


def test_create_wallet_valid_seed_still_decodes(rpc_server) -> None:
    mnemonic = "word1 word2 word3 word4 word5 word6 word7 word8 word9 word10 word11 word12"
    srv = rpc_server(
        result={"mnemonic": {"type": "NewlyGenerated", "content": {"mnemonic": mnemonic}}}
    )
    client = Client(srv.url)
    got = client.create_wallet(CreateWalletParams(path="/tmp/test.db", store_seed_phrase=True))
    assert got.mnemonic is not None
    assert got.mnemonic.content is not None
    assert got.mnemonic.content.mnemonic == mnemonic
    client.close()


# ── digit-strict amounts and identifier guards surface via the client ────────


def test_amount_fractional_atoms_raises_jsonrpc_error(rpc_server) -> None:
    """Atoms like "1.5" are not atom counts and must fail the whole call."""
    srv = rpc_server(result={"coins": {"atoms": "1.5"}, "tokens": {}})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="account_balance: malformed result"):
        client.get_balance(0)
    client.close()


def test_composed_tx_empty_hex_raises_jsonrpc_error(rpc_server) -> None:
    srv = rpc_server(result={"hex": "", "fees": {"coins": {"atoms": "10"}, "tokens": {}}})
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="transaction_compose: malformed result"):
        client.compose_transaction(ComposeParams(outputs=[{"output": "raw"}]))
    client.close()


def test_wallet_info_bad_account_names_raises_jsonrpc_error(rpc_server) -> None:
    srv = rpc_server(
        result={
            "wallet_id": "aabb1234",
            "account_names": "Main",
            "extra_info": {"type": "SoftwareWallet"},
        }
    )
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="wallet_info: malformed result.*account_names"):
        client.get_wallet_info()
    client.close()


def test_huge_daemon_payload_does_not_flood_error_message(rpc_server) -> None:
    """A hostile megabyte-scale payload must produce a bounded error message
    (the shared repr-capping helper), never a megabyte-long exception."""
    huge_entry = {"pool_id": "x" * 5000, "pledge": "y" * 5000}
    srv = rpc_server(result=[huge_entry])
    client = Client(srv.url)
    with pytest.raises(JSONRPCError, match="staking_list_pools: malformed result") as excinfo:
        client.list_owned_pools(0)
    assert len(str(excinfo.value)) < 500
    assert "...<truncated>" in str(excinfo.value)
    client.close()
