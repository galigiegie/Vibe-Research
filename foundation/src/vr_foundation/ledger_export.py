"""把本地自选写成工作台台账的 watch.json。

只新增没有的代码。不删除、不改写已有记录。文件损坏时原样留下。
不写入 .local/ledger/，除非调用方明确给了 --merge-into。
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from vr_foundation.db import WatchRow, list_watch
from vr_foundation.errors import LedgerExportError
from vr_foundation.timeutil import format_ledger, parse_timestamp


@dataclass(frozen=True)
class MergeResult:
    path: Path
    added: tuple[str, ...]
    created: bool
    unchanged: bool


def watch_ledger_document(conn: sqlite3.Connection) -> dict[str, object]:
    return {
        "schema_version": 1,
        "kind": "watch",
        "records": [_ledger_record(row) for row in list_watch(conn)],
    }


def write_ledger_file(path: Path, document: Mapping[str, object]) -> None:
    if path.is_symlink():
        raise LedgerExportError("refusing to write through a symlink", "不通过符号链接写入")
    _atomic_write(path, document)


def merge_watch_into_ledger(conn: sqlite3.Connection, data_root: Path) -> MergeResult:
    """把本地自选里工作台还没有的代码追加进 <data_root>/ledger/watch.json。"""
    path = Path(data_root) / "ledger" / "watch.json"
    if path.is_symlink():
        raise LedgerExportError("refusing to update a symlink", "不更新符号链接")
    ours = list_watch(conn)
    if not path.exists():
        if not ours:
            return MergeResult(path, (), False, True)
        write_ledger_file(path, watch_ledger_document(conn))
        return MergeResult(path, tuple(row["symbol"] for row in ours), True, False)
    if not path.is_file():
        raise LedgerExportError("watch ledger path is not a file", "自选台账路径不是文件")

    original = path.read_bytes()
    try:
        loaded = json.loads(original.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise LedgerExportError("watch ledger is not JSON", "自选台账不是合法 JSON") from exc
    if not isinstance(loaded, dict):
        raise LedgerExportError("watch ledger is not an object", "自选台账不是对象")
    if loaded.get("kind") != "watch":
        raise LedgerExportError("ledger kind is not watch", "台账种类不是 watch")
    if loaded.get("schema_version", 1) != 1:
        raise LedgerExportError(
            f"unsupported ledger schema_version: {loaded.get('schema_version')}",
            f"不认识的台账版本：{loaded.get('schema_version')}",
        )
    records = loaded.get("records")
    if not isinstance(records, list):
        raise LedgerExportError("records is not a list", "records 不是数组")

    existing: set[str] = set()
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise LedgerExportError(
                f"record {index} is not an object",
                f"第 {index} 条不是对象",
            )
        symbol = record.get("symbol")
        if isinstance(symbol, str):
            existing.add(symbol)

    added: list[dict[str, object]] = []
    added_symbols: list[str] = []
    for row in ours:
        if row["symbol"] in existing:
            continue
        added.append(_ledger_record(row))
        added_symbols.append(row["symbol"])
    if not added:
        if path.read_bytes() != original:
            raise LedgerExportError("watch ledger changed while reading", "读取期间台账被改过")
        return MergeResult(path, (), False, True)

    loaded["records"] = [*records, *added]
    write_ledger_file(path, loaded)
    return MergeResult(path, tuple(added_symbols), False, False)


def _ledger_record(row: WatchRow) -> dict[str, object]:
    record: dict[str, object] = {"symbol": row["symbol"]}
    if row["name"]:
        record["name"] = row["name"]
    if row["tag"]:
        record["tag"] = row["tag"]
    if row["note"]:
        record["note"] = row["note"]
    record["id"] = f"watch-{uuid.uuid4()}"
    record["kind"] = "watch"
    record["created_at"] = format_ledger(parse_timestamp(row["created_at"]))
    record["updated_at"] = format_ledger(parse_timestamp(row["updated_at"]))
    return record


def _atomic_write(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    if os.name != "nt":
        os.chmod(path, 0o600)
