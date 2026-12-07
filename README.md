<p align="center">
  <img src="docs/assets/banner.png" alt="York笔记 · 记点真东西。用 Claude 组一支短线交易团队" width="100%">
</p>

<h1 align="center">claude-trading-desk</h1>

<p align="center"><strong>用 Claude 组一支短线交易团队</strong></p>

<p align="center">
  <strong>记点真东西。</strong> · <em>Log what's real.</em><br>
  一套跑在 Claude 上的 A 股 AI 投研与盘中作战系统 · 完整源码公开
</p>

<p align="center">
  <a href="https://yorklog.github.io/claude-trading-desk/demo/"><strong>▶ 在线看一个交易日回放(不用装)</strong></a> ·
  <a href="https://yorklog.me/market/">今日盘面</a> ·
  <a href="README.en.md">English</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/Claude-Desktop%20%2B%20MCP-D97757" alt="Claude">
  <img src="https://img.shields.io/badge/License-AGPL--3.0%20%2B%20商业授权-FF4D3D" alt="License">
</p>

---

## 这是什么

白天它陪你盯盘，夜里它自己复盘备战。

- **程序干脏活**：抓数、清洗、对账、算读数、守风控底线，全部是确定性代码，不花模型额度。
- **Claude 做判断**：研判主线、裁决持仓、盘中决定买什么卖什么，每个判断都要带数据来源和证伪条件。
- **每一步留账**：指令、成交、对错都进数据库，第二天自动对账打分。

> 这套系统是和 Claude 一起，一条决策一条决策磨出来的。

## 一天怎么跑

<p align="center"><img src="docs/assets/day.svg" alt="24 小时运转图" width="100%"></p>

| 北京时间 | 环节 | 谁在干 | 干什么 |
|---|---|---|---|
| 收盘后 | 数据底座 | 程序 | 行情、龙虎榜、公告、研报落库，双源对账，缺口自愈 |
| 00:10 起 | 夜链 | Claude | 主线研判场 → 裁决庭，产出次日**作战计划** |
| 07:30 | 隔夜哨兵 | Claude | 外盘与夜间公告落到具体对象，修打法表 |
| 08:40 / 11:50 | 盘中作战台 | Claude | 常驻会话接事件流，当场下指令；程序先过风控快核 |
| 尾盘与收盘 | 对账 | 程序 | 每笔指令、没买的机会、判断对错记账 |

## 看一眼长什么样（不用装任何东西）

[点这里在线看](https://yorklog.github.io/claude-trading-desk/demo/)，或下载后双击 `demo/index.html`：一个交易日从夜链到收盘的完整回放。演示里的股票和数字全部是虚构的。

## 里面有什么

| 目录 | 内容 |
|---|---|
| `src/` | 运行代码：抓数、读数、风控快核、指令账、对账、调度、推送 |
| `src/db/migrations/` | 351 个数据库迁移脚本，从空库建到现行结构 |
| `mcp-servers/` | 5 个 MCP Server，200 多个工具，Claude 靠它们读写系统 |
| `cowork-marketplace/` | 20 个投研技能包（含短线读法卡） |
| `cowork-projects-source/` | 定时任务工作流提示词：夜链、哨兵、作战台、周会 |
| `knowledge-base/` | 方法与案例库：十倍股案例、历史陷阱、操纵手法、行业与宏观 |
| `config/` | 规则、阈值、字典与配置模板 |
| `CLAUDE.md` · `docs/` | 系统契约与地图：Claude 打开仓库先读这些 |

## 盘中打法：三本账

| 账本 | 做什么 |
|---|---|
| 顺势账 | 主线走强、票还买得到时，买线里最强最有弹性的；它或它的线转弱就走 |
| 逆向账 | 只做跌出来的：恐慌日的指数反弹为主 |
| 事件账 | 没有成簇、只有单票催化的机会 |

每笔买入必须先答"谁在推"和"错了在哪认"，机器核对引用的每个数字。仓位、止损、停手线由程序执行，盘中不能临时改。

## 上手

> ⚠️ 这是**完整系统源码**，不是一键应用。需要你有一点动手基础，也需要自备账号。本仓库未在全新环境做过整套安装验证。

**需要准备**

- Windows 10/11、Python 3.12、[uv](https://docs.astral.sh/uv/)、PostgreSQL 16、Node.js（跑 PM2）
- Claude 订阅与 Claude 桌面应用
- 行情数据账号：**同花顺 iFinD 专业数据需自行接入**，见 [数据接入说明](docs/DATA-ADAPTER.md)
- 飞书自建应用（接收推送）

**数据源现状**

| 类型 | 状态 |
|---|---|
| 快讯、公告、研报、热榜、宏观（FRED）、美股公告（SEC） | ✅ 自带免费公开源 |
| 日线应急补数（tushare） | ✅ 代码自带，需自己的 token |
| 实时行情、日线主源、盘中读数（iFinD） | 🔌 接口未随仓库提供，留了同名占位模块 |

**五步**：装环境 → 建库迁移 → 填密钥 → 接 MCP 与技能 → 建定时任务。逐条命令见 [安装说明](docs/INSTALL.md)。

最省事的办法：用 Claude Code 打开仓库，对它说"按 docs/INSTALL.md 带我装一遍"。

## 支持与交流

**York笔记 · AI 技术交流群（飞书）**：聊这套系统怎么搭、怎么分工、怎么防 AI 偷懒，装的时候卡住了也可以来问。群里不聊个股和买卖点。

<a href="https://applink.feishu.cn/client/chat/chatter/add_by_link?link_token=840j98e0-5ef3-4830-a3fc-1983fff8c0b8"><img src="docs/assets/qr-feishu-group.png" width="180" alt="飞书扫码加入 York笔记 · AI 技术交流群"></a>

[用飞书打开，加入「York笔记 · AI 技术交流群」](https://applink.feishu.cn/client/chat/chatter/add_by_link?link_token=840j98e0-5ef3-4830-a3fc-1983fff8c0b8)

不用飞书的朋友（包括海外）：到 [GitHub 讨论区](https://github.com/YorkLog/claude-trading-desk/discussions) 提问。

装不上、想聊设计取舍、想做定制：发邮件到 **yorkasure@gmail.com**。企业 AI 转型与其他合作：[yorklog.me/work](https://yorklog.me/work/)。

如果这套东西帮你少走了弯路，可以请 York 喝杯咖啡：

| 爱发电（国内） | Patreon（海外） |
|:---:|:---:|
| <a href="https://afdian.com/a/yorklog"><img src="docs/assets/qr-afdian.png" width="180" alt="爱发电扫码"></a> | <a href="https://www.patreon.com/YorkLog/membership"><img src="docs/assets/qr-patreon.png" width="180" alt="Patreon 扫码"></a> |
| [afdian.com/a/yorklog](https://afdian.com/a/yorklog) | [patreon.com/YorkLog](https://www.patreon.com/YorkLog/membership) |

更多内容：[yorklog.me](https://yorklog.me)

## 免责声明

本项目是软件工程与研究方法的分享，**不构成任何投资建议**，不推荐任何证券，不承诺任何收益。仓库里的案例和数字只用于说明系统怎么工作。股市有风险，决策和后果由使用者自行承担。

## 许可

代码采用 [AGPL-3.0](LICENSE)；闭源商用请见 [商业授权](COMMERCIAL_LICENSE.md)。
