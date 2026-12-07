"""Yahoo chart v8 日线。只要这一只公开接口，不带 key。

不跟随跳转，也不接受别的主机。调整后的收盘价不在这里：close 是未复权报价，
避免和复权序列混成一列。
"""
from __future__ import annotations

import email.message
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import IO
from datetime import datetime, timezone

from vr_foundation.errors import UserError
from vr_foundation.models import DailyBar
from vr_foundation.numbers import optional_float, optional_volume
from vr_foundation.symbols import canonicalize_us_symbol

YAHOO_HOST = "query2.finance.yahoo.com"
SOURCE = "yahoo"
MAX_BYTES = 8 * 1024 * 1024
RANGES = frozenset({"1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"})
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_YAHOO_SYMBOL = re.compile(r"^[A-Z0-9.-]{1,32}$")


class YahooRedirectRefusal(urllib.request.HTTPRedirectHandler):
    """跳转直接拒绝。不把目标地址写进错误文本，避免异常日志跟着转到别的主机。"""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: email.message.Message,
        newurl: str,
    ) -> urllib.request.Request | None:
        del fp, msg, newurl
        raise urllib.error.HTTPError(req.full_url, code, f"redirect refused ({code})", headers, None)


def chart_url(source_symbol: str, range_: str) -> str:
    if range_ not in RANGES:
        raise UserError(
            f"unsupported range: {range_}",
            f"不支持的区间：{range_}（可用 1d 5d 1mo 3mo 6mo 1y 2y 5y 10y ytd max）",
        )
    if not _YAHOO_SYMBOL.fullmatch(source_symbol):
        raise UserError(f"bad yahoo symbol: {source_symbol}", f"Yahoo 代码不合法：{source_symbol}")
    query = urllib.parse.urlencode({"interval": "1d", "range": range_})
    quoted = urllib.parse.quote(source_symbol, safe=".-")
    return f"https://{YAHOO_HOST}/v8/finance/chart/{quoted}?{query}"


def assert_yahoo_chart_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    allowed = (
        parsed.scheme == "https"
        and host == YAHOO_HOST
        and not parsed.username
        and not parsed.password
        and parsed.port in (None, 443)
        and parsed.path.startswith("/v8/finance/chart/")
    )
    if not allowed:
        raise UserError(
            "only the Yahoo daily chart URL is allowed",
            "只允许 Yahoo 日线 chart 地址",
        )


def http_get(url: str, timeout: float = 20.0) -> bytes:
    assert_yahoo_chart_url(url)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    opener = urllib.request.build_opener(YahooRedirectRefusal())
    with opener.open(request, timeout=timeout) as response:
        data = response.read(MAX_BYTES + 1)
    if not isinstance(data, bytes):
        raise ValueError("yahoo response was not bytes")
    if len(data) > MAX_BYTES:
        raise ValueError("yahoo response exceeds 8 MiB")
    return data


def parse_chart(
    payload: object,
    *,
    canonical: str,
    source_symbol: str,
    fetched_at: str,
) -> tuple[list[DailyBar], str]:
    """解析 chart JSON。价格缺了记 None；来源给的 0 保留。返回 (日线, 附加说明)。"""
    symbol = canonicalize_us_symbol(canonical)
    chart = _mapping(_mapping(payload, "payload").get("chart"), "chart")
    error = chart.get("error")
    if error:
        description = _error_text(error)
        raise ValueError(f"yahoo chart error: {description}")
    result = chart.get("result")
    if not isinstance(result, list) or not result:
        return [], ""
    first = result[0]
    if not isinstance(first, dict):
        raise ValueError("yahoo chart result is not an object")
    currency = _currency(first.get("meta"))
    timestamps = first.get("timestamp")
    if timestamps is None:
        return [], ""
    if not isinstance(timestamps, list):
        raise ValueError("yahoo timestamps are not a list")
    quote = _quote(first.get("indicators"))
    by_date: dict[str, DailyBar] = {}
    skipped = 0
    for index, stamp in enumerate(timestamps):
        if stamp is None:
            skipped += 1
            continue
        trade_date = _trade_date(stamp)
        bar = DailyBar(
            symbol=symbol,
            trade_date=trade_date,
            open=optional_float(_at(quote.get("open"), index), "open"),
            high=optional_float(_at(quote.get("high"), index), "high"),
            low=optional_float(_at(quote.get("low"), index), "low"),
            close=optional_float(_at(quote.get("close"), index), "close"),
            volume=optional_volume(_at(quote.get("volume"), index)),
            currency=currency,
            source=SOURCE,
            source_symbol=source_symbol,
            fetched_at=fetched_at,
        )
        by_date[trade_date] = bar
    note = ""
    if skipped:
        note = f"skipped {skipped} bars with no timestamp / 跳过 {skipped} 根没有时间戳的 K 线"
    return [by_date[key] for key in sorted(by_date)], note


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"yahoo {field} is not an object")
    return value


def _error_text(error: object) -> str:
    if isinstance(error, dict):
        raw: object = error.get("description") or error.get("code") or "unknown"
    else:
        raw = error
    text = str(raw).replace("\n", " ").strip() or "unknown"
    if len(text) > 200:
        return text[:200] + "…"
    return text


def _currency(meta: object) -> str | None:
    if not isinstance(meta, dict):
        return None
    raw = meta.get("currency")
    if not isinstance(raw, str):
        return None
    text = raw.strip().upper()
    if len(text) == 3 and text.isalpha():
        return text
    return None


def _quote(indicators: object) -> Mapping[str, object]:
    if indicators is None:
        return {}
    if not isinstance(indicators, dict):
        raise ValueError("yahoo indicators are not an object")
    quotes = indicators.get("quote")
    if quotes is None:
        return {}
    if not isinstance(quotes, list) or not quotes:
        raise ValueError("yahoo quote is not a list")
    first = quotes[0]
    if not isinstance(first, dict):
        raise ValueError("yahoo quote is not an object")
    return first


def _at(values: object, index: int) -> object:
    if not isinstance(values, list) or index >= len(values):
        return None
    return values[index]


def _trade_date(stamp: object) -> str:
    if isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
        raise ValueError(f"bad yahoo timestamp: {stamp!r}")
    if isinstance(stamp, float) and not stamp.is_integer():
        raise ValueError(f"bad yahoo timestamp: {stamp!r}")
    epoch = int(stamp)
    if epoch < 0:
        raise ValueError(f"bad yahoo timestamp: {stamp!r}")
    moment = datetime.fromtimestamp(epoch, timezone.utc)
    return moment.strftime("%Y-%m-%d")
