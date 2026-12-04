---
name: earnings-comprehensive
description: |
  财报窗口的数据方法库:披露前 Preview(业绩预告类型 + 共识 EPS 温度计 + 行业景气 + 历史兑现率)、披露后 Recap(实际 vs 共识 surprise · 业绩驱动 vs 估值驱动 · 评级跳变 · 与 Preview 校准)、高商誉公司的减值预警(5 信号 · goodwill 红旗读法)。产出给研判场 / 裁决庭的兑现两问(realize_basis = earnings_window)、持仓 kill 核对与周会归因;不出 action、不出仓位。Use when 用户或任务问「这家要出财报了怎么看」「业绩预告披露了 · 预增 / 预亏后一般怎么走」「beat 还是 miss · 为什么涨 / 跌」「财报前已经涨这么多会不会兑现下跌」「商誉减值风险大不大 · 并购会不会爆雷」。关键词:财报 · 业绩预告 · 业绩快报 · Preview · Recap · 共识 EPS · surprise · 利好兑现 · 商誉。Do NOT use for:估值贵不贵(valuation-comprehensive)、管理层 / 商业模式(company-fundamentals-comprehensive)、暗雷与治理(governance-risk-comprehensive)、宏观数据兑现(macro-info-comprehensive)。
disable-model-invocation: false
user-invocable: true
allowed-tools: Read Grep Bash mcp__china-invest-china-market__* mcp__china-invest-query-intraday__* mcp__china-invest-ledger-read__*
---

# earnings-comprehensive · 财报综合(兑现依据的数据面,不是买卖入口)

## 它在系统里的位置(为什么只出读数)

财报是四类兑现依据之一(`realize_basis = earnings_window` · 闸门 15:买入类必答「谁来推、什么时候推」且窗口 ≤ `BET_WINDOW_MAX_TD`),也是持仓 kill 清单里 `fundamental_kill` / `downgrade_review` 阈值(`companies/<code>/dossier.md` Kill 底稿)的核对面。本 cluster 的三个方法各答一问:① **披露前**(skill-14)业绩预告 / 共识 / 行业 / 历史兑现率 → outlook + 「earnings_window 成不成立」;② **披露后**(skill-15)实际 vs 共识 surprise + 业绩质量 + 评级跳变 + 与 Preview 校准 → kill 对照 + 兑现窗终态材料 + 周会记分;③ **商誉**(skill-92)5 信号 → `redflag_daily` 的 `goodwill` 硬红旗背后的读法(≥100% 或资不抵债 hard · 50~100% hard 可降档 · 30~50% advisory · <30% pass · 无财报行 no_data)。读口三级兑现链:`query_earnings_forecast`(预告 · 比正式财报早 1~2 月)→ `query_earnings_express`(快报 · 有真实营收 / 净利)→ `query_financial_statements`(正式财报 · 含 `goodwill` / `deducted_net_profit` / `ocf`);共识走 `get_consensus_eps`(均值)+ `query_consensus_revision`(`consensus_report_rc` 逐份研报)—— 🔴 **共识与研报是叙事温度计,不是早期信号**(DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 20 日中位 −1.27% vs 基准 −0.53% · 胜率 46% vs 48% · n=1,367 ⇒ 是对已发生价格的追认);它在系统里的去处是**卖方覆盖阶段**(深页「卖方 …」格 · `stock_game_state_daily.sellside_stage`:过度共识 = 拥挤读数 · 写口只减仓不否决)与**覆盖停更率**(≥50% ⇒ kill 预核 `sellside_abandon` 读数);证据包 seg6 事件日历印「未来 14 天待披露」(源 `disclosure_date` · 2026-09-05 现状:最新 `pre_date` 2026-08-31,Q3 预约日历待灌,缺时用 `search_announcement` 补),seg2 印「预期:上修 N / 下修 M 首家 XX」。买不买仍看方向 + 点火 + 红旗 + 段 ≠ `distribute`(段位是必答判断不是闸 · DEC-287 E-1 · 段 B),卖不卖在段 A;财报前已涨 + 拥挤读数 ≥2 条 = 拥挤读数(进仓位与止损 · 不定段;段写 `distribute` 只认本线线状态派发确认 · DEC-312)。北极星不变:业绩兑现时动态合理估值(研究层论点)由财报验证,下注层只吃 ≤ 窗口的那一段。

## 方法表(想回答的问题 → 读哪份 → 产出)

| 想回答的问题 | 读哪份 | 产出 |
|---|---|---|
| 要出财报了 · 预告 / 共识怎么看 · earnings_window 成不成立 | `reference/skill-14-earnings-preview.md` | outlook 4 档 + 4 维度 + 卖方共识对照 + `realize_basis` 建议 + 拥挤读数 |
| 财报出了 · beat 还是 miss · 为什么涨 / 跌 · 论点还在不在 | `reference/skill-15-earnings-recap.md` | surprise% + 业绩质量 + 评级跳变 + 校准 + kill 对照 + `cycle_phase` 候选 |
| 商誉会不会爆雷 | `reference/skill-92-goodwill-impairment-radar.md` | 4 档风险 + 5 信号 + 机械红旗现值 + 反方 |

披露前 W-2 ~ W-1 读 14;披露后 D+0(短版)/ D+1(完整版)读 15;高商誉票财报前后都读 92。读全文再答,别只凭本文。

## 财报读数 ↔ 主力周期段 / 兑现依据(全 cluster 共用 · DEC-218 D0 · 数字来自 2026-09-05 PG 复算)

> 读法:本表是 PG 复算的背景读法(表源 · 窗口 · n 逐行标);下单依据的同类基率只认 `query_form_base_rate`(DEC-309),本表数字不作买卖依据。

| 读数 | PG 读数(中位 / 胜率) | 含义 | 去向 |
|---|---|---|---|
| 业绩预告类型(`earnings_forecast` 2026-06 ~ 08 中报季 · n=1,827) | 预增 t5 −4.9% / 27.9% · t20 +2.3% / 56.6%(n=569);扭亏 / 预减 / 首亏 / 续亏 t5 −4.5 ~ −6.9% / 16 ~ 25% · t20 +6 ~ +8% / 71 ~ 82% | 预告后 5 日普遍先跌 = 已在价格里;t20 高胜率是当季 beta,类型间差 < beta | 兑现依据看预期差不看类型;单季样本每季重跑 |
| 财报净利 yoy 六桶(`financial_statements` 披露 2025-04 ~ 2026-08 · n≈27,000) | t20 中位 −1.6 ~ −4.4% · 胜率 32 ~ 47% · 桶间差 <3pp · d0 中位 ≈0 | 财报 yoy 本身 20 日信息弱;旧「beat d0 +5 ~ 15% / miss −10 ~ −20%」是印象 | Recap 看 surprise vs 共识 + 现金流质量(surprise 桶留待 `consensus_report_rc`) |
| 财报前 60 日涨幅 ≥30% vs <30%(yoy ≥50%) | t20 −1.6% / 47.3%(n=1,009)vs −4.4% / 35.2%(n=5,000) | 「已涨 30% = 利好兑现下跌」不成立,已涨的略好 | 涨幅不是证据;拥挤读数(人气榜 / 融资 / 连板)≥2 条才是 `distribute` |
| 人气榜进 top 10 首日(`hot_rank_daily` 2026-06 ~ 09) | t20 −14.0% / 25.5%(n=248) | 财报前拥挤 = 拥挤读数(进仓位与止损 · 不单独定段 · 段 `distribute` 只认本线线状态派发确认 · DEC-312)| Preview / Recap 的拥挤维;段 A 依据 |
| 商誉 / 净资产(最新报告期 · n=2,860 有商誉科目) | >10% 19.2% · >30% 4.8% · >50% 2.1% · p90 18.3% | 30% 以上是全市场约 5% 的票 | 机械红旗照标严重度(30 ~ 50 advisory · 50 以上标 hard),买入时商誉一律是必答读数(规则 `redflag.hard_no_bet`);只有净资产 ≤0(资不抵债)归退市 / ST 那一面 |
| GDP 2024-01-17 利好兑现(`benchmark_quotes`) | 当日 −2.09% · t5 −0.45% · 低点 02-05 −4.6% · t60 +7.4% | 宏观利好兑现:方向对、幅度小;旧「−11.74%」无出处 | macro-info 的兑现读数,不是本 cluster 的闸 |
| 共识首家上修(`consensus_report_rc` × `daily_quotes_qfq` 2026-03 ~ 09 · DEC-263 E2) | 首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · 胜率 46% vs 48%(n=1,367);跟进上修更差(前 20 日已 +3.7%);研报首次买入后 10 日 −1.64% vs 基准 −1.59%(n=1,996) | 「首家上修领先均值 2 ~ 6 周」本库这次检验未见(单家券商 · 20 日 · 弱市 · 无区间 · 待核) | 研究层线索读数(共识修订拐点 · DEC-312)+ 叙事温度计:不定买卖、不当「谁来推」、不当 T≤10 反证(研报类慢反证对 theme_ignition / chain_leadlag 两类兑现依据不作数 · 写口怎么核见任务 spec · DEC-262 C2 ②) |
| 卖方覆盖阶段(`sellside_stage` · 90 日覆盖家数 × 30 日增量 × 首发券商层级 · 19:57) | 未被发现 / 刚被发现(≤2 家)/ 共识中 / 过度共识(≥5 家 或 >2 家且 30 日 +≥3) | 过度共识 = 卖方已全面追认 | 拥挤读数(C8 减档第三条 · 只减仓不否决);深页 / 回踩窗页印「卖方 过度共识(5 家 · 30 日 +3 · 首发 tier1 · 停更 50%)」 |
| 覆盖停更率(`sellside_stale_ratio` · 180 日覆盖券商里最近一份 >60 日的占比 · 覆盖 <3 家 NULL) | ≥0.5 ⇒ kill 预核 scope `sellside_abandon` hit(初值 = 2026-10-02 截面 n=458 p90 0.50) | 卖方弃守 | 持仓 kill 读数(加不加 kill 条款归段 A);Recap 时与 surprise 同看 |
| 业绩快报(`earnings_express` 2026-04 ~ 08 · n=86) | 预告 → 快报 → 正式财报三级 | 兑现质量初判(快报 yoy vs 预告区间) | Recap 的 D+0 版可先用快报 |

依据 ≥2 条读数,答不出写 `unknown`,不许凑;三张表窗口都短(一个季度到一年半),每季重跑。

## 工作流

1. **定对象与时点**:哪只票 · 距披露多少天(证据包 seg6 / `disclosure_date` / `search_announcement`)· 披露前还是披露后 · 是候选票(兑现依据)还是持仓(kill 核对)。
2. **读论点**:候选票读方向图 / 研判场论点(业绩是不是「谁来推」);持仓读 `list_holding_theses` 的 kill 清单 + `companies/<code>/dossier.md` Kill 底稿(`fundamental_kill` / `downgrade_review` 阈值)。
3. **先用证据包行,缺才 query_***:逐票渲染包 seg6(财报窗 · `disclosure_date`)与「持仓主力周期读数」优先;不在包里再走读口:`query_earnings_forecast` → `query_earnings_express` → `query_financial_statements`(三级兑现链 · `ocf` / `deducted_net_profit` / `goodwill`)· `query_consensus_revision`(上 / 下修家数 · 首发券商 —— 温度计)· `query_game_state(codes=[…])`(卖方覆盖阶段 / 停更率 / 调研机构类型)· `query_daily_quotes`(财报前 60 日涨幅)· `query_hot_rank` / `query_margin`(拥挤)· `query_decisions`(本股历史财报后 t5 / t20);实时 / 共识均值 / 研报 / 公告走 `get_realtime_quote_extended` · `get_consensus_eps` · `get_research_reports` · `search_announcement`;商誉走 `get_financial_statement(balance)` + `get_insider_trades` / `get_share_pledge_status` / `get_actual_controller`。估值一律 `pe_ttm` + forward 共识 EPS,`pe_static` 不当锚(AGENT_IDENTITY §4)。
4. **按方法表做**:14 → outlook + `realize_basis` 建议;15 → surprise + 业绩质量 + kill 对照 + 校准;92 → 4 档 + 机械红旗现值;每次翻成拥挤读数 → `cycle_phase` 候选。
5. **去向**(说了就要落库):研判场 → 方向论点里的兑现依据一句(`append_direction_delta(delta_type='note')`);段 B → `realize_basis = earnings_window` + `realize_window_td`;段 A → kill 命中 / 未命中 / 未核对 + 兑现窗到期终态;周会 → Preview 校准记分;对话 → `record_decision(action='observe')` 议案带 `parent_decision_id`。
6. **反方**:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;各 reference 末尾「本方法的判断字段与反方问题」只列该方法特有的反方问题。

## 输出结构

```
## 财报读数 · <code name[MCP 真核]> · <日期> · 距披露 N 天 / 披露后 D+n
- 三级兑现链:预告 <类型 · 区间> / 快报 <yoy> / 正式 <实际 vs 共识 surprise%>(各带表源与时点)
- 共识(温度计 · 不当早期信号):均值 X · 30 天上修 / 下修 家数 · 卖方覆盖阶段 <未被发现 / 刚被发现 / 共识中 / 过度共识> · 停更率
- 业绩质量:OCF / 净利 · 扣非占比 · 一次性
- 拥挤:财报前 60 日涨幅 · 人气榜位次 · 融资 5 日 → cycle_phase 候选 + 依据 ≥2 条
- 商誉(若 >10%):比率 · 机械红旗档 · 5 信号
- 去向:earnings_window 成立 / 不成立 · kill 第 k 条 命中 / 未命中 · 周会校准
- 反方:最强一条 disconfirming evidence
- 证伪:什么读数出现就推翻(一句可判 · 带数字 · 内容门 DEC-287 E-2)
```

名字一律 MCP 真核;每个判断至少引一条 KB(`companies/<code>/dossier.md` · `industries/<industry>/profile.md`)与一条 PG / MCP 读数(Citations 口径见 AGENT_IDENTITY §4)。

## 常见错法(为什么这样规定 · 数字来自 2026-09-05 PG 复算,脚本形态见 `_eval_workspace/README.md`)

- **把「共识首家上修」当买卖依据或「谁来推」**:共识修订拐点是研究层线索读数(DEC-312),不定买卖、不进候选面第一项;DEC-263 E2 本库检验首家上修 >2% 后 20 日中位 −1.27% vs 基准 −0.53%(n=1,367 · 单家券商 · 20 日 · 弱市 · 无区间 · 待核);早期信号看机构脚印(建仓签名六条),卖方信息同时是温度计与拥挤读数。
- **把「预喜 + 财报前已涨 +30% = 利好兑现下跌 high 概率」当铁律**:yoy ≥50% 且已涨 ≥30% 的票 t20 −1.6% / 47.3%,未涨的 −4.4% / 35.2% —— 样本里不成立;该看的是拥挤读数(进仓位与止损 · 不定段;派发看本线线状态 · DEC-312)。
- **把「beat 通常 d0 +5 ~ 15% / miss d0 −10 ~ −20%」「预亏 t5 −8 ~ −15% / 业绩雷 −15 ~ −30%」当数据**:六个 yoy 桶 d0 中位 ≈0、t20 全负差 <3pp;预告六类 t5 −4.5 ~ −6.9%;旧区间是印象。
- **把预告类型的 t20(续亏 +7.8% / 82%)当规律**:一个中报季的样本,t20 是当季 beta;稳的只有「预告后 5 日先跌」。
- **把「4 重奏 ≥3 命中 = 内幕异动确认」当结论**:公开数据判不了内幕,是嫌疑读数;「融资余额 +30% / 7 日」在三所合计口径本季 p90 只有 +0.56%,个股口径待证。
- **把「区间下修 = 散户必撤(skill-41 −10% 档)」当撤防指令**:它是持仓 kill 候选(`thesis_falsified` / `fundamental_kill`),终态在段 A。
- **把「beat → 调 skill-38 加仓 / skill-59 止盈 · 目标权重 10% → ≤7%」当去向**:买入在段 B、卖出在段 A;本 cluster 不出目标权重。
- **把「GDP 2024-01 后续 5 日 −11.74%」「t30 −11.74%」当数**:PG 当日 −2.09% · t5 −0.45% · 低点 −4.6% · t60 +7.4%;方向对幅度错。
- **把「茅台 Q3 2024 案例见 KB maotai 文件」当出处**:那份 KB 是 skill-58 调度测试用例,非持仓案例;数字走联网核(营收 +16.91% / 净利 +15.04% / Q3 单季 +13.23%)。
- **把「沪电 2024-12 +61% 估值 60% / 业绩 40%」当真案例**:PG 2024-Q4 −1.3%,KB 只记 2026-05-06 一次候选决策(第 ⑩ 型);拆解模板保留。
- **把「暴风 2018 商誉减值 65 亿 / 神雾 70 亿 / 海伦哲 12 亿」当案例库**:暴风联网核商誉账面 1.62 亿 · 减值 2,727 万;`historical-traps/` 目前没有商誉雷案例,三例未核前只能标 `verified: false`。
- **把「商誉 / 净资产 >30% 高风险 · >50% 极端」当本方法的闸**:商誉在买入时怎么用见规则 `redflag.hard_no_bet`(`redflag_daily` 的 `goodwill` 照标严重度,买入时是必答读数;净资产 ≤0 归退市 / ST 那一面);本方法只读深。
- **把「行业阶段 5 / 6 → 商誉减值概率 +30%」当数**:印象数,待证。
- **把 KB 路径 `companies/<code>/profile.md / financials.md / earnings_history.md` · `industries/<x>/earnings_alpha_history.md` · `tenbagger-genesis/case-XXX/financials.md` 当存在**:公司档案是 `dossier.md`(77 / 88),财务走 `query_financial_statements`,其余文件不存在,行业 alpha 用 PG 现算。
- **把 `stk_account_weekly` / 「45 家共识」当现役口径**:开户数表 2019 起停采;共识家数以 `get_consensus_eps` 返回为准。

## 评测

`evals/evals.json` 5 个场景(预告 Preview + earnings_window / 财报 Recap + kill 对照 / 已涨 30% 的 beat / 商誉 advisory 档 / 快报三级链);触发评测集在 `backups/skills_global/_eval_workspace/earnings-comprehensive/trigger_eval.json`(不随包)。
