"""日线一行。price_gap 由 OHLC 是否有空值算出来，调用方不能另外标。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from vr_foundation.errors import UserError
from vr_foundation.symbols import canonicalize_us_symbol
from vr_foundation.timeutil import parse_timestamp, require_day

_SOURCE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class DailyBar:
    symbol: str
    trade_date: str
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: int | None
    currency: str | None
    source: str
    source_symbol: str
    fetched_at: str

    def __post_init__(self) -> None:
        canonical = canonicalize_us_symbol(self.symbol)
        if canonical != self.symbol:
            raise UserError(
                f"symbol is not canonical: {self.symbol}",
                f"代码不是规范形：{self.symbol}",
            )
        require_day(self.trade_date, "trade_date")
        if not _SOURCE.fullmatch(self.source):
            raise UserError(f"bad source name: {self.source}", f"来源名不合法：{self.source}")
        if not self.source_symbol or len(self.source_symbol) > 32:
            raise UserError("source symbol is missing", "来源代码是空的")
        if self.currency is not None and not _CURRENCY.fullmatch(self.currency):
            raise UserError(f"bad currency: {self.currency}", f"币种不合法：{self.currency}")
        if self.volume is not None and self.volume < 0:
            raise UserError("volume is negative", "成交量是负数")
        parse_timestamp(self.fetched_at)

    @property
    def price_gap(self) -> bool:
        return any(value is None for value in (self.open, self.high, self.low, self.close))
