<p align="center">
  <img src="docs/assets/banner.png" alt="claude-trading-desk" width="100%">
</p>

<h1 align="center">claude-trading-desk</h1>
<p align="center"><strong>Running a short-term trading team made of Claude</strong> · <a href="README.md">中文</a></p>
<p align="center"><a href="https://yorklog.github.io/claude-trading-desk/demo/"><strong>▶ Watch one trading day replay (no install)</strong></a></p>

An AI research and intraday desk for the China A-share market, built on Claude + MCP. This is the full system source.

- **Code does the chores**: data collection, cleaning, reconciliation, readings and hard risk limits are deterministic Python.
- **Claude makes the calls**: nightly review, overnight checks and an intraday desk, each judgement carrying its data sources and a falsifier.
- **Everything is logged**: instructions, fills and outcomes go to PostgreSQL and get scored the next day.

## What's inside

| Path | Content |
|---|---|
| `src/` | Runtime code: ingestion, readings, risk checks, instruction ledger, scheduling, notifications |
| `src/db/migrations/` | 351 database migrations |
| `mcp-servers/` | 5 MCP servers with 200+ tools |
| `cowork-marketplace/` | 20 skill packs |
| `cowork-projects-source/` | Scheduled-task workflow prompts |
| `knowledge-base/` | Methods and historical case library |

## Before you try it

This is source code, not a one-click app, and it has not been verified with a clean-machine install. You need Windows, Python 3.12, PostgreSQL 16, a Claude subscription with the desktop app, a Feishu app for notifications, and your own market data. **The primary market-data adapter (iFinD) is not included**; placeholder modules show what to implement. See [docs/INSTALL.md](docs/INSTALL.md) and [docs/DATA-ADAPTER.md](docs/DATA-ADAPTER.md) (Chinese).

## Support

Questions: [GitHub Discussions](https://github.com/YorkLog/claude-trading-desk/discussions) · **yorkasure@gmail.com** · [Patreon](https://www.patreon.com/YorkLog/membership) · [afdian](https://afdian.com/a/yorklog) · [yorklog.me](https://yorklog.me)

Not investment advice. Code under [AGPL-3.0](LICENSE); closed-source commercial use needs a [commercial license](COMMERCIAL_LICENSE.md).
