> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `daily-workflow-comprehensive`(入口已并入 `research-dialogue`)迁来;读法以 `research-dialogue/SKILL.md` §1 第 7 条「时点 → 家」表为准,本件只留时点特有的方法句。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 03 · 盘后(事实复盘清单 · 指路件)

> 类型:工作流类 · 指路件。**盘后的家是夜链三件**:证据包(七段 + 逐票深页 + 方向内点火榜 + 今日点火共振 · 收盘后机械产)→ `mainline_review` spec(研判场 · 每晚主攻 ≤3 · 方向内最强 1 ~ 2 只必答 · 零裁决权)→ `daily_council` spec(段 A 持仓法庭 = 卖出裁决 + 每仓明日剧本 · 段 B 机会法庭 = 买入裁决 + 收尾作战计划 · 段 C 行政 + 当日指令复盘 · 白天作战台两场按作战计划执行 · DEC-283);机械面已做的是 `plan_eod_sweep` · `opportunity_audit`(机会捕获对账 · 随机基线)· `payoff_ledger` · `exit_quality` · `redflag_daily_job`(15 旗)· `sector_state_job`(雷达四态)· `night_readiness` · `evening_delta_pack`。用户的盘后对话面 = `research-dialogue` §1-5(讨论不出 buy)。旧文的「LHB 黄金窗口 / 接力链 / 次日观察清单 / 持仓 next_day_action」四件全部有家:LHB 解读 = 证据包资金段 + hot-money;接力 = limit-move;次日候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗(D6) ∪ 强概念 · 大涨不封板(DEC-300);持仓动作 = 段 A。本文只剩一句方法:**用户盘后问的每类问题,事实已经在哪一页、缺什么**。

## 一句话定位

> 把「今天怎么样 / 明天谁接力 / 我的持仓怎么办 / 错过了什么 / 卖得对不对」翻成「已经在哪张终稿 / 哪个机械面 / 哪个读口」的指路句,加一行收盘事实;不产 `next_day_watchlist` / `lhb_relay_chain` / `holdings_diagnosis` / 优先级 1 ~ 5。

## 输入契约

- `date`(必需)· `question`(可选:用户原话)· `holdings`(可选 · 缺则 `list_active_holdings`)

## 输出契约(判断字段)

- `fact_review`:大盘 / 主线 / 持仓三行收盘事实(带读口与时点)
- `where_it_lives`:每类问题 → 终稿 / 机械面 / 读口(下表)
- `gaps`:机械面缺位(如证据包某段 `DEP_MISSING` · 研判场一行退)
- `route`:归 theme / hot-money / limit-move / position-health / 段 A / 段 B 的各一句
- 不出候选清单 / 接力名单 / 持仓动作 / 优先级

## 盘后问题 → 已在哪(方法论 · 指路表)

| 用户会问 | 已在哪 | 读口 | 本文写什么 |
|---|---|---|---|
| 今天大盘 / 板块怎么样 | 证据包「市场与方向」段 · `sector_state_job` 雷达四态 · `regime_context` | `query_regime_context` · `query_industry_flow(days_back=1)` · `query_concept_flow` · `query_limit_daily`(涨停 / 炸板家数) | 收盘事实一句(指数 · 涨停 / 炸板 · 雷达翻转) |
| 主线 / 题材是确认还是退潮 | 研判场终稿 `mainline_review-<庭日>-final.md`(每链主导环节 · 生命周期 · 与市场线的关系〔带日期〕· 主攻 ≤3 条缝合主线 · DEC-289 P1 / P2 · DEC-313)· 线状态 = 主线页「机器判线状态」· 方向页方向级读数 | `query_active_directions(summary=true)` · 终稿 | 指路;题材生命周期与切换速度归 theme |
| 今天龙虎榜谁在买 | 证据包资金段(已解读)· `query_lhb_list` / `query_lhb_inst_detail` | 同左 · `get_lhb_detail` | 事实一行;席位 / 抱团 / 接力归 hot-money;「黄金窗口」只是 `data_freshness_windows.md` §1 的时效事实 |
| 明天谁能接力 / 次日候选 | 方向内点火榜 + 今日点火共振(证据包两页 · D6)· 研判场「方向内最强」· 庭段 B 裁 | 证据包 · `query_t1_qualifier` · `query_limit_list_daily` | **不产 next_day_watchlist**;方向外点火票上桌名单外的只进新簇线索(`ignition_cluster_leads` · 上桌成员与市场主线龙头 / 卡位票照样进候选面 · DEC-227 / DEC-233) |
| 我的持仓明天怎么办 | 段 A(每仓先答段 · S1 ~ S6)· 证据包持仓页四段 · `kill_materialize` advisory 腿 · `kill_precheck` | `list_holding_theses` · `list_trigger_ledger` · 庭终稿 | **不产 next_day_action**;只列持仓页事实 + kill 预核 `verdict` |
| 今天错过了什么 | `opportunity_audit`(承诺窗 top movers 三问 + 五类归因 + 随机基线) | `query_intraday(task_id='opportunity_audit')` | 去重只数 · 对着随机基线念(周会 §2 口径) |
| 今天卖得对不对 | `exit_quality`(`exit_quality_daily` · 回吐 / 捕获比)· `playbook_outcomes` 反事实 | `query_playbook_outcomes(days_back=1)` | 事实一行;评判在周会五把尺 |
| 今天推了哪些卡 · 成交了什么 | `query_pushed_cards` · 指令账成交行(`query_battle_plan` · DEC-332 起机器记) | 同左 | 对账一行 |

## 归属指路(旧文里的方法段各自的家)

| 旧段 | 家 / 处置 |
|---|---|
| 「LHB 黄金窗口 hard-code(发布 → 初步解读 → 抱团识别 → 接力链构建)· 真 alpha 来源 · 跟散户错位」 | 时效事实在 `data_freshness_windows.md` §1;解读方法在 hot-money skill-11 / 65 / 66;夜链不按这段排(研判场 / 庭是事件驱动,时刻见 spec) |
| 席位换牌照(同营业部多账户 · 跨营业部抱团 · 机构 + 游资共振「t20 +3.5%」) | hot-money skill-66(真假抱团 5 维)· skill-68;「拉萨天团 2024 前 5」已在 skill-11 核过;「t20 +3.5% 真共识」「t1 60% / t20 35%」无出处,不引 |
| 案例「北方长龙 61 次操纵 · 罚款数千万」 | 系统内无核记录;监管案例走 governance-risk(`search_announcement` / 证监会公告现查),本文删 |
| 接力档胜率表(首板 t1 50 ~ 60% · 2 ~ 3 板 45 ~ 55% · N 连板 30 ~ 40%) | limit-move skill-100 / skill-67(接力读数已按 PG `limit_list_daily` 复算,带 n);本文不复述数字 |
| 持仓深度诊断 `next_day_action` | 段 A 卖出裁决 + 每仓明日剧本(白天执行官按剧本条款卖 · DEC-283);kill 证据归 position-health |

## 输出格式

```markdown
[Skill 03 · 盘后事实清单]

postmarket_facts:
  date: "YYYY-MM-DD"
  fact_review: {market: "上证 <±%> · 涨停 <n> / 炸板 <m> · 雷达翻转 <k>", mainline: "主攻 <3 条 key> · 研判场 <DONE / 一行退>", holdings: "<code name> <±%> · kill 预核 <verdict>"}
  where_it_lives: [{q: "明天谁接力", at: "证据包·方向内点火榜 + 今日点火共振", reader: "query_t1_qualifier"}, ...]
  gaps: ["证据包资金段 DEP_MISSING", "研判场 links=2/3"]
  route: {theme: "…", hot_money: "…", limit_move: "…", seg_A: "持仓动作在段 A", seg_B: "买入在段 B"}
  citations: ["[终稿:mainline_review-<庭日>-final.md]", "[PG:evidence_pack_daily@<date>]", "[MCP:china-invest-query-intraday.query_limit_daily@<date>]", "[KB:data_freshness_windows.md §1]"]
```

## 历史决策对照(D8.4)

旧盘后任务 `decisions`(postclose review 4 条 · 2026-05-25;lhb eod decode 58 条 · 至 2026-07-31)停在 v4 切换日前;现役对照走 `query_decisions(task_id='daily_council', days_back=…)`(近 30 天 131 条)与研判场终稿;会话里临时 SQL 算的数不作依据(DEC-309)。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`fact_review` · `where_it_lives` · `gaps` · `route`。
- 本方法特有的反方:① 你写的「次日候选」是不是把研判场 / 段 B 的活抢了?② 龙虎榜那一行引的是证据包资金段还是你的临时解读?③ 「错过了什么」念的是去重只数还是行次?④ 缺位写进 `gaps` 了还是被「大致正常」盖过去了?

## Dependencies

- spec:`mainline_review` §1 ~ §3 · `daily_council` §1 ~ §3 · 证据包页目录见 `docs/MAP-DATA.md`;时刻见 spec
- MCP:`query_regime_context` / `query_industry_flow` / `query_concept_flow` / `query_limit_daily` / `query_limit_list_daily` / `query_active_directions` / `query_lhb_list` / `query_lhb_inst_detail` / `query_t1_qualifier` / `query_intraday` / `query_playbook_outcomes` / `query_pushed_cards` / `list_holding_theses` / `list_trigger_ledger`
- PG 表:`evidence_pack_daily` · `exit_quality_daily` · `playbook_outcomes`
- 知识库:`data_freshness_windows.md`(§1 LHB 时效)· `system-decision-lessons/INDEX.md`

## 读法锚点

- **盘后的家是证据包 → 研判场 → 庭** · 本文只指路 + 一行事实
- **候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗 ∪ 强概念 · 大涨不封板(DEC-300)** · 不产接力名单
- **持仓动作只在段 A** · 本文只列 kill 预核
