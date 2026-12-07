# Research foundation

[中文](README.md)

This folder is a local notebook added on **galigiegie/Vibe-Research**. It stores a watchlist, research notes, and US daily bars. It is read-only: it does not place orders or move money.

Upstream is [simonlin1212/Vibe-Research](https://github.com/simonlin1212/Vibe-Research) (MIT), the A-share / HK / US research workbench. Install and run that app from the repository [README.md](../README.md). This folder does not replace the six-stage research flow.

## Hard rules

- Research only. No orders, cancels, transfers, deposits, leverage changes, or stop changes. A paper order is still an order; there is no order path here.
- Missing data is a gap, not a zero. A price or quantity the source omitted is stored as empty. A zero is stored only when the source sent a zero.
- Every daily bar has a source and a fetch time. A failed fetch is logged as a failure and does not invent a bar.

Autonomy stops at the first two levels from AI Pirate's *AI Trading Desk-in-a-Box*: 0 read-only (automatic) and 1 prepare plans (automatic; a plan is a note, not an order). Levels 2 (reversible actions), 3 (place orders), and 4 (leverage / stop changes / transfers) are not implemented. The full wording is in [AGENTS.md](AGENTS.md) and [brain/rules.md](brain/rules.md).

## How this sits next to upstream

| | Workbench | This folder |
| --- | --- | --- |
| Job | Six-stage research, filings, valuation, ledger | Local watchlist, notes, US daily bars |
| Data | `.local/ledger/`, one directory per research run | `.local/foundation/research.sqlite` |
| Fetching | The orchestrator runs the data scripts per stage | `vrf bars fetch`, Yahoo's public daily chart only |
| Research brain | Five controlled tools, no shell | Not wired into those tools |

Both live in one git checkout so the fork can keep merging upstream. The code stays in its own folder so those merges do not have to retouch the workbench.

The workbench watchlist is `.local/ledger/watch.json`. `export-ledger` can append this notebook's US tickers to it. By default it does not touch the ledger. A merge adds symbols that are not already there and does not delete A-share or HK rows you already keep.

## Run it on a Mac

Python 3.11 or newer (`python3 --version`). The CLI uses the standard library only, so listing and notes do not need `pip install`.

```bash
git clone https://github.com/galigiegie/Vibe-Research.git
cd Vibe-Research
./foundation/vrf init
./foundation/vrf watch add AAPL --name Apple
./foundation/vrf watch add BRK.B
./foundation/vrf bars fetch --watchlist --range 6mo
./foundation/vrf bars query AAPL
```

`./foundation/vrf` uses `.venv/bin/python` when the repo virtualenv exists (created by `scripts/setup`), otherwise `python3`.

The database is `.local/foundation/research.sqlite` and is not committed. To put it somewhere else:

```bash
export VR_FOUNDATION_DB="$HOME/Research/foundation.sqlite"
./foundation/vrf watch list
```

Or pass `--db <file>` before the subcommand.

The first fetch needs access to `query2.finance.yahoo.com`. On failure the status is `error` and no bar is inserted with a close of 0. `./foundation/vrf bars log` shows that attempt.

### Commands

```bash
./foundation/vrf watch list
./foundation/vrf watch remove AAPL
./foundation/vrf note add --symbol AAPL --title "gap" --body "No close was published; it is not stored as 0"
./foundation/vrf note list --json
./foundation/vrf bars query AAPL --start 2024-01-01 --end 2024-06-30 --json
./foundation/vrf positions --json
```

`positions` always reports `connected: false`. The `broker_positions` table is a placeholder for a later read-only sync. This version does not connect to Alpaca and does not read a key.

Without the shell wrapper:

```bash
PYTHONPATH=foundation/src python3 -m vr_foundation watch list
```

CLI errors are bilingual (`English / 中文`).

### Export into the workbench

Write a standalone file and leave the ledger alone:

```bash
./foundation/vrf export-ledger --out .local/foundation/watch.json
```

Append into the workbench watchlist without deleting existing rows:

```bash
./foundation/vrf export-ledger --merge-into .local
```

That writes `.local/ledger/watch.json`. If the file is corrupt, the command fails and leaves the original bytes in place. Do not commit the export.

## Tests

Tests do not open the network. From the repository root:

```bash
python3 -m pip install pytest mypy==2.4.0   # once
python3 -m pytest foundation -q
cd foundation && python3 -m mypy src
```

## Syncing upstream

Do this in a clone of the fork. Do not push these commits to simonlin1212, and do not open a pull request against upstream.

```bash
git remote add upstream https://github.com/simonlin1212/Vibe-Research.git   # skip if it exists
git fetch upstream
git checkout main
git merge upstream/main
git push origin main
```

`foundation/` is ours, so a normal upstream merge should not touch it. The only file outside that directory is `.github/workflows/foundation.yml`, which runs the offline tests above. If upstream later adds that same workflow path or its own top-level `foundation/`, stop and read the diff before keeping either side.

## Not in this version

- No broker connection, no Alpaca paper sync, and no API keys in the repo.
- No A-share or HK daily bars. Those symbols are rejected here.
- No adjusted close, and no Stooq fallback.
- Notes are not turned into orders.
