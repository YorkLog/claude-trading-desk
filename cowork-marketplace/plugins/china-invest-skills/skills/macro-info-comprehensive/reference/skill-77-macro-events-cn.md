> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 77 · 中国宏观事件分析(政策 / 数据 / 会议 / 国际事件的事实层)

> 类型:数据类 · 宿主:研判场每链「证据增量」与周会周末扫底的政策 WebSearch(命中 active 方向显式标关联 · 不 fast_track 不出 buy)· 哨兵 `llm_required` 政策类判读 · `event_inbox` `policy_urgent` 行 · 用户对话(略);政策周期 alpha 的题材判断归 `theme-comprehensive`(skill-98 中字头)。

## 一句话定位

> 中国宏观事件(货币 / 行业政策 / 经济数据 / 重大会议 / 国际事件)的事实层:事件是什么、谁发的、哪天、影响面假设是什么、**市场定价到哪一段**(埋伏 / 试探 / 兑现 / 退潮形态)+ 历史相似事件对照 · 不出 action。PG 底座:常规货币宽松是**兑现型读数**(LPR 1 年期 2019-08 起 13 次下调后沪深 300 t5 −1.26% / 30.8% · t20 −2.09% / 30.8%,基线 t5 +0.10 · t20 +0.38 / 49.5%);政策反转(9-24 型)是另一类,两类分开写。

## 输入契约

- `lookback_days`(可选):回看天数(默认 7)
- `event_types`(可选):monetary / industry / economic_data / meeting / international(默认全部)

## 输出契约(判断字段 · 不出 action)

- `recent_events`:近 N 天宏观事件清单(类型 / 日期 / 官方源 / 内容 / 影响面假设[标待证或带 PG]/ 定价段形态)
- `upcoming_events`:未来 7 ~ 14 天日历(国家统计局发布日程 / 央行公告 / 会议 · **只记日期不写时刻** · 当日单一事实源)
- `pricing_stage`:埋伏 / 试探 / 兑现 / 退潮(形态描述 · 依据 ≥2 条读数)· `realization_read`:PG 兑现读数一句
- `direction_links`:命中的 active 方向(研判场 / 周末扫底用)
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);**不出 action**

## 中国宏观事件五类(方法 · 影响面是假设,PG 能算的带数)

| 类型 | 来源 | 时效(描述) | 影响面假设 · 读法 |
|---|---|---|---|
| **货币政策**(降息 / 降准 / MLF / OMO / LPR) | 央行公告 | 当日 ~ 次日定价 | 旧「银行 / 地产 / 券商 T+0 +1 ~ 3%」按 PG 订正:LPR 1 年期 13 次下调后沪深 300 t1 −0.42% / 38.5% · t5 −1.26% / 30.8% · t20 −2.09% / 30.8%;申万行业三次(2024-07-22 / 10-21 / 2025-05-20)银行 t5 −0.32 / −1.28 / +0.51 · 房地产 −3.47 / +6.13 / −2.24 · 非银 −2.01 / +1.17 / −1.98,方向不一(n=3 待证)⇒ 常规宽松 = 兑现型读数 |
| **行业政策**(医保 / 半导体 / 新能源 / 地产) | 国务院 / 部委公告 | 当日强催化 · 数周渗透(假设) | 单板块催化 · 龙头先反应(形态 · 待证);题材生命周期与龙头判断归 `theme-comprehensive` |
| **经济数据**(CPI / PPI / PMI / M2 / 社融 / 信贷) | 国家统计局 / 央行 | 预期内当日消化 · 超预期当日 ~ 次日 | 通胀 / 周期 / 成长的传导假设(下表)· 现值与 4 期序列见 `china_macro_monthly`,历史走 `get_china_macro` |
| **重大会议**(两会 / 政治局 / 中央经济工作会议) | 新华社 | 会前抢跑 · 会后定调(形态) | 主线题材定调 → 交 `theme-comprehensive`;本方法只记事实与日期 |
| **国际事件**(关税 / 制裁 / 一带一路) | 外交部 / 商务部 / 外媒 | 突发当日 · 数周修复(假设) | 出口 / 中概 / 自主可控替代逻辑(假设);全球传导与美股读数归 `cross-market-comprehensive`;`event_inbox` `policy_urgent` 现查两行都是关税类快讯 |

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = 宿主给的原文**:哨兵预核包 `llm_required` 政策类行 · `query_event_inbox()` 的 `policy_urgent` 行(payload title / topic / scoped_to)· 证据包方向页「宏观 <象限> <标签> · 源 n/4」一行(`regime_context` · 显示标签 · 两融源恒缺位)。
- 宏观数据:`query_china_macro(indicator=库内名, months_back)`(indicator 取库内现有值 · 错名时错误里会列出;**DEC-230 起 CPI_yoy / PPI_yoy / M2_yoy / GDP_q_yoy = iFinD 经济数据库**,PMI / social_financing_inc / shibor_1y 暂 tushare,`LPR_*` / `PPI_yearly` 是 akshare 旧行无人续写;🔴 `GDP_q_yoy` 当季同比 ≠ 旧名 `GDP_yoy` 累计同比)· 历史序列 `get_china_macro(indicator ∈ cpi / ppi / money_supply / gdp / pmi / social_financing, limit)`(读 PG · 按期升序) · 杠杆率 `query_macro_leverage(years_back)`。
- 事件与日历:日程联网查官方页(央行 / 统计局 / 国务院 · 标源 · **只记日期**)· `search_announcement("", days, keyword="政策|央行|降息|降准|医保|半导体")` · `get_cls_telegraph(keywords, hours)`(快讯 = 新闻面)· `get_theme_sentiment(theme)` / `get_sector_rotation()`(当日板块反应 · 事实)。
- 指数与行业复算:PG `benchmark_quotes`(000001 / 000300 / 399006 等 · 1990 起)· `sw_industry_daily`(申万一级 2024-01 起 · `name` / `close` / `pe` / `pb`)。

## 知识库引用(现役路径)

- `knowledge-base/policy-cases/a-share-policy-history/README.md`(5 大政策周期 · 占位状态 · 只作背景)· `policy-cases/calendar/README.md`(12 个月政策日历 · 只记月份 · 衰减率是占位待统计)· `policy-cases/<year>_<topic>.md`(2019 科创板 / 2020 双碳 / 2021 共同富裕 / 2023 中特估 / 2024 新质生产力 · v1 训练数据占位,只作提示并标)· `historical-traps/2024-2026/INDEX.md` + `trap-2024-01-gdp.md`(9-24 / GDP 案例事实 · PG 收盘口径)· `macro/ariston_frameworks/F02_denarrativization.md`(去叙事化归因 · 利好兑现的三层归因)· `F07_micro_macro_rhythm_switch.md`(宏观窗 / 微观窗切换)。
- 不存在(旧引用 · 勿引):`macro/policy_archive/` · `macro_events_cn/`;`industries/<x>/profile.md` 与 `narrative-cases/<theme>/` 是题材 / 产业面,归 theme / ICR。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- 判断字段:`recent_events`(事件 / 日期 / 官方源 / 影响面假设 / 定价段形态)· `upcoming_events`(只记日期)· `pricing_stage` · `realization_read`(PG 一句)· `direction_links`;每条依据带 `[MCP:macro.get_china_macro@…]` / `[WS:gov.cn|pbc.gov.cn|stats.gov.cn@date]` / `[KB:policy-cases/…]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 「利好」是不是已在会前 / 数据前被抢跑(LPR 13 次的 t20 −2.09% 就是答案的一半);② 这次是常规宽松还是政策反转(9-24 型:降准 + 降息 + 互换便利 + 回购增持再贷款四件同日);③ 影响面假设有没有 PG 行业读数,没有就写待证而不是抄「+5 ~ 10%」;④ 日历事件的「预期值」来源是谁,tushare eco_cal 无 impact 分级。

## 政策定价四阶段(形态 · 2026-05-09 首版 · 2026-09-05 按 PG 订正)

A 股政策驱动型市场:主力在政策出台前埋伏,散户在落地后入场,时间差是形态描述,不是买卖规则。

| 阶段 | 时间窗口(形态) | 信号 | 主力行为(描述) | 散户行为(描述) | 案例读数 |
|---|---|---|---|---|---|
| **1 埋伏** | 政策出台前数周 | 部委调研 / 行业座谈 / 内部讨论 | 低位吸筹(筹码脚印 · 不是净流入) | 不知道 | 9-24 前:上证 09-23 收 2749(2024 年内低位) |
| **2 试探** | 出台前 1 ~ 2 周 | 行业媒体吹风 · 部委表态 | 主流题材升温 | 个别跟进 | 「券商 9 月中旬温和上涨」待证(`sw_industry_daily` 非银 2024-09 可算) |
| **3 兑现** | 出台当日 ~ 数日 | **正式发布** | 减持 / 高位拥挤读数 | 大量追高 | 09-24 +4.15% · 09-30 3336(5 日 +21.4%)· 10-08 3490 高点 |
| **4 退潮** | 出台后数周 | 无新催化 | 持续派发 | 套牢 | 10-09 3259(−6.62%)· 10-18 3262;旧「政策驱动板块 t30 −5% 至 −15%」待证 |

**读数(不是铁律)**:常规宽松 = 兑现型 —— LPR 1 年期 13 次下调后沪深 300 t20 −2.09% / 30.8%(基线 +0.38 / 49.5%);「政策出台当日 = 高点」翻成读数是「利好满屏 = 拥挤读数」(进仓位与止损 · 不定段 · DEC-312),不是撤防指令。旧文「北向温和净流入 / 9-27 北向 224 亿」北向 daily 已退役,只作历史。

## 9-24 政策案例(联网核 ✅ · PG `benchmark_quotes` 000001 收盘 · 2026-09-05 订正)

**背景**:2024-09-24 国新办发布会,央行行长宣布**降准 0.5 个百分点**(释放约 1 万亿)· **7 天逆回购 −0.2 个百分点**(1.7% → 1.5%)· 创设**证券 / 基金 / 保险公司互换便利(首期 5,000 亿)**与**股票回购增持再贷款(首期 3,000 亿)**;旧文「1.5 万亿 SLF」无出处,已删。

| 阶段 | 日期 | 上证收盘 | 读数 |
|---|---|---|---|
| 埋伏 | 2024-08-15 ~ 09-23 | 09-23 收 2749 | 年内低位;「上证 −8% 探底 2700」是描述,收盘口径 2749 |
| 兑现 | 09-24 | 2863(+4.15%) | 发布当日 |
| 狂热 | 09-30 | 3336(+8.06% · 5 日 +21.4%) | 旧「3358」→ 3336 |
| 高点 | 10-08 | 3490(距 09-23 +26.9%) | 旧「10-08 −7% 至 3128」→ 10-08 是高点 |
| 退潮 | 10-09 ~ 10-18 | 10-09 3259(−6.62%)· 10-18 3262 | 高点后一日 −6.6%,两周横盘 |

**性质**:政策反转(四件同日 · 方向性表态),与常规 LPR 下调(兑现型)不是一类;9-24 型识别靠「政策反转」信号先于数据(2024-08 PMI 49.1 → 10 月 50.1 · M2 +6.3% → +7.5%,机械四象限当日不翻 · 联网核 ✅ 见 `historical-traps/2024-2026/INDEX.md` 6h 核段)。数据来源:央行 2024-09-24 发布会实录 · PG `benchmark_quotes`。

## GDP 2024-01-17 利好兑现案例(PG `benchmark_quotes` 000001 收盘 · 2026-09-05 订正)

**背景**:2024-01-17 国家统计局公布 2023 年 GDP +5.2%(达成目标 · 预期内)。

**走势(收盘口径)**:01-16 2894 → 01-17 2834(**−2.09%**)· t5 −0.45% · t10 −1.59% · t20 +5.46%;01-29 2883 → 02-05 2702(**−6.28%**)→ 02-06 2789(+3.23%)。旧文「后续 5 日 −11.74%」「1-29 至 2-5 跌 11.74%」都对不上 PG(`trap-2024-01-gdp.md` 同句同改)。

**归因层(F02 去叙事化)**:① 预期已定价(卖方连续数周强调「达标」);② 政策真空期;③ 春节前流动性偏紧 + 1 月 LPR 未动。旧「北向 2024-01 净流出 145 亿」北向 daily 已退役,只作历史。**读法**:GDP 类宏观数据兑现 = 方向对、幅度小(当日 −2.09%),翻成读数是「利好满屏 = 拥挤读数」(不定段),不是「利好一出就撤」。

## 五类宏观事件传导路径(假设 · 旧文的 ±% 数字全部占位,能算的已换 PG,其余标待证)

### 1 · 货币政策传导(降息 / 降准 / MLF)

```
央行公告(当日)
       ↓
银行 / 券商 / 地产(当日 ~ 次日)  ← PG:LPR 13 次下调后申万三次方向不一(n=3 待证)
       ↓
高股息 / 周期股(数日)            ← 待证
       ↓
全市场风险偏好(数日 ~ 数周)      ← PG:沪深 300 t5 −1.26% / 30.8% · t20 −2.09% / 30.8%(兑现型)
```

### 2 · 行业政策传导(部委 / 国务院)

```
政策吹风(出台前数周)→ 板块龙头主力埋伏(筹码脚印)→ 正式公告当日强催化(旧「+5 ~ 10%」待证)
→ 数日渗透:跟风股跟涨(旧「+3 ~ 8%」待证)→ 数周分化:龙头 vs 跟风 → 无新催化则题材熄火(旧「−5% 至 −15%」待证)
```
题材阶段与龙头判断归 `theme-comprehensive`。

### 3 · 经济数据传导(CPI / PPI / PMI / M2 / 信贷)

| 数据 | 超预期(假设) | 不及预期(假设) |
|---|---|---|
| **CPI** | 偏利空(通胀)→ 利率敏感板块弱 / 周期股强 | 偏利好(通缩缓解)→ 科技 / 成长 |
| **PPI** | 企业盈利改善 → 周期 / 中游 | 需求弱 → 周期弱 / 防御 |
| **PMI >50** | 扩张 → 全市场风险偏好升 | 收缩 → 防御 |
| **M2** | 流动性 → 银行 / 地产 / 资产价格 | 流动性敏感板块弱 |

四象限归 `quant-regime-comprehensive`(机械面 `regime_classifier` · 显示标签);本表只是传导假设,月度序列 PG 只有四期,无法回测,**全部待证**。

### 4 · 重大会议(两会 / 中央经济工作会议)

```
会议预期期(会前一周)→「对应主线」题材抢跑(旧「+3 ~ 8%」待证)→ 正式定调
→ 主线确认 → 主线题材延续(旧「t30 +10 ~ 30%」待证)· 主线变化 → 旧主线退潮 + 新主线启动
```

### 5 · 国际事件(关税 / 制裁 / 一带一路)

```
事件突发(当日)→ 出口板块 / 中概(旧「±5 ~ 10%」待证)→ 军工 / 半导体 / 自主可控替代逻辑(数日 · 待证)→ 情绪修复(数周 · 待证)
```
全球传导、美股映射与哨兵美股读数归 `cross-market-comprehensive`。

## 政策窗口期 vs 政策真空期(日历面 · 只记月份 · 旧「投资策略」列已删)

| 时段类型 | 时间窗口(形态) | A 股表现(描述) |
|---|---|---|
| **政策窗口期** | 两会前 / 中央经济工作会议前 / 重大行业会议前数周 | 主线题材活跃 · 题材龙头领涨(题材判断归 theme) |
| **政策真空期** | 重大会议后数周 · 长假前 | 整体震荡 · 风格切换频繁(风格归 quant-regime skill-69) |
| **政策兑现窗口** | 政策出台当日 ~ 数日 | 高位震荡 · 拥挤读数(定段仍须本线线状态派发确认 · DEC-312)(D0 读数,不是减持指令) |

年度日历(1 月 LPR / PMI · 3 月两会 · 4 / 7 / 12 月政治局会议 · 12 月中央经济工作会议等)见 `policy-cases/calendar/README.md`;具体发布日以国家统计局发布日程页与央行公告为当日单一事实源。

## 中国宏观 vs 美国宏观传导差异

| 维度 | 中国 A 股 | 美股 |
|---|---|---|
| 政策驱动度 | 极高(政策 = 主线)| 低(基本面 / 业绩驱动) |
| 政策埋伏期 | 30-60 天前(部委调研期) | 7-14 天前(公告前期) |
| 利好兑现下跌 | 普遍(政策出台 T+0 高点)| 较少(基本面驱动)|
| 散户参与度 | 极高(政策出台后散户大量追高) | 低(机构主导) |
| 板块轮动速度 | 月级(2024-2026 加速) | 季度级 |

## 联动

- 同 cluster:skill-64(政策类归类与真实性核查 · 本方法接 policy 路由)· skill-76(宏观事件当日的南向 / AH 读数)· skill-78(央视联播 / 热搜词)。
- 跨 cluster:`theme-comprehensive`(政策周期 alpha · skill-98 中字头 · 题材生命周期萌芽 / 试探段)· `quant-regime-comprehensive`(政策反转 = 切换 5 信号之一 · 四象限显示标签)· `devil-bias-comprehensive`(利好兑现 = 反共识模式)· `cross-market-comprehensive`(全球宏观 · 美股)· `limit-move-comprehensive` skill-31 / 75(注册制)· `governance-risk-comprehensive` skill-32(退市政策)。

## 输出结构

```markdown
[Skill 77 · 中国宏观事件]

---
macro_events_cn:
  date: "YYYY-MM-DD"
  recent_events:
    - {type: "monetary", date: "<日期>", source: "央行", content: "LPR 1 年期 −10bp", affected_sectors_hypothesis: ["银行", "地产", "券商"], pricing_stage: "兑现", realization_read: "LPR 13 次下调后沪深 300 t20 −2.09% / 30.8%(PG)"}
    - {type: "industry", date: "<日期>", source: "国务院 / 工信部", content: "…", affected_sectors_hypothesis: ["…"], pricing_stage: "试探", realization_read: "行业级读数待证"}
    - {type: "economic_data", date: "<日期>", source: "国家统计局", content: "CPI 同比 <x>(预期 <y>)", pricing_stage: "兑现", realization_read: "月度序列 PG 四期 · 无法回测"}
  upcoming_events:
    - {date: "<日期>", type: "economic_data", content: "<月> 制造业 PMI", source: "国家统计局发布日程页"}
  direction_links: ["<active direction_key>"]
  reasoning: "近 N 天事件 · 定价段形态 · 命中方向"
  citations: ["[MCP:macro.get_china_macro@<date>]", "[WS:pbc.gov.cn@<date>]", "[KB:historical-traps/2024-2026/INDEX.md]", "[HIST:decisions]"]
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

旧模板里 `confidence_history` 的「降息后银行 5d 内 +2 ~ 5% 概率 50%」「国补延续 5d 内新能源车 +8% 概率 70%」是占位数字,已删。

## 联动读口

- MCP:`mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-query-intraday__*`;PG:`china_macro_monthly` · `macro_leverage_yearly` · `benchmark_quotes` · `sw_industry_daily` · `regime_context` · `event_inbox` · `decisions`(D8.4)。

## 锚点

- **五类事件先答四件事**:谁发的 · 哪天 · 影响面假设(标待证或带 PG)· 定价到哪一段。
- **常规宽松 = 兑现型读数**(LPR 13 次 t20 −2.09% / 30.8%);**政策反转**(9-24 型)另算。
- **历史相似事件对照**走 PG 收盘口径与 `query_decisions`,不抄「t30 −5 ~ −15%」占位。
- **宏观日历只记日期**,当日单一事实源;不写时刻。
- **不出 action**:「兑现窗口」翻成兑现读数(进仓位与止损 · 不定段),不是减持指令。
- 北极星:把研究优势转化为可度量的超额收益;宏观事件是研判场沿链的背景与证据增量。

