"""Tests for the lenient numeric decoders (mintlayer.indexer.number).

Mirrors go-sdk/indexer/number.go semantics: out-of-contract payload shapes
must raise IndexerError (the library's codec failure), never a bare
TypeError from float()/str conversion.
"""

from __future__ import annotations

import pytest

from mintlayer.indexer import IndexerError
from mintlayer.indexer.number import parse_per_thousand, parse_uint64


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(None, id="null"),
        pytest.param([1], id="list"),
    ],
)
def test_parse_per_thousand_non_scalar_raises_indexer_error(data: object) -> None:
    """None/list payloads raise IndexerError instead of a bare TypeError."""
    with pytest.raises(IndexerError, match="PerThousand: invalid value"):
        parse_per_thousand(data)


@pytest.mark.parametrize(
    "data",
    [
        10**5000,
        -(10**5000),
    ],
    ids=["huge-positive-int", "huge-negative-int"],
)
def test_parse_per_thousand_huge_int_raises_indexer_error(data: int) -> None:
    """Out-of-range ints raise a typed error without rendering the digits."""
    with pytest.raises(IndexerError, match="PerThousand: value out of range"):
        parse_per_thousand(data)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("1" * 21, id="21_digits"),
        pytest.param("18446744073709551616", id="uint64_max_plus_one"),
    ],
)
def test_parse_uint64_overlong_numeric_string_raises_indexer_error(data: str) -> None:
    """Numeric strings longer than 20 digits cannot be uint64 values."""
    with pytest.raises(IndexerError, match="out of range"):
        parse_uint64(data)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param("0", 0, id="zero"),
        pytest.param("18446744073709551615", 18446744073709551615, id="uint64_max"),
    ],
)
def test_parse_uint64_boundary_string_parses(data: str, expected: int) -> None:
    """20-digit values up to the uint64 maximum must still parse fine."""
    assert parse_uint64(data) == expected


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(18_446_744_073_709_551_616, id="uint64_max_plus_one"),
        pytest.param(2**64 + 5, id="arbitrary-overflow"),
        pytest.param(-1, id="negative"),
    ],
)
def test_parse_uint64_out_of_range_int_raises(data: int) -> None:
    """A bare JSON int beyond uint64 cannot come from a compliant daemon;
    an unsanitised int would corrupt block heights and counts."""
    with pytest.raises(IndexerError, match="out of range|negative"):
        parse_uint64(data)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(10**5000, id="huge-positive-int"),
        pytest.param(-(10**5000), id="huge-negative-int"),
    ],
)
def test_parse_uint64_huge_int_raises_indexer_error(data: int) -> None:
    """repr() of an int with >=4301 digits raises a bare ValueError on
    Python >=3.11, so the bounds check must gate on magnitude before any
    repr() of the payload."""
    with pytest.raises(IndexerError, match="out of range"):
        parse_uint64(data)


def test_parse_uint64_max_int_accepted() -> None:
    """The uint64 maximum itself is a legal value."""
    assert parse_uint64(18_446_744_073_709_551_615) == 18_446_744_073_709_551_615


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("١٢", id="arabic-indic-digits"),
        pytest.param("12.5", id="fractional"),
        pytest.param("-1", id="negative"),
        pytest.param(" 1", id="whitespace"),
        pytest.param(True, id="bool-true"),
        pytest.param(False, id="bool-false"),
    ],
)
def test_parse_uint64_non_ascii_or_garbage_string_raises(data: object) -> None:
    """Decimal strings are ASCII ``[0-9]`` on the wire: ``\\d`` would accept
    non-ASCII Unicode digits that int() silently converts. JSON booleans are
    not uint64 payloads either."""
    with pytest.raises(IndexerError, match="invalid value"):
        parse_uint64(data)


def test_parse_uint64_huge_value_error_message_is_capped() -> None:
    """Hostile oversized payloads produce a bounded error message."""
    with pytest.raises(IndexerError) as excinfo:
        parse_uint64("9" * 1000)
    assert len(str(excinfo.value)) < 300
    assert "...<truncated>" in str(excinfo.value)
