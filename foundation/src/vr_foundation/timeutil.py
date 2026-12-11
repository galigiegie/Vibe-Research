"""时间戳。日线日期用 UTC 的日历日；取数时间带时区，不写成光秃秃的日期。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from vr_foundation.errors import UserError

UTC = timezone.utc
SHANGHAI = timezone(timedelta(hours=8))


def utc_now_iso() -> str:
    return format_utc(datetime.now(UTC))


def format_utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise UserError("timestamp is missing a timezone", "时间戳没有时区")
    utc = moment.astimezone(UTC)
    millis = utc.microsecond // 1000
    return utc.strftime("%Y-%m-%dT%H:%M:%S") + f".{millis:03d}Z"


def format_ledger(moment: datetime) -> str:
    """工作台台账的时间：上海墙钟，后缀 +08:00。与 orchestrator nowIso 同一种顺序。"""
    if moment.tzinfo is None:
        raise UserError("timestamp is missing a timezone", "时间戳没有时区")
    local = moment.astimezone(SHANGHAI)
    millis = local.microsecond // 1000
    return local.strftime("%Y-%m-%dT%H:%M:%S") + f".{millis:03d}+08:00"


def parse_timestamp(text: str) -> datetime:
    raw = text.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise UserError(f"bad timestamp: {text}", f"时间戳读不懂：{text}") from exc
    if moment.tzinfo is None:
        raise UserError(f"timestamp is missing a timezone: {text}", f"时间戳没有时区：{text}")
    return moment


def require_day(value: str, field: str) -> str:
    """真实日历日。2026-02-31 这种拒绝，不让它混进查询。"""
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise UserError(
            f"{field} is not a calendar date: {value}",
            f"{field} 不是真实日期：{value}",
        ) from exc
    return value
