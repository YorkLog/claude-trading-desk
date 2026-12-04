# LLM 定时任务拓扑(yaml 单一真相 · 两套注册表真扫 · enabled 0 / 总 13)

> 🤖 **机器生成 · 请勿手改** —— 改了下次跑就没了。
> 生成命令 `uv run python scripts/gen_system_map.py` · 生成时刻 2026-12-04 18:05
> 判断性内容(为什么这么设计 / 边界在哪)写在 `docs/MAP-*.md`,不写这里。


> 注册表源:cowork: `C:\Users\you\AppData\Local\Claude-Data\claude_pzs8sxrjxfjjc\local-agent-mode-sessions\11dfd5e2-6767-4d2e-b481-68b425fdf373\11d28261-44b1-4e80-84c5-117e5facdeb2\scheduled-tasks.json` · claude_code: `C:\Users\you\AppData\Local\Claude-Data\claude_pzs8sxrjxfjjc\claude-code-sessions\11dfd5e2-6767-4d2e-b481-68b425fdf373\11d28261-44b1-4e80-84c5-117e5facdeb2\scheduled-tasks.json`(本地墙钟 cron)。
> **载体**(`runner`)= `config/schedule_expected.yaml` 声明的调度器(DEC-258 · 2026-10-02 起现役 = `claude_code`
> Claude Code Desktop 本地定时任务;`cowork` 七条 disabled 保留 90 天回滚窗)。`cron=yaml` 列 = 注册表 cron 原文
> 与 yaml 逐字一致否(`schedule_reconcile` 09:00 同一把尺);`旧载体仍 enabled` 非空 = 双载体同时启用(切换日先关那边)。
> **期望北京(当日真实)** = yaml `beijing`(按该任务声明的 `tz` 写的稳态值)按**当日**本地偏移换算。
> 10-04 本地进 UTC+11 后与稳态值重合,`(yaml 稳态 …)` 那一段会自动消失。`❌未登记` = 任务没进期望表(哨兵特性)。

| 任务 | 载体 | enabled | cron(注册表) | cron=yaml | **期望北京(当日真实)** | cron 按哪个 tz 写 | model | prompt 文件 | spec | 登记 | 旧载体仍 enabled | lastRun |
|---|:-:|:-:|---|:-:|---|:-:|---|:-:|:-:|---|:-:|---|
| `commodity_deep` | cowork | — | `30 19 * * 1-5` | — | — | — | claude-opus-4-8 | ✅ | ✅ | ignore |  |  |
| `commodity_screen` | cowork | — | `0 19 * * 1-5` | — | — | — | claude-opus-4-8 | ✅ | ✅ | ignore |  | 2026-07-11T14:57 |
| `daily_council` | cowork | — | `30 4,6,8 * * *` | — | — | — | claude-opus-5-5 | ✅ | ✅ | ignore |  | 2026-10-03T06:39 |
| `dec-065-day6-dry-run-test` | claude_code | — | `` | — | — | — | — | 🔴缺 | 🔴缺 | ignore |  | 2026-05-10T22:06 |
| `endgame_plan` | claude_code | — | `50 14 * * 1-5` | ✅ | 11:50 | UTC+11 | claude-opus-5-5 | ✅ | ✅ | tasks | 否 | 2026-11-30T12:00 |
| `endgame_plan_am` | claude_code | — | `40 11 * * 1-5` | ✅ | 08:40 | UTC+11 | claude-opus-5-5 | ✅ | ✅ | tasks | 否 | 2026-11-30T08:48 |
| `industry_chain_research` | claude_code | — | `20 19 * * *` | ✅ | 16:20 | UTC+11 | claude-opus-5-5 | ✅ | ✅ | tasks | 否 | 2026-11-29T16:25 |
| `lh_pig_deep` | cowork | — | `30 18 * * 1-5` | — | — | — | claude-opus-4-8 | ✅ | ✅ | ignore |  |  |
| `mainline_review` | cowork | — | `0 2,4 * * *` | — | — | — | claude-opus-5-5 | ✅ | ✅ | ignore |  | 2026-10-03T02:06 |
| `night_chain_trunk` | claude_code | — | `10 3 * * *` | ✅ | 00:10 | UTC+11 | claude-opus-5-5 | ✅ | ✅ | tasks |  | 2026-11-30T00:12 |
| `overnight_sentinel` | claude_code | — | `30 10 * * *` | ✅ | 07:30 | UTC+11 | claude-opus-5-5 | ✅ | ✅ | tasks | 否 | 2026-11-30T07:38 |
| `system_maintenance` | claude_code | — | `10 17 * * *` | ✅ | 14:10 | UTC+11 | claude-opus-5-5 | ✅ | ✅ | tasks |  | 2026-11-30T14:24 |
| `weekly_review` | claude_code | — | `30 22 * * *` | ✅ | 19:30 | UTC+11 | claude-opus-5-5 | ✅ | ✅ | tasks | 否 | 2026-11-29T19:39 |
