---
name: sell-strategy-comprehensive
description: |
  卖出侧的方法库,不是第二个庭:对单只持仓做 14 维度卖出证据强度评估(对照 holding_thesis kill 清单、每仓答主力周期段、产 evidence_tag 建议与目标权重议案)、把段 A 定下的减幅拆成执行路径(一次清 / 三档分批 / 网格 / 移动止盈 / 时间衰减,按拟卖金额 ÷ 日均成交额与执行窗拆批,不按浮盈 % 定)、把「留多少 vs 全清」推演成两个目标权重候选值并排(6 维双向 + 机会成本 + 心理锚定);卖出裁决在持仓法庭段 A(白天执行官按段 A 的持仓剧本执行 · DEC-283),兑现腿到 realize_target 是复核点、先交执行官裁(见规则 `holding.realize_checkpoint`),由成交钩子自动落。Use when 用户或任务问「这票该不该卖 / 止盈还是止损」「到目标了残仓怎么办」「怎么卖不砸盘、分批还是一次清」「留底仓还是全清」「减持公告要不要跟着卖」。关键词:卖出 · 减仓 · 止盈 · 止损 · 分批 · 留底仓 · 清仓 · 目标价 · 兑现 · evidence_tag。Do NOT use for:kill 核对与反死扛 / 反贪婪挑战(position-health-comprehensive)、通用反方(devil-bias-comprehensive)、暗雷核查(governance-risk-comprehensive)、买入评估(skill-38-opportunity)。
disable-model-invocation: false
user-invocable: true
allowed-tools: Read Grep Bash mcp__china-invest-china-market__* mcp__china-invest-ledger-read__* mcp__china-invest-record-decision__* mcp__china-invest-query-intraday__*
---

# sell-strategy-comprehensive · 卖出减仓策略综合(卖出侧的方法库,不是第二个庭)

## 它在系统里的位置(为什么只产议案)

卖出裁决在持仓法庭段 A(`daily_council` · 夜链 · 庭日 `court_day()` · 每仓写明日剧本 · DEC-283):段 A 每仓先答 `cycle_phase`(DEC-218 D0),**派发段必出终态**;kill 硬命中(公告类 / 逻辑证伪类 / ≥2 条并发)→ 卖出裁决(`target_position_pct` 制),单条技术位软命中 → 收紧保护位,零命中 → 维持一句话;**兑现窗到达 = 信号**(DEC-213 §1.2):兑现 / 止损两条腿在买入成交那一刻由成交钩子自动落 —— 兑现腿到 `realize_target` **是复核点、先交执行官裁**(见规则 `holding.realize_checkpoint`),残仓保护位只升不降,目标到达当晚禁上修(上修 = 记一次兑现失败);🔴 **「谁来接」决定要不要多挂一条腿(DEC-262 C7 · 2026-10-02)**:买入成交时本票弱手接盘度 60 日分位 `retail_absorb_pctile_60d` ≥0.9 ⇒ 成交钩子**多挂一条尾盘分批腿 `tail_exit`**(次日 14:48 卖 25%)—— 先卖一部分给正在接盘的弱手,到价兑现腿照挂;拆批时先看账本里这仓有没有这条腿,别重复议一次「分批」。四问 **Q4 谁来接**的读数(弱手接盘度 / 融资买入占比分位 / 回踩支撑方含融资强平带)在深页「博弈」行。盘中作战台两场 = 执行官,按持仓剧本卖出条款给卖出 / 减半 / 上移止损指令(卖出永不被底线拦 · 止损只升不降 · DEC-283)。本 cluster 的三个方法各答一个问题:① **这仓的卖出证据有多硬**(skill-59 · 14 维 = 证据强度输入,不查表出档位;产 `evidence_tag` 五选一建议 `structure_break / thesis_falsified / valuation_excess / target_reached / distribution` + 目标权重议案 + `cycle_phase`)② **段 A 定了减幅之后怎么卖到那儿**(skill-60:执行路径按流动性与执行窗拆,不按浮盈 % 定)③ **留多少 vs 全清**(skill-63:两个目标权重候选值并排 + 机会成本,推演给段 A)。「浮亏 X%」不是理由(闸门 14);兑现的轴是目标达成度,不是成本的分数(DEC-213 §1.3);减仓不读浮亏、仓位不读信心(AGENT_IDENTITY §5);议案是对最优的无偏估计,不打折(DEC-181)。合法调用场景 = 段 A 对某仓要证据强度 /用户对话问卖 / 到目标后残仓复核 / 事件(减持公告 · 财报 · 板块集体跌停);段 A 例行 kill 核对不加载本 cluster 重打 14 维(重打 = 持仓反复重定价 = 裁决权碎片化)。北极星不变:卖出是真兑现盈利的唯一动作,卖飞与死扛同样严重;买点与卖点同为机会,答不出写 `unknown`(DEC-218 ⑨)。

## 方法表(想回答的问题 → 读哪份 → 产出)

| 想回答的问题 | 读哪份 | 产出 |
|---|---|---|
| 这仓卖出证据有多硬 · `evidence_tag` 写什么 | `reference/skill-59-sell-eval.md` | S1-S14 证据强度 + kill 核对 + `cycle_phase` + 目标权重议案 + 防卖飞 / 防死扛反方 |
| 段 A 定了减幅,怎么卖不砸盘 | `reference/skill-60-batch-trim.md` | 5 档执行路径 + 逐批 date / 执行窗 / pct / price_zone + 冲击成本 + 备选路径 |
| 留多少 vs 全清 | `reference/skill-63-keep-vs-clear.md` | 留仓案 / 清仓案两个目标权重候选值 + K1-K6 双向 + 机会成本 + K7 锚定命中 |

典型链:59 →(段 A 裁)→ 60;有留仓争议时 59 → 63 → 段 A → 60。单个问题读对应一份;读全文再答,别只凭本文。

## 卖出读数 ↔ 主力周期段 / 离场证据(全 cluster 共用 · DEC-218 D0 · 数字来自 2026-09-05 PG 复算)

> 读法:本表是 PG 复算的背景读法(表源 · 窗口 · n 逐行标);下单依据的同类基率只认 `query_form_base_rate`(DEC-309),本表数字不作买卖依据。

| 读数 | PG 读数(中位 / 胜率) | 含义 | 去向 |
|---|---|---|---|
| 到过 `realize_target` | 档案 sell 建议后 20 日标的仍涨 68.3% / +17.9%(n=62 · `decisions` 2026;已执行 22 条 +2.8% · 未执行 28 条 +27.8%) | 到达 = 信号;建议侧偏早卖,执行侧无大卖飞 · ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4) | 第四类 `target_reached`(不施反证与资金腿)· 兑现腿到价走复核点 · 残仓保护位 · 当晚禁上修 |
| 距 60 日高点回撤 ≤−30% | t60 +3.3% / 55.3% · 60 日内收复前高 **14.0%** · 反弹 ≥10% 72.5%(n=199,892 · `daily_quotes` 2024-01 ~ 2026-09 全市场) | 市场不惩罚回撤;但回本很难 | 反死扛对象 = kill 核对,不是浮亏数字;留仓案预期是反弹不是回本 |
| 系统 hold 决策 t5 已 <−10% | t20 胜率 15.1% · 中位 −15.9%(n=232) | 结构已破的票继续跌 · ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4) | kill 硬命中 → `structure_break` / `thesis_falsified` |
| 60 日涨幅 ≥50% / ≥100% | 20 日内先跌 −10% 58.3% / 69.1% · 60 日内再涨 ≥10% 62.5% / 62.2% · t20 −5.3% / −8.8%(n=168,215 / 38,649) | 两头都常见 | 分批(卖 50% 留 50%)优于一次清或不卖 |
| 移动止盈 −10% 首触(60 日涨幅 ≥50%) | t20 −4.7% / 39.1%(n=10,296)vs 仍在 20 日高点附近 −5.7% / 38.5%(n=52,297) | 触发本身无预测力 | 保护位 = 执行纪律(锁已兑现部分),不是「该卖了」的信号 |
| 连板高度 | 5 板 T+1 跌停率 16.9% · t20 −15.2%(n=451);6 板 15.9% / 7+ 板 14.7%(`limit_list_daily` 2024-01 ~ 2026-08) | 本票赔率读数 · 不单独定段(DEC-312) | 赔率进止损 · 兑现腿;本线派发确认 ⇒ 第五类 `distribution`(不施资金腿)· 段 A 必出终态;旧「5+ 连板必清仓」已改 |
| 板块涨停潮顶次日集体跌停 | 商业航天 2026-01-12 52 只涨停 → 01-13 33 只跌停(theme / limit-move 批) | 本线 L 类读数(线内跌停 · 再有一类同日成立 = 线待分流 · 连续两日 = 派发确认 · DEC-312) | 派发确认 ⇒ 段 A 终态 |
| 人气榜进 top 10 首日 | t20 −14.0% / 25.5%(n=248 · `hot_rank_daily` 2026-06 ~ 09) | 拥挤读数(不定段 · DEC-312) | 段依据之一 · 进仓位与止损 |
| 大股东减持公告 | 格力珠海明骏 2026-02-25 拟减持 2% ≈ 43 亿(原因偿还贷款 · 联网核) | S6 证据 +1 级;看规模占总股本 % / 原因 / 是否与利好同窗 | 不是自动减仓 |
| 治理 RED | 实控人涉案 / 造假坐实 / 重大事故 | 最强离场证据并标 reason | 议案 0 候选 · 终态段 A;YELLOW = 警示 + 严格止损 |
| 派发签名 `distribute_sig`(博弈表五条 · 可算 <3 条 = unknown) | 深页「签名 派发✔n/m」 | true = 本票资金意图读数(并排印 · 不改机械段位 · 可作推翻依据之一 · DEC-314 A-2);段写 `distribute` 只认本线线状态(DEC-312) | 卖出读数;第五类 `distribution` 只在本线派发确认时用 |
| 弱手接盘度 / 融资买入占比 60 日分位 · 卖方弃守(停更率 ≥0.5) | 深页「博弈」行 · kill 预核 `sellside_abandon` | 接盘方在场 = 能卖出去的窗口;卖方弃守 = 论点支撑在撤 | 拆批节奏(接盘度高 ⇒ 前置批次)· kill 读数归段 A |

依据 ≥2 条读数,答不出写 `unknown`,不许凑;两融 / 人气榜只有 2026-06 起一个季度,每季重跑。

## 工作流

1. **定对象与场景**:哪只持仓;触发是段 A 要证据强度、用户对话问卖、到目标后残仓复核,还是事件(减持公告 · 财报 · 板块集体跌停)。
2. **读论点与真值**:`list_holding_theses(status='active')`(论点 + kill 清单 + `realize_target` / `realize_window_td`;缺口标「无论点档 · 最小纪律版」)· `list_active_holdings`(名单 / 权重 / 成本 / `t1_status` 原文 · 唯一真值)· 证据包持仓页(D0 读数行 · `exit_quality_daily` 的 `target_touched` / `giveback_pct`)。
3. **先用证据包行,缺才 query_***:上一步读过的证据包持仓页(「持仓主力周期读数」「持仓出场质量」「持仓风险旗」)优先;不在包里再走读口:`query_daily_quotes`(回撤 / 涨幅桶 / 20 日高点)· `query_hot_rank` · `query_limit_list_daily` · `query_lhb_inst_detail`(游资出口 = 本票出货意图读数 · 和本线状态一起读 · DEC-312)· `query_decisions`(同票 / 同 setup 档案 · `matured_n` <10 只入附注);治理走 `get_actual_controller` / `get_share_pledge_status`;公告 `search_announcement`;实时 `get_realtime_quote_extended`(name 真核 · `pe_ttm`)。按单子大小的资金流是意图读数之一,和价格 · 筹码一起读,单独不定买卖(DEC-312);资金身份读数(画像 / 20 日买方身份 / 龙虎榜强手席位)另读前瞻校准表 `forward_calibration_daily`(5 日尺度 · 证据包「同类历史 T+5 超额」徽章 · 先验不是闸 · DEC-289 P6)。
4. **按方法表做**:skill-59 评分 + kill 核对 + 段 → 需要时 skill-63 两案 → 段 A 裁 → skill-60 执行路径。每仓翻成 `cycle_phase` + 2 条读数。
5. **去向**(说了就要落库):段 A → 议案材料(`evidence_tag` 建议 · 目标权重议案 · `cycle_phase`);对话 → `record_decision`(`portfolio_action` hold / reduce · `cycle_phase` 必填 · reduce 带 `evidence_tag`)或 `observe` 议案带 `parent_decision_id`;卖出预案 `record_trade_plan`(`auction_exit` / `close` / `conditional_exit`)由段 A 落,成交由机器按执行官指令记(DEC-332 · `exec.desk_auto_fill` · 应急更正才走 `record_execution`);盘中执行官按剧本条款下卖出指令,上移止损走 `review_trade_plan(action='tighten')`(止损只升不降 · DEC-283)。
6. **反方**:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;各 reference 末尾「本方法的判断字段与反方问题」只列该方法特有的反方问题。反怯懦对偶:防卖飞与防死扛并排,不许只挑一边。

## 输出结构

```
## 卖出评估 · <code name[MCP 真核]> · <庭日>
- 论点:<thesis 一句话> · kill 清单 N 条 · realize_target X · 达成度 y%
- 证据强度:S1-S14 总分 · 主证据维度(≥7 的 2-3 个 · 每条带数据与工具名)
- kill 核对:第 k 条 命中 / 未命中 / 未核对
- cycle_phase:<四态> · 依据 ① … ② …
- 议案:target_position_pct 候选(留仓案 / 清仓案并排时两个数)· evidence_tag 建议 · 终态归段 A /用户
- 执行路径(段 A 已裁时):路径 · 逐批 date / 执行窗 / pct / price_zone · 冲击成本 · 账本已有腿(兑现 / 止损 / 到期 / 尾盘分批 `tail_exit`)
- 四问 Q4 谁来接:弱手接盘度分位 · 融资买入占比分位 · 回踩支撑方 一句(答不出写 unknown)
- 反方:最强一条 disconfirming evidence(防卖飞 / 防死扛各一)
- 证伪:什么读数出现就推翻本议案(一句可判 · 带数字 · 内容门 DEC-287 E-2)
```

名字一律 MCP 真核;每个判断至少引一条 KB(`companies/<code>/dossier.md` Kill 底稿 · `mental-models/INDEX.md` §1.4 处置效应)与一条 PG / MCP 读数(Citations 口径见 AGENT_IDENTITY §4)。

## 常见错法(为什么这样规定 · 数字来自 2026-09-05 PG 复算,脚本形态见 `_eval_workspace/README.md`)

- **把「浮盈 +30 / +50 / +80% 减 30 / 30 / 40%」「+100% 几乎全清」当分批纪律**:按成本分档已废;兑现腿到目标走复核点(见规则 `holding.realize_checkpoint`),分批比例按流动性拆。旧阶梯照做会把研究层十倍候选在 2x 处清光。
- **把「5+ 连板必清仓 / 6+ 板 ≤30% / 7+ 板全清」当铁律**:连板高度是本票赔率读数(5 板 T+1 跌停率 16.9% · 进止损与兑现腿),不单独定段;本线派发确认时段 A 必出终态(DEC-312);不是清仓档位(用户09-05 拍板方法论按证据改)。
- **把「治理黑天鹅 → 立即 ≤20% / 立即全清」当动作表**:治理 RED = 最强离场证据并标 reason,YELLOW = 警示 + 严格止损(AGENT_IDENTITY §5「红旗与治理」),终态段 A。
- **把「沪电 2024-Q4 35 → 56 +61% 三档分批真案例」当真**:PG 2024-Q4 40.16 → 39.65(−1.3%);+68% 那段是 2025-03-31 → 07-29,此后再 +40%;KB 无沪电卖出案例(第 ⑩ 型)。
- **把「9-24 大盘 +12.81% 单周」当数**:上证 09-23 2749 → 09-30 3336 = +21.4%(5 个交易日)。
- **把「30d 平均成交 <1 亿 = 流动性差 → 时间衰减」「日成交 >5 亿给 8」当筛子**:全市场 30 日日均成交额中位 1.25 亿,<1 亿占 43%,>5 亿占 17.5%(n=5,538 · 2026-07-20 ~ 09-04);冲击成本看拟卖金额 ÷ 日均成交额(哲学 4 按比例)。
- **把「跌 30%+ t60 回归概率 <50%」当结论**:收复前高 14.0%,但 t60 为正 55.3%、反弹 ≥10% 72.5% —— 留仓案预期是反弹不是回本。
- **把「移动止盈跟随最高价 −10% 触发减仓」当信号**:触发后 t20 −4.7% / 39.1% 与未触发 −5.7% / 38.5% 一样;保护位只升不降是执行纪律。
- **把「减持烟雾弹 5 类任 1 命中 = 目标权重额外下调」当规则**:只上调 S6 / S10 证据强度;看规模 % / 原因 / 与利好同窗(高瓴 43 亿 = 2% 偿还贷款)。
- **把 14 维总分查表出 trim 档位 / 把 S14「单股超上限」当卖出证据**:总分 = 证据强度;五类离场证据里没有「仓位超限」,超上限的兑现走 `target_reached`。
- **把「同日反向禁忌」「板块分布 board_constraint」「5 stages 链式辩论」「skill-58 触发器」当本 cluster 规则**:同日反向由 `record_decision` 管,板块分布参考已删(DEC-068 · 6e),反方由任务 spec 派单路 agent。
- **把「*ST 类 60% 被打脸 / 摘帽失败率 35% / 6 案例 67% 留对」当数据**:印象数与格式示例,待证(复算路径写在 reference)。
- **把 `keep_partial_*` 当 `record_decision` 的 action_type**:它不在 PG 枚举里,只是留仓案的内部档位标签;落库由段 A 以 `target_position_pct` 归桶。

## 评测

`evals/evals.json` 5 个场景(派发段卖出证据 / 到目标残仓 / 分批执行路径 / 留仓 vs 清仓两案 / 减持烟雾弹);触发评测集在 `backups/skills_global/_eval_workspace/sell-strategy-comprehensive/trigger_eval.json`(不随包)。
