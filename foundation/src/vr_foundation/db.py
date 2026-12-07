"""本地 SQLite。库文件默认在 .local/foundation/，不入库。

broker_positions 只是以后只读同步的表结构。这个模块不连接券商。
"""
from __future__ import annotations

import os
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TypedDict

from vr_foundation.errors import UserError
from vr_foundation.models import DailyBar
from vr_foundation.numbers import optional_float
from vr_foundation.symbols import canonicalize_us_symbol
from vr_foundation.timeutil import require_day, utc_now_iso

NAME_MAX = 40
TAG_MAX = 40
NOTE_MAX = 1000
TITLE_MAX = 160
BODY_MAX = 100_000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_bars (
  symbol TEXT NOT NULL,
  trade_date TEXT NOT NULL,
  open REAL,
  high REAL,
  low REAL,
  close REAL,
  volume INTEGER,
  currency TEXT,
  source TEXT NOT NULL,
  source_symbol TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  price_gap INTEGER NOT NULL CHECK (price_gap IN (0, 1)),
  PRIMARY KEY (symbol, trade_date, source)
);

CREATE TABLE IF NOT EXISTS watchlist (
  symbol TEXT PRIMARY KEY,
  name TEXT,
  tag TEXT,
  note TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_notes (
  id INTEGER PRIMARY KEY,
  symbol TEXT,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS broker_positions (
  id INTEGER PRIMARY KEY,
  account TEXT NOT NULL,
  symbol TEXT NOT NULL,
  qty REAL,
  avg_entry_price REAL,
  market_value REAL,
  unrealized_pl REAL,
  currency TEXT,
  as_of TEXT,
  source TEXT NOT NULL,
  synced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingest_log (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL,
  source TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  range_token TEXT,
  status TEXT NOT NULL CHECK (status IN ('ok', 'gap', 'error')),
  bars_upserted INTEGER,
  price_gaps INTEGER,
  detail TEXT
);
"""

_UPSERT_BAR = """
INSERT INTO daily_bars (
  symbol, trade_date, open, high, low, close, volume, currency,
  source, source_symbol, fetched_at, price_gap
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(symbol, trade_date, source) DO UPDATE SET
  open = excluded.open,
  high = excluded.high,
  low = excluded.low,
  close = excluded.close,
  volume = excluded.volume,
  currency = excluded.currency,
  source_symbol = excluded.source_symbol,
  fetched_at = excluded.fetched_at,
  price_gap = excluded.price_gap
"""


class WatchRow(TypedDict):
    symbol: str
    name: str | None
    tag: str | None
    note: str | None
    created_at: str
    updated_at: str


class NoteRow(TypedDict):
    id: int
    symbol: str | None
    title: str
    body: str
    created_at: str
    updated_at: str


class BarRow(TypedDict):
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
    price_gap: bool


class PositionRow(TypedDict):
    id: int
    account: str
    symbol: str
    qty: float | None
    avg_entry_price: float | None
    market_value: float | None
    unrealized_pl: float | None
    currency: str | None
    as_of: str | None
    source: str
    synced_at: str


class IngestLogRow(TypedDict):
    id: int
    symbol: str
    source: str
    fetched_at: str
    range_token: str | None
    status: str
    bars_upserted: int | None
    price_gaps: int | None
    detail: str | None


class PositionInput(TypedDict):
    symbol: str
    qty: float | None
    avg_entry_price: float | None
    market_value: float | None
    unrealized_pl: float | None
    currency: str | None
    as_of: str | None


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        marker = parent / "vibe-research.config.json"
        agents = parent / "foundation" / "AGENTS.md"
        if marker.is_file() and agents.is_file():
            return parent
    raise UserError(
        "cannot find the Vibe-Research checkout; pass --db",
        "找不到仓库根目录，请用 --db 指定数据库文件",
    )


def resolve_db(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("VR_FOUNDATION_DB")
    if env:
        return Path(env).expanduser()
    return repo_root() / ".local" / "foundation" / "research.sqlite"


def connect(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path).expanduser()
    if db_path.is_dir():
        raise UserError(f"db path is a directory: {db_path}", f"数据库路径是目录：{db_path}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    _migrate(conn)
    _private(db_path)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.execute(
        "INSERT INTO schema_meta(key, value) VALUES ('schema_version', '1') "
        "ON CONFLICT(key) DO NOTHING"
    )
    row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    version = None if row is None else str(row["value"])
    if version != "1":
        raise UserError(
            f"unsupported foundation schema version: {version}",
            f"不认识的数据库版本：{version}",
        )
    conn.commit()


def _private(path: Path) -> None:
    if os.name == "nt" or not path.exists():
        return
    os.chmod(path, 0o600)


def _opt_str(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _opt_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise UserError(f"stored {field} is not an integer", f"库里的 {field} 不是整数")
    return value


def _opt_float_stored(value: object, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UserError(f"stored {field} is not a number", f"库里的 {field} 不是数字")
    return float(value)


def _clean(value: str | None, field: str, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise UserError(f"{field} must be text", f"{field} 必须是文本")
    if "\x00" in value:
        raise UserError(f"{field} contains NUL", f"{field} 里有空字节")
    text = value.strip()
    if not text:
        return None
    if len(text) > limit:
        raise UserError(f"{field} exceeds {limit} characters", f"{field} 超过 {limit} 个字符")
    return text


def _require_text(value: str, field: str, limit: int, *, strip: bool) -> str:
    if not isinstance(value, str) or "\x00" in value:
        raise UserError(f"{field} must be text", f"{field} 必须是文本")
    text = value.strip() if strip else value
    if not text.strip():
        raise UserError(f"{field} is empty", f"{field} 是空的")
    if len(text) > limit:
        raise UserError(f"{field} exceeds {limit} characters", f"{field} 超过 {limit} 个字符")
    return text


def _watch_from(row: sqlite3.Row) -> WatchRow:
    return {
        "symbol": str(row["symbol"]),
        "name": _opt_str(row["name"]),
        "tag": _opt_str(row["tag"]),
        "note": _opt_str(row["note"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def list_watch(conn: sqlite3.Connection) -> list[WatchRow]:
    rows = conn.execute(
        "SELECT symbol, name, tag, note, created_at, updated_at FROM watchlist ORDER BY symbol"
    ).fetchall()
    return [_watch_from(row) for row in rows]


def get_watch(conn: sqlite3.Connection, symbol: str) -> WatchRow | None:
    canonical = canonicalize_us_symbol(symbol)
    row = conn.execute(
        "SELECT symbol, name, tag, note, created_at, updated_at FROM watchlist WHERE symbol = ?",
        (canonical,),
    ).fetchone()
    return None if row is None else _watch_from(row)


def add_watch(conn: sqlite3.Connection, symbol: str, updates: Mapping[str, str | None] | None = None) -> WatchRow:
    """加入或更新自选。updates 里没提到的字段，更新时保持原样，新加入时记成空（不是 0）。"""
    canonical = canonicalize_us_symbol(symbol)
    fields = dict(updates or {})
    unknown = set(fields) - {"name", "tag", "note"}
    if unknown:
        joined = ", ".join(sorted(unknown))
        raise UserError(f"unknown watch fields: {joined}", f"自选没有这些字段：{joined}")
    cleaned = {
        "name": _clean(fields["name"], "name", NAME_MAX) if "name" in fields else None,
        "tag": _clean(fields["tag"], "tag", TAG_MAX) if "tag" in fields else None,
        "note": _clean(fields["note"], "note", NOTE_MAX) if "note" in fields else None,
    }
    now = utc_now_iso()
    current = get_watch(conn, canonical)
    if current is None:
        conn.execute(
            "INSERT INTO watchlist(symbol, name, tag, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (canonical, cleaned["name"], cleaned["tag"], cleaned["note"], now, now),
        )
    else:
        name = cleaned["name"] if "name" in fields else current["name"]
        tag = cleaned["tag"] if "tag" in fields else current["tag"]
        note = cleaned["note"] if "note" in fields else current["note"]
        conn.execute(
            "UPDATE watchlist SET name = ?, tag = ?, note = ?, updated_at = ? WHERE symbol = ?",
            (name, tag, note, now, canonical),
        )
    conn.commit()
    stored = get_watch(conn, canonical)
    if stored is None:
        raise UserError("watchlist write was not readable afterwards", "自选写完读不回来")
    return stored


def remove_watch(conn: sqlite3.Connection, symbol: str) -> bool:
    canonical = canonicalize_us_symbol(symbol)
    cur = conn.execute("DELETE FROM watchlist WHERE symbol = ?", (canonical,))
    conn.commit()
    return cur.rowcount > 0


def add_note(
    conn: sqlite3.Connection,
    *,
    title: str,
    body: str,
    symbol: str | None = None,
) -> NoteRow:
    canonical = None if symbol is None or not str(symbol).strip() else canonicalize_us_symbol(symbol)
    stored_title = _require_text(title, "title", TITLE_MAX, strip=True)
    stored_body = _require_text(body, "body", BODY_MAX, strip=False)
    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO research_notes(symbol, title, body, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (canonical, stored_title, stored_body, now, now),
    )
    conn.commit()
    if cur.lastrowid is None:
        raise UserError("note id was not assigned", "笔记没有分到 id")
    found = get_note(conn, int(cur.lastrowid))
    if found is None:
        raise UserError("note write was not readable afterwards", "笔记写完读不回来")
    return found


def get_note(conn: sqlite3.Connection, note_id: int) -> NoteRow | None:
    row = conn.execute(
        "SELECT id, symbol, title, body, created_at, updated_at FROM research_notes WHERE id = ?",
        (note_id,),
    ).fetchone()
    return None if row is None else _note_from(row)


def list_notes(conn: sqlite3.Connection, symbol: str | None = None) -> list[NoteRow]:
    if symbol is None:
        rows = conn.execute(
            "SELECT id, symbol, title, body, created_at, updated_at FROM research_notes "
            "ORDER BY id DESC"
        ).fetchall()
    else:
        canonical = canonicalize_us_symbol(symbol)
        rows = conn.execute(
            "SELECT id, symbol, title, body, created_at, updated_at FROM research_notes "
            "WHERE symbol = ? ORDER BY id DESC",
            (canonical,),
        ).fetchall()
    return [_note_from(row) for row in rows]


def _note_from(row: sqlite3.Row) -> NoteRow:
    note_id = row["id"]
    if isinstance(note_id, bool) or not isinstance(note_id, int):
        raise UserError("stored note id is not an integer", "库里的笔记 id 不是整数")
    return {
        "id": note_id,
        "symbol": _opt_str(row["symbol"]),
        "title": str(row["title"]),
        "body": str(row["body"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def upsert_bars(conn: sqlite3.Connection, bars: Sequence[DailyBar]) -> int:
    """按 (symbol, trade_date, source) 覆盖。新载荷里的空值会盖掉旧数字，不用旧收盘价填缺口。

    载荷里没出现的日期不动：短区间重取不会把更早的日线删掉，也不会写成 0。
    """
    for bar in bars:
        conn.execute(
            _UPSERT_BAR,
            (
                bar.symbol,
                bar.trade_date,
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                bar.volume,
                bar.currency,
                bar.source,
                bar.source_symbol,
                bar.fetched_at,
                1 if bar.price_gap else 0,
            ),
        )
    return len(bars)


def query_bars(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    start: str | None = None,
    end: str | None = None,
) -> list[BarRow]:
    canonical = canonicalize_us_symbol(symbol)
    start_day = require_day(start, "start") if start else None
    end_day = require_day(end, "end") if end else None
    if start_day and end_day and start_day > end_day:
        raise UserError("start is after end", "开始日期晚于结束日期")
    rows = conn.execute(
        """
        SELECT symbol, trade_date, open, high, low, close, volume, currency,
               source, source_symbol, fetched_at, price_gap
        FROM daily_bars
        WHERE symbol = ?
          AND (? IS NULL OR trade_date >= ?)
          AND (? IS NULL OR trade_date <= ?)
        ORDER BY trade_date ASC, source ASC
        """,
        (canonical, start_day, start_day, end_day, end_day),
    ).fetchall()
    return [_bar_from(row) for row in rows]


def _bar_from(row: sqlite3.Row) -> BarRow:
    flag = row["price_gap"]
    if flag not in (0, 1):
        raise UserError("stored price_gap is not 0 or 1", "库里的 price_gap 不是 0 或 1")
    return {
        "symbol": str(row["symbol"]),
        "trade_date": str(row["trade_date"]),
        "open": _opt_float_stored(row["open"], "open"),
        "high": _opt_float_stored(row["high"], "high"),
        "low": _opt_float_stored(row["low"], "low"),
        "close": _opt_float_stored(row["close"], "close"),
        "volume": _opt_int(row["volume"], "volume"),
        "currency": _opt_str(row["currency"]),
        "source": str(row["source"]),
        "source_symbol": str(row["source_symbol"]),
        "fetched_at": str(row["fetched_at"]),
        "price_gap": flag == 1,
    }


def record_ingest(
    conn: sqlite3.Connection,
    *,
    symbol: str,
    source: str,
    fetched_at: str,
    range_token: str | None,
    status: str,
    bars_upserted: int | None,
    price_gaps: int | None,
    detail: str | None,
) -> IngestLogRow:
    if status not in {"ok", "gap", "error"}:
        raise UserError(f"bad ingest status: {status}", f"不认识的取数状态：{status}")
    if status == "error":
        # 失败时计数是未知，不是 0。0 会让人以为取到了空结果。
        bars_upserted = None
        price_gaps = None
    canonical = canonicalize_us_symbol(symbol)
    cur = conn.execute(
        """
        INSERT INTO ingest_log (
          symbol, source, fetched_at, range_token, status, bars_upserted, price_gaps, detail
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (canonical, source, fetched_at, range_token, status, bars_upserted, price_gaps, detail),
    )
    if cur.lastrowid is None:
        raise UserError("ingest log id was not assigned", "取数日志没有分到 id")
    row = conn.execute("SELECT * FROM ingest_log WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    if row is None:
        raise UserError("ingest log write was not readable afterwards", "取数日志写完读不回来")
    return _log_from(row)


def list_ingest_log(conn: sqlite3.Connection, symbol: str | None = None, *, limit: int = 50) -> list[IngestLogRow]:
    if limit < 1 or limit > 500:
        raise UserError("limit must be between 1 and 500", "条数要在 1 到 500 之间")
    if symbol is None:
        rows = conn.execute(
            "SELECT * FROM ingest_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    else:
        canonical = canonicalize_us_symbol(symbol)
        rows = conn.execute(
            "SELECT * FROM ingest_log WHERE symbol = ? ORDER BY id DESC LIMIT ?",
            (canonical, limit),
        ).fetchall()
    return [_log_from(row) for row in rows]


def _log_from(row: sqlite3.Row) -> IngestLogRow:
    log_id = row["id"]
    if isinstance(log_id, bool) or not isinstance(log_id, int):
        raise UserError("stored ingest id is not an integer", "库里的取数 id 不是整数")
    return {
        "id": log_id,
        "symbol": str(row["symbol"]),
        "source": str(row["source"]),
        "fetched_at": str(row["fetched_at"]),
        "range_token": _opt_str(row["range_token"]),
        "status": str(row["status"]),
        "bars_upserted": _opt_int(row["bars_upserted"], "bars_upserted"),
        "price_gaps": _opt_int(row["price_gaps"], "price_gaps"),
        "detail": _opt_str(row["detail"]),
    }


def list_positions(conn: sqlite3.Connection) -> list[PositionRow]:
    rows = conn.execute(
        """
        SELECT id, account, symbol, qty, avg_entry_price, market_value, unrealized_pl,
               currency, as_of, source, synced_at
        FROM broker_positions
        ORDER BY account, symbol, id
        """
    ).fetchall()
    return [_position_from(row) for row in rows]


def replace_broker_snapshot(
    conn: sqlite3.Connection,
    *,
    account: str,
    source: str,
    synced_at: str,
    rows: Sequence[PositionInput],
) -> int:
    """换成某一账户、某一来源的本地缓存。不访问网络，不向券商写任何东西。

    数量没给就存 NULL。来源明确给了 0 才存 0。同一 account+source 的旧缓存整段换掉，
    不保留历史快照（见 brain/decisions.md）。
    """
    account_text = _require_text(account, "account", 80, strip=True)
    source_text = _require_text(source, "source", 80, strip=True)
    when = str(synced_at)
    conn.execute(
        "DELETE FROM broker_positions WHERE account = ? AND source = ?",
        (account_text, source_text),
    )
    for row in rows:
        symbol = canonicalize_us_symbol(row["symbol"])
        as_of = row["as_of"]
        if as_of is not None:
            as_of = require_day(as_of, "as_of")
        currency = row["currency"]
        if currency is not None:
            currency = currency.strip().upper()
            if len(currency) != 3 or not currency.isalpha():
                raise UserError(f"bad currency: {row['currency']}", f"币种不合法：{row['currency']}")
        conn.execute(
            """
            INSERT INTO broker_positions (
              account, symbol, qty, avg_entry_price, market_value, unrealized_pl,
              currency, as_of, source, synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_text,
                symbol,
                optional_float(row["qty"], "qty"),
                optional_float(row["avg_entry_price"], "avg_entry_price"),
                optional_float(row["market_value"], "market_value"),
                optional_float(row["unrealized_pl"], "unrealized_pl"),
                currency,
                as_of,
                source_text,
                when,
            ),
        )
    conn.commit()
    return len(rows)


def _position_from(row: sqlite3.Row) -> PositionRow:
    pos_id = row["id"]
    if isinstance(pos_id, bool) or not isinstance(pos_id, int):
        raise UserError("stored position id is not an integer", "库里的持仓 id 不是整数")
    return {
        "id": pos_id,
        "account": str(row["account"]),
        "symbol": str(row["symbol"]),
        "qty": _opt_float_stored(row["qty"], "qty"),
        "avg_entry_price": _opt_float_stored(row["avg_entry_price"], "avg_entry_price"),
        "market_value": _opt_float_stored(row["market_value"], "market_value"),
        "unrealized_pl": _opt_float_stored(row["unrealized_pl"], "unrealized_pl"),
        "currency": _opt_str(row["currency"]),
        "as_of": _opt_str(row["as_of"]),
        "source": str(row["source"]),
        "synced_at": str(row["synced_at"]),
    }
