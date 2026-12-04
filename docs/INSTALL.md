# 安装说明

> 这套步骤按系统现在的实际运行方式整理，**没有在一台全新电脑上完整走过一遍**。卡住时让 Claude Code 打开仓库帮你排查，或发邮件交流。
>
> 代码里的默认安装位置是 `C:\trading-desk`。装在这里改动最少；装别处请全仓搜索 `C:/trading-desk` 与 `C:\trading-desk` 替换。

## 0. 准备

- Windows 10/11
- Python 3.12、[uv](https://docs.astral.sh/uv/)
- PostgreSQL 16（命令行里能用 `psql`）
- Node.js 与 PM2：`npm install -g pm2`
- Claude 订阅、Claude 桌面应用、Claude Code
- 飞书自建应用一个

## 1. 取代码、装依赖

```powershell
git clone https://github.com/YorkLog/claude-trading-desk.git C:\trading-desk
```

```powershell
cd C:\trading-desk; uv sync
```

## 2. 填密钥

密钥存在 Windows 凭据管理器里，不写进任何文件。清单见 `config/secrets_config.yaml`。

```powershell
uv run python scripts/setup_secrets.py
```

必填：数据库密码 `pg_password`、飞书的 `feishu_app_id` / `feishu_app_secret` / `feishu_receive_id`。
按需：`tushare_token`、`fred_api_key`、`eia_api_key` 等。

飞书的其它参数改 `config/feishu.yaml`。

## 3. 建库

先把数据库密码放进环境变量，再初始化用户和库：

```powershell
$env:PGPASSWORD_BIZ = uv run python -c "from src.core.secrets import get_secret; print(get_secret('pg_password'))"
```

```powershell
psql -U postgres -d postgres -h 127.0.0.1 -v biz_pw="$env:PGPASSWORD_BIZ" -f scripts/db/01_init_cluster.sql
```

建表（从空库走完全部迁移）：

```powershell
uv run alembic upgrade head
```

之后按需运行 `scripts/seed_*.py` 写入登记表类种子数据。

## 4. 接数据

行情主源 iFinD 的接口没有随仓库提供。先读 [DATA-ADAPTER.md](DATA-ADAPTER.md) 实现自己的数据接口，否则行情类任务会报"未接入"。快讯、公告、研报等免费源可直接用。

## 5. 起调度器

```powershell
pm2 start ecosystem.config.js
```

```powershell
pm2 save
```

## 6. 接 MCP 与技能

在 Claude 桌面应用的 MCP 配置（`claude_desktop_config.json`）里登记 5 个服务。每个格式相同，换目录名即可：

```json
{
  "mcpServers": {
    "china-invest-ledger-read": {
      "command": "C:/trading-desk/.venv/Scripts/python.exe",
      "args": ["C:/trading-desk/mcp-servers/ledger-read-mcp/server.py"]
    }
  }
}
```

| 服务名 | 目录 |
|---|---|
| `china-invest-china-market` | `mcp-servers/china-market-mcp` |
| `china-invest-external-markets` | `mcp-servers/external-markets-mcp` |
| `china-invest-ledger-read` | `mcp-servers/ledger-read-mcp` |
| `china-invest-query-intraday` | `mcp-servers/query-intraday-mcp` |
| `china-invest-record-decision` | `mcp-servers/record-decision-mcp` |

服务名请照抄：工作流提示词按这些名字调用工具。

安装技能包：

```powershell
claude plugin marketplace add C:\trading-desk\cowork-marketplace
```

```powershell
claude plugin install china-invest-skills@china-invest-local
```

## 7. 建定时任务

在 Claude 桌面应用里按下表建本地定时任务，工作目录选 `C:\trading-desk`。任务提示词只写一句：

> 读 `cowork-projects-source/scheduled-tasks/<目录名>/SKILL.md`，按它执行。

| 任务 | 目录名 | 北京时间 |
|---|---|---|
| 夜链 | `night_chain_trunk` | 00:10 |
| 隔夜哨兵 | `overnight_sentinel` | 07:30 |
| 作战台上午场 | `endgame_plan` | 08:40（交易日） |
| 作战台下午场 | `endgame_plan` | 11:50（交易日） |
| 系统维护 | `system_maintenance` | 14:10 |
| 产业链深研 | `industry_chain_research` | 16:20 |

`mainline_review` 和 `daily_council` 由夜链依次调起；周会等其余任务见 `docs/generated/TASKS.md`。时刻按你电脑的时区换算。

## 8. 先空跑几天

先只看产出的作战计划和指令账，别照着下单。系统默认是**记账模式**：指令记成模拟成交，不连接任何券商。
