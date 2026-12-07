# 决定

2026-12-07，第一版。主人是 Yiyong Sun 的 fork（galigiegie/Vibe-Research）。上游是 simonlin1212/Vibe-Research，MIT。

## 1. 代码放在 `foundation/`，不进研究线程

上游还在发版。这个底座若散落进 `orchestrator/`、`desktop/` 或取数脚本，下次合并上游就会冲突，也容易把下单能力误接进研究大脑。

研究大脑继续只有列文件、读文件、确定性计算、写阶段产物、写报告。`vrf` 不加入那组工具。

仓库里唯一出了 `foundation/` 的新文件是 `.github/workflows/foundation.yml`。它只跑离线测试和类型检查，这样 PR 上能看见这套测试。合并上游时，只要上游没有同名 workflow，就不会冲突。

## 2. SQLite，不用 DuckDB

日线和个人自选用标准库 `sqlite3` 就够。不增加要随平台下载的二进制包，Mac 上也不必先 `pip install` 才能查询。库文件默认在 `.local/foundation/research.sqlite`，权限 600，已被根目录 `.gitignore` 的 `.local/` 忽略。`foundation/.gitignore` 再挡一层误放在这个目录里的 `*.sqlite`。

## 3. 自己写一个很小的 Yahoo chart 客户端

上游 `.agents/skills/data-access/scripts/sources/yahoo.py` 已经用 chart v8 取未复权日线，而且不需要 key。那个函数会把原始响应写进研究运行的 `raw/`，还依赖取数脚本的 `sys.path`。底座不借用它，避免一次“更新自选”变成一次研究取数。

请求只允许 `https://query2.finance.yahoo.com/v8/finance/chart/...`。别的主机、明文 http、带账号的 URL 都拒绝。跳转也拒绝，而且不把跳转目标写进错误文本。

股份类别沿用上游：库存 `BRK.B`（和工作台台账一样），请求 Yahoo 时写成 `BRK-B`。

Stooq 没有做。Yahoo 若开始要 crumb 或在云上被拦，再加第二个来源；失败时记 error，不换一个静默的 0。

## 4. `close` 是未复权价

复权序列是另一列数据。混进 `close` 会让同一列在不同日期口径不同，而且不报错。这一版不存 `adjclose`。

## 5. 重新取数的覆盖范围

主键是 `(symbol, trade_date, source)`。

- 载荷里有的日期：整行换成这次的值。null 会盖掉旧的收盘价。
- 载荷里没有的日期：保留，不删除，也不写成 0。行上的 `fetched_at` 仍是上次真正写它的时间。

## 6. 券商持仓只是表

`broker_positions` 给以后的只读同步留位置。这一版没有任何 Alpaca（或别的券商）客户端，CLI 也不提供写入持仓的命令。`positions` 永远报告 `connected: false`，意思是“这条命令没有去连券商”，不是“连了但对方宕了”。

数量没给存 NULL。来源给了 0 才存 0。同一 `account + source` 只留一份当前缓存，不保留快照历史。

## 7. 导出台账只追加

工作台自选是 `.local/ledger/watch.json`，字段以 v2.2.8 的 `watch` 种类为准：`symbol` 必填，`name` / `tag` 最长 40，`note` 最长 1000。见 `orchestrator/src/finance/ledger_kinds.ts`。

`export-ledger` 默认打印 JSON，不碰台账。`--out` 写一个独立文件。`--merge-into <数据根>` 才写入 `<数据根>/ledger/watch.json`，并且：

- 只追加本地有、台账里还没有的代码（按字符串精确匹配，不改用户已有的名字）
- 不删除任何旧记录
- JSON 损坏、`kind` 不是 `watch`、版本不是 1、或路径是符号链接：放弃，原字节不动

时间戳改成工作台那一种上海时间 `+08:00`，方便按字符串排序。每次导出的新记录用新的 `watch-<uuid>`。已有记录的 id 不动。

## 8. 这一版只收美股

A 股、港股在工作台里已经有规范形。底座若半支持，取数却没有，空着的价格容易被人补 0。所以 `600519`、`00700.HK` 直接拒绝。导出合并时，台账里已有的 A 股 / 港股原样留下。

## 9. 测试不联网

`foundation/conftest.py` 把 `urlopen` 和 `OpenerDirector.open` 换成会失败的函数。取数测试注入自己的 `opener`。这是为了让“忘了注入”的测试失败，而不是悄悄打到 Yahoo。
