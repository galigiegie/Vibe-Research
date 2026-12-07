from __future__ import annotations

import json
from pathlib import Path

import pytest

from vr_foundation.db import add_watch, connect
from vr_foundation.errors import LedgerExportError
from vr_foundation.ledger_export import merge_watch_into_ledger, watch_ledger_document


def test_empty_watch_does_not_create_a_ledger_file(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        result = merge_watch_into_ledger(conn, tmp_path / "data")
    finally:
        conn.close()
    assert result.unchanged is True
    assert result.created is False
    assert not result.path.exists()


def test_wrong_kind_and_symlink_are_left_untouched(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        add_watch(conn, "AAPL")
        data = tmp_path / "data"
        ledger = data / "ledger" / "watch.json"
        ledger.parent.mkdir(parents=True)
        ledger.write_text(json.dumps({"schema_version": 1, "kind": "position", "records": []}), encoding="utf-8")
        before = ledger.read_bytes()
        with pytest.raises(LedgerExportError, match="kind is not watch"):
            merge_watch_into_ledger(conn, data)
        assert ledger.read_bytes() == before

        target = tmp_path / "elsewhere.json"
        target.write_text("{}\n", encoding="utf-8")
        ledger.unlink()
        ledger.symlink_to(target)
        with pytest.raises(LedgerExportError, match="symlink"):
            merge_watch_into_ledger(conn, data)
        assert target.read_text(encoding="utf-8") == "{}\n"
    finally:
        conn.close()


def test_standalone_document_omits_empty_optional_fields(tmp_path: Path) -> None:
    conn = connect(tmp_path / "research.sqlite")
    try:
        add_watch(conn, "AAPL", {"tag": "core"})
        document = watch_ledger_document(conn)
    finally:
        conn.close()
    record = document["records"]
    assert isinstance(record, list)
    assert record[0]["symbol"] == "AAPL"
    assert record[0]["tag"] == "core"
    assert "name" not in record[0]
    assert "note" not in record[0]
    assert str(record[0]["created_at"]).endswith("+08:00")
    assert str(record[0]["id"]).startswith("watch-")
