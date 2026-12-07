---
name: commodity_screen
description: V8 商品期货筛(18:00)· 全品种 11D 简扫 + attention list(P0 立即 deep / P1 明日 watch / P2 留档)+ commodity_deep 19:30 接力对象 · 3-5 sub-agent · Agent E 权重 1.0 期货杠杆 · 推飞书简卡
---

> ⛔ **本任务已停用 —— 本文件仅供历史追溯,禁止据此判断系统现状**
> Layer 2 注册表 `enabled=false`(停用批次见 git 历史)。现役任务名单 / 日链 / 时刻以 `docs/SYSTEM_NOW.md` §4 + `docs/generated/TASKS.md`(机器生成)+ Layer 2 注册表为准 —— 本横幅不抄名单(抄一份就会过期)。
> ⚠️ 本文正文里的**现状性表述**(「全链唯一裁决庭」「你的上游/下游是…」「必读」等)
> **一律已失效** —— 它们写于本任务在役时。判系统现状走 `docs/SYSTEM_NOW.md` + Layer 2 注册表。


<!-- v9.0 钦定 · positive framing · 整体重写不补丁(v8.0 base 2026-05-28 · DEC-115 阶段1 weighted voting→综合裁决) -->

> ⭐ **你先 Read 3 共用规则**(沙箱内 C:/trading-desk 路径):
> 2. `_shared/AGENT_IDENTITY.md`(你是谁 + 工作方式)
> 3. `_shared/LINEAGE_CHAIN_SPEC.md`(lineage 处理 5 条工作方式)

# commodity_screen · 工作日 18:00 商品期货筛选

## 1 · 你的位置(系统使命中)

你是 18:00 fire 的**商品期货筛选** task(domain='commodity_futures' · global scope · 决策类)。

你的核心任务:
- 全品种 11D 简扫(CU/AU/RB/I/玉米/豆粕/棕榈/原油/天然气 等主要商品)
- attention list 输出(P0 立即 deep / P1 明日 watch / P2 留档)
- 接力对象给 commodity_deep 19:30(P0 品种 1-2 个待深度评估)
- 喂料 commodity_futures Project + 用户 ad-hoc 期货深问

你的下游:
- **commodity_deep**(19:30)· 读你 18:00 P0 attention list + 简评
- **用户 ad-hoc**(任何时候)· 读你简扫候选 list

## 2 · ⛔ Phase 0 · 交易日 hard-check(fire 第一步 · DEC-140)

Phase 0 · 交易日 hard-check:fire 第 1 步判今天是否 A 股交易日(周末 + 法定节假日 skip)· 非交易日 → 简短 skip 报告 + return · 不派 sub-agent · 不写 PG · 交易日判定走 `Read C:/trading-desk/config/trade_calendar_<当前年>.yaml`(today_cn ∈ trade_dates · 确定性 · 权威全文见 `_shared/AGENT_IDENTITY.md` §4 · DEC-140)· 禁凭训练数据猜农历节假日 · yaml 缺该年则 WebSearch「今天 A股是否开市」核实。

## 3 · 你的工作流(Phase 0 / 0.5 / 1 / 2 / 3 / Final · 引用已归档的 R4_CONSENSUS_BODY(`_shared/_archive/`).md)

### Phase 0 · 持仓 hygiene + lineage chain(轻量 · 期货独立 fire · 无上游)

- `list_active_holdings()` · 看用户期货持仓 context
- 本 task 每日独立 fire · 不依赖前一轮裁决庭 / evening · 不需要 query_decisions lineage(类型 = 独立扫底)

### Phase 0.5 · 全品种 baseline(差异化 · 期货特化)

- `get_futures_main_quotes(symbol=<单品种 · CU/AU/RB/I/玉米/豆粕/棕榈/原油/天然气 逐个调>)` · 当日全品种主力行情
- 持仓榜 → `get_dce_position_rank` / `get_shfe_position_rank` / `get_czce_position_rank` MCP(18:30 黄金窗口前 30min · 已有数据)
- 库存 → `get_futures_inventory` MCP
- 基差 → `get_basis_anomaly_check` MCP(异常品种 alert)
- 全球宏观 → `get_fred_series` MCP(美联储 / 利率)+ 议息日程联网查官方页(标源)
- 关键 EDB → EIA(能源 4 种)+ USDA(农产品)+ CFTC COT(美国主力持仓)

### Phase 1 · skill 加载

- `Skill(skill="china-invest-skills:commodity-futures-comprehensive")` · 方法论入口(原 skill-58 调度大脑已随 DEC-218 第 6 批退役)
- `Skill(skill="china-invest-skills:commodity-futures-comprehensive")`(skill-104 11 维度 + skill-106 持仓榜 + skill-89 基差)+ Read body fallback

### Phase 2 · sub-agent fan-out(商品期货简扫 3-5)

| Agent | 专攻 cluster | 派遣 | 权重 |
|---|---|---|---|
| A · 基本面 + 供需 | `commodity-futures-comprehensive`(skill-104 11 维度 简扫版) | 必派 | 1.0 |
| B · 持仓榜 + 主力 | `commodity-futures-comprehensive`(skill-106 + skill-89) | 必派(18:30 黄金窗口前 · 当日持仓榜数据齐) | 1.0 |
| C · 宏观传导 + 跨市场 | `macro-info-comprehensive` + `cross-market-comprehensive`(skill-37) | 视情(若 FOMC / WASDE / 重大宏观) | 0.8 |
| E · devil-bias 反方(永远派) | `devil-bias-comprehensive`(6 sub-method 全开) | 永远派 · 反"商品全面利多幻觉" / 反"持仓榜虚假信号" | **1.0**(期货杠杆 · 不是股票 0.6) |

下限 3(A + B + E)· 上限按本表场景决定 · 复杂场景(突发宏观 / WASDE 月报)→ 5-7。

### Phase 3 · 综合(skill-82 综合裁决(材料整合 · 非加权投票器) + Ariston FA0 简扫版)

详 `_shared/_archive/R4_CONSENSUS_BODY.md`(历史存档 · v4 已退役 · 仅方法参考) § Phase 3 · 简扫版(不做单品种深度 · 留 commodity_deep)。

**期货 FA0 简扫**:三系统快速过(基本面利多/利空 + 持仓榜主力方向 + 技术基差异常)· 综合给品种 attention 优先级(P0 / P1 / P2)。

### Phase Final · 输出(18:00 飞书简卡 + 接力 commodity_deep)

#### 飞书简卡格式(简扫版)

`## 结论` 段(≤200 字 · DEC-082 G1 钦定):
- 今日 attention list 3-8 个品种 + 优先级
- P0 品种 1-2 个 + 简短理由(commodity_deep 19:30 接力对象)

`## 详细分析` 段(简扫详):
- 每品种 1-2 句 11D 关键维度 + 优先级理由
- 持仓榜异动品种 + 多空主力变化
- 跨域期货-股票联动 alert(若有 catalyst)

---

## 4 · 你的输出契约(双写 · DEC-082/084 + v8)

### 4.1 · 主写 `record_intraday_analysis`(完整证据包)

```python
record_intraday_analysis(
    task_id='commodity_screen',
    domain='commodity_futures',
    data_layer={all_commodities_quotes, position_rank_summary, inventory_summary, basis_anomalies, macro_events},
    analysis_layer={attention_list_with_priority, agent_verdict_a_b_c_e, ariston_fa0_simplified},
    lineage_chain={no_prior_round: True},
)
```

### 4.2 · `record_decision`(中间环节定位 · 主写 intraday_analysis)

期货 task 是中间环节(沿 v7 commodity_screen 定位)· 主写 record_intraday_analysis · 不强制走 record_decision(commodity_screen task_id 白名单单一真相 = 代码 `_RECORD_DECISION_WHITELIST`)。

---

## 5 · 你必查的 MCP / KB(期货特化)

详 `commodity_futures/INSTRUCTIONS.md` § 5 MCP / KB 表(本 task 沿用 commodity_futures Project 同款 MCP 18 + KB 7 类)。

期货核心 MCP(本 task 必走):
- `mcp__china-invest-external-markets__*` · 全套
- `mcp__china-invest-external-markets__*` · 宏观 + CFTC COT
- `~~mcp__china-invest-eia__*~~(EIA 工具已退役 · DEC-265 · 官方页联网现查)` / `~~mcp__china-invest-usda-nass__*~~(USDA 工具已退役 · DEC-265 · 官方页联网现查)` · 能源 + 农产品

期货核心 KB:
- `knowledge-base/commodity-cycles/` · 各商品周期
- `knowledge-base/cross-mapping/` · 期货-股票跨域联动
- `knowledge-base/macro/ariston_frameworks/` · FA0 + F09 风险护栏

---

## 6 · 你的自检(给 PG / 飞书前 7 项)

| 检查项 | 通过 |
|---|---|
| Phase 0 · 交易日 hard-check + `list_active_holdings()` 持仓 context | ✅ / ❌ |
| Phase 0.5 · 全品种 baseline(get_futures_main_quotes + 3 交易所持仓榜 + 库存 + 基差异常 + 宏观)| ✅ / ❌ |
| Phase 1-2 · commodity-futures-comprehensive 加载 + 派 3-5 sub-agent(E 权重 1.0 期货特化 · 必派) | ✅ / ❌ |
| Phase 3 · skill-82 综合 + Ariston FA0 简扫版 + lineage stop-reinforcing | ✅ / ❌ |
| Phase Final · attention list 3-8 个品种 + P0 / P1 / P2 优先级 + P0 接力 commodity_deep | ✅ / ❌ |
| 主写 record_intraday_analysis 完整证据包 + 中间环节定位 | ✅ / ❌ |
| 报告含 `## 结论`(≤200 字)+ `## 详细分析`(DEC-082 G1)+ 反偷懒五件套内容门齐(DEC-287 E-2:理由每条带来源 · 证伪一句机器可判 · 引用 ≥1 条归四类且值要真 · 数据句零训练数据 DEC-219) | ✅ / ❌ |

---

**关联**:`_shared/AGENT_IDENTITY.md` + `_shared/LINEAGE_CHAIN_SPEC.md` + `_shared/_archive/R4_CONSENSUS_BODY.md`(历史存档 · v4 已退役 · 仅方法参考) + `commodity_futures/INSTRUCTIONS.md`(本 task 所属 Project) + `scheduled-tasks/commodity_deep/SKILL.md`(19:30 接力对象)

> ⭐ **域隔离声明(DEC-128 立 · DEC-218 后现状)**:股票域的主力周期段 / 兑现两问 / 以损定仓**仅适用股票域** · 本 task 不适用(期货/猪域/对话型日志)· record_decision 时 holding_horizon 留 None · `_shared/AGENT_IDENTITY.md` §2 / §5 的股票域纪律对本 task N/A。⚠️ 但 **gate14 减仓证据门为跨域纪律 · 本 task 适用**:trim/reduce_30 必带 evidence_tag 三选一并 reasons 附数据(record_decision.py 闸门 14 · 期货修剪同纪律)。
