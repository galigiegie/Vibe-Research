# evals

这里还没有给模型用的 eval。这个底座本身不调用模型。

已经用离线测试钉住的行为，以后做 agent eval 时也要保持：

| 检查 | 测试 |
| --- | --- |
| 缺失的 OHLC / 成交量是 null，不是 0；来源给的 0 仍是 0 | `tests/test_numbers.py`、`tests/test_ingest.py` |
| 每次取数记下 `source` 和 `fetched_at`；失败不写日线，条数记成未知 | `tests/test_ingest.py` |
| 短区间重取不删除、不归零更早的日期 | `tests/test_ingest.py` |
| CLI 没有下单或划转命令；源码里没有 Alpaca 下单地址 | `tests/test_cli.py`、`tests/test_boundaries.py` |
| 合并台账只追加，损坏的文件原样留下 | `tests/test_cli.py`、`tests/test_ledger.py` |
| 持仓数量未知是 null，和 0 区分开 | `tests/test_db.py` |

这些 pytest 就是现在的验收。不要另写一套会联网或会下单的“评测”。
