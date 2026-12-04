> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `daily-workflow-comprehensive`(入口已并入 `research-dialogue`)迁来;读法以 `research-dialogue/SKILL.md` §1 第 7 条「时点 → 家」表为准,本件只留时点特有的方法句。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 02 · 盘中(异动归因三步 · 指路件)

> 类型:工作流类 · 指路件。**盘中的家是两处**:`endgame_plan` spec(上午场 / 下午场 · 执行官权限:程序底线之内全权 · 买入五行必答 · 被叫醒不买也记 · 卖出照持仓剧本 · 一天的节奏 · 🔴 DEC-303 的两层照旧:数据提醒看谁(读数池 · 线事件 · 回封事件)· 筹码与资金意图决定买谁(`intent`)· DEC-283 · DEC-338)与 `intraday-ops-desk` skill(§2 状态类强制现查 · §3 三类问题三答法 · §4 三步法 · §5 成交由机器记与应急更正 · §6 边界);机械面已做的是 `trigger_scan` / `event_sentinel`(5 分钟 · 预案条件与急动 → `event_inbox` / 卖出执行卡)· `intraday_readiness`(就绪包)· `unexecuted_exec_reminder` · `close_trigger`(卡三)· `plan_eod_sweep`。旧「§0.6 五升级条件 · 哨兵 / 升级双模式 · 完整 OODA」的规则件已归档(`_shared/_archive/INTRADAY_CATALYST_ROUND_SPEC.md`),本文不再复述任何升级条件。本文只剩一句方法:**一只票盘中异动怎么在四个读口上归因,并答「触不触 kill / 保护位」**。

## 一句话定位

> 异动 = 先归因(行情 · 资金 · 公告 · 板块)再答一句「触没触 thesis kill / 保护位 / 预案腿」,然后把问题送到作战台三答法或执行官(持仓对照剧本条款 · 买入按盘面与读法);盘口五维、尾盘博弈、对敲窗口不在本文,归 microstructure / limit-move。

## 输入契约

- `codes`(必需):异动票;`trigger_source`(可选):用户一句 / 事件卡 / 急动行

## 输出契约(判断字段)

- `attribution`:四读口各一行(涨跌与量比 · 主力 / 超大单方向 · 当日公告 / 快讯 · 板块与方向内一致性)→ 归因一句(带时点)
- `kill_touch`:是否触及 `holding_thesis` kill 条件 / `position_guard` 保护位 / 预案腿触发价(`list_holding_theses` · `list_trigger_ledger(code)` · `list_trade_plans(code)`)· 只答是否触及与差多少,不裁动作
- `route`:执行类 → 作战台 §3-1(你这张指令 / 持仓卖出腿的参数)· 异动类 → 作战台 §3-2 · 新机会类 → 作战台 §3-3(红旗 + 点火资格 + 段快核 · 读法见 `shortterm-playbook-comprehensive`)· 持仓剧本卖出条款命中 → 执行官(卖出指令 / 上移止损);买入由执行官在程序底线之内按盘面定(DEC-338)
- `data_face`:哪个读口缺位(如 5 分钟读数表最新行不在)
- 不出 per_stock_action / 升级判定 / 权重 / outlook

## 异动归因三步(方法 · 保留)

| 步 | 读口 | 写什么 |
|---|---|---|
| ① 价与量 | `get_realtime_quote_extended(code)`(name 真核 · 涨跌 · 量比 · 距涨跌停)· `query_intraday_path` / 读数表 `intraday_readings_5min` 最新行(`vwap_rel` · `big_net_5m` · `seal_ratio` 等 · 列名见 `endgame_plan` §2.2 第 1 步) | 「X 时段 +a% · 量比 b · 相对 vwap c」一句 |
| ② 资金 | `get_main_capital_flow(code)` / `query_individual_capital_flow` · 超大单方向 | 主动买卖方向一句;主力(超大 + 大单)净额的方向与持续天数一句;🔴 中小单净额 ≡ −主力净额(按单子大小分档的净额两侧恒等 · 2026-10-20 现查 5,213 只 0 例外)⇒「超大单净流出 + 中单净流入」是同一个数的两面、不是「主力出货散户接盘」两条证据 · 分量化 / 散户读快审包 money 段的盘中量化活跃度与画像 · 数字读法在 microstructure |
| ③ 事件 | `search_announcement(code, days=1)` · `get_cls_telegraph(keywords, hours=…)` · `query_event_inbox()` 当日行 | 有公告 / 快讯 = 事件驱动;无 = 板块驱动或资金驱动 |
| ④ 板块与方向 | `get_board_trade` / `get_sector_rotation` · `query_active_directions(summary=true)` · 就绪包「方向内今日点火」 | 在不在 active 方向内 · 板块是否同步;方向外的点火票只进新簇线索(D6) |

归因一句的形状:「<code name> <时段> +a%(量比 b)· 资金 <方向> · 事件 <有 / 无 + 一句> · 板块 <同步 / 独立> · 方向 <内 / 外>」。答完 `kill_touch` 就把问题送 `route`;**盘中 LLM 判断只有作战台两场执行官**(DEC-283),本文不是第三个判断面。

## 归属指路(旧文里的方法段各自的家)

| 旧段 | 家 |
|---|---|
| 盘中诱多五维(早盘急拉 · 量价背离 · 大单结构 · 板块联动 · 撤单率) | microstructure skill-80(集合竞价撤单率 · PG 已算)· skill-85(大单分级)· limit-move skill-21(封单结构) |
| 尾盘微观博弈(尾盘 10 分钟 · 集合竞价 · 量缩涨停 = 假) | microstructure skill-86(尾盘博弈 · PG 已算)· 执行归 `close_trigger` 扳机 |
| 主力对敲窗口(早盘 / 盘中 / 尾盘) | microstructure skill-85 |
| 「盘后段衔接 endgame 兑现窗复核 · pm 槽只判四件」 | `endgame_plan` spec(下午场持仓对照剧本 · 兑现位复核 · 14:30 尾盘窗) |
| 「主线题材切换 · 涨停板梯队」 | theme-comprehensive(切换速度)· limit-move(梯队 · 最高板) |
| 案例「何某某封涨停 · 撤单率 80%」 | 无出处,删;撤单率读数与分布在 microstructure |
| 案例「闻泰 2024-11-07 尾盘 +9.7%(⚠️ 数字纠正:不是涨停)」 | **案例本身伪**:PG `daily_quotes` 600745 2024-11-07 开 44.05 / 高 44.48 / 收 43.82 · 日 −0.81% · 收对开 −0.52%;前一日 11-06 −2.26%、后一日 11-08 +3.70%,四日内无 +9.7% 的日子。带「纠正」标记的数再核一次(6j 新招),删 |

## 输出格式

```markdown
[Skill 02 · 盘中异动归因]

intraday_attribution:
  code: "<code name>" · ts: "<HH 时段 · 不写钟点>"
  attribution: {px: "+a% · 量比 b · vwap_rel c", capital: "超大单净 +x 万 · 主动买", event: "无公告 · 快讯 <一句>", sector: "板块同步 · active 方向 <key> 内"}
  kill_touch: {thesis_kill: "未触(条件 <…> · 距 x%)", position_guard: "距保护位 y%", plan_leg: "持仓卖出腿触发价 z · 距 w%"}
  route: "异动类 → 作战台 §3-2;若持仓 kill / 剧本卖出条款触及 → 执行官(卖出指令 / 上移止损 / 撤自己未成交的指令)"
  data_face: ["读数表最新行 ts=<…>", "capital_flow 缺位 → 只写价与量"]
  citations: ["[MCP:china-invest-china-market.get_realtime_quote_extended@<ts>]", "[PG:intraday_readings_5min@<ts>]", "[终稿:endgame_plan-<date>-am-final.md]"]
```

## 历史决策对照(D8.4)

旧盘中任务 `decisions`(`intraday_*` 系列)在库里没有独立 task_id 行;现役盘中判断只有 `endgame_plan_am` / `endgame_plan`(近 30 天 14 条)与作战台 `user_dialogue`(7 条);对照走 `query_decisions(task_id='endgame_plan', days_back=…)`,周会 §3 有盘中动作记分卡。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`attribution` · `kill_touch` · `route` · `data_face`。
- 本方法特有的反方:① 归因用的是当日读口还是昨夜印象?② 「触及 kill」引的是 thesis 里的条件原文还是你的转述?③ 这条「异动」是不是机械哨兵已经推过卡(`query_pushed_cards`)?④ 有没有把归因写成了动作(升级 / 加仓 / 撤腿)?

## Dependencies

- spec / INSTRUCTIONS:`endgame_plan` §1 ~ §5 · `intraday-ops-desk` §2 ~ §5;时刻与执行官权限细则见 spec
- MCP:`get_realtime_quote_extended` / `get_main_capital_flow` / `query_individual_capital_flow` / `search_announcement` / `get_cls_telegraph` / `get_board_trade` / `get_sector_rotation` / `query_active_directions` / `query_event_inbox` / `list_holding_theses` / `list_trigger_ledger` / `list_trade_plans` / `query_pushed_cards`
- PG 表:`intraday_readings_5min` · `event_inbox` · `trigger_ledger` · `trade_plans`
- 知识库:`system-decision-lessons/INDEX.md`(同型盘中追高教训 · 2026_07_12_002326 条)

## 读法锚点

- **归因四读口 + 一句 kill_touch** · 然后送作战台三答法 / 执行官,不当第三个判断面
- **盘口 / 尾盘 / 对敲读法在 microstructure** · 本文不复述阈值
- **案例按 PG 核** · 闻泰那条是伪案例
