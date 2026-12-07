from __future__ import annotations

import email.message
import io
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone

import pytest

from vr_foundation.db import connect, list_ingest_log, query_bars
from vr_foundation.errors import UserError
from vr_foundation.ingest import fetch_daily, fetch_symbols
from vr_foundation.yahoo import (
    YahooRedirectRefusal,
    chart_url,
    http_get,
    parse_chart,
)

FETCHED = "2026-12-07T03:18:00.000Z"
CLOCK = lambda: FETCHED  # noqa: E731 — 测试里固定取数时间


def _stamps() -> list[int]:
    return [1704067200, 1704153600]


def _days() -> list[str]:
    return [datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d") for stamp in _stamps()]


def _payload() -> dict[str, object]:
    return {
        "chart": {
            "result": [
                {
                    "meta": {"currency": "USD", "symbol": "AAPL"},
                    "timestamp": _stamps(),
                    "indicators": {
                        "quote": [
                            {
                                "open": [100.5, 0],
                                "high": [101.0, 1.0],
                                "low": [99.0, 0.5],
                                "close": [100.5, None],
                                "volume": [0],
                            }
                        ]
                    },
                }
            ],
            "error": None,
        }
    }


def test_chart_url_uses_the_yahoo_share_class_form() -> None:
    url = chart_url("BRK-B", "1mo")
    assert url.startswith("https://query2.finance.yahoo.com/v8/finance/chart/BRK-B?")
    assert "BRK.B" not in url
    assert "interval=1d" in url
    assert "range=1mo" in url


@pytest.mark.parametrize(
    "url",
    [
        "http://query2.finance.yahoo.com/v8/finance/chart/AAPL",
        "https://127.0.0.1/v8/finance/chart/AAPL",
        "https://example.com/v8/finance/chart/AAPL",
        "https://user:pass@query2.finance.yahoo.com/v8/finance/chart/AAPL",
        "https://query1.finance.yahoo.com/v8/finance/chart/AAPL",
    ],
)
def test_default_client_refuses_anything_but_the_chart_host(url: str) -> None:
    with pytest.raises(UserError, match="Yahoo daily chart"):
        http_get(url)


def test_http_get_is_what_the_offline_guard_blocks() -> None:
    with pytest.raises(AssertionError, match="must not open the network"):
        http_get(chart_url("AAPL", "5d"))


def test_redirect_is_refused_without_echoing_the_target() -> None:
    handler = YahooRedirectRefusal()
    request = urllib.request.Request("https://query2.finance.yahoo.com/v8/finance/chart/AAPL?interval=1d&range=1mo")
    with pytest.raises(urllib.error.HTTPError) as caught:
        handler.redirect_request(
            request,
            io.BytesIO(b""),
            302,
            "Found",
            email.message.Message(),
            "https://evil.example/steal",
        )
    assert "evil.example" not in str(caught.value)
    assert caught.value.code == 302


def test_parse_keeps_explicit_zero_and_leaves_missing_fields_empty() -> None:
    bars, note = parse_chart(_payload(), canonical="AAPL", source_symbol="AAPL", fetched_at=FETCHED)
    assert note == ""
    assert [bar.trade_date for bar in bars] == _days()
    assert bars[0].close == 100.5
    assert bars[0].volume == 0
    assert bars[0].price_gap is False
    assert bars[1].open == 0.0
    assert bars[1].close is None
    assert bars[1].volume is None
    assert bars[1].price_gap is True
    assert bars[0].currency == "USD"
    assert bars[1].source == "yahoo"
    assert bars[1].fetched_at == FETCHED


def test_duplicate_timestamp_keeps_the_later_print() -> None:
    payload = _payload()
    chart = payload["chart"]
    assert isinstance(chart, dict)
    result = chart["result"]
    assert isinstance(result, list)
    first = result[0]
    assert isinstance(first, dict)
    first["timestamp"] = [1704067200, 1704067200]
    indicators = first["indicators"]
    assert isinstance(indicators, dict)
    quote = indicators["quote"]
    assert isinstance(quote, list)
    quote[0] = {
        "open": [1, 5],
        "high": [1, 5],
        "low": [1, 5],
        "close": [1, 5],
        "volume": [1, 5],
    }
    bars, _note = parse_chart(payload, canonical="AAPL", source_symbol="AAPL", fetched_at=FETCHED)
    assert len(bars) == 1
    assert bars[0].close == 5


def test_null_timestamp_is_skipped_not_invented() -> None:
    payload = _payload()
    chart = payload["chart"]
    assert isinstance(chart, dict)
    result = chart["result"]
    assert isinstance(result, list)
    first = result[0]
    assert isinstance(first, dict)
    first["timestamp"] = [None, _stamps()[1]]
    bars, note = parse_chart(payload, canonical="AAPL", source_symbol="AAPL", fetched_at=FETCHED)
    assert len(bars) == 1
    assert bars[0].trade_date == _days()[1]
    assert "skipped 1" in note


def test_fetch_records_source_and_does_not_fill_a_missing_close(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    seen: list[str] = []

    def opener(url: str) -> bytes:
        seen.append(url)
        body = _payload()
        chart = body["chart"]
        assert isinstance(chart, dict)
        result = chart["result"]
        assert isinstance(result, list)
        first = result[0]
        assert isinstance(first, dict)
        meta = first["meta"]
        assert isinstance(meta, dict)
        meta["symbol"] = "BRK-B"
        return json.dumps(body).encode()

    try:
        result = fetch_daily(conn, "brk.b", range_="1mo", opener=opener, clock=CLOCK)
        assert result.status == "ok"
        assert result.source == "yahoo"
        assert result.fetched_at == FETCHED
        assert result.price_gaps == 1
        assert seen and "BRK-B" in seen[0] and "BRK.B" not in seen[0]
        rows = query_bars(conn, "BRK.B")
        assert rows[1]["close"] is None
        assert rows[1]["volume"] is None
        assert rows[0]["volume"] == 0
        assert rows[0]["source"] == "yahoo"
        assert rows[0]["fetched_at"] == FETCHED
        log = list_ingest_log(conn, "BRK.B")
        assert log[0]["status"] == "ok"
        assert log[0]["source"] == "yahoo"
        assert log[0]["range_token"] == "1mo"
    finally:
        conn.close()


def test_failed_fetch_writes_no_bars_and_keeps_older_ones(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")

    def good(_url: str) -> bytes:
        return json.dumps(_payload()).encode()

    def bad(_url: str) -> bytes:
        raise urllib.error.URLError("offline")

    try:
        first = fetch_daily(conn, "AAPL", range_="6mo", opener=good, clock=CLOCK)
        assert first.status == "ok"
        failed = fetch_daily(conn, "AAPL", range_="6mo", opener=bad, clock=lambda: "2026-12-08T00:00:00.000Z")
        assert failed.status == "error"
        assert failed.bars_upserted is None
        assert failed.price_gaps is None
        rows = query_bars(conn, "AAPL")
        assert rows[0]["close"] == 100.5
        assert rows[0]["fetched_at"] == FETCHED
        log = list_ingest_log(conn, "AAPL")
        assert log[0]["status"] == "error"
        assert log[0]["bars_upserted"] is None
        assert "offline" in (log[0]["detail"] or "")
    finally:
        conn.close()


def test_empty_payload_is_a_gap_not_a_zero_price(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")

    def opener(_url: str) -> bytes:
        return json.dumps({"chart": {"result": [], "error": None}}).encode()

    try:
        result = fetch_daily(conn, "AAPL", range_="5d", opener=opener, clock=CLOCK)
        assert result.status == "gap"
        assert result.bars_upserted == 0
        assert query_bars(conn, "AAPL") == []
        assert "没有日线" in result.detail
    finally:
        conn.close()


def test_html_body_does_not_become_bars(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")

    def opener(_url: str) -> bytes:
        return b"<html>nope</html>"

    try:
        result = fetch_daily(conn, "AAPL", range_="5d", opener=opener, clock=CLOCK)
        assert result.status == "error"
        assert result.detail == "response was not JSON"
        assert query_bars(conn, "AAPL") == []
    finally:
        conn.close()


def test_non_numeric_price_does_not_land_as_zero(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    payload = _payload()
    chart = payload["chart"]
    assert isinstance(chart, dict)
    result = chart["result"]
    assert isinstance(result, list)
    first = result[0]
    assert isinstance(first, dict)
    indicators = first["indicators"]
    assert isinstance(indicators, dict)
    quote = indicators["quote"]
    assert isinstance(quote, list)
    assert isinstance(quote[0], dict)
    quote[0]["close"] = ["n/a", 1]

    def opener(_url: str) -> bytes:
        return json.dumps(payload).encode()

    try:
        result_row = fetch_daily(conn, "AAPL", range_="5d", opener=opener, clock=CLOCK)
        assert result_row.status == "error"
        assert query_bars(conn, "AAPL") == []
    finally:
        conn.close()


def test_shorter_refetch_does_not_delete_or_zero_older_dates(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    calls = {"n": 0}

    def opener(_url: str) -> bytes:
        calls["n"] += 1
        payload = _payload()
        chart = payload["chart"]
        assert isinstance(chart, dict)
        result = chart["result"]
        assert isinstance(result, list)
        first = result[0]
        assert isinstance(first, dict)
        indicators = first["indicators"]
        assert isinstance(indicators, dict)
        quote = indicators["quote"]
        assert isinstance(quote, list)
        assert isinstance(quote[0], dict)
        if calls["n"] == 1:
            quote[0]["close"] = [100.5, 88.0]
            quote[0]["volume"] = [1, 2]
            return json.dumps(payload).encode()
        first["timestamp"] = [_stamps()[0]]
        quote[0] = {"open": [None], "high": [4], "low": [3], "close": [None], "volume": [None]}
        return json.dumps(payload).encode()

    try:
        fetch_daily(conn, "AAPL", range_="1mo", opener=opener, clock=CLOCK)
        second = fetch_daily(conn, "AAPL", range_="5d", opener=opener, clock=lambda: "2026-12-08T00:00:00.000Z")
        assert second.status == "gap"
        rows = query_bars(conn, "AAPL")
        assert [row["trade_date"] for row in rows] == _days()
        assert rows[0]["close"] is None
        assert rows[0]["fetched_at"] == "2026-12-08T00:00:00.000Z"
        assert rows[1]["close"] == 88.0
        assert rows[1]["fetched_at"] == FETCHED
    finally:
        conn.close()


def test_chart_error_stores_nothing(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")

    def opener(_url: str) -> bytes:
        return json.dumps(
            {"chart": {"result": None, "error": {"code": "Not Found", "description": "No data found, symbol may be delisted"}}}
        ).encode()

    try:
        result = fetch_daily(conn, "AAPL", range_="1y", opener=opener, clock=CLOCK)
        assert result.status == "error"
        assert "No data found" in result.detail
        assert query_bars(conn, "AAPL") == []
    finally:
        conn.close()


def test_fetch_symbols_requests_each_canonical_ticker_once(tmp_path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    seen: list[str] = []

    def opener(url: str) -> bytes:
        seen.append(url)
        return json.dumps({"chart": {"result": [], "error": None}}).encode()

    try:
        results = fetch_symbols(conn, ["aapl", "AAPL", "msft"], range_="1mo", opener=opener, clock=CLOCK)
        assert [item.symbol for item in results] == ["AAPL", "MSFT"]
        assert len(seen) == 2
        with pytest.raises(UserError, match="no symbols"):
            fetch_symbols(conn, [], range_="1mo", opener=opener, clock=CLOCK)
    finally:
        conn.close()
