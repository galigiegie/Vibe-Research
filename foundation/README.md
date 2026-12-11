# 研究底座

[English](README_en.md)

这是 **galigiegie/Vibe-Research** 在上游之外加的一层本地笔记，用来记自选、研究笔记和美股日线。它只读，不下单，也不动钱。

上游是 [simonlin1212/Vibe-Research](https://github.com/simonlin1212/Vibe-Research)（MIT）：浏览器里的 A 股 / 港股 / 美股研究工作台。工作台该怎么装、怎么跑，仍以仓库根目录的 [README.md](../README.md) 为准。这个目录不替换那套六阶段研究。

## 硬规则

- 只做研究。不许下单、撤单、转账、出入金、改杠杆或止损。模拟盘下单也算下单，这里没有。
- 缺的数是缺口，不是 0。来源没给的价格或数量记成空；来源写了 0 才记 0。
- 每根日线都带着来源和取数时间。取失败了就记一笔失败，不编一根 K 线。

自治只到 AI Pirate《AI Trading Desk-in-a-Box》的前两级：0 只读（自动），1 准备计划（自动，计划是笔记不是订单）。2 可逆动作、3 下单、4 杠杆 / 止损 / 划转都不做。展开写在 [AGENTS.md](AGENTS.md) 和 [brain/rules.md](brain/rules.md)。

## 和上游怎么相处

| | 工作台 | 这个目录 |
| --- | --- | --- |
| 做什么 | 六阶段研究、财报、估值、台账 | 本地自选、笔记、美股日线 |
| 数据 | `.local/ledger/`、每次研究的运行目录 | `.local/foundation/research.sqlite` |
| 谁来取数 | 编排器按阶段跑取数脚本 | `vrf bars fetch`，只打 Yahoo 的公开日线接口 |
| 研究大脑 | 5 个受控工具，没有 Shell | 不接入那 5 个工具 |

两边都在这一个 git 仓库里，是为了同步上游时少搬家。业务代码分开，避免一合并就冲突。

工作台自选是 `.local/ledger/watch.json`。需要让工作台看见这里的美股时，用下面的 `export-ledger`。它默认不写台账；合并时只追加还没有的代码，不删你已经记着的 A 股或港股。

## 在 Mac 上跑

需要 Python 3.11 或更高（`python3 --version`）。只用标准库，查询和记笔记不必 `pip install`。

```bash
git clone https://github.com/galigiegie/Vibe-Research.git
cd Vibe-Research
./foundation/vrf init
./foundation/vrf watch add AAPL --name Apple
./foundation/vrf watch add BRK.B
./foundation/vrf bars fetch --watchlist --range 6mo
./foundation/vrf bars query AAPL
```

`./foundation/vrf` 会优先用仓库里的 `.venv/bin/python`（跑过根目录 `scripts/setup` 就有），否则用 `python3`。

数据库在 `.local/foundation/research.sqlite`，不进 git。换地方可以：

```bash
export VR_FOUNDATION_DB="$HOME/Research/foundation.sqlite"
./foundation/vrf watch list
```

也可以每次加 `--db <文件>`。`--db` 要写在子命令前面。

第一次拉日线需要能访问 `query2.finance.yahoo.com`。失败时终端是 `error`，库里不会多出一根收盘价为 0 的 K 线。`./foundation/vrf bars log` 能看到这次失败。

### 常用命令

```bash
./foundation/vrf watch list
./foundation/vrf watch remove AAPL
./foundation/vrf note add --symbol AAPL --title "缺口" --body "没有收盘价，不记成 0"
./foundation/vrf note list --json
./foundation/vrf bars query AAPL --start 2024-01-01 --end 2024-06-30 --json
./foundation/vrf positions --json
```

`positions` 永远是 `connected: false`。表 `broker_positions` 是给以后只读同步预留的，这一版不连接 Alpaca，也不读任何 key。

不经过脚本时：

```bash
PYTHONPATH=foundation/src python3 -m vr_foundation watch list
```

### 导出给工作台

只生成文件，不改台账：

```bash
./foundation/vrf export-ledger --out .local/foundation/watch.json
```

追加进工作台自选（不删除已有记录）：

```bash
./foundation/vrf export-ledger --merge-into .local
```

这会写 `.local/ledger/watch.json`。文件若已损坏，命令失败并留下原文件。不要把导出结果提交进 git。

## 测试

测试不联网。在仓库根：

```bash
python3 -m pip install pytest mypy==2.4.0   # 只需这一次
python3 -m pytest foundation -q
cd foundation && python3 -m mypy src
```

## 同步上游

在 fork 的克隆里做。不要把这些提交推到 simonlin1212，也不要向上游开 pull request。

```bash
git remote add upstream https://github.com/simonlin1212/Vibe-Research.git   # 已有就跳过
git fetch upstream
git checkout main
git merge upstream/main
git push origin main
```

`foundation/` 是我们自己的目录，正常情况下合并不冲突。唯一在这个目录外面的文件是 `.github/workflows/foundation.yml`（只跑上面的离线测试）。若上游以后新增了同名文件或自己的 `foundation/`，先停下来看差异，不要覆盖任何一边。

## 这一版没有做的

- 不连接券商，没有 Alpaca paper 的同步，仓库里不放 key。
- 不取 A 股、港股日线。这两种代码在这里会直接拒绝。
- 不存复权收盘价，也没有 Stooq 作为第二来源。
- 不把计划自动变成订单。笔记就是笔记。
