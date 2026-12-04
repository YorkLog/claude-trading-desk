---
name: position-health-comprehensive
description: |
  持仓侧的 kill 信号源与反方挑战:对照 holding_thesis 逐条核对每只持仓的 kill 条件(6 维健康检查 = 信号源,评分不是裁决阈值)、按资金曲线回撤档做反方挑战、算组合两两相关性与集中度、对浮亏做反死扛挑战(5 死扛偏见)、按目标达成度四档做反贪婪兑现挑战,并为每仓答主力周期段(派发段 = 第五类离场证据);输出 kill 证据与议案材料,议案权在持仓法庭段 A,无信号 = 维持,不出 action、不出减仓比例。Use when 用户或任务问「我持仓还健康吗」「这票浮亏这么多为什么还不砍」「到目标价了要不要兑现 · 距目标还差多少」「整体回撤太大了」「我的仓位是不是太集中 / 相关性太高」,以及持仓法庭段 A / 周会 / 突发事件核持仓时。关键词:持仓健康 · kill 条件 · 资金曲线 · 回撤 · 相关性 · 集中度 · 反死扛 · 反贪婪 · 目标达成度 · 兑现。Do NOT use for:卖出维度评估与分批策略(sell-strategy-comprehensive)、通用反方与偏见挑战(devil-bias-comprehensive)、暗雷核查(governance-risk-comprehensive)、单票估值(valuation-comprehensive)。
disable-model-invocation: false
user-invocable: true
allowed-tools: Read Grep Bash mcp__china-invest-china-market__* mcp__china-invest-ledger-read__* mcp__china-invest-query-intraday__* mcp__china-invest-query-intraday__query_hot_rank mcp__china-invest-query-intraday__query_hot_keywords
---

# position-health-comprehensive · 持仓监控综合(kill 信号源,不是第二个庭)

## 它在系统里的位置(为什么不出 action)

每只持仓的论点与 kill 清单在成交那一刻由机器从执行官的买入五行种下(论点 = 线与票两行合成一句 · 证伪 = 他写的止损与失效条件 · DEC-338),之后由持仓法庭每晚重判,落 PG `holding_thesis`(读 `list_holding_theses` / 写 `upsert_holding_thesis`);本 cluster 的每个方法只产「是否触发某条 kill 条件」的证据,**不重新给持仓开庭**。卖出裁决在持仓法庭段 A(`daily_council` · 夜链 · 庭日 `court_day()` · 每仓写明日剧本,白天执行官按剧本条款执行 · DEC-283);段 A 每仓必答 `cycle_phase`(DEC-218 D0),**派发段必出终态**,离场证据五类 `structure_break / thesis_falsified / valuation_excess / target_reached / distribution`(`target_reached` 不施反证与资金腿,`distribution` 不施资金腿)。盘中作战台两场 `endgame_plan_am` / `endgame_plan`(时刻见 spec)= 执行官:按持仓剧本卖出条款给卖出 / 减半 / 上移止损指令(卖出永不被底线拦 · 止损只升不降 · 夜里已答 `distribute` 的不能降回 · DEC-283)。**无信号 = 维持**(默认正确输出,不是省略);**「浮亏 X%」不是理由**(闸门 14),浮亏档只是挑战强度分层;**反贪婪的轴 = 目标达成度,不是成本的分数**(DEC-213 §1.3),兑现腿到 `realize_target` 走复核点(见规则 `holding.realize_checkpoint`)、残仓保护位只升不降(AGENT_IDENTITY §5 · DEC-338 起兑现位是复核点:夜里挂的兑现腿是缺省提醒位,到价先交执行官裁、缺席才代卖)。合法调用场景 = 事件触发(突发公告 / 大跌 / 异动)/ 周会(`weekly_review`)/用户主动问;段 A 例行核 kill 不加载本 cluster 跑 6 维重评(重评 = 持仓反复重定价 = 裁决权碎片化 · DEC-163)。北极星不变:吃透产业链 · lead-lag —— 持仓侧的职责是让研究定下的论点不被情绪替换。

## 方法表(想回答的问题 → 读哪份 → 产出)

| 想回答的问题 | 读哪份 | 产出 |
|---|---|---|
| 这只持仓的 kill 条件命中了吗 | `reference/skill-40-position-health.md` | per-kill 命中 / 未命中 / 未核对 + 6 维信号源 + `cycle_phase` |
| 整体或单股回撤穿档了,论点还成立吗 | `reference/skill-41-equity-curve-guard.md` | 3 档反方挑战 + 5 维 disconfirming evidence + 段读数 |
| 我的仓位是不是同一个方向的几倍敞口 | `reference/skill-43-correlation-check.md` | 30 / 60 / 250 天 ρ 矩阵 + 大盘 / 主线 ρ + 集中度等级 |
| 浮亏这么多为什么还不砍 | `reference/skill-61-anti-stubborn.md` | 5 死扛偏见 + 「为什么还不砍」5 反方证据 + kill 核对结论 |
| 到目标了要不要兑现 · 距目标还差多少 | `reference/skill-62-anti-greed.md` | 4 档 · 轴 = 目标达成度(<50 / ≥50 / ≥100 / >100% 未兑现)+ 5 论据 + 拥挤 / 出货读数 |

单个问题读对应一份;段 A 事件触发默认读 skill-40 + skill-61 / skill-62,周会全读。读全文再答,别只凭本文。

## 持仓读数 ↔ 主力周期段 / 离场证据(全 cluster 共用 · DEC-218 D0 · 数字来自 2026-09-05 PG 复算)

> 读法:本表是 PG 复算的背景读法(表源 · 窗口 · n 逐行标);下单依据的同类基率只认 `query_form_base_rate`(DEC-309),本表数字不作买卖依据。

| 读数 | PG 读数(中位 / 胜率) | 含义 | 去向 |
|---|---|---|---|
| 距 60 日高点回撤 ≤−30% | t20 +3.2% / 58.6% · t60 +3.5% / 55.7% · t60 再跌 >10% 占 27.5%(n=325,913 · `daily_quotes` 2024-01 ~ 2026-09 全市场) | **市场不惩罚回撤本身** | 反死扛的对象是 kill 核对,不是浮亏数字(闸门 14) |
| 系统 hold 决策 t5 已 <−10% | t20 胜率 15.1% · 中位 −15.9%(n=232 · `decisions` 2026) | 档案里的死扛形:**结构已破的票继续跌** · ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4) | kill 核对不能省;命中 → 段 A 议案 |
| 处在 60 日高点 | t20 −2.5% / 42.4% · t60 −3.7% / 42.2%(n=188,289) | 高点不是兑现理由,目标位才是 | 兑现腿看 `realize_target` |
| 60 日涨幅 ≥200% / 100 ~ 200% / 50 ~ 100% | t60 −14.4% / 28.9% · −8.4% / 36.8% · −5.5% / 39.9%(n=5,762 / 32,887 / 129,566) | 均值回归成立,幅度中位 −5 ~ −14% | 反贪婪论据 1;不夸大成「必清仓」 |
| 系统 sell / reduce_30 后 20 日标的仍涨 | 69% / 69% · 中位 +17.9% / +10.9%(n=62 / 75) | 卖飞形:反贪婪 ≠ 早卖 · ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4) | 兑现位复核点的纪律(见规则 `holding.realize_checkpoint`)|
| 连板高度 / 涨停潮顶次日集体跌停 | 5 板 T+1 跌停率 16.9% · t20 −15.2%;商业航天 01-12 52 只 → 01-13 33 只跌停(limit-move / theme 批) | 连板高度 = 本票赔率读数;线内集体跌停 = L 类线状态读数 —— 本线 ≥2 类连续两日 = 派发确认(`phase.line_state` · DEC-312) | 赔率进止损 · 兑现腿;派发确认 ⇒ 第五类离场证据 → 段 A 必出终态 |
| 人气榜进 top 10 首日 | t20 −14.0% / 25.5%(n=248 · `hot_rank_daily` 2026-06 ~ 09) | 拥挤读数(不定段 · DEC-312) | 段 A 依据之一 · 进仓位与止损 |
| 融资 5 日变动 / 股东户数 / 超大单派发天数 / 游资出口席位 | 证据包持仓页 D0 读数行(已印) | 段的依据 | 每仓 ≥2 条 |
| 派发签名 `distribute_sig`(博弈表 DEC-261 ⑩ 五条:高于真强手成本 >1 板幅〔没有真来源这条不可算 · 筹码均价不算〕∧ 20 日边际卖方 = 强手 ∧ 弱手接盘 ≥60 ∧ 超大单 20 日净卖 ∧ 20 日价涨 · 可算 <3 条 = unknown) | 深页「签名 派发✔n/m」 | true = 本票资金意图读数(并排印 · 不改机械段位 · 可作推翻依据之一 · DEC-314 A-2);段写 `distribute` 只认本线线状态(DEC-312) | 卖出读数;第五类离场证据 `distribution` 只在本线派发确认时用 |
| 卖方弃守 `sellside_stale_ratio`(180 日覆盖券商里最近一份 >60 日的占比 · 覆盖 <3 家 NULL) | ≥0.5 ⇒ kill 预核 `scope='sellside_abandon'` hit(20:14 · 初值 = 2026-10-02 截面 n=458 p90) | 「不再更新」比「下修」早:得罪公司的卖方不写卖出,只是不再写(DEC-263 E2) | 只摆读数,加不加 kill 条款归段 A |
| 谁来接(四问 Q4):弱手接盘度 / 融资买入占比 60 日分位 · 回踩支撑方 `pullback_support`(含融资强平带) | 深页「博弈」行 | 卖的时候对手盘是谁;接盘度分位 ≥0.9 的票买入成交时已自动多挂尾盘分批腿(次日 14:48 卖 25% · DEC-262 C7) | 兑现执行读数 → `sell-strategy-comprehensive` |

依据 ≥2 条读数,答不出写 `unknown`,不许凑;两融 / 人气榜只有 2026-06 起一个季度,每季重跑。

## 工作流

1. **定对象与场景**:哪只持仓 / 整体资金曲线 / 组合;触发是事件、周会还是用户主动问(段 A 例行不加载本 cluster)。
2. **读论点与持仓真值**:`list_holding_theses(status='active')`(thesis + kill 清单;缺口标「无论点档 · 最小纪律版核对」并建议补建)· `list_active_holdings`(名单 / 权重 / 成本 / `t1_status` 原文 · 唯一真值)· 证据包持仓页(D0 读数行 · `exit_quality_daily` 的 `giveback_pct`)。
3. **先用证据包行,缺才 query_***:上一步读过的证据包持仓页(「持仓主力周期读数」「持仓风险旗」「持仓出场质量」)与 20:14 kill 预核页(`var/outputs/kill_precheck-<日>.md` · 机械已核结论 + `llm_required` 条款 + 卖方弃守块)优先,深页「博弈」行给签名 / 接盘度 / 支撑方;不在包里再走读口:`query_daily_quotes`(回撤 / 涨幅桶 / 相关性窗口)· `query_hot_rank` · `query_lhb_inst_detail`(游资出口)· `query_limit_list_daily`(连板)· `query_decisions`(同票 / 同 setup 档案 · `matured_n` <10 只入附注);治理走 `get_actual_controller` / `get_share_pledge_status`。
4. **按方法表核**:kill 逐条(40)· 回撤档反方(41)· 相关性(43)· 反死扛(61)· 反贪婪按达成度(62);每仓翻成 `cycle_phase` + 2 条读数。
5. **去向**(说了就要落库):段 A → kill 证据 + 议案材料(`evidence_tag` 由庭定 · 目标权重由庭出);盘中 → 执行官指令带 `parent_decision_id` + `reason_class` + `playbook_ref`(持仓剧本条款 · DEC-283),剧本外写议案 `record_decision(action='observe', parent_decision_id=…)`;论点过时 → 修订建议(经用户拍板走 `upsert_holding_thesis`,不现场改);周会 → 写进 `weekly_review` 终稿。
6. **反方**:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;各 reference 末尾「本方法的判断字段与反方问题」只列该方法特有的反方问题。反怯懦对偶:反死扛不许变成怯懦帮凶,「回撤到哪个结构位证伪 thesis」才是论点。

## 输出结构

```
## 持仓核对 · <code name[MCP 真核]> · <庭日>
- 论点:<thesis 一句话> · kill 清单 N 条
- kill 核对:第 k 条 命中 / 未命中 / 未核对(每条带数据与工具名)→ 维持证据 / 议案证据 + evidence_tag 建议
- 达成度:(现价 − 入场) / (realize_target − 入场) = x% · 兑现腿状态 · 残仓保护位
- 回撤:from_high / from_cost 取大 · 档位 · 反方 5 维
- PG 对照:同回撤桶 / 同涨幅桶全样本读数(表源 + 窗口 + n)
- 博弈:派发签名 <✔ / ✘ / ? n/m> · 卖方弃守 <停更率> · 四问 Q4 谁来接 一句(答不出写 unknown)
- cycle_phase:<四态> · 依据 ① … ② …
- 反方:最强一条 disconfirming evidence(反死扛 / 反贪婪各一)
- 证伪:什么读数出现就推翻本次核对(一句可判 · 带数字 · 内容门 DEC-287 E-2)
```

名字一律 MCP 真核;每个判断至少引一条 KB(`mental-models/INDEX.md` 处置效应 / 损失厌恶)与一条 PG / MCP 读数(Citations 口径见 AGENT_IDENTITY §4)。

## 常见错法(为什么这样规定 · 数字来自 2026-09-05 PG 复算,脚本形态见 `_eval_workspace/README.md`)

- **把「−15% 强制 trim_50 / −25% trim_70 / −30% 全清」当纪律**:机械档已废(DEC-163:reduce_30 方向感知胜率 32%,减后标的次日均超额 +3.95%);浮亏档 = 挑战强度分层与 kill 核对触发线。 · ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4)
- **把「历史 hold 浮亏 >20% 80% 被打脸」当数据**:全市场距 60 日高点 ≤−30% 桶 t60 为正(55.7%),档案里 t5 已 <−10% 的 hold t20 胜率 15.1% —— 两个数说的是两件事:市场不惩罚回撤,惩罚结构已破;旧数是印象数。 · ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4)
- **把「+50% → t60 −10% / +100% → −22% / +200% → −35%」当均值回归系数**:PG 60 日涨幅桶 t60 中位 −5.5% / −8.4% / −14.4%,方向对幅度约大一倍;doubled+ 后 60 日为负 63 ~ 71%。
- **把「中国卫星 +179% · 多日一字板 + 5+ 连板 · 回吐 −50%」当案例**:PG 无一字板 · 最高 4 连板 · 峰值后 −38%;+179% 是 2025-12-01 → 2026-01-13 收盘。旧「5+ 连板必清仓铁律」已改为段读数:连板高度是本票赔率读数(5 板 T+1 跌停率 16.9% · 进止损与兑现腿),不单独定段;本线派发确认时段 A 必出终态(用户09-05 拍板方法论按证据改 · DEC-312)。
- **把「治理黑天鹅 → 立即清仓 100% / 减仓 ≥80% / ≥50%」当动作表**:治理 RED = 最强离场证据并标 reason(AGENT_IDENTITY §5「红旗与治理」),议案与终态在段 A;表里的操作列只剩证据强度。
- **把「留底仓 30 / 50 / 70% 二选一」「Step 5 减仓比例」「主板 30% / 创业 25% 板块分布」写进持仓侧**:仓位、留几成、组合装不装得下归段 A 与 AGENT_IDENTITY §5(`solo_size` 与 `size` 并排);本 cluster 只给证据。
- **把「三档回撤强制联动 skill-38 复核 / skill-63 二选一」当流程**:持仓侧联动的是 skill-40 kill 核对与 skill-61;机会评估复核不是持仓侧的事,留底 vs 清仓推演只作挑战素材(sell-strategy-comprehensive)。
- **把「持仓法庭早盘出议案 / 午后 endgame 高潮相兑现评估」当时刻**:持仓法庭 = 夜链段 A(写每仓明日剧本);盘中作战台两场(时刻见 spec)按剧本条款执行(DEC-283);情绪五相只作背景读数(DEC-212 · 见规则 `readings.sentiment_phase_label`;环境档是顺势账的预算表、另一回事)。
- **evidence_tag 三选一**:现在五选一,`distribution` 与 `target_reached` 并列。
- **把「处置效应 60% 浅赚 / 40% 深亏」当账户画像**:档案说这个账户卖飞多于死扛(sell 后仍涨 69%),但一旦死扛的是结构已破的票就继续跌(t5 <−10% 的 hold t20 胜率 15%)—— 反贪婪与反死扛都对着档案读,不对着印象读。 · ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4)
- **拿达成度去挑战方向图论点**:研究层论点(方向图)绝不因近期没翻倍 / 翻倍就劝减(DEC-214),它的反贪婪只在估值过热与派发段读数两档触发。

## 评测

`evals/evals.json` 5 个场景(kill 核对 / 浮亏反死扛 / 到目标反贪婪 / 资金曲线黑警示 / 相关性集中度);触发评测集在 `backups/skills_global/_eval_workspace/position-health-comprehensive/trigger_eval.json`(不随包)。
