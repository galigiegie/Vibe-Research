"""个股 K 线工具：复权换算、成交量单位、均线、北交所与代码核对、Yahoo 周期线的日期与重复行。"""
from __future__ import annotations

import io
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backtest import kline as K  # noqa: E402


def _days(n, start=date(2025, 12, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _tx_rows(code="sh600519", n=70, adjust="none"):
    return [{"code": code, "adjust": adjust, "date": d, "open": 100.0 + i, "high": 102.0 + i, "low": 99.0 + i,
             "close": 101.0 + i, "volume": 1000.0 + i} for i, d in enumerate(_days(n))]


def _fake_fetch(calls, *, rows=None, unit="手", factors=None, factor_status="ok", yahoo=None):
    """按端点写一份 raw 文件并返回信封，记下每次调用的参数。"""
    def fake(endpoint, symbol, args, out_dir, python, timeout):
        calls.append((endpoint, symbol, dict(args)))
        raw = Path(out_dir) / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        if endpoint == "tx_kline":
            (raw / "extracted_tx.json").write_text(json.dumps({"rows": rows if rows is not None else _tx_rows()}))
            return {"status": "ok", "fetched_at": "2026-10-08T15:31:00+08:00",
                    "evidence": [{"field": "kline_volume", "unit": unit}],
                    "extra": {"raw_files": ["raw/tencent_page.html", "raw/extracted_tx.json"]}}
        if endpoint == "sina_adjust_factor":
            data = factors if factors is not None else [{"d": "2026-01-05", "f": "1.0"}, {"d": "1900-01-01", "f": "2.0"}]
            (raw / "f.js").write_text("var qfq=" + json.dumps({"total": len(data), "data": data}))
            return {"status": factor_status, "extra": {"raw_files": ["raw/f.js"]}}
        if endpoint == "yahoo_kline":
            (raw / "y.json").write_text(json.dumps(yahoo))
            return {"status": "ok", "fetched_at": "2026-10-08T10:00:00+08:00", "extra": {"raw_files": ["raw/y.json"]}}
        raise AssertionError(f"没想到会调 {endpoint}")
    return fake


@pytest.mark.parametrize("req, msg", [
    ({"symbol": ""}, "请给一个美股代码"),
    ({"symbol": "AAPL", "period": "m5"}, "period"),
    ({"symbol": "AAPL", "adjust": "xx"}, "adjust"),
    ({"symbol": "EURUSD"}, "认不出"),
])
def test_bad_requests(monkeypatch, tmp_path, req, msg):
    monkeypatch.setattr(K, "_run_fetch", _fake_fetch([]))
    with pytest.raises(K.KlineError, match=msg):
        K.build(req, tmp_path)


def _us_weekly(symbol="AAPL"):
    # 美东周一 0 点；末尾再跟一行「当前报价」快照
    ny = ZoneInfo("America/New_York")
    mondays = [datetime(2026, 9, 14, tzinfo=ny) + timedelta(weeks=i) for i in range(4)]
    ts = [int(m.timestamp()) for m in mondays]
    ts.append(int(datetime(2026, 10, 8, 9, 50, tzinfo=ny).timestamp()))
    q = {"open": [400, 410, 420, 430, 431], "high": [405, 415, 425, 435, 432],
         "low": [395, 405, 415, 425, 429], "close": [402, 412, 422, 432, 430], "volume": [9, 9, 9, 9, 3]}
    return {"chart": {"result": [{"meta": {"symbol": symbol, "exchangeTimezoneName": "America/New_York"},
                                  "timestamp": ts, "indicators": {"quote": [q]}}]}}


def test_yahoo_weekly_uses_local_dates_and_drops_trailing_snapshot(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(K, "_run_fetch", _fake_fetch(calls, yahoo=_us_weekly()))
    r = K.build({"symbol": "AAPL", "period": "week", "adjust": "hfq", "charts": True}, tmp_path)
    assert calls == [("yahoo_kline", "AAPL", {"interval": "1wk", "range_": "10y"})]
    s = r["ui_only"]["series"]
    assert s["dates"] == ["2026-09-14", "2026-09-21", "2026-09-28", "2026-10-05"], "按美东日期"
    assert s["close"][-1] == 432, "末尾那行报价快照去掉"
    assert r["adjust"] == "split" and r["volume_unit"] == "股"
    assert any("复权选项不适用" in n for n in r["notes"]) and any("周期第一天" in n for n in r["notes"])


def test_yahoo_wrong_symbol_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "_run_fetch", _fake_fetch([], yahoo=_us_weekly("MSFT")))
    with pytest.raises(K.KlineError, match="不是同一只"):
        K.build({"symbol": "AAPL", "period": "week"}, tmp_path)


def test_main_catalog_and_error_are_json(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"action":"catalog"}'))
    K.main()
    cat = json.loads(capsys.readouterr().out)
    assert cat["ok"] is True and "美股走 Yahoo" in cat["catalog"]["description"]
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"symbol":"920001"}'))
    K.main()
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and "美股代码" in out["error"]
    blob = json.dumps(cat, ensure_ascii=False)
    assert not any(w in blob for w in ("目标价", "买入信号", "卖出信号", "评级")), "只给行情，不给买卖建议"


