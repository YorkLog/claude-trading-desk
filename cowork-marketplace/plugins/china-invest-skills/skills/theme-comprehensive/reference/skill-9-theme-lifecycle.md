> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 9 · Theme Lifecycle · 题材生命周期 6 阶段

> 类型:数据类

## 一句话定位

> 判定题材当前所处的 6 阶段(萌芽 / 扩散 / 主升 / 分化 / 退潮 / 反复)+ 持续天数 + 关键量化指标 + 反方信号 + 历史案例对照 · 给本 cluster 的决策方法(skill-12 题材轮动 / skill-38 机会评估 D5+D6+D12 / skill-72 热点实时)与研判场提供线的生命周期输入(方向写它和这条线的关系 · 票级段位由庭按本票读数答 · DEC-313)· 不出 action。

## 输入契约

- `theme_name`(必需):题材名(中文 · 如"卫星通信" / "AI 算力" / "商业航天")
- `industry_code`(可选):对应板块代码(如 satellite_comm)
- `keywords`(可选):题材关键词列表(用于新闻热度抓取)
- `as_of_date`(可选):判定基准日(默认今日)

## 输出契约

- `current_stage`:6 阶段之一(1_seedling / 2_spreading / 3_main_rally / 4_differentiation / 5_decline / 6_rebound_or_zombie)
- `stage_duration_days`:当前阶段已持续天数
- `metrics`:6 维度量化指标(连板梯队 / 板块涨跌停比 / 5 日板块涨幅 / 板块净流入 / 龙头连板 / 政策事件)
- `historical_analogs`:对照历史相似题材案例(KB tenbagger-genesis / narrative-cases)
- `phase_duration_estimate`:基于历史预估当前阶段剩余时长 + 真涨幅空间
- `next_stage_warning`:下阶段切换信号
- `disconfirming_signals`:反方信号(写到读数说完)
- `confidence`:1-10 整数(口径见 AGENT_IDENTITY · 只落库不上卡)
- `citations`:4 类标签清单(MCP / KB / HIST / WebSearch)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算阶段 · 供决策类综合)

## 6 阶段定量阈值 hard-code

### 阶段 1 · 萌芽(seedling)

**特征**:个别公司 / 偶发新闻 / 散户少关注

| 维度 | 阈值 |
|---|---|
| 连板梯队 | 0-1 只 |
| 板块涨跌停比 | 涨停 <5 只 / 跌停股数比 ≥0.5 |
| 板块日均净流入 | <1 亿 |
| 政策事件 | 0 次或仅"远期预期" |
| 新闻热度 | <10 篇/周 |
| 散户参与 | 极少(雪球热度 <50)|
| 持续天数 | 数天-数月(可长可短)|

### 阶段 2 · 扩散(spreading)

**特征**:相关公司逐渐增加 / 题材开始被识别 / 部分游资关注

| 维度 | 阈值 |
|---|---|
| 连板梯队 | 2-4 只(分散 · 无明确龙头)|
| 板块涨跌停比 | 涨停 5-10 只 / 涨停占比 >5% |
| 板块日均净流入 | 1-3 亿(连续 3-5 天)|
| 政策事件 | 1-2 次(近期催化或行业新闻)|
| 新闻热度 | 10-50 篇/周 |
| 散户参与 | 少(雪球热度 50-200)|
| 持续天数 | 3-7 天 |

### 阶段 3 · 主升(main_rally)⭐ 核心机会

**特征**:龙头明确 / 连板梯队成型 / 主流资金接力 / 题材登上头版

| 维度 | 阈值 |
|---|---|
| 连板梯队 | 5-10 只(龙头 + 跟风梯队明确)|
| 板块涨跌停比 | 涨停 >10 只 / 涨停占比 >10% |
| 板块 5 日指数涨幅 | >15% |
| 板块日均净流入 | >3 亿(连续 3 天 +)|
| 龙头日均换手率 | >15% |
| 政策事件 | 核心催化已发生(政策落地 / 重大事件)+ 媒体大量报道 |
| 新闻热度 | >50 篇/周 |
| 散户参与 | 中-多(雪球热度 200-500)|
| 持续天数 | 5-15 天(典型 7-10 天)|

### 阶段 4 · 分化(differentiation)

**特征**:龙头继续涨 / 跟风分化(部分跌停)/ 资金集中度上升

| 维度 | 阈值 |
|---|---|
| 连板梯队 | 3-5 只(龙头继续 · 跟风减少)|
| 板块涨跌停比 | 涨停 + 跌停同时出现 / 比例 1:0.3-1:0.7 |
| 板块日均净流入 | 净流入下降 / 单股集中度上升(龙头流入 + 跟风流出)|
| 龙头连板天数 | ≥5 天 |
| 烂板增多 | 涨停后炸板率 >30% |
| 持续天数 | 3-7 天 |

**警示**:此阶段龙头的票级默认可能仍是 `early_markup`(skill-38 D6 龙头地位 ≥8);跟风票的段看本线线状态(写待分流 / 派发确认须引本线读数 · DEC-312)· 拥挤读数必答(进仓位与止损 · 不定段)

### 阶段 5 · 退潮(decline)

**特征**:龙头连板断 / 跟风普跌 / 资金净流出

| 维度 | 阈值 |
|---|---|
| 连板梯队 | 0-2 只(龙头断板)|
| 板块涨跌停比 | 跌停 > 涨停 · 比例 ≥1.5:1 |
| 板块日均净流出 | >2 亿(连续 2 天)|
| 龙头价格信号 | 跌停或大幅低开 |
| 持续天数 | 3-7 天 |

**警示**:线退潮(票级默认 `unknown` · 只印读数);本线派发确认(段与动作见 `phase.line_state`)· 持仓 kill 核对走 `position-health-comprehensive`(skill-41 资金曲线守护)· 段 A 出终态

### 阶段 6 · 反复(rebound_or_zombie)

**特征**:已退潮 + 偶发反弹 / 题材资金已弃 / 仅剩"故事"

| 维度 | 阈值 |
|---|---|
| 连板梯队 | 0-1 只(零星反弹)|
| 板块涨跌停比 | 涨跌相当或跌多 |
| 板块资金流 | 正负交替 · 月均净流出 |
| 龙头脱离前高 | -30% 以上 |
| 持续天数 | 数月-数年(僵尸状态)|

**警示**:此阶段不应进场(除非新政策催化重启周期)· skill-38 D12 催化剂评分应 ≤3

## 阶段 ↔ 票级默认段位(背景不是结论 · DEC-313)

六阶段是**线**(题材)的生命周期,不是票的段位,也不上移成方向的段位。下表是线 → 票的默认映射(与预裁机械段位同一套 · 见 `SKILL.md`「题材(线)生命周期 ↔ 票级默认段位」),依据句写明来源线与日期,判票级段位用本票读数确认或推翻;研究方向写它和这条线的关系(先手 / 共振 / 跟随补涨 / 脱节 / 独立行情 / 无市场线)。

| 阶段 | 线相位(显示词)→ 票级默认段位 | 说明 |
|---|---|---|
| 1 萌芽 · 2 扩散 | 线还没起 ⇒ 方向关系 `lead` 先手、票没点火不进庭;线启动 / 发酵 ⇒ `early_markup` | 没点火的研究票挂 advisory 观察腿等点火(埋伏仓 1~4 周 alpha 为负 · DEC-214);点火后按本票读数答段 |
| 3 主升 | 发酵 ⇒ `early_markup`;高潮 ⇒ `unknown`(高潮龙头必答读数 · 不再默认否决 · DEC-298) | 庭段 B 候选(在候选面裁四件事 · 票级段位 + 本线线状态) |
| 4 分化 | 分歧 ⇒ `unknown` | 拥挤读数(本票炸板 / 人气榜 / 融资 / 游资出口 / 户数)照印、进仓位与止损;派发看本线线状态(DEC-312) |
| 5 退潮 · 6 反复 | 退潮 ⇒ `unknown`(只印读数 · DEC-274);本线派发确认(`phase.line_state`) | 派发确认 ⇒ 持仓必出终态(段 A);买入侧动作见 `phase.line_state` |

线状态(DEC-312)优先于相位:线待分流 ⇒ `unknown` · 派发确认(`phase.line_state`)· 再吸筹 ⇒ `early_markup`。答单票时段位 + ≥2 条读数(线 / 市场读数写明量级与日期);答不出写 `unknown`,不许凑。首板日是点火不是派发。

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)         # 板块成分股
- mcp__china-invest-china-market__get_sector_rotation                       # 板块轮动数据
- mcp__china-invest-china-market__get_board_trade(date=today)               # 全市场涨跌停池
- mcp__china-invest-china-market__get_main_capital_flow(<INDUSTRY>)         # 板块资金流 30d
- mcp__china-invest-china-market__get_top_tier_list(date=today)             # 涨停梯队 + 龙头连板
- mcp__china-invest-china-market__get_theme_sentiment(<theme>, days=30)     # 题材热度 30d
- mcp__china-invest-china-market__classify_stage(<theme>)                   # 阶段辅助分类(参考)
- mcp__china-invest-query-intraday__query_hot_keywords                       # 雪球热度
- mcp__china-invest-query-intraday__query_hot_rank                       # 同花顺人气
- ~~mcp__china-invest-alt-data__get_cctv_finance_keywords~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)                     # 央视关键词(政策风向)
- mcp__china-invest-china-market__get_cls_telegraph(keywords=[<theme>], hours=168)  # 政策事件(快讯 + 外媒 · 库存档 · 上限 7 天)
- mcp__china-invest-china-market__get_cls_telegraph(keywords=[<theme>], hours=168)                     # 题材新闻 14d
```

## D8.3 · 知识库引用

- `knowledge-base/tenbagger-genesis/INDEX.md` 维度 8(题材)+ 维度 9(lifecycle 跨案例规律)
- `knowledge-base/tenbagger-genesis/case-XXX/lifecycle.md`(60 案例真核 6 阶段时长 + 真涨幅)
- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺)(题材历史案例)
- `knowledge-base/industries/<industry>/profile.md`(行业 lifecycle_stage 字段)
- `knowledge-base/data_freshness_windows.md`(题材数据时效窗口)

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:lifecycle_phase 6 阶段之一(萌芽 / 扩散 / 主升 / 分化 / 退潮 / 反复 · 每阶段量化阈值 hard-code · 不允许"中间态")+ 当前阶段持续天数 + 下阶段 trigger
2. **具体证据**:每条含 6 阶段量化阈值数据(如"萌芽:涨停 ≤3 只 + 雪球热搜 < 10/周" / "扩散:涨停 5-10 只 + LHB 头部游资 1-2 席 [MCP:get_lhb_detail]" / "主升:涨停 ≥10 只 + LHB 头部 ≥3 席 + 卖方研报 ≥5 篇 [MCP:get_research_reports]" / "分化:涨停从峰值降 50% + 龙头炸板首次" / "退潮:涨停 <5 只 + 主力 5d 净流出 +10 亿")+ 历史同阶段持续天数对照
3. **证伪条件**:一句机器可判 · 量化关键词必含 · 明确"什么数据出现就推翻 lifecycle_phase"(如"3 天内出现:① 阶段切换信号反向(主升期涨停股从 ≥10 → < 5)+ ② 下阶段 trigger 提前命中(分化期 → 退潮期切换)+ ③ 跟历史同阶段持续天数偏差 > 50% → lifecycle_phase 必须重审")
4. **本方法特有的反方问题**:候选阶段有两个时选的是哪一个、为什么(不许写中间态);60 案例对照是不是真读了 lifecycle.md 而不是印象;新闻热度 / 雪球热度阈值是不是过时(阈值是 2026-04 印象数,待用 `query_hot_rank` / alt-data 历史复算);阶段 4 分化与阶段 5 退潮的边界证据是什么;政策催化重置周期的判断有没有被「利好满屏」误导

## 历史案例真核对照流程(KB Wave 1 60 案例)

1. 调 `knowledge-base/tenbagger-genesis/INDEX.md` 维度 8(题材)+ 维度 9(lifecycle 规律)真匹配最相似 3 案例
2. 真读 `case-XXX/lifecycle.md` 真核 6 阶段时长 + 真涨幅
3. 当前题材对照判断:萌芽 vs 试探 vs 共识 vs 阶段顶 vs 真见顶
4. 输出 LLM 报告:"对照 case-002 中际旭创(2023-01 → 2025-09 · 18.7x · 6+1 阶段 · 两次阶段顶回撤 −40% / −39%)/ case-036 宁德时代(50x 跨周期)/ case-047 网宿(2013 同款)· 当前题材处于 X 阶段 · 距真见顶约 Y 月 + Z%"(阶段时长与涨幅一律抄 lifecycle.md 表,示例数字不是通则)

⚠️ 严禁凭训练数据描述题材阶段 · 必须真引案例 lifecycle.md。

## 工作流(Phase 1-3)

### Phase 1: 实时数据收集(D8.2)

- MCP 拉板块 30 天指数 + 涨跌停池 + 资金流 + 龙头连板 + 政策事件 + 新闻热度
- 雪球 / 同花顺 / 央视 替代数据补散户参与维度

### Phase 2: 阈值对照 + 历史案例匹配

- 6 维度量化指标对照 6 阶段阈值表 → 候选阶段(可能多个)
- KB tenbagger-genesis 维度 8/9 真匹配 3 案例 → 阶段 + 持续 + 涨幅参考
- 综合判定当前阶段 + 持续天数 + 置信度

### Phase 3: 反方信号 + 输出

- 列反方信号(可能让阶段判定推翻的量化条件)
- 输出 YAML + markdown 摘要 + 历史案例对照 + 下阶段切换警示

## 输出格式

```markdown
[Skill 9 · L1+L4+L5+L7 · ⏰ 阶段判定时效 24h · 6 阶段]

---
lifecycle:
  theme: "卫星通信"
  industry_code: "satellite_comm"
  as_of_date: "2026-04-29"

  current_stage: 4_differentiation     # 1_seedling / 2_spreading / 3_main_rally / 4_differentiation / 5_decline / 6_rebound_or_zombie
  stage_duration_days: 5
  confidence: 7
  color: 🟡

  metrics:
    limit_up_count_5d: 8
    limit_up_pct_5d: 0.08
    sector_index_5d_change: 0.12
    sector_net_inflow_5d_yuan: 25_000_000_000   # 250 亿
    leader_consecutive_limit_up: 6
    policy_events_30d: 2
    news_heat_weekly: 180
    xueqiu_hot_rank: 12

  historical_analogs:
    - case_id: "case-002"
      name: "中际旭创(光模块)"
      similar_dim: "题材主升 + 龙头连板 + 资金集中"
      stage_duration_history: "萌芽 1.5 月 +27% → 试探 2 月 +150% → 共识 2 月 +55% → 阶段顶 1 4 月 −40% → 二次共识 5 月 +97% → 阶段顶 2 4 月 −39% → 第二轮 12 月 +335%(读 lifecycle.md §9 表)"
      total_return: "18.7x(2023-01-13 → 2025-09-26 · 6+1 阶段)"
      reference: "[KB:tenbagger-genesis/case-002-300308-中际旭创-AI光模块/lifecycle.md]"
    - case_id: "case-036"
      name: "宁德时代(锂电)"
      similar_dim: "政策催化 + 主升 + 跨周期"
      stage_duration_history: "首轮主升 12 天 + 分化 8 天"
      total_return: "50x 跨周期"
      reference: "[KB:tenbagger-genesis/case-036-300750-宁德时代-锂电龙头/lifecycle.md]"
    - case_id: "case-047"
      name: "网宿科技(2013 移动互联)"
      similar_dim: "题材主升中段分化"
      stage_duration_history: "主升 9 天 + 分化 6 天 + 退潮 5 天"
      total_return: "8.2x"
      reference: "[KB:tenbagger-genesis/case-047-300017-网宿科技-CDN/lifecycle.md]"

  phase_duration_estimate: "对照 case-002/036/047(先对尺度:case-002 以月计)· 当前已 5 天分化 · 预估剩余分化 2-3 天 + 进退潮 5-7 天 · 龙头若不破连板 还有 +5-10% 空间(示例数)"

  disconfirming_signals:
    - "若涨停股数 3 日内回升到 >12 只 + 龙头继续连板 → 推翻分化 · 改回主升 3"
    - "若龙头跌停或大幅低开 + 跟风普跌 → 跳过分化 · 直接进退潮 5"
    - "若新政策催化(如频谱拍卖) → 重置周期 · 回 2 扩散"
    - "若雪球热度 >500 + 央视头版报道 → 阶段升级到狂热(超出 6 阶段框架)"

  next_stage_warning: "若龙头连板继续断 → 5 退潮(预期 2-3 天后)· 若资金流恢复 + 新催化 → 反弹回 3 主升"

  citations:
    - "[MCP:china-invest-china-market.get_top_tier_list@2026-04-29]"
    - "[MCP:china-invest-china-market.get_main_capital_flow@2026-04-29]"
    - "[MCP:china-invest-china-market.get_sector_rotation@2026-04-29]"
    - "[PG:hot_keywords_daily@2026-04-29]"
    - "[MCP:china-invest-china-market.get_cls_telegraph@2026-04-29]"
    - "[KB:tenbagger-genesis/case-002-300308-中际旭创-AI光模块/lifecycle.md]"
    - "[KB:tenbagger-genesis/case-036-300750-宁德时代-锂电龙头/lifecycle.md]"
    - "[KB:tenbagger-genesis/case-047-300017-网宿科技-CDN/lifecycle.md]"
    - "[KB:industries/]"
    - "[HIST:decisions thesis_statement~satellite_comm]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## 阶段判定:阶段 4 分化 · 持续 5 天 · 置信度 7/10 🟡

**核心证据**:
- 涨停股数从 14 只(3 日前)降到 8 只 · 跟风减弱
- 龙头 <*ST 示例标的> 连板 6 天 + 主力资金集中 · 典型分化(龙头继续 / 跟风分化)
- 板块 5 日涨幅 +12%(已超主升典型 +15% 临界)
- 雪球热度 180(主升中段水平)· 央视未头版

**对照历史**:case-002 中际旭创的阶段时长以月计(共识 2 月 → 阶段顶 4 月 · lifecycle.md §9),与本例的「天级」题材周期不是同一尺度 —— 对照时先对尺度,再对形状;当前已 5 天分化 · 预估剩余 2-3 天进退潮(本例印象数)。

**反方关注**:若龙头继续连板 + 涨停股回升 → 推翻分化 · 改回主升。

**下阶段警示**:5 退潮信号是龙头跌停 + 板块跌停 >2 倍涨停。
```

## Dependencies

- **MCP**:china-invest-china-market(板块 / 涨跌停 / 资金流 / 龙头) · china-invest-alt-data(替代数据) · china-invest-macro(政策) · china-invest-china-market cls 快讯(get_cls_telegraph)
- **PG 读口**:`query_decisions`(读历史)· `query_theme_index`(概念指数日线)· `query_limit_list_daily` · `query_hot_rank`
- **知识库**:tenbagger-genesis/(60 案例 · Wave 1 ship) + narrative-cases/ + industries/ + data_freshness_windows.md
- **配套方法**:本 cluster skill-12 题材轮动(共享 6 阶段框架)/ skill-10 龙头识别 / skill-72 热点实时 / skill-99 切换速度 / skill-38 D5+D6+D12 评分

## 真投资规则锚点

- **6 阶段框架是题材决策的骨架** · 萌芽-扩散是埋伏期 / 主升-分化是核心机会期 / 退潮-反复是规避期
- **量化阈值不允许凭感觉解读** · 6 维度指标必查真数据 + 对照阈值表
- **历史案例真核对照** · KB tenbagger-genesis 60 案例是题材阶段的研究层类比(季 / 年尺度 · 不进票级段位与买卖 · DEC-283 K4)· 不允许凭训练数据描述
- **数据类不出 action** · 阶段判定是线的生命周期输入 · 票级段位由庭按本票读数答(上表只给默认背景 · DEC-313);买卖由裁决庭裁
- **推送纪律不在本文**(卡归任务 · 红线 9 见任务 spec);本方法给完整证据 + 反方信号
