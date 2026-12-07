from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from vr_foundation.cli import build_parser, main
from vr_foundation.db import add_watch, connect


def _choices(parser: argparse.ArgumentParser) -> set[str]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


def _all_help(parser: argparse.ArgumentParser) -> str:
    chunks = [parser.format_help()]
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for sub in action.choices.values():
                chunks.append(_all_help(sub))
    return "\n".join(chunks)


def test_commands_stay_inside_the_notebook() -> None:
    parser = build_parser()
    assert _choices(parser) == {"init", "watch", "note", "bars", "positions", "export-ledger"}
    help_text = _all_help(parser).lower()
    for banned in ("place-order", "transfer", "buy", "sell"):
        assert banned not in help_text
    assert "read-only" in help_text


def test_help_exits_cleanly(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    assert "watch" in capsys.readouterr().out


def test_watch_note_and_rejected_symbol(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "research.sqlite"
    assert main(["--db", str(db), "watch", "add", "brk-b", "--name", "Berkshire"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "watch", "list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["symbol"] == "BRK.B"
    assert rows[0]["name"] == "Berkshire"
    assert main(["--db", str(db), "note", "add", "--title", "缺口不是零", "--body", "没收盘价", "--symbol", "BRK.B"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "note", "list", "--json"]) == 0
    notes = json.loads(capsys.readouterr().out)
    assert notes[0]["title"] == "缺口不是零"
    assert main(["--db", str(db), "watch", "add", "600519"]) == 1
    err = capsys.readouterr().err
    assert "not a US ticker" in err
    assert main(["--db", str(db), "watch", "remove", "NOPE"]) == 1
    assert main(["--db", str(db), "watch", "remove", "BRK.B"]) == 0


def test_fetch_query_and_positions_do_not_invent_zeros(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = tmp_path / "research.sqlite"
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {"currency": "USD"},
                    "timestamp": [1704067200],
                    "indicators": {"quote": [{"open": [1], "high": [2], "low": [0.5], "close": [None], "volume": [None]}]},
                }
            ],
            "error": None,
        }
    }

    def fake(_url: str) -> bytes:
        return json.dumps(payload).encode()

    monkeypatch.setattr("vr_foundation.ingest.http_get", fake)
    assert main(["--db", str(db), "bars", "fetch", "AAPL", "--range", "1mo", "--json"]) == 0
    fetched = json.loads(capsys.readouterr().out)
    assert fetched[0]["status"] == "gap"
    assert fetched[0]["source"] == "yahoo"
    assert main(["--db", str(db), "bars", "query", "AAPL", "--json"]) == 0
    bars = json.loads(capsys.readouterr().out)
    assert bars[0]["close"] is None
    assert bars[0]["volume"] is None
    assert bars[0]["price_gap"] is True
    text = capsys.readouterr()  # drain nothing; next command
    del text
    assert main(["--db", str(db), "bars", "query", "AAPL"]) == 0
    human = capsys.readouterr().out
    assert "—" in human
    assert main(["--db", str(db), "positions", "--json"]) == 0
    positions = json.loads(capsys.readouterr().out)
    assert positions["connected"] is False
    assert positions["positions"] == []


def test_failed_cli_fetch_exits_nonzero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_url: str) -> bytes:
        raise urllib_error()

    monkeypatch.setattr("vr_foundation.ingest.http_get", boom)
    assert main(["--db", str(tmp_path / "research.sqlite"), "bars", "fetch", "AAPL"]) == 1


def urllib_error() -> Exception:
    import urllib.error

    return urllib.error.URLError("offline")


def test_export_merge_and_standalone_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "research.sqlite"
    conn = connect(db)
    try:
        add_watch(conn, "AAPL", {"name": "Apple"})
        add_watch(conn, "MSFT")
    finally:
        conn.close()
    data_root = tmp_path / "data"
    ledger = data_root / "ledger" / "watch.json"
    ledger.parent.mkdir(parents=True)
    original = {
        "schema_version": 1,
        "kind": "watch",
        "records": [
            {
                "symbol": "600519",
                "name": "贵州茅台",
                "id": "watch-existing-cn",
                "kind": "watch",
                "created_at": "2024-01-01T08:00:00.000+08:00",
                "updated_at": "2024-01-01T08:00:00.000+08:00",
            },
            {
                "symbol": "AAPL",
                "name": "苹果",
                "id": "watch-existing-us",
                "kind": "watch",
                "created_at": "2024-01-02T08:00:00.000+08:00",
                "updated_at": "2024-01-02T08:00:00.000+08:00",
            },
        ],
    }
    ledger.write_text(json.dumps(original, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert main(["--db", str(db), "export-ledger", "--merge-into", str(data_root)]) == 0
    merged = json.loads(ledger.read_text(encoding="utf-8"))
    assert merged["records"][0] == original["records"][0]
    assert merged["records"][1] == original["records"][1]
    assert merged["records"][2]["symbol"] == "MSFT"
    assert "name" not in merged["records"][2]
    assert merged["records"][2]["kind"] == "watch"
    assert merged["records"][2]["id"].startswith("watch-")
    capsys.readouterr()

    broken = data_root / "ledger" / "watch.json"
    before = b"{"
    broken.write_bytes(before)
    assert main(["--db", str(db), "export-ledger", "--merge-into", str(data_root)]) == 1
    assert broken.read_bytes() == before
    assert "not JSON" in capsys.readouterr().err

    out = tmp_path / "standalone.json"
    assert main(["--db", str(db), "export-ledger", "--out", str(out)]) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["kind"] == "watch"
    assert [row["symbol"] for row in document["records"]] == ["AAPL", "MSFT"]
    assert broken.read_bytes() == before
