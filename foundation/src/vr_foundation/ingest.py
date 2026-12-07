"""把 Yahoo 日线写入本地库，并记下来源和取数时间。

网络失败或解析失败时不写日线。失败日志的条数是未知（NULL），不是 0。
"""
from __future__ import annotations

import json
import sqlite3
import urllib.error
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from vr_foundation.db import record_ingest, upsert_bars
from vr_foundation.errors import UserError
from vr_foundation.models import DailyBar
from vr_foundation.symbols import canonicalize_us_symbol, yahoo_symbol
from vr_foundation.timeutil import utc_now_iso
from vr_foundation.yahoo import MAX_BYTES, RANGES, SOURCE, chart_url, http_get, parse_chart

Opener = Callable[[str], bytes]
Clock = Callable[[], str]


@dataclass(frozen=True)
class IngestResult:
    symbol: str
    source: str
    fetched_at: str
    status: str
    bars_upserted: int | None
    price_gaps: int | None
    detail: str


def fetch_symbols(
    conn: sqlite3.Connection,
    symbols: Sequence[str],
    *,
    range_: str,
    opener: Opener | None = None,
    clock: Clock | None = None,
) -> list[IngestResult]:
    if range_ not in RANGES:
        raise UserError(
            f"unsupported range: {range_}",
            f"不支持的区间：{range_}（可用 {' '.join(sorted(RANGES))}）",
        )
    ordered: list[str] = []
    seen: set[str] = set()
    for raw in symbols:
        symbol = canonicalize_us_symbol(raw)
        if symbol not in seen:
            seen.add(symbol)
            ordered.append(symbol)
    if not ordered:
        raise UserError("no symbols", "没有代码")
    return [
        fetch_daily(conn, symbol, range_=range_, opener=opener, clock=clock)
        for symbol in ordered
    ]


def fetch_daily(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    range_: str,
    opener: Opener | None = None,
    clock: Clock | None = None,
) -> IngestResult:
    canonical = canonicalize_us_symbol(symbol)
    if range_ not in RANGES:
        raise UserError(
            f"unsupported range: {range_}",
            f"不支持的区间：{range_}",
        )
    fetched_at = (clock or utc_now_iso)()
    source_symbol = yahoo_symbol(canonical)
    url = chart_url(source_symbol, range_)
    get = opener or http_get
    try:
        raw = get(url)
        bars, extra = _parse_body(raw, canonical, source_symbol, fetched_at)
    except (OSError, urllib.error.URLError, ValueError, UnicodeError, TimeoutError, OverflowError, UserError) as exc:
        detail = _short(exc)
        conn.rollback()
        record_ingest(
            conn,
            symbol=canonical,
            source=SOURCE,
            fetched_at=fetched_at,
            range_token=range_,
            status="error",
            bars_upserted=None,
            price_gaps=None,
            detail=detail,
        )
        conn.commit()
        return IngestResult(canonical, SOURCE, fetched_at, "error", None, None, detail)

    price_gaps = sum(1 for bar in bars if bar.price_gap)
    if not bars or all(bar.close is None for bar in bars):
        status = "gap"
    else:
        status = "ok"
    detail = _detail(extra, bars_empty=not bars, all_closes_missing=bool(bars) and status == "gap", price_gaps=price_gaps)
    try:
        written = upsert_bars(conn, bars)
        record_ingest(
            conn,
            symbol=canonical,
            source=SOURCE,
            fetched_at=fetched_at,
            range_token=range_,
            status=status,
            bars_upserted=written,
            price_gaps=price_gaps,
            detail=detail or None,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return IngestResult(canonical, SOURCE, fetched_at, status, written, price_gaps, detail)


def _parse_body(
    raw: object,
    canonical: str,
    source_symbol: str,
    fetched_at: str,
) -> tuple[list[DailyBar], str]:
    if not isinstance(raw, (bytes, bytearray)):
        raise ValueError("response was not bytes")
    if len(raw) > MAX_BYTES:
        raise ValueError("response exceeds 8 MiB")
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeError as exc:
        raise ValueError("response was not UTF-8") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("response was not JSON") from exc
    return parse_chart(payload, canonical=canonical, source_symbol=source_symbol, fetched_at=fetched_at)


def _detail(extra: str, *, bars_empty: bool, all_closes_missing: bool, price_gaps: int) -> str:
    parts: list[str] = []
    if extra:
        parts.append(extra)
    if bars_empty:
        parts.append("no daily bars in payload / 载荷里没有日线")
    elif all_closes_missing:
        parts.append("no close in payload; stored as gap, not zero / 没有收盘价，记成缺口，不记成 0")
    elif price_gaps:
        parts.append(
            f"{price_gaps} bars have a missing OHLC field / {price_gaps} 根 K 线有缺失的价格"
        )
    return "; ".join(parts)


def _short(exc: BaseException) -> str:
    text = str(exc).replace("\n", " ").strip() or exc.__class__.__name__
    if len(text) > 300:
        return text[:300] + "…"
    return text
