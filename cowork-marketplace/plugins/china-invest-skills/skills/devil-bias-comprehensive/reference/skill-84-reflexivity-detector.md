> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 84 · A 股反身性 6 阶段

> 类型:挑战类

## 一句话定位

> Soros 反身性 6 阶段(不知 / 怀疑 / 验证 / 加速 / 狂热 / 崩溃)+ A 股政策驱动型特化 · 给当前阶段定位 + 反方挑战 · 不出 action。

## 输入契约

- `subject`(必需):查询主题(stock_code / theme)
- `subject_history_days`(可选 · 默认 180d)

## 输出契约

- `current_reflexivity_phase`:6 阶段之一
- `confidence`:1-10
- `phase_evidence`:阶段定位证据
- `next_phase_forecast`:下阶段预测 + trigger
- `position_value_feedback_loop`:股价 vs 基本面 反馈循环强度
- `disconfirming_evidence`:反方证据(若已狂热阶段)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻)
- `citations`:4 类标签
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**

## Soros 反身性公式

```
观点 → 行动 → 反馈到现实 → 修正观点 → 行动加强 → 反馈加强 → ...
反身性 = 自我强化的正反馈循环 · 终结于"无法继续支持的临界点"
```

## A 股反身性 6 阶段(政策驱动型特化)

> **阶段 ↔ 票级默认段位(背景不是结论 · 每阶段带 PG 读数 · 2026-09-05 复算)**:情绪五相只作背景读数(DEC-212 · 见规则 `readings.sentiment_phase_label`;环境档是顺势账的预算表、另一回事 · `env.gear_system_new_only` · DEC-283);反身性阶段是题材 / 线的读数,下表第二列是它翻成的票级默认段位,只是背景 —— 依据句写明来源线与日期,票级段位用本票读数确认或推翻(DEC-313);派发 / 待分流只看本线线状态(DEC-312),拥挤读数不定段、进仓位与止损:
>
> | 反身性阶段 | 票级默认段位(背景) | 同形状 PG 读数 |
> |---|---|---|
> | 1 不知 / 2 怀疑 | 线还没起:票级多答 `accumulate`(可下注,须写清为什么现在就是买点 · ≥2 条读数 · DEC-287 E-1);研究方向关系 `lead` 先手 | 人气榜 >100 的票 t20 +1.4% / 54.9%(n=270,529)—— 无人问津不等于买点 |
> | 3 验证 | `early_markup`(拉升早段 · 本轮有点火;距点火 / 离点火位是必答读数) | 首板 T+1 涨停率 17.5% · 跌停率 1.4%(limit-move 批 n=35,018) |
> | 4 加速 | 线发酵 ⇒ `early_markup` · 拥挤读数进仓位与止损;线高潮 ⇒ `unknown`(机器不替你定段) | 3 板 / 4 板 T+1 跌停率 9.3% / 11.9% · t20 −8.7% / −12.5%;近 30 日 >50% 后买入 t60 −11.1% / 31.7% |
> | 5 狂热 | 线高潮 / 分歧 ⇒ `unknown`;拥挤读数不定段,本线线状态两类同时成立 = 线待分流、次日仍成立 = 派发确认(段与动作见 `phase.line_state`) | 人气榜进 top 10 首日 t20 −14.0% / 25.5%(n=248);涨停潮顶次日集体跌停(商业航天 01-12 52 只 → 01-13 33 只) |
> | 6 崩溃 | 线退潮 ⇒ `unknown`(只印读数);本线派发确认(段与动作见 `phase.line_state`) | 龙头峰值后 −38%(中国卫星 2026-01-13 → 04-07) |
>
> 动作跟段走:<!-- rule:phase.must_answer_not_gate -->段位(主力周期哪一段)是必答判断,不是买入闸:自己答了 `distribute` 的票不新买(自洽核 · 对象的派发确认另是默认拦、先改判再买 · `gates.default_block_overridable`);`unknown` 必附 `unknown_kind` + `unknown_resolver`,`accumulate` 下注须写清为什么现在就是买点(≥2 条读数)。 庭对候选票的观察 / 否与票卡判断栏不答段位(DEC-327 A-3);执行官每笔买入(五行第 ② 行 `stock.cycle_phase` · `desk.buy_five_lines`)、持仓法庭每仓照旧必答。<!-- /rule:phase.must_answer_not_gate --> 持仓侧派发确认必出终态。本方法只定位阶段与读数,不出仓位。

### 阶段 1 · 不知(unaware)
- **特征**:政策刚出 / 题材未被市场识别 + 1-2 只异动
- **量化**:涨停 ≤2 只 + 雪球热度 <10 / 周
- **段**:线还没起 · 票级多答 `accumulate`(可下注,须写清为什么现在就是买点 · ≥2 条读数 · DEC-287 E-1;埋伏仓 1~4 周 alpha 为负是读数,不是闸);没点火的研究票挂 advisory 观察腿等点火

### 阶段 2 · 怀疑(skeptical)
- **特征**:少数人尝试 + 卖方研报开始关注
- **量化**:涨停 3-5 只 + 卖方研报 1-3 篇 + 雪球热度 10-30
- **段**:`accumulate` → 点火前;方向图论点武装点火触发器

### 阶段 3 · 验证(validation)
- **特征**:LHB 显示主力进场 + 政策细节落地
- **量化**:LHB 头部游资席位连续上 + 涨停 5-10 只 + 主流卖方研报跟进
- **段**:`early_markup` —— 拉升早段(本轮有点火 · 红旗干净 · 由裁决庭裁;段位规则见 `phase.must_answer_not_gate`)

### 阶段 4 · 加速(acceleration)
- **特征**:连板梯队成型 + 涨停股 ≥10 只
- **量化**:龙头 5+ 板 + 二线 3+ 板 + 涨停 ≥10 只 + 雪球热度 50+
- **段**:线发酵 ⇒ `early_markup`、线高潮 ⇒ `unknown`(机器不替你定段);拥挤读数(连板高度 / 炸板率 / 人气榜进前列)照印、不定段,进仓位与止损(DEC-312)· 持仓维持、兑现腿照挂;「防过早卖飞」的对偶是「首封一天比一天晚」的分歧读数

### 阶段 5 · 狂热(mania)
- **特征**:散户大量接力 + 涨停股 ≥30 只 + 抖音 / 央视密集报道
- **量化**:全民炒作 + 估值 95% 分位 + 卖方共识 EPS 同质化上调
- **段**:线高潮 / 分歧 ⇒ 票级默认 `unknown`;狂热是拥挤读数(进仓位与止损 · 不定段);派发看本线线状态(H 高度断层 · B 广度收缩过半 · L 亏钱效应 · M 昨停股今日亏钱 · 两类同时成立 = 线待分流 · 次日仍成立 = 派发确认 · DEC-312):派发确认的段与动作见 `phase.line_state`,持仓法庭段 A 出终态时 `evidence_tag='distribution'`(权重由庭出)
- **反身性公式**:股价上涨 → 散户加倍乐观 → 加买 → 股价继续涨(自我强化但脱离基本面)

### 阶段 6 · 崩溃(collapse)
- **特征**:主力退场 + 散户被套 + 题材死亡
- **量化**:涨停 <3 只 + 龙头连板被打开 + 板块指数破位
- **段**:线退潮 ⇒ 票级默认 `unknown`(只印读数);本线派发确认(段与动作见 `phase.line_state`);所属市场线派发确认 / 线待分流 ⇒ 不列主攻(DEC-313)

## 阶段切换 5 信号

1. **量价配合度**:量增价涨 = 加强 / 量缩价涨 = 减弱
2. **散户参与度**:雪球热搜 / 抖音财经 / 央视
3. **卖方共识**:研报覆盖 + 评级跳变
4. **资金链质量**:主力 vs 头部游资 vs 散户席位比例
5. **基本面支撑**:政策细则 + 业绩兑现度

任 3+ 信号同向加强 → 阶段加速;任 3+ 反向 → 阶段切换 / 崩溃

## D8.2 · MCP 反向数据

```
- mcp__china-invest-china-market__get_top_tier_list(date=today)
- mcp__china-invest-china-market__get_board_trade(date=today)
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=30)
- mcp__china-invest-china-market__get_main_capital_flow(<CODE>)
- mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)
- mcp__china-invest-china-market__get_consensus_eps(<CODE>)
- mcp__china-invest-query-intraday__query_hot_keywords()
- mcp__china-invest-query-intraday__query_hot_rank(<theme>)
- ~~mcp__china-invest-alt-data__get_cctv_finance_keywords~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()
- ~~mcp__china-invest-alt-data__get_douyin_finance_topics~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=4)   # 基本面 vs 股价
```

## D8.3 · 知识库引用

- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺):同类反身性案例
- `knowledge-base/policy-cases/`:政策驱动历史
- `knowledge-base/mental-models/`:Soros 反身性 + 凯恩斯选美
- `knowledge-base/tenbagger-genesis/INDEX.md`:真见顶 case

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · Soros 反身性公式 + A 股政策驱动 6 阶段(2026-05-09)

### A · Soros 反身性公式 hard-code

#### 公式

价格 ↔ 基本面 双向反馈:
- 价格上涨 → 引发 thesis 正向加强(故事变好)→ 更多人买 → 价格再涨
- 价格下跌 → 引发 thesis 负向加强(故事变坏)→ 更多人卖 → 价格再跌

→ **真心理**:股价不仅反映基本面 · 还反过来影响基本面(self-fulfilling prophecy)

### B · A 股政策驱动 6 阶段 hard-code(真核 Soros + A 股特化)

| 阶段 | 名称 | 真信号 | 真案例 |
|---|---|---|---|
| **1. unaware(不知)** | 政策刚出 · 市场未反应 | 散户搜索热度 < 50% 分位 / 量价无变化 | 2024-08 9-24 政策前 |
| **2. skeptical(怀疑)** | 部分资金试探 + 主流观望 | 龙头小幅上涨 + 主力试探 / 卖方观望 | 2024-09-初 政策预期升温 |
| **3. validation(验证)** | 政策落地 + 资金确认 | 主力大单流入 + 板块涨停股 ≥ 5 | 2024-09-24 当日 +4.15% |
| **4. acceleration(加速)** | 散户跟风 + 卖方一致看多 | 散户搜索热度 > 80% 分位 / 卖方共识 80% | 2024-09-24 收 2863 → 09-30 3336(+16.5% · 09-30 单日 +8.06% · PG) |
| **5. mania(狂热)** | 题材炒作 + 业绩脱离 | 二线 / 三线小盘股普涨 / PE > 100x 大量出现 | 创业板 09-30 +15.4% / 10-08 +17.3% 单日,09-23 → 10-08 +66.6%(PG) |
| **6. collapse(崩塌)** | 资金抽水 + 大盘暴跌 | 主力净流出 5d > -10% / 板块龙头连板梯队断 | 10-09 上证 −6.62% / 创业板 −10.59%;10-17 上证 3169(自 10-08 −9.2%)· 创业板 2033(−20.3%)(PG) |

→ **读法**:9-24 一轮从怀疑到崩塌用了 3 周(09-19 → 10-09 · PG),「约 1-3 周完成」只有这一个案例支撑,其他题材待证;切换 ≥3 信号命中就答段,不拿「再观察一周」当终态

### C · 5 切换信号 hard-code

| 信号 | 阈值 | 真核 |
|---|---|---|
| **1. 量价配合** | 量能 > 历史 30d 均值 +50% | 量价齐升 = 真上行 |
| **2. 散户参与度** | 雪球 / 抖音 / 央视搜索 80%+ 分位 | mania 阶段必到 |
| **3. 卖方共识** | 90%+ 卖方看多 | mania 阶段必到 · 反向信号(警惕顶部) |
| **4. 资金链质量** | 主力净流入 > 散户净流入(⚠️ 按单子大小分档的两侧净额恒为相反数,这一句只是「主力净流入为正」的同期事实,不单独说明「真主力」;真主力看席位与筹码) | validation 阶段必有 |
| **5. 基本面支撑** | 业绩对账 thesis · 是否真 |  acceleration / mania 阶段必查 |

### D · 真案例 · 9-24 政策驱动 6 阶段(✅ 真核)

#### 真情境

- **8 月底 - 9 月初(unaware)**:政策预期未出 · 上证 09-13 低 2704 · 09-23 收 2749(PG)· 量能 30d 均值
- **9-19(skeptical)**:美联储降息 50bp · 市场预期 A 股政策跟进 · 部分资金试探
- **9-24(validation)**:三部委记者会 · 当日 +4.15% · 主力 + 北向资金净流入(历史·北向 2024-08-19 退役·DEC-113)
- **9-25 至 9-30(acceleration)**:四个交易日 2863 → 3336(+16.5% · 09-30 单日 +8.06%);09-24 ~ 30 五日 +21.4%(PG · 指数没有「涨停」,旧「连续 5 涨停 · 当周 +12.81%」已订正)· 散户疯狂入场
- **10-08(mania)**:上证 +4.59% 收 3490 · 创业板 +17.3% 收 2550(09-23 起 +67%)(PG);「PE 200+ 普涨 · 卖方共识 95%」待证
- **10-09 起(collapse)**:10-09 上证 −6.62% / 创业板 −10.59%;10-17 上证 3169(自 10-08 峰 −9.2%)· 创业板 2033(−20.3%)(PG `benchmark_quotes`;旧「3358 → 3250 · 创业板 −10%」已订正)

→ **段语言**:这是全市场 / 线的阶段,不是票的段位(DEC-313):validation / acceleration 对应线启动 / 发酵(票级默认 `early_markup` · 本轮有点火);mania / collapse 对应线高潮 / 退潮(票级默认 `unknown`;派发看各线自己的线状态 · 段与动作见 `phase.line_state` · DEC-312);进 / 加 / 减 / 清由裁决庭与持仓法庭出,不在本文

### E · A 股反身性 4 大特化(跟美股不同)

| 特化 | 真核 | 真案例 |
|---|---|---|
| **政策驱动主导** | A 股 60-70% 反身性来自政策预期 · 美股是基本面 | 9-24 政策 / 中特估 / 注册制 |
| **散户主导加速** | A 股散户占 60%+ · acceleration / mania 阶段散户疯狂 | 9-27 全民炒股 |
| **题材炒作放大** | 二线 / 三线小盘跟涨 · 美股没这个现象 | 9-30 普涨 / 10-08 普跌 |
| **退潮快速** | A 股 collapse 比美股急 · 1-2 天完成 | 10-09 单日上证 −6.6% / 创业板 −10.6%(PG) |

### F · 防陷阱 4 大铁律

❌ **禁止**:
- mania 阶段进场(追高)
- collapse 阶段抄底("跌不动了")
- 不识别阶段切换(死守 acceleration thesis)
- 6 阶段重叠混淆(validation / acceleration 错判)

✅ **必做**:
- 阶段翻成 `cycle_phase` 并写 ≥2 条读数(表见文首)
- 阶段切换 ≥ 3 信号命中 = 必触发 Bayesian 更新(skill-81)
- 阶段 5 / 6 的持仓交持仓法庭段 A 答终态;阶段 1 / 2 没点火的票进方向图挂观察腿等点火(DEC-214 C-1);已点火的按本票读数答段(DEC-287 E-1)
- 旧「skeptical 进 · acceleration 加 7 成 · mania 减 5 成 · collapse 清」是仓位档,已剥(家在 AGENT_IDENTITY §5)

## 本方法的判断字段与反方问题

1. **明确反方判断**:current_reflexivity_phase 6 阶段之一(unaware / skeptical / validation / acceleration / mania / collapse · 不允许"也许")+ next_phase_forecast(下阶段 + 概率)+ `cycle_phase_counter`(四态 · 依据 ≥2 条)
2. **反方证据**(写到读数说完为止):每条含 5 信号之一的具体数据(量价配合 / 散户参与 / 卖方共识 / 资金链质量 / 基本面支撑)+ 数据来源 · 优先含股价 vs 基本面脱离度 + 同形状 PG 对照
3. **反方证伪条件**:一句机器可判 · 量化 · 明确"什么数据出现就推翻反方判断 · 让反身性持续 / 阶段重启"(如"30 天内政策再加码 + 龙头新一轮首板(不是连板)+ Q2 业绩超预期 +50% + 人气榜退出前 50 → mania 不进入 collapse")
4. **本方法特有的反方问题**:① 阶段 3 和 4 的边界:首封时刻是不是一天比一天晚(分歧读数比「第几板」更早)?② 「验证」的资金链是主力还是一日游派系(hot-money 批:游资在买不是理由)?③ 基本面支撑用的是 pe_ttm 还是 pe_static?④ 阶段 5 的持仓,段 A 的终态写了吗;⑤ 阶段 1 / 2 的票有没有被当成买点(埋伏仓 alpha 为负)

## 输出格式

```markdown
[Skill 84 · L1+L4 · A 股反身性 6 阶段]

---
challenge:
  skill: skill-84-reflexivity-detector
  subject: "AI 算力 / 688256 寒武纪"
  subject_history_days: 180

  current_reflexivity_phase: "5_mania"
  cycle_phase_counter: "unknown"  # 依据:人气榜第 1 [PG:hot_rank_daily];营业部席位 +50% / 头部游资 −30% [MCP:get_lhb_detail] —— 拥挤读数进仓位与止损、不定段;派发看本线线状态(DEC-312)
  confidence: 8

  phase_evidence:
    量价配合度: "量缩价涨 · 反身性减弱"
    散户参与度: "雪球热搜第 1 + 抖音 + 央视 = 极度狂热"
    卖方共识: "评级买入 25 / 增持 0 = 同质化"
    资金链质量: "营业部席位 +50% / 头部游资 -30% = 散户接力"
    基本面支撑: "Q1 业绩 +35% 但远低于股价 +85% 涨幅"
    phase_signals_count: 5/5 触发狂热

  next_phase_forecast:
    most_likely: "phase_6_collapse"
    triggers: "若主力 5d 净流出 +5 亿 + 龙头连板被打开 + 雪球热搜跌出 top 10 → 崩溃确认"
    probability: 65
    timeline: "1-3 周内"

  position_value_feedback_loop:
    strength: "强(自我强化 +85%)但脱离基本面"
    sustainability: "低 · 业绩 +35% << 股价 +85% · 不可持续"

  disconfirming_evidence:
    - "[PG:hot_keywords_daily@<date>] 寒武纪东财热搜第 1 = mania 顶部"
    - "[MCP:get_consensus_eps] 共识 EPS 同质化 = 信息已 priced in"
    - "[MCP:get_lhb_detail 30d] 营业部 +50% / 头部游资 -30% = 散户接力主力撤"
    - "[MCP:get_financial_metrics] Q1 业绩 +35% << 股价 +85%(基本面不支持)"
    - "[KB:narrative-cases AI compute] 5G 2019 / 区块链 2017 类似 mania 后崩溃 -50%+"

  falsification: "若 30 天内出现:① 政策再加码(国务院级 AI 战略 2026)+ ② 龙头新一轮连板 ≥5 板 + ③ Q2 业绩超预期 +50%+ + ④ 主力 5d 净流入 +20 亿+ → mania 阶段持续 / 不进入 collapse · 反身性公式重启"

  citations:
    - "[PG:hot_keywords_daily@<date>]"
    - "[MCP:get_consensus_eps 寒武纪]"
    - "[MCP:get_lhb_detail 30d]"
    - "[MCP:get_financial_metrics 4 季度]"
    - "[KB:narrative-cases 历史 mania → collapse 案例]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## ═══ Stage 2 · 反身性 6 阶段 ═══

**当前阶段**:5 mania(狂热)
- 5/5 信号触发 mania · 反身性强但脱离基本面
- 下阶段:phase_6 collapse 概率 65% · 1-3 周内
- **强反对**:拥挤读数(进仓位与止损 · 不定段)· 派发看本线线状态(段与动作见 `phase.line_state` · DEC-312)

---
```

## Dependencies + 真投资规则锚点

- 不出 action · 只挑战
- 6 阶段 hard-code · 不允许凭感觉判阶段
- 反身性公式核心:股价 vs 基本面 · 脱离 = 不可持续
- 不识别个人状态 · 永久禁止

