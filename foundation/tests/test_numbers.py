from __future__ import annotations

import math

import pytest

from vr_foundation.errors import UserError
from vr_foundation.numbers import optional_float, optional_volume
from vr_foundation.timeutil import format_ledger, parse_timestamp, require_day


def test_missing_number_stays_missing_and_explicit_zero_stays_zero() -> None:
    assert optional_float(None, "close") is None
    assert optional_float(0, "close") == 0.0
    assert optional_float(0.0, "close") == 0.0
    assert optional_float(float("nan"), "close") is None
    assert optional_float(float("inf"), "close") is None
    assert optional_volume(None) is None
    assert optional_volume(0) == 0
    assert optional_volume(0.0) == 0
    assert optional_volume(float("nan")) is None


def test_numbers_are_not_coerced_from_text_or_bool() -> None:
    with pytest.raises(UserError):
        optional_float("0", "close")
    with pytest.raises(UserError):
        optional_float(True, "close")
    with pytest.raises(UserError):
        optional_volume(1.5)
    with pytest.raises(UserError):
        optional_volume(False)


def test_non_finite_is_not_rewritten_as_zero() -> None:
    assert optional_float(math.nan, "close") is None
    assert optional_float(math.nan, "close") != 0


def test_ledger_timestamp_uses_shanghai_offset() -> None:
    moment = parse_timestamp("2024-01-01T00:00:00.000Z")
    assert format_ledger(moment) == "2024-01-01T08:00:00.000+08:00"


def test_impossible_calendar_day_is_rejected() -> None:
    with pytest.raises(UserError, match="calendar date"):
        require_day("2026-02-31", "start")
