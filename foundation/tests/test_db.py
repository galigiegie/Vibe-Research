from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from vr_foundation.db import (
    add_note,
    add_watch,
    connect,
    list_notes,
    list_positions,
    list_watch,
    query_bars,
    remove_watch,
    replace_broker_snapshot,
    resolve_db,
    upsert_bars,
)
from vr_foundation.errors import UserError
from vr_foundation.models import DailyBar

FETCHED = "2026-12-07T03:18:00.000Z"


def _bar(symbol: str, day: str, close: float | None, *, volume: int | None = 10, fetched_at: str = FETCHED) -> DailyBar:
    return DailyBar(
        symbol=symbol,
        trade_date=day,
        open=1.0 if close is not None else None,
        high=2.0 if close is not None else None,
        low=0.5 if close is not None else None,
        close=close,
        volume=volume,
        currency="USD" if close is not None else None,
        source="yahoo",
        source_symbol=symbol.replace(".", "-"),
        fetched_at=fetched_at,
    )


def test_schema_and_private_file_mode(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "research.sqlite"
    conn = connect(path)
    try:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()
    assert {
        "schema_meta",
        "daily_bars",
        "watchlist",
        "research_notes",
        "broker_positions",
        "ingest_log",
    } <= names
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600


def test_unknown_schema_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "research.sqlite"
    conn = connect(path)
    conn.execute("UPDATE schema_meta SET value = '2' WHERE key = 'schema_version'")
    conn.commit()
    conn.close()
    with pytest.raises(UserError, match="schema version"):
        connect(path)


def test_watch_update_keeps_fields_that_were_not_sent(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        add_watch(conn, "brk-b", {"name": "Berkshire", "note": "看 B 股"})
        add_watch(conn, "BRK.B", {"tag": "core"})
        rows = list_watch(conn)
        assert rows == [
            {
                "symbol": "BRK.B",
                "name": "Berkshire",
                "tag": "core",
                "note": "看 B 股",
                "created_at": rows[0]["created_at"],
                "updated_at": rows[0]["updated_at"],
            }
        ]
        assert remove_watch(conn, "BRK.B") is True
        assert remove_watch(conn, "BRK.B") is False
        assert list_watch(conn) == []
    finally:
        conn.close()


def test_clearing_a_name_stores_null_not_zero(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        add_watch(conn, "AAPL", {"name": "Apple"})
        add_watch(conn, "AAPL", {"name": "  "})
        assert list_watch(conn)[0]["name"] is None
        with pytest.raises(UserError, match="exceeds 40"):
            add_watch(conn, "AAPL", {"name": "A" * 41})
    finally:
        conn.close()


def test_notes_keep_text_and_reject_blanks(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        saved = add_note(conn, title="缺口不是零", body="收盘价缺失，不记成 0", symbol="aapl")
        assert saved["symbol"] == "AAPL"
        assert list_notes(conn, "AAPL")[0]["body"] == "收盘价缺失，不记成 0"
        with pytest.raises(UserError, match="empty"):
            add_note(conn, title="  ", body="x")
        with pytest.raises(UserError, match="not a US ticker"):
            add_note(conn, title="A", body="x", symbol="600519")
    finally:
        conn.close()


def test_missing_close_overwrites_a_previous_close_and_absent_dates_stay(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        upsert_bars(conn, [_bar("AAPL", "2024-01-02", 10.0), _bar("AAPL", "2024-01-03", 11.0)])
        conn.commit()
        upsert_bars(
            conn,
            [_bar("AAPL", "2024-01-03", None, volume=None, fetched_at="2026-12-08T00:00:00.000Z")],
        )
        conn.commit()
        rows = query_bars(conn, "AAPL")
        assert [row["trade_date"] for row in rows] == ["2024-01-02", "2024-01-03"]
        assert rows[0]["close"] == 10.0
        assert rows[1]["close"] is None
        assert rows[1]["close"] != 0
        assert rows[1]["volume"] is None
        assert rows[1]["price_gap"] is True
        assert rows[1]["fetched_at"] == "2026-12-08T00:00:00.000Z"
        assert rows[0]["fetched_at"] == FETCHED
    finally:
        conn.close()


def test_query_is_inclusive_and_rejects_a_bad_range(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        upsert_bars(conn, [_bar("MSFT", "2024-01-02", 1.0), _bar("MSFT", "2024-01-04", 2.0)])
        conn.commit()
        got = query_bars(conn, "msft", start="2024-01-02", end="2024-01-02")
        assert [row["trade_date"] for row in got] == ["2024-01-02"]
        with pytest.raises(UserError, match="start is after end"):
            query_bars(conn, "MSFT", start="2024-02-02", end="2024-01-01")
    finally:
        conn.close()


def test_broker_cache_keeps_unknown_quantity_distinct_from_zero(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        synced = "2026-12-07T00:00:00.000Z"
        replace_broker_snapshot(
            conn,
            account="alpaca-paper",
            source="local-fixture",
            synced_at=synced,
            rows=[
                {
                    "symbol": "AAPL",
                    "qty": None,
                    "avg_entry_price": None,
                    "market_value": None,
                    "unrealized_pl": None,
                    "currency": None,
                    "as_of": None,
                },
                {
                    "symbol": "MSFT",
                    "qty": 0,
                    "avg_entry_price": 10,
                    "market_value": 0,
                    "unrealized_pl": -1.5,
                    "currency": "usd",
                    "as_of": "2024-01-02",
                },
            ],
        )
        replace_broker_snapshot(
            conn,
            account="other",
            source="local-fixture",
            synced_at=synced,
            rows=[
                {
                    "symbol": "USB",
                    "qty": 3,
                    "avg_entry_price": 1,
                    "market_value": 4,
                    "unrealized_pl": 1,
                    "currency": "USD",
                    "as_of": "2024-01-02",
                }
            ],
        )
        replace_broker_snapshot(conn, account="alpaca-paper", source="local-fixture", synced_at=synced, rows=[])
        left = list_positions(conn)
        assert [row["symbol"] for row in left] == ["USB"]
        assert left[0]["qty"] == 3
    finally:
        conn.close()


def test_explicit_zero_quantity_is_readable(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        replace_broker_snapshot(
            conn,
            account="paper",
            source="local-fixture",
            synced_at="2026-12-07T00:00:00.000Z",
            rows=[
                {
                    "symbol": "AAPL",
                    "qty": 0,
                    "avg_entry_price": None,
                    "market_value": None,
                    "unrealized_pl": None,
                    "currency": None,
                    "as_of": None,
                }
            ],
        )
        row = list_positions(conn)[0]
        assert row["qty"] == 0
        assert row["avg_entry_price"] is None
    finally:
        conn.close()


def test_resolve_db_prefers_the_explicit_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VR_FOUNDATION_DB", str(tmp_path / "from-env.sqlite"))
    assert resolve_db(None) == tmp_path / "from-env.sqlite"
    assert resolve_db(str(tmp_path / "explicit.sqlite")) == tmp_path / "explicit.sqlite"


def test_default_database_path_is_gitignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VR_FOUNDATION_DB", raising=False)
    path = resolve_db(None)
    assert path.parts[-3:] == (".local", "foundation", "research.sqlite")
    import subprocess

    probe = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=path.parents[2], check=False)
    assert probe.returncode == 0


def test_database_does_not_coerce_a_hand_edited_close(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        upsert_bars(conn, [_bar("AAPL", "2024-01-02", 10.0)])
        conn.commit()
        conn.execute("UPDATE daily_bars SET close = NULL WHERE symbol = 'AAPL'")
        conn.commit()
        assert query_bars(conn, "AAPL")[0]["close"] is None
    finally:
        conn.close()


def test_bar_rejects_a_naive_fetch_time() -> None:
    with pytest.raises(UserError):
        DailyBar(
            symbol="AAPL",
            trade_date="2024-01-02",
            open=1,
            high=1,
            low=1,
            close=1,
            volume=1,
            currency="USD",
            source="yahoo",
            source_symbol="AAPL",
            fetched_at="2024-01-02",
        )


def test_sqlite_row_factory_is_on(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        assert conn.row_factory is sqlite3.Row
    finally:
        conn.close()
