> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `daily-workflow-comprehensive`(入口已并入 `research-dialogue`)迁来;读法以 `research-dialogue/SKILL.md` §1 第 7 条「时点 → 家」表为准,本件只留时点特有的方法句。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 01 · 盘前(隔夜增量怎么翻成事实句 · 指路件)

> 类型:工作流类 · 指路件。**盘前的家是 `overnight_sentinel` spec**(§1 允许动作四类白名单 · §2 卖出预案 fail-open · §3 流程 · §4 收尾 = 卡一「今日预案」+ 三源冲突 + 仪表盘)与 `research-dialogue` skill §1-4(盘前情报快核 · 机械核对不点名 skill);机械面已做的是 `morning_backfill` · `sentinel_precheck`(`mechanical_precheck_daily` · 停牌 / 跳空 / kill 价格资金类 + 美股档位)· `overnight_opportunity_scan` · `regime_check` · `sentinel_card_guard`(卡面守卫 · 买入侧机械放行那一半随 DEC-338 退:哨兵只报隔夜事实增量,不放行、不否决)· `auction_trigger`(卡二)。本文只剩一句方法:**隔夜信息怎么翻成「增量事实 / 背景 / 失真」三类句子**,不产 `market_outlook`、不核预案、不重排序。

## 一句话定位

> 把昨夜到今早的跨市场读数按「读口 → 什么算增量事实 → 去向」摆成一张表,标出哪些已被预核包核过、哪些只是背景、哪些是传导失真;9-24 那种政策日按 PG 核过的路径写。

## 输入契约

- `date`(必需)· `holdings` / `plans`(可选 · `plans` = 持仓的卖出预案 · 缺则 `list_active_holdings` / `list_trade_plans(status='born')` 现查)
- `overnight_paste`(可选):用户粘贴的夜间新闻

## 输出契约(判断字段)

- `overnight_facts`:美股三指 / 纳指期货 / A50 / 港股早盘 / 商品 / 美元 · 美债 读数各一行(带读口与时点)
- `precheck_seen`:预核包已核的三类(停牌 / 跳空 / kill 价格资金类)与美股档位照抄 `verdict`,不重核
- `increment_vs_background`:每条读数标「增量事实(进哨兵四类白名单核对)/ 背景(只上卡面)/ 失真(见下)」
- `distortion_check`:传导失真三问的答案
- `route`:哪些去哨兵 spec §1 动作、哪些去 `research-dialogue` §1-4、哪些是 cross-market / commodity-futures / hot-money 的活
- 不出 outlook / 放行 / 否决 / 重排 / 权重

## 跨市场读口表(方法论 · 只写读口与「什么算增量事实」,不写同向概率)

| 链条 | 读口 | 什么算增量事实 | 去向 |
|---|---|---|---|
| 美股三指 / 纳指期货 → 映射个股 | `get_us_stock_daily`(指数 + 关键映射股)· 预核包美股档位 | 哨兵 spec §1 第 4 条:市场级只印冲击读数、不拦任何腿(DEC-277 ③′);个股映射 = **方向 β**(半导体对费城半导体 · 其余对 worst · 滚动 60 日 · 回落 0.25 · 2026-08-19 实测按 β=1 预测跳空 4 / 4 全错)· 竞价腿预期开盘落到自己带外才是预案层的事(`shift_anchor`) | 哨兵 §1 · 传导规律归 cross-market |
| 港股早盘 → AH 同标 | `get_hk_stock_daily` · AH 溢价 `get_ah_premium` | 同标的 H 股大幅异动 = 该票的增量事实;板块级涨跌 = 背景 | cross-market skill-34 |
| 隔夜商品(LME / COMEX / NYMEX)→ 周期链上游 | `get_global_futures_spot(keyword)` | 方向内持仓 / 预案所在链的上游价格跳变 = 链上游读数;其余背景 | commodity-futures skill-104 |
| 美元 / 美债 10Y | `get_fred_series` · 今日日程联网查官方页(标源) | 背景;只有当日有 FOMC / 数据发布才作「今日风险事项」一行 | macro-info · cross-market skill-37 |
| 中概股 → 港股 / A 股映射 | `get_us_stock_daily`(映射股) | 同一公司 ADR / H 股 = 个股自身传导(spec 允许平移锚);概念映射 = 背景 | cross-market |
| 隔夜公告 / 快讯 | `search_announcement(code, days=1)` · `get_cls_telegraph(hours=…)` 隔夜段 | 四类白名单里的 `overnight_announcement` 由哨兵按 exclude 词核;`llm_required` 行才需要语义判读 | 哨兵 §1 第 2 条 |
| 集合竞价 | `get_auction_snapshot` · `get_auction_cancel_rate` | 撤单率与竞价结构读法在 microstructure;执行窗前最后一步是 0-LLM 竞价扳机(卡二),不是本文 | microstructure skill-80 · 扳机 |
| 昨日龙虎榜 | 证据包资金段(收盘后已解读)· `get_lhb_detail` | 席位语境只作事实记录与 kill 核对素材,不是入场依据;「余热四档」在 hot-money | hot-money skill-11 / 66 |

旧表里的「纳指 −1.5% → 科技板块 60% 跟跌 · 港股 70% · 大宗 50% · 中概 30% 同向概率」无出处,删;要传导系数只认预核包与 cross-market 的复算。

## 传导失真三问(方法 · 保留)

1. **美股大涨 + A 股早盘弱**:先查国内独有事实(政策 / 资金面 / 节前 / 公告),再写「失真 · 国内因素待查」,不线性外推。
2. **港股大涨 + A 股早盘平**:先查是港股先行反弹还是南向 / 汇率驱动(`get_southbound_flow`),标「传导未跟上」。
3. **全球大宗大涨 + A 股周期股弱**:先查个股风险与去库存(公告 / 库存联网),标「链上游涨 · 中游未传导」。
失真时结论只写「传导失真 · data_gap(点名缺的源 · DEC-287 E-4)」,不改任何预案;预案层动作只有哨兵 spec §1 的四种。

## 9-24 政策日路径(PG `benchmark_quotes` 上证 000001 · 2026-09-06 核 · 旧文三处错)

| 日 | 开 | 收 | 日涨 | 旧文错处 |
|---|---|---|---|---|
| 2024-09-23 | 2,735.4 | 2,748.9 | +0.44% | 「−0.06%」错 |
| 2024-09-24 | 2,770.8 | 2,863.1 | **+4.15%** | 「低开 → 早盘冲高」错:开盘 +0.79% 高开 |
| 09-25 / 09-26 / 09-27 | — | 2,896.3 / 3,001.0 / 3,087.5 | +1.16 / +3.61 / +2.88% | — |
| 2024-09-30 | 3,194.7 | 3,336.5 | **+8.06%** | — |
| 2024-10-08 | **3,674.4** | 3,489.8 | +4.59% | 「累计 +27% 至 3,674 点」:3,674 是 10-08 开盘价,09-23 收 → 10-08 收 +26.9% |
| 2024-10-09 | 3,427.2 | 3,258.9 | −6.62% | — |

读法:政策日是市场级事实,进卡一「隔夜」一句与 `risk_flags`,不改单张预案(白名单只对个股自身事实);「晨会必升级 outlook → 持仓全 hold / add · 政策窗口积极加仓不允许等回调」是动作句,已删 —— 夜里不出买单,买入由白天执行官在程序底线之内按盘面当场定(DEC-283 · DEC-338)。

## 输出格式

```markdown
[Skill 01 · 盘前增量事实]

premarket_facts:
  date: "YYYY-MM-DD"
  overnight_facts: [{item: "纳指", value: "−1.2%", source: "[MCP:get_us_stock_daily@…]", kind: "背景"}, {item: "<code name> ADR", value: "−6%", kind: "增量事实 · 个股自身传导 · 哨兵 shift_anchor 范围"}]
  precheck_seen: {suspend: "clear", gap: "hit:<code>", kill_price: "clear", us_shock_tier: "none"}   # 照抄 mechanical_precheck_daily
  distortion_check: {q1: "…", q2: "…", q3: "…"}
  route: {sentinel_sec1: ["<code> shift_anchor"], dialogue_sec1_4: ["…"], other_cluster: ["商品 → commodity-futures"]}
  citations: ["[PG:mechanical_precheck_daily@<date>]", "[MCP:china-invest-us-market.get_us_stock_daily@<date>]", "[终稿:overnight_sentinel-<date>-final.md]", "[KB:cross-mapping/INDEX.md]"]
```

## 历史决策对照(D8.4)

旧盘前任务的 `decisions`(morning strategy 6 条 · midmorning strategy 6 条 · 2026-05-22 ~ 25;morning position review 86 条 · 至 2026-07-31)全部停在 v4 切换日前,不作对照;现役对照走 `query_decisions(task_id='overnight_sentinel' / 'daily_council', days_back=…)`。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`overnight_facts` · `precheck_seen` · `increment_vs_background` · `distortion_check` · `route`。
- 本方法特有的反方:① 这条「增量事实」是个股自身的还是市场级的?市场级只印读数、不拦也不否决;② 美股映射用了 β=1 吗(4 / 4 全错的那种)?③ 预核包已核的三类有没有被你重核一遍?④ 政策日路径引的是收盘还是开盘价?

## Dependencies

- spec / INSTRUCTIONS:`overnight_sentinel` §1 ~ §4 · `research-dialogue` §1-4;时刻与档位阈值见 spec 与 `SYSTEM_NOW` §2
- MCP:`get_us_stock_daily` / `get_hk_stock_daily` / `get_ah_premium` / `get_global_futures_spot` / `get_fred_series` / `search_announcement` / `get_cls_telegraph` / `get_auction_snapshot` / `list_trade_plans` / `list_active_holdings`
- PG 表:`mechanical_precheck_daily` · `benchmark_quotes`
- 知识库:`cross-mapping/INDEX.md`(映射对子)· `data_freshness_windows.md`(时效事实)

## 读法锚点

- **盘前的家是哨兵 spec** · 本文只翻事实,不核预案不产 outlook
- **增量事实 vs 背景 vs 失真** 三类句子 · 个股自身才进白名单
- **数字按 PG 写** · 9-24 用收盘对收盘
