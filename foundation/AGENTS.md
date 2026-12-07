# foundation — 只读研究底座

这是 galigiegie/Vibe-Research 这个 fork 自己的本地层，不是上游 simonlin1212/Vibe-Research 的一部分。
研究工作台（六阶段、calc、台账、编排器）保持原样。这里只做一件事：在这台电脑上记自选、笔记和美股日线，供人查阅。

研究线程里的大脑仍然只有那 5 个受控工具。不要把 `vrf`、Shell 或这张 SQLite 塞进研究线程。

## 硬规则

1. 只做研究，只读外部账户。不许下单、改单、撤单，不许转账、出入金，不许改杠杆或止损。
2. 缺数是缺口。价格、数量、币种没给就记 NULL / gap，不许写成 0。来源明确给了 0，才记 0。
3. 每个数字都要有来源和取数时间（`source` + `fetched_at`）。没有来源的数不要入库，也不要写进笔记里当成事实。
4. 不读、不写、不提交 API key、券商令牌、`.env`，也不提交 `.local/`。
5. 自治只停在 0 和 1。下面 2–4 写出来是为了挡住“顺手做了”，不是待办。

本地 SQLite 的增删是这本笔记自己的记录，不是交易动作。任何发往券商、银行或交易所的请求都超出范围。

## 自治级别

来自 AI Pirate 的 *AI Trading Desk-in-a-Box*。本 fork 只运行 0 和 1。

| 级别 | 含义 | 这里 |
| --- | --- | --- |
| 0 | read-only（自动） | 现在就在做：取日线、查询、记笔记、导出只读快照 |
| 1 | prepare plans（自动） | 可以写计划草稿。计划是笔记，不是订单 |
| 2 | reversible actions（要批准） | 不做。包括“先在模拟盘挂一笔还能撤”的单 |
| 3 | place orders（要批准，而且要先用模拟盘证明） | 不做。仓库里没有下单代码 |
| 4 | leverage / stop changes / transfers（永远要批准） | 不做 |

模拟盘下单仍然是下单，属于级别 3。以后若只读同步 Alpaca paper 的持仓，那是级别 0，而且这一版还没做，也不放钥匙。

## 数据

默认数据库：`<仓库>/.local/foundation/research.sqlite`（已随 `.local/` 忽略）。
表：`daily_bars`、`watchlist`、`research_notes`、`broker_positions`（占位）、`ingest_log`、`schema_meta`。

`close` 是 Yahoo 未复权报价。不要把复权收盘价写进同一列。

短区间重新取数只覆盖载荷里出现的日期，不删除更早的日线，也不把没出现的日期写成 0。载荷里某个价格是 null，就用 null 盖掉旧值，不用旧收盘价填洞。

## 改代码时

- 新东西放在 `foundation/`。不要为了这个底座去改 `orchestrator/`、`desktop/`、`calc/`。
- 测试必须离线。`foundation/conftest.py` 会让真实 `urlopen` 直接失败。
- 在仓库根运行：`python3 -m pytest foundation -q`
- 类型检查在 `foundation/` 里：`python3 -m mypy src`
- 文件名用 ASCII。便携包打包会拒绝 `docs/` 以外的非 ASCII 文件名。

规则的展开在 [`brain/rules.md`](brain/rules.md)，已经定下的取舍在 [`brain/decisions.md`](brain/decisions.md)。
