"""Transport-level tests for the indexer REST client.

Mirrors the "Transport" and "HTTP error path" sections of
go-sdk/indexer/client_test.go, plus base-URL handling.
"""

from __future__ import annotations

import pytest
import requests

from mintlayer.indexer import Client, HTTPError, IndexerError


class TestClientConstruction:
    def test_defaults(self) -> None:
        client = Client("http://127.0.0.1:3000")
        assert client.api_base == "http://127.0.0.1:3000/api/v2"
        assert client.timeout == 30.0
        client.close()

    def test_timeout_parameter(self) -> None:
        client = Client("http://127.0.0.1:3000", timeout=5.0)
        assert client.timeout == 5.0
        client.close()

    def test_custom_session(self, rest_server) -> None:
        """A caller-supplied session is used for requests."""
        session = requests.Session()
        srv = rest_server(payload={"block_height": 1, "block_id": "x"})
        client = Client(srv.url, session=session)
        assert client._session is session
        assert client.get_tip().block_height == 1
        client.close()
        session.close()


def test_trailing_slash_trimmed(rest_server) -> None:
    """A trailing slash on the base URL must not produce a double slash."""
    srv = rest_server(payload="deadbeef0102")
    client = Client(srv.url + "/")
    assert client.get_block_id_at_height(1) == "deadbeef0102"
    assert srv.capture.path == "/api/v2/chain/1"
    client.close()


def test_paths_land_under_api_v2(rest_server) -> None:
    srv = rest_server(payload={"block_height": 123456, "block_id": "aabbccdd"})
    client = Client(srv.url)
    client.get_tip()
    assert srv.capture.path == "/api/v2/chain/tip"
    assert srv.capture.method == "GET"
    client.close()


def test_http_error_404(rest_server) -> None:
    srv = rest_server(raw='{"error":"NotFound"}\n', status=404)
    client = Client(srv.url)
    with pytest.raises(HTTPError) as excinfo:
        client.get_tip()
    err = excinfo.value
    assert err.status_code == 404
    assert err.body == '{"error":"NotFound"}'  # trailing newline trimmed
    client.close()


def test_http_error_500(rest_server) -> None:
    srv = rest_server(raw="internal error\n", status=500, content_type="text/plain; charset=utf-8")
    client = Client(srv.url)
    with pytest.raises(HTTPError) as excinfo:
        client.get_pool("mpool1abc")
    err = excinfo.value
    assert err.status_code == 500
    assert err.body == "internal error"
    # The rendered text embeds the body through the shared repr-capping
    # helper (repr keeps the body's boundaries visible); the raw body stays
    # available on the attribute.
    assert str(err) == "HTTP 500: 'internal error'"
    client.close()


def test_http_error_huge_body_is_capped(rest_server) -> None:
    """A hostile multi-kilobyte error page must not flood the rendered
    error; the raw body stays available on the attribute."""
    huge = "boom: " + "x" * 5000
    srv = rest_server(raw=huge, status=503)
    client = Client(srv.url)
    with pytest.raises(HTTPError) as excinfo:
        client.get_tip()
    assert excinfo.value.body == huge
    assert len(str(excinfo.value)) < 300
    assert "...<truncated>" in str(excinfo.value)
    client.close()


def test_block_id_at_height_404(rest_server) -> None:
    """Unknown height -> HTTPError 404 (no JSON body)."""
    srv = rest_server(raw="not found\n", status=404)
    client = Client(srv.url)
    with pytest.raises(HTTPError) as excinfo:
        client.get_block_id_at_height(9999999)
    assert excinfo.value.status_code == 404
    assert excinfo.value.body == "not found"
    client.close()


def test_transaction_merkle_path_404(rest_server) -> None:
    """Merkle path is 404 until the transaction is included in a block."""
    srv = rest_server(raw='{"error":"NotFound"}', status=404)
    client = Client(srv.url)
    with pytest.raises(HTTPError) as excinfo:
        client.get_transaction_merkle_path("tx01")
    assert excinfo.value.status_code == 404
    client.close()


def test_invalid_json_raises_indexer_error(rest_server) -> None:
    """A 200 response with a non-JSON body raises IndexerError, not HTTPError."""
    srv = rest_server(raw="this is not json", status=200)
    client = Client(srv.url)
    with pytest.raises(IndexerError, match="decode response"):
        client.get_tip()
    client.close()


# ── hostile transport responses (decode barriers, redirect rejection) ────────


def test_deeply_nested_json_body_raises_indexer_error(rest_server) -> None:
    """A pathological (deeply nested) JSON body raises the documented
    IndexerError contract, never a raw RecursionError from the decoder."""
    deep_body = "[" * 100_000 + "]" * 100_000
    srv = rest_server(raw=deep_body)
    client = Client(srv.url)
    with pytest.raises(IndexerError, match="decode response") as excinfo:
        client.get_tip()
    # The decoder's RecursionError is chained as the cause, not let loose.
    assert isinstance(excinfo.value.__cause__, RecursionError)
    client.close()


def test_get_redirect_rejected_not_followed(rest_server, redirect_server) -> None:
    """A 3xx answer to a query is a hard error; the request is never re-sent
    to the Location target (queries must stay on the configured indexer)."""
    target = rest_server(payload={"block_height": 1, "block_id": "x"})
    srv = redirect_server(status=307, location=f"{target.url}/api/v2/chain/tip")
    client = Client(srv.url)
    with pytest.raises(IndexerError, match="http redirect rejected: 307"):
        client.get_tip()
    assert srv.capture.request_count == 1
    assert target.capture.request_count == 0
    client.close()


def test_post_text_redirect_rejected_not_followed(rest_server, redirect_server) -> None:
    """The transaction submission POST must not be replayed to whatever host
    the Location header names."""
    target = rest_server(payload="submitted01")
    srv = redirect_server(status=307, location=f"{target.url}/api/v2/transaction")
    client = Client(srv.url)
    with pytest.raises(IndexerError, match="http redirect rejected: 307"):
        client.submit_transaction("cafebabe")
    assert srv.capture.request_count == 1
    assert target.capture.request_count == 0
    client.close()
