"""命令行。本地笔记本的读写都在这里；没有下单、划转或券商连接。"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

from vr_foundation.db import (
    add_note,
    add_watch,
    connect,
    list_ingest_log,
    list_notes,
    list_positions,
    list_watch,
    query_bars,
    remove_watch,
    resolve_db,
)
from vr_foundation.errors import UserError
from vr_foundation.ingest import fetch_symbols
from vr_foundation.ledger_export import merge_watch_into_ledger, watch_ledger_document, write_ledger_file
from vr_foundation.symbols import canonicalize_us_symbol

UNSET = object()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vrf",
        description=(
            "Read-only research notebook for this fork (autonomy levels 0-1). "
            "It does not place orders or move money."
        ),
    )
    parser.add_argument(
        "--db",
        default=None,
        help="SQLite file. Default: $VR_FOUNDATION_DB or .local/foundation/research.sqlite",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="create the local database")
    init.set_defaults(func=cmd_init)

    watch = commands.add_parser("watch", help="list or edit the local watchlist")
    watch_cmds = watch.add_subparsers(dest="watch_cmd", required=True)
    watch_add = watch_cmds.add_parser("add", help="add or update one US ticker")
    watch_add.add_argument("symbol")
    watch_add.add_argument("--name", default=UNSET)
    watch_add.add_argument("--tag", default=UNSET)
    watch_add.add_argument("--note", default=UNSET)
    watch_add.set_defaults(func=cmd_watch_add)
    watch_remove = watch_cmds.add_parser("remove", help="remove one ticker from the local watchlist")
    watch_remove.add_argument("symbol")
    watch_remove.set_defaults(func=cmd_watch_remove)
    watch_list = watch_cmds.add_parser("list", help="show the local watchlist")
    watch_list.add_argument("--json", action="store_true")
    watch_list.set_defaults(func=cmd_watch_list)

    note = commands.add_parser("note", help="keep a research note on this machine")
    note_cmds = note.add_subparsers(dest="note_cmd", required=True)
    note_add = note_cmds.add_parser("add", help="save a note")
    note_add.add_argument("--title", required=True)
    note_add.add_argument("--body", default=UNSET)
    note_add.add_argument("--body-file", default=UNSET)
    note_add.add_argument("--symbol", default=None)
    note_add.set_defaults(func=cmd_note_add)
    note_list = note_cmds.add_parser("list", help="list notes")
    note_list.add_argument("--symbol", default=None)
    note_list.add_argument("--json", action="store_true")
    note_list.set_defaults(func=cmd_note_list)

    bars = commands.add_parser("bars", help="fetch or read daily bars")
    bar_cmds = bars.add_subparsers(dest="bars_cmd", required=True)
    fetch = bar_cmds.add_parser("fetch", help="fetch US daily bars from Yahoo")
    fetch.add_argument("symbols", nargs="*")
    fetch.add_argument("--watchlist", action="store_true", help="also fetch every local watchlist ticker")
    fetch.add_argument("--range", default="6mo", dest="range_")
    fetch.add_argument("--json", action="store_true")
    fetch.set_defaults(func=cmd_bars_fetch)
    query = bar_cmds.add_parser("query", help="print stored daily bars")
    query.add_argument("symbol")
    query.add_argument("--start", default=None)
    query.add_argument("--end", default=None)
    query.add_argument("--json", action="store_true")
    query.set_defaults(func=cmd_bars_query)
    log = bar_cmds.add_parser("log", help="show fetch attempts, including gaps and failures")
    log.add_argument("--symbol", default=None)
    log.add_argument("--limit", type=int, default=50)
    log.add_argument("--json", action="store_true")
    log.set_defaults(func=cmd_bars_log)

    positions = commands.add_parser("positions", help="show the local broker-position cache")
    positions.set_defaults(func=cmd_positions)
    positions.add_argument("--json", action="store_true")

    export = commands.add_parser("export-ledger", help="write the watchlist in workbench ledger form")
    export.add_argument("--out", default=None, help="write a standalone watch.json")
    export.add_argument(
        "--merge-into",
        default=None,
        help="append missing symbols into <dir>/ledger/watch.json; existing rows stay",
    )
    export.set_defaults(func=cmd_export)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return _exit_code(exc.code)
    try:
        return int(args.func(args))
    except UserError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def cmd_init(args: argparse.Namespace) -> int:
    path = resolve_db(args.db)
    conn = connect(path)
    conn.close()
    print(path)
    return 0


def cmd_watch_add(args: argparse.Namespace) -> int:
    updates: dict[str, str | None] = {}
    if args.name is not UNSET:
        updates["name"] = args.name
    if args.tag is not UNSET:
        updates["tag"] = args.tag
    if args.note is not UNSET:
        updates["note"] = args.note
    with _db(args) as conn:
        row = add_watch(conn, args.symbol, updates)
    if _wants_json(args):
        _print_json(row)
    else:
        print(f"saved {row['symbol']}")
    return 0


def cmd_watch_remove(args: argparse.Namespace) -> int:
    symbol = canonicalize_us_symbol(args.symbol)
    with _db(args) as conn:
        removed = remove_watch(conn, symbol)
    if not removed:
        raise UserError(f"not on the watchlist: {symbol}", f"自选里没有 {symbol}")
    print(f"removed {symbol}")
    return 0


def cmd_watch_list(args: argparse.Namespace) -> int:
    with _db(args) as conn:
        rows = list_watch(conn)
    if args.json:
        _print_json(rows)
        return 0
    if not rows:
        print("watchlist is empty / 自选是空的")
        return 0
    _print_table(["symbol", "name", "tag", "note"], [dict(row) for row in rows])
    return 0


def cmd_note_add(args: argparse.Namespace) -> int:
    if args.body is not UNSET and args.body_file is not UNSET:
        raise UserError("pass only one of --body and --body-file", "只写 --body 或 --body-file 其中一个")
    if args.body_file is not UNSET:
        body = Path(args.body_file).read_text(encoding="utf-8")
    elif args.body is not UNSET:
        body = str(args.body)
    else:
        raise UserError("pass --body or --body-file", "需要 --body 或 --body-file")
    with _db(args) as conn:
        row = add_note(conn, title=str(args.title), body=body, symbol=args.symbol)
    print(f"saved note {row['id']}")
    return 0


def cmd_note_list(args: argparse.Namespace) -> int:
    with _db(args) as conn:
        rows = list_notes(conn, args.symbol)
    if args.json:
        _print_json(rows)
        return 0
    if not rows:
        print("no notes / 没有笔记")
        return 0
    _print_table(["id", "symbol", "title", "created_at"], [dict(row) for row in rows])
    return 0


def cmd_bars_fetch(args: argparse.Namespace) -> int:
    with _db(args) as conn:
        symbols = list(args.symbols)
        if args.watchlist:
            symbols = [row["symbol"] for row in list_watch(conn)] + symbols
        results = fetch_symbols(conn, symbols, range_=args.range_)
    payload = [
        {
            "symbol": item.symbol,
            "source": item.source,
            "fetched_at": item.fetched_at,
            "status": item.status,
            "bars_upserted": item.bars_upserted,
            "price_gaps": item.price_gaps,
            "detail": item.detail,
        }
        for item in results
    ]
    if args.json:
        _print_json(payload)
    else:
        for item in payload:
            count = "—" if item["bars_upserted"] is None else str(item["bars_upserted"])
            print(
                f"{item['symbol']}\t{item['status']}\tbars={count}\t"
                f"source={item['source']}\tfetched_at={item['fetched_at']}"
            )
            if item["detail"]:
                print(f"  {item['detail']}")
    return 1 if any(item["status"] == "error" for item in payload) else 0


def cmd_bars_query(args: argparse.Namespace) -> int:
    symbol = canonicalize_us_symbol(args.symbol)
    with _db(args) as conn:
        rows = query_bars(conn, symbol, start=args.start, end=args.end)
    if args.json:
        _print_json(rows)
        return 0
    if not rows:
        print(f"no bars stored for {symbol}")
        return 0
    _print_table(
        ["trade_date", "open", "high", "low", "close", "volume", "price_gap", "source", "fetched_at"],
        [dict(row) for row in rows],
    )
    return 0


def cmd_bars_log(args: argparse.Namespace) -> int:
    with _db(args) as conn:
        rows = list_ingest_log(conn, args.symbol, limit=args.limit)
    if args.json:
        _print_json(rows)
        return 0
    if not rows:
        print("no fetches yet / 还没有取过数")
        return 0
    _print_table(
        ["id", "symbol", "status", "bars_upserted", "price_gaps", "source", "fetched_at", "detail"],
        [dict(row) for row in rows],
    )
    return 0


def cmd_positions(args: argparse.Namespace) -> int:
    with _db(args) as conn:
        rows = list_positions(conn)
    payload = {
        "connected": False,
        "detail": (
            "This command does not contact a broker. "
            "Any rows are a local cache only, and this version does not fill that cache. / "
            "这条命令不联系券商。即使有行，也只是本地缓存；这一版不会去填它。"
        ),
        "positions": rows,
    }
    if args.json:
        _print_json(payload)
        return 0
    print(payload["detail"])
    if rows:
        _print_table(
            ["account", "symbol", "qty", "avg_entry_price", "market_value", "unrealized_pl", "source", "synced_at"],
            [dict(row) for row in rows],
        )
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    if args.out and args.merge_into:
        raise UserError("pass only one of --out and --merge-into", "只写 --out 或 --merge-into 其中一个")
    with _db(args) as conn:
        if args.merge_into:
            result = merge_watch_into_ledger(conn, Path(args.merge_into))
            _print_merge(result.path, result.added, result.created, result.unchanged)
            return 0
        document = watch_ledger_document(conn)
    if args.out:
        destination = Path(args.out)
        write_ledger_file(destination, document)
        print(destination)
        return 0
    _print_json(document)
    return 0


def _print_merge(path: Path, added: tuple[str, ...], created: bool, unchanged: bool) -> None:
    if unchanged:
        print(f"ledger unchanged ({path})")
    elif created:
        print(f"wrote {path} ({len(added)} symbols)")
    else:
        print(f"added {len(added)} symbols to {path}: {', '.join(added)}")


def _wants_json(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "json", False))


def _print_json(payload: object) -> None:
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


def _cell(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _print_table(headers: list[str], rows: Sequence[Mapping[str, object]]) -> None:
    rendered = [[_cell(row.get(header)) for header in headers] for row in rows]
    widths = [
        max([len(header), *[len(row[index]) for row in rendered]])
        for index, header in enumerate(headers)
    ]
    print("  ".join(header.ljust(widths[index]) for index, header in enumerate(headers)))
    for row in rendered:
        print("  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)))


@contextmanager
def _db(args: argparse.Namespace) -> Iterator[sqlite3.Connection]:
    conn = connect(resolve_db(args.db))
    try:
        yield conn
    finally:
        conn.close()


def _exit_code(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    return 1
