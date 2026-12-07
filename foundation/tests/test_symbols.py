from __future__ import annotations

import pytest

from vr_foundation.errors import UserError
from vr_foundation.symbols import canonicalize_us_symbol, yahoo_symbol


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("aapl", "AAPL"),
        ("AAPL", "AAPL"),
        ("BRK.B", "BRK.B"),
        ("brk-b", "BRK.B"),
        ("US:AAPL", "AAPL"),
        ("us.brk.b", "BRK.B"),
        ("AAPL.US", "AAPL"),
        ("BRK-B.US", "BRK.B"),
        ("USB", "USB"),
        ("US:USB", "USB"),
        ("BRK-PR", "BRK-PR"),
        ("A", "A"),
    ],
)
def test_canonical_us_symbols(raw: str, expected: str) -> None:
    assert canonicalize_us_symbol(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "600519", "00700.HK", "hk00700", "../AAPL", "AAPL/", "AAPL US"])
def test_rejects_non_us_symbols(raw: str) -> None:
    with pytest.raises(UserError, match="not a US ticker|symbol is empty"):
        canonicalize_us_symbol(raw)


def test_yahoo_uses_hyphen_for_share_class() -> None:
    assert yahoo_symbol("BRK.B") == "BRK-B"
    assert yahoo_symbol("brk-b") == "BRK-B"
    assert yahoo_symbol("AAPL") == "AAPL"
    assert yahoo_symbol("USB") == "USB"
