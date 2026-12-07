> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `daily-workflow-comprehensive`(入口已并入 `research-dialogue`)迁来;读法以 `research-dialogue/SKILL.md` §1 第 7 条「时点 → 家」表为准,本件只留时点特有的方法句。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 05 · 复盘(当日七问 + 反思闭环 · 指路件)

> 类型:工作流类 · 指路件。**复盘的家是 `weekly_review` spec**(§2 下注记分卡五把尺 · §2 反思闭环 `query_unreflected_failures` → `record_reflection` → `query_reflections` · §3 盘中动作记分卡 + 偏差 / a-ha 记录 · §5 欠账)与度量层 D9(五把尺之外不设新尺);机械面已做的是 `playbook_outcomes_backfill`(反事实)· `exit_quality` · `opportunity_audit` · `skills_transcript_audit`。旧 eod_log 的三项(推卡对账 · 记账 · 偏差记录)已迁入哨兵收尾 / 指令账成交行(DEC-332 起机器按执行官指令记 · `fill_source`)/ 周会 §3(DEC-218 §4.1 · 阶段 4 2026-09-06 关账后旧条目已删 · `intraday_analysis` 里 eod_log 行止于 2026-09-03)。本文只剩一句方法:**当日复盘的七问怎么问、失败怎么归到 12 个 `failure_pattern` 之一写进 `record_reflection`**;不产 A ~ D 评级、不产「日复盘卡」、不搞「5 stages + git commit 沉淀」(决策档案在 PG)。

## 一句话定位

> 用七个读口把「昨晚裁了什么 → 今早放了什么 → 盘中 fired / 成交了什么 → 执行官下了什么指令 → 计划 vs 实际 → 错过与卖错 → 偏见对照」摆成账,失败条目按 12 值写反思;评级与胜率归周会五把尺。

## 输入契约

- `date`(必需)· `executions`(可选 · 缺则读指令账成交行 `query_battle_plan` · DEC-332 起成交由机器按执行官指令记)

## 输出契约(判断字段)

- `day_ledger`:七问各一行(计数 + 读口 + 时点)
- `plan_vs_actual`:方向 / 时点 / 量三维差(只记,不评「执行率」· DEC-209)
- `bias_check`:疑似偏见 + 证据行(读法在 devil-bias)
- `reflection_entries`:每条失败的 `failure_pattern` + `lesson_text`(概念化教训 · 长度门槛以 `record_reflection` 说明为准)+ `applicable_setup` + `confidence_1_10` + `created_by`
- `route`:评级 / 胜率 / 记分卡 → 周会;kill → position-health;题材 → theme
- 不出 decision_quality A ~ D / 分数 / 「今日无偏见」

## 当日七问(方法 · 每问一个读口)

| 问 | 读口 | 写什么 |
|---|---|---|
| ① 昨晚庭裁了什么 | `query_decisions(task_id='daily_council', days_back=1)` · 庭终稿 | 持仓裁决 n · 线级最强票论点 n · 作战台议案终态 n(夜里不出买单 · DEC-338) |
| ② 哨兵报了哪些隔夜事实 · 平移了什么 | 哨兵终稿 · `list_trade_plans(trade_date=今日)`(持仓的卖出预案) | 隔夜事实增量条数 · 除权平移的腿(哨兵不放行、不否决 · DEC-338) |
| ③ 扳机 fired 了什么 · 成交了什么 | `list_trigger_ledger(status='fired')` · 指令账成交 / 挂单 / 当日未成交(`query_battle_plan`)· `query_pushed_cards` | fired n · 成交 n · 未处置 n(fired 未处置不是违规 · DEC-209 描述性) |
| ④ 执行官下了什么指令 | `query_battle_plan(plan_date=今日)` 的 `directives` / `arrivals` · `query_decisions(task_id='endgame_plan_am' / 'endgame_plan', days_back=1)` | 买(按入场类别分组)/ 卖 / 放过 / 做T / 改档 / 议案 各 n · 快核过 / 拒 · 用户回应(`reason_class` 照抄 · DEC-283) |
| ⑤ 计划 vs 实际差在哪 | ① ~ ④ 对照 + 成交真价真股数 | 方向 / 时点 / 量三维差,只记不追问 |
| ⑥ 错过与卖错 | `query_intraday(task_id='opportunity_audit')` · `exit_quality_daily` · `query_playbook_outcomes(days_back=1)` | 事实行(去重只数 · 买 / 卖分号念)· 机会账四格(买了 · 判断不买 · 底线拦了 · 没看见);评判归周会 |
| ⑦ 偏见对照 | ① ~ ⑥ 里有没有追高 / 锚定 / 处置 / 过度自信的形状 | 「疑似 + 证据行」;四类长期偏见与五类短期情绪的读法在 devil-bias(skill-49 / 48) |

## 12 个 `failure_pattern`(`record_reflection` 闸门全集 · 出场四值判读与 `exit_quality_daily` 列一一对应)

| 类 | 值 | 怎么判 |
|---|---|---|
| 认知 | `entry_stage_weight_error` · `fundamental_signal_miss` · `technical_overfit` · `sentiment_trap` · `liquidity_trap` · `external_shock` | 判断层错(段判错 / 基本面漏 / 技术过拟合 / 情绪陷阱 / 流动性 / 外部冲击) |
| 机会 | `missed_opportunity` | 踏空(机器观察模板条默认 `include_observations=False` 不返;被 t20 证伪的不返) |
| 执行 | `execution_gap` | 判断没错但没落成交(kill 命中未卖 / 预案有终态无 / fired 未处置)—— 禁塞进认知类 |
| 出场 | `exit_too_early`(卖后又涨 · post_exit_t5 / t10 / t20 显著为正)· `profit_giveback`(到过目标没兑现 · giveback_pct 高 · capture_ratio 低)· `capitulation_exit`(出场点 ≈ mae 且反弹)· `chase_entry`(没有资金意图依据的追价 —— 🔴 DEC-298 / 303 起 pre5 高 / 距点火 0 ~ 3 日本身不算追高;三个距离照写,强势入场失败按真实原因归类 · DEC-338) | 这四类禁塞进 `fundamental_signal_miss` / `execution_gap` |

`lesson_text`(概念化教训 · 长度门槛以 `record_reflection` 说明为准)、`confidence_1_10`、`created_by` ∈ decision_learning_llm / user_manual / system_auto、`applicable_setup` {code / stage / theme / domain} 供 `query_reflections` 匹配。反思表现状(PG `reflections` · 2026-09-06):292 条(2026-06-07 ~ 09-03)· active 82 · `missed_opportunity` 211(机器观察)· `execution_gap` 35 · `technical_overfit` 14 · `sentiment_trap` 12 · `entry_stage_weight_error` 10 · `fundamental_signal_miss` 8 · 出场四值合计 **1 条**(`profit_giveback`)—— 卖错归因几乎空白,复盘时出场类优先写;周会 §2 反思闭环按簇吃头部(`group_by_cluster=True`)。

## 错误归因五类 → 家(旧表保留分类,skill 名换成现役 cluster)

| 错误类 | 识别 | 家 |
|---|---|---|
| 凭感觉(无数据) | 无 `[MCP]` / `[PG]` / `[KB]` 引用 | 五件套与 Citations 口径 `AGENT_IDENTITY` §4 |
| 偏见(追高 / 锚定 / 处置 / 过度自信) | ⑦ 对照 | devil-bias-comprehensive |
| 主力操控误判(假涨停 / 拉高出货) | 撤单率 / 封单 / 大单读数 | microstructure(skill-80 / 85 / 86)· limit-move(skill-21) |
| 题材切换错过 | 老主线退潮仍持有 | theme-comprehensive(切换速度)· 研判场每晚主攻 |
| 治理黑天鹅未识别 | 实控人 / 减持 / 商誉 | governance-risk · `redflag_daily` hard 旗 |

「教科书 vs 真实操控五偏差」(涨停真伪 · 利好出尽 · 业绩超预期反跌 · 治理 · 拉高出货)保留为读法,但「A 股 30%+ 假涨停 · 30%+ 利好出尽」两个数无出处,标待证;涨停真伪的分布在 limit-move / microstructure(PG 已算)。

## 9-24 当日复盘(PG `benchmark_quotes` 核 · 旧文两处错)

2024-09-24 上证开盘 2,770.8(**+0.79%**,旧文「开盘 +2%」错)· 收 2,863.1(+4.15% ✓)· 09-25 +1.16% · 09-26 +3.61% · 09-27 +2.88% · 09-30 +8.06%;旧文「若加仓 4 只 t1 平均 +5% · t5 +18% · 后续 5 涨停 · Stage 1 ~ 5」是编造情境(匿名真历史),删。复盘那天该写的是七问的账 + 一条 `missed_opportunity` 或 `chase_entry` 的反思,不是「政策驱动期早盘秒板必跟」这种规则句。

## 输出格式

```markdown
[Skill 05 · 当日复盘账]

daily_ledger:
  date: "YYYY-MM-DD"
  day_ledger: {council: "下注 3 · 持仓裁 5 · 议案终态 2/2", sentinel: "armed 2 · veto 1(overnight_announcement)", triggers: "fired 1 · 成交 1 · 未处置 0", slots: "am 收紧 1 · pm 议案 1", cards: "<n> 张"}
  plan_vs_actual: [{code: "<code name>", dir: "同", timing: "尾盘 vs 竞价", qty: "−40%"}]
  bias_check: [{kind: "chase_entry 疑似", evidence: "pre5 +18% · 距点火 1 日 · [PG:decisions@…]"}]
  reflection_entries: [{decision_id: "…", failure_pattern: "execution_gap", lesson_text: "<概念化教训 · 写清机制>", applicable_setup: {code: "…", stage: "…"}, confidence_1_10: 7, created_by: "user_manual"}]
  route: {scorecard: "周会 §2 五把尺", kill: "position-health", theme: "theme"}
  citations: ["[PG:decisions@<date>]", "[MCP:china-invest-holdings-read.list_trigger_ledger@<date>]", "[PG:exit_quality_daily@<date>]", "[KB:system-decision-lessons/INDEX.md]"]
```

## 历史决策对照(D8.4)

旧复盘任务 `decisions`(weekly monthly review 2 条 · 2026-05-22)停;现役 `weekly_review` 近 30 天 11 条;对照走 `query_reflections(code / stage / theme)`(默认只返 active 真教训)与 `query_unreflected_failures(days_back=…, group_by_cluster=True)`。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`day_ledger` · `plan_vs_actual` · `bias_check` · `reflection_entries` · `route`。
- 本方法特有的反方:① 七问里哪几问是「印象」不是读口?② 失败条目有没有塞进 `fundamental_signal_miss` 的出场类?③ `lesson_text` 是机制句还是「下次注意」?④ 「今日无偏见」的证据是什么?⑤ 有没有把复盘写成了评级或新的纪律?

## Dependencies

- spec:`weekly_review` §2 / §3 / §5 · `AGENT_IDENTITY` §4;时刻见 spec
- MCP:`query_decisions` / `list_trade_plans` / `list_trigger_ledger` / `query_pushed_cards` / `query_intraday` / `query_playbook_outcomes` / `query_unreflected_failures` / `record_reflection` / `query_reflections` / `record_execution`
- PG 表:`decisions` · `trade_plans` · `trigger_ledger` · `exit_quality_daily` · `playbook_outcomes` · `reflections`
- 知识库:`system-decision-lessons/INDEX.md`(系统性偏差镜子 · 周会 K7 沉淀)· `user_personal_decisions/`(用户真执行库 · 分开读)

## 读法锚点

- **七问各一个读口** · 账不是评级
- **失败归 12 值** · 出场四类单独格子 · 出场归因几乎空白优先补
- **反思写进 PG** · 不写「5 stages + git commit」
