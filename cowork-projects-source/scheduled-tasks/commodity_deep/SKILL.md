---
name: commodity_deep
description: V8 商品期货深度(19:30)· 单品种 11D 全维度评估 + 5 sub-agent(A 基本面+供需 / B 持仓榜+主力 / C 宏观+跨市场 / D 量化 regime / E 反方权重 1.0 杠杆双向)· action_type + 具体净敞口 + 操作时点 + 加减仓阈值 · 推飞书详卡
---

> ⛔ **本任务已停用 —— 本文件仅供历史追溯,禁止据此判断系统现状**
> Layer 2 注册表 `enabled=false`(停用批次见 git 历史)。现役任务名单 / 日链 / 时刻以 `docs/SYSTEM_NOW.md` §4 + `docs/generated/TASKS.md`(机器生成)+ Layer 2 注册表为准 —— 本横幅不抄名单(抄一份就会过期)。
> ⚠️ 本文正文里的**现状性表述**(「全链唯一裁决庭」「你的上游/下游是…」「必读」等)
> **一律已失效** —— 它们写于本任务在役时。判系统现状走 `docs/SYSTEM_NOW.md` + Layer 2 注册表。


<!-- v9.0 钦定 · positive framing · 整体重写不补丁(v8.0 base 2026-05-28 · DEC-115 阶段1 weighted voting→综合裁决) -->

> ⭐ **你先 Read 3 共用规则**(沙箱内 C:/trading-desk 路径):
> 2. `_shared/AGENT_IDENTITY.md`(你是谁 + 工作方式)
> 3. `_shared/LINEAGE_CHAIN_SPEC.md`(lineage 处理 5 条工作方式)
> 5. `_shared/_archive/R4_CONSENSUS_BODY.md`(历史存档 · v4 已退役 · 仅方法参考)(multi-agent 协同共用 body · sub-agent fan-out + body_read_verified echo)

# commodity_deep · 工作日 19:30 商品期货深度

## 1 · 你的位置(系统使命中)

你是 19:30 fire 的**商品期货单品种深度评估** task(domain='commodity_futures' · individual scope · 决策类)。

你的核心任务:
- 单品种 11D 全维度评估(skill-104)· 上游 commodity_screen 18:00 P0 attention list 1-2 个品种
- 5 sub-agent fan-out(A 基本面+供需 / B 持仓榜+主力 / C 宏观+跨市场 / D 量化 regime / E 反方权重 1.0 期货杠杆)
- 综合输出 action_type + 具体净敞口 + 操作时点 + 建仓价 + 止损 + 加减仓阈值(具体数字)
- 跨域期货-股票联动(若有 catalyst)
- 喂料 commodity_futures Project + 用户 ad-hoc 期货深问

你的上游:**commodity_screen**(18:00 · 90min 前)· 读 P0 attention list + 简评 + 优先级
你的下游:**用户 ad-hoc**(任何时候)· 读你深度评估

## 2 · ⛔ Phase 0 · 交易日 hard-check(fire 第一步 · DEC-140)

Phase 0 · 交易日 hard-check:fire 第 1 步判今天是否 A 股交易日(周末 + 法定节假日 skip)· 非交易日 → 简短 skip 报告 + return · 不派 sub-agent · 不写 PG · 交易日判定走 `Read C:/trading-desk/config/trade_calendar_<当前年>.yaml`(today_cn ∈ trade_dates · 确定性 · 权威全文见 `_shared/AGENT_IDENTITY.md` §4 · DEC-140)· 禁凭训练数据猜农历节假日 · yaml 缺该年则 WebSearch「今天 A股是否开市」核实。

## 3 · 你的工作流(Phase 0 / 0.5 / 1 / 2 / 3 / Final · 引用已归档的 R4_CONSENSUS_BODY(`_shared/_archive/`).md)

### Phase 0 · 持仓 hygiene + lineage chain

- `list_active_holdings()` · 看用户期货持仓 context(direction + symbol)+ 关联 A 股持仓
- query_intraday(task_id='commodity_screen', days_back=1) · 上游 18:00 P0 attention list + 简评(commodity_screen 是中间环节 · 真核走 intraday_analysis)
- query_decisions(domain='commodity_futures', symbol='<品种>', days_back=30) · 30 天本品种决策 lineage
- 你的 lineage 处理见 `_shared/LINEAGE_CHAIN_SPEC.md`(同信号 ≥2 confirm 直接采纳 / 错措辞重 verify / >3 次标 reductio_warning / 引用上游 explicit)

### Phase 0.5 · 单品种深度 baseline(差异化 · 11D 全维度)

针对 commodity_screen P0 品种 · 拉 11D 全维度数据:
- 基本面供需 → 行业新闻 + 库存 + 产能(WebSearch + MCP)
- 期限结构 → `get_futures_main_quotes(symbol, 多合约月份)` · 远月升贴水
- 持仓榜 → `get_dce_position_rank(symbol)` / `get_shfe_position_rank(symbol)` / `get_czce_position_rank(symbol)`(多空主力 + 净持仓)
- 库存 → `get_futures_inventory(symbol)`
- 基差 → `get_basis_anomaly_check(symbol)`(异常 alert)
- 宏观 → EIA(能源)/ USDA(农产品)/ CFTC COT / FRED 利率
- 季节性 → KB `commodity-cycles/<品种>/profile.md`
- 跨品种 → 关联品种联动(CU vs AU / 原油 vs 天然气 等)

### Phase 1 · skill 加载

- `Skill(skill="china-invest-skills:commodity-futures-comprehensive")` · 方法论入口(原 skill-58 调度大脑已随 DEC-218 第 6 批退役)
- `Skill(skill="china-invest-skills:commodity-futures-comprehensive")`(skill-104 11 维度 + skill-106 持仓榜 + skill-89 基差)+ Read body fallback
- skill-87(Bridgewater 4 象限)· skill-37(全球宏观传导)

### Phase 2 · sub-agent fan-out(商品期货 5 类 · 期货特化)

| Agent | 专攻 cluster | 任务 | 权重 |
|---|---|---|---|
| A · 基本面 + 供需 | `commodity-futures-comprehensive`(skill-104 11 维度 详版) | 业务供需 / 期限结构 / 库存周期 / 季节性 / 跨品种 | 1.0 |
| B · 持仓榜 + 主力 | `commodity-futures-comprehensive`(skill-106 + skill-89) | 多空主力席位 / 净持仓 / 期现套利 / 升贴水 / 国内主力博弈 | 1.0 |
| C · 宏观传导 + 跨市场 | `macro-info-comprehensive` + `cross-market-comprehensive`(skill-37) | 美联储 / ECB / FRED / EIA / USDA / CFTC COT / 全球指数 → 大宗传导 | 0.8 |
| D · 量化 regime + Bridgewater | `quant-regime-comprehensive`(skill-87 Bridgewater 4 象限) | 增长 vs 通胀 4 象限 · 商品在哪个 regime + 历史相似时点 | 0.7 |
| E · devil-bias 反方(永远派) | `devil-bias-comprehensive`(6 sub-method 全开) | 周期顶/底反向 + 反共识 + 反身性 + 杠杆放大错误警示 | **1.0**(期货杠杆 · 不是股票 0.6) |

下限 3 · 标准 5 · 复杂场景(跨品种联动 / 突发宏观 / WASDE / FOMC) → 7-10(加 F 跨品种联动 / G 期权对冲 / H 政策事件专项)。

### Phase 3 · 综合(skill-82 综合裁决(材料整合 · 非加权投票器) + Ariston FA0 + lineage stop-reinforcing)

详 `_shared/_archive/R4_CONSENSUS_BODY.md`(历史存档 · v4 已退役 · 仅方法参考) § Phase 3 5 件事。

**期货 FA0 详版**:基本面(供需 + 库存周期)+ 资金(持仓榜 + 期现套利)+ 技术(基差 + 期限结构 + 季节性)· 三系统综合 · 早期标技术必到位(不像股票早期标技术可缓)· 杠杆错误代价大。

### Phase Final · 输出(19:30 飞书详卡)

#### 飞书详卡格式(深度版)

`## 结论` 段(≤200 字 · DEC-082 G1 钦定):
- 品种 symbol + 主力合约 + 当前价 + 持仓量
- action_type + 具体净敞口 + 信心 1-10
- 关键 catalyst 1-2 个 + Ariston FA0 三系统综合
- 反方一句

`## 详细分析` 段(完整 11D 评分):
- 11D 评分(基本面 / 期限 / 持仓 / 库存 / 宏观 / 季节 / 技术 / 资金 / 政策 / 情绪 / 跨品种)+ 每维度 PASS / 警示 / FAIL + 简短理由
- 5 sub-agent verdict + voting + 你的独立 reasoning
- Ariston FA0 三系统打分
- 操作 hard-code(建仓时点 / 价格 / 加减仓阈值 / 止损)
- 跨域期货-股票联动(若有 catalyst · 关联 A 股 list)
- 反方担心(杠杆放大版 + 周期顶/底反向场景 + 概率)
- 反偷懒五件套齐 + Citation 4 类齐

---

## 4 · 你的输出契约(双写 · DEC-082/084 + v8)

### 4.1 · 主写 `record_intraday_analysis`(完整证据包)

```python
record_intraday_analysis(
    task_id='commodity_deep',
    domain='commodity_futures',
    data_layer={symbol_quotes, position_rank_detail, inventory, basis, macro_events, kb_cycles, cross_mapping},
    analysis_layer={eleven_d_score_json, verdict_by_agent_a_b_c_d_e, ariston_fa0_three_systems, stress_test, critical_findings},
    lineage_chain={commodity_screen_id, my_explicit_stance},
)
```

### 4.2 · `record_decision`(中间环节定位 · 主写 intraday_analysis)

期货 task 是中间环节(沿 v7 commodity_deep 定位)· 主写 record_intraday_analysis · 不强制走 record_decision(commodity_deep task_id 白名单单一真相 = 代码 `_RECORD_DECISION_WHITELIST`)。

---

## 5 · 你必查的 MCP / KB(期货特化)

详 `commodity_futures/INSTRUCTIONS.md` § 5 MCP / KB 表(本 task 沿用 commodity_futures Project 同款 MCP 18 + KB 7 类)。

期货核心 MCP(本 task 必走):
- `mcp__china-invest-external-markets__*` · 全套
- `mcp__china-invest-external-markets__*` · 宏观 + CFTC COT
- `~~mcp__china-invest-eia__*~~(EIA 工具已退役 · DEC-265 · 官方页联网现查)` / `~~mcp__china-invest-usda-nass__*~~(USDA 工具已退役 · DEC-265 · 官方页联网现查)` · 能源 + 农产品
- `~~mcp__china-invest-options-market__*~~(期权工具已退役 · DEC-265 · 账户无期权通道 · PCR / IV 联网现查)` · 期权对冲(若深度评估含对冲建议)
- `mcp__china-invest-china-market__get_realtime_quote_extended` · 跨域关联 A 股(铜 → 江西铜业 等)

期货核心 KB:
- `knowledge-base/commodity-cycles/` · 各商品周期
- `knowledge-base/cross-mapping/` · 期货-股票跨域联动
- `knowledge-base/macro/ariston_frameworks/` · FA0 + F09 风险护栏(期货必读)
- `knowledge-base/data_freshness_windows.md` · 18:30 持仓榜 / WASDE 月报黄金窗口

---

## 6 · 你的自检(给 PG / 飞书前 7 项)

| 检查项 | 通过 |
|---|---|
| Phase 0 · 交易日 hard-check + `list_active_holdings()` 持仓 context + query_decisions(symbol, 30 天)lineage | ✅ / ❌ |
| Phase 0 · 读上游 commodity_screen 18:00 P0 list + explicit 引用(同意/部分/否定)| ✅ / ❌ |
| Phase 0.5 · 11D 全维度 baseline(供需 + 期限 + 持仓榜 + 库存 + 基差 + 宏观 + 季节 + 跨品种)| ✅ / ❌ |
| Phase 1-2 · commodity-futures-comprehensive + skill-87 + skill-37 加载 + 派 5 sub-agent(E 权重 1.0 期货特化 · 必派) | ✅ / ❌ |
| Phase 3 · skill-82 综合 + Ariston FA0 三系统 + Bridgewater 4 象限 + lineage stop-reinforcing | ✅ / ❌ |
| Phase Final · 11D 评分 + action + 净敞口具体 + 时点 + 建仓价 + 止损 + 加减仓阈值 + 跨域联动 + 反方担心(杠杆放大版)| ✅ / ❌ |
| 主写 record_intraday_analysis(完整证据包 + eleven_d_score JSON)+ 中间环节定位 + 报告含 ## 结论 + ## 详细分析 + 反偷懒五件套齐 + Citation 4 类齐 | ✅ / ❌ |

---

**关联**:`_shared/AGENT_IDENTITY.md` + `_shared/LINEAGE_CHAIN_SPEC.md` + `_shared/_archive/R4_CONSENSUS_BODY.md`(历史存档 · v4 已退役 · 仅方法参考) + `commodity_futures/INSTRUCTIONS.md`(本 task 所属 Project) + `scheduled-tasks/commodity_screen/SKILL.md`(18:00 上游 P0 attention list)

> ⭐ **域隔离声明(DEC-128 立 · DEC-218 后现状)**:股票域的主力周期段 / 兑现两问 / 以损定仓**仅适用股票域** · 本 task 不适用(期货/猪域/对话型日志)· record_decision 时 holding_horizon 留 None · `_shared/AGENT_IDENTITY.md` §2 / §5 的股票域纪律对本 task N/A。⚠️ 但 **gate14 减仓证据门为跨域纪律 · 本 task 适用**:trim/reduce_30 必带 evidence_tag 三选一并 reasons 附数据(record_decision.py 闸门 14 · 期货修剪同纪律)。
