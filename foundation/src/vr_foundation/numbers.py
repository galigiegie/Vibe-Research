"""外部数字。缺了就是缺了，不写成 0。"""
from __future__ import annotations

import math

from vr_foundation.errors import UserError


def _reject_bool(value: object, field: str) -> None:
    if isinstance(value, bool):
        raise UserError(f"{field} is a boolean, not a number", f"{field} 是布尔值，不是数字")


def optional_float(value: object, field: str) -> float | None:
    """None 保持 None。0 只有来源明确给了 0 才保留。NaN / Infinity 当缺口，不当 0。"""
    if value is None:
        return None
    _reject_bool(value, field)
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            return None
        return number
    raise UserError(f"{field} is not a number: {value!r}", f"{field} 不是数字：{value!r}")


def optional_volume(value: object) -> int | None:
    """成交量。来源没给就是 None；来源给了 0 就记 0。不把小数截断成整数。"""
    if value is None:
        return None
    _reject_bool(value, "volume")
    if isinstance(value, int):
        if value < 0:
            raise UserError("volume is negative", "成交量是负数")
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if not value.is_integer():
            raise UserError(f"volume is not an integer: {value}", f"成交量不是整数：{value}")
        if value < 0:
            raise UserError("volume is negative", "成交量是负数")
        return int(value)
    raise UserError(f"volume is not a number: {value!r}", f"成交量不是数字：{value!r}")
