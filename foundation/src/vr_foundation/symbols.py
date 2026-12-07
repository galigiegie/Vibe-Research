"""美股代码的规范形，与工作台台账一致：AAPL、BRK.B。

工作台规则见 desktop/src/verticals/finance/lib/marketSymbol.ts 的 classDot，
以及 orchestrator/src/finance/ledger_kinds.ts 的美股 pattern。这里不接受 A 股和港股，
避免半支持一个还没取数的市场。
"""
from __future__ import annotations

import re

from vr_foundation.errors import UserError

# 与 ledger_kinds.ts 的 US_SYMBOL_VALUE 同一条。
_US = re.compile(r"^[A-Z][A-Z0-9]{0,9}(?:[.-][A-Z0-9]{1,4})?$")
# 工作台在判美股之前先认的 A 股 / 港股写法。HK00700 这种若直接套美股正则会变成“合法代码”。
_OTHER_MARKET = re.compile(
    r"^(?:(?:SH|SZ|BJ)\d{6}|\d{6}(?:\.(?:SH|SZ|BJ))?|\d{1,5}(?:\.HK)?|HK[:.]?\d{1,5})$",
    re.IGNORECASE,
)
# 新输入里的单字母股份类别：BRK-B → BRK.B。多字母后缀（BRK-PR）保持原样。
_CLASS_HYPHEN = re.compile(r"^([A-Z][A-Z0-9]{0,9})-([A-Z])$")
_PREFIX = re.compile(r"US[:.]([A-Za-z][A-Za-z0-9.-]*)", re.IGNORECASE)


def canonicalize_us_symbol(raw: str) -> str:
    """收成规范形。对不上就拒绝，不猜代码，也不改成空或 0。"""
    text = str(raw).strip()
    if not text:
        raise UserError("symbol is empty", "代码是空的")
    if _OTHER_MARKET.fullmatch(text):
        raise UserError(
            f"not a US ticker: {raw}",
            f"不是美股代码：{raw}（这一版不要 A 股或港股）",
        )
    prefixed = _PREFIX.fullmatch(text)
    if prefixed:
        text = prefixed.group(1)
    symbol = text.upper()
    while symbol.endswith(".US") and len(symbol) > 3:
        symbol = symbol[:-3]
    classed = _CLASS_HYPHEN.fullmatch(symbol)
    if classed:
        symbol = f"{classed.group(1)}.{classed.group(2)}"
    if not _US.fullmatch(symbol):
        raise UserError(
            f"not a US ticker: {raw}",
            f"不是美股代码：{raw}（这一版只要 AAPL、BRK.B 这种写法）",
        )
    return symbol


def yahoo_symbol(canonical: str) -> str:
    """Yahoo chart 认 BRK-B，不认 BRK.B。点号全部换成连字符，与上游 us_ticker_for('yahoo') 一致。"""
    symbol = canonicalize_us_symbol(canonical)
    return symbol.replace(".", "-")
