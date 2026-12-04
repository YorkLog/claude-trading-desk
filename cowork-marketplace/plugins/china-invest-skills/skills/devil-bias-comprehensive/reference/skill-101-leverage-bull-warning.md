> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 101 · 杠杆牛重演警示

> 类型:挑战类

## 一句话定位

> 2015 杠杆牛 vs 当前 9 维度对照 · 9/9 命中 = 重演确认 · 极端反方挑战 · 不出 action。

## 输入契约

- `evaluation_window`(可选 · 默认 90d)

## 输出契约

- `leverage_bull_grade`:no_risk / early_signs / similar / strong_resemblance / extreme_match(5 档)
- `confidence`:1-10
- `9_dimensions_compare`:9 维度逐项对照(2015 vs 当前)
- `total_match_pct`:9 维度匹配度
- `extreme_warning`:极端警示
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻)
- `citations`:4 类标签
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**

## 9 维度对照 hard-code

| # | 维度 | 2015 阈值 | 当前数据 | 命中 |
|---|---|---|---|---|
| 1 | 融资余额 / 流通市值 | >5% / 2 万亿+ | 当前 X% | ?/9 |
| 2 | 两融比(融资 vs 融券) | >30:1 | 当前 X | ? |
| 3 | 公募基金爆款(单日发行) | +500 亿 | 当前 +X 亿 | ? |
| 4 | 创业板估值 PE | >120x | 当前 X x | ? |
| 5 | 南向·外资跨境情绪(北向 daily 流向 2024-08-19 退役·改南向/两融) | 南向月度净流入 / 两融比 | 当前参考 | ? |
| 6 | 政策驱动(注册制 / 牛市政策) | 国务院级 + 央视宣传 | 当前 X | ? |
| 7 | 题材集中度(单主线占比) | >30% | 当前 X% | ? |
| 8 | 散户开户数(月度新增) | +500 万 | 当前 +X 万 | ? |
| 9 | 媒体狂热度(央视 + 抖音 + 雪球) | 全 ≥9 三源命中 | 当前 X/9 | ? |

**现值读口(每次调用现查 · 不引本文数)**:维度 1 / 2 `query_margin`(`margin_summary_daily` 三所 `rzye` 加总 ÷ 当日 `daily_quotes.mcap_yi` 合计)· 维度 4 `query_index_valuation`(399006 vs 000300 `pe_ttm`)· 维度 5 `query_southbound_flow` · 维度 7 `query_limit_cpt_daily` / `query_theme_index` · 维度 9 `query_hot_keywords` + `query_hot_rank`(央视 / 抖音的 alt-data 读口已退役 · DEC-265 · 联网现查标 `[WS:…]`);维度 3 / 8 无 PG 表 → WebSearch(基金业协会 / 中登)并标 `[WebSearch@date]`。

## 5 档警示分级

```
0-2/9 命中 → no_risk
3-4/9 → early_signs(早期信号)
5-6/9 → similar(类似)
7-8/9 → strong_resemblance(强重演)
9/9 → extreme_match(极端)
```

> 警示等级不出 action:它是 D0 拥挤读数的市场级补充 —— 进研判场的方向背景句(写明量级与日期 · 不进票级段位 · DEC-313);仓位与撤防归 AGENT_IDENTITY §5 与裁决庭。regime 是背景不是闸(DEC-212);环境档是顺势账的预算表(11 个收盘信号 · 风险上限不是预测 · 另一回事 · 见规则 `env.gear_system_new_only` · DEC-283 R1 · DEC-312)。

## D8.2 · MCP 反向数据

```
- mcp__china-invest-external-markets__get_china_macro()             # 大盘宏观
- mcp__china-invest-query-intraday__query_margin()       # 融资余额 / 两融(2026-06 起 · 每季重跑)
- mcp__china-invest-query-intraday__query_index_valuation()   # 创业板 / 沪深 300 pe_ttm(2023 起)
- mcp__china-invest-query-intraday__query_benchmark_quotes()  # 上证 1990 起 / 创业板 2010 起(2015 路径)
- mcp__china-invest-china-market__get_consensus_eps(["399006"])   # 创业板估值
- mcp__china-invest-query-intraday__query_hot_keywords()
- ~~mcp__china-invest-alt-data__get_cctv_finance_keywords~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()
- ~~mcp__china-invest-alt-data__get_douyin_finance_topics~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()
- ⛔ ~~`get_etf_subscription_flow`~~ **已退役 2026-08-18 · 别调**(它从不返申赎流:不传参 ⇒ akshare 默认 `fund='511280'` 一只债券 ETF 的净值史) ⇒ 「Δ份额=申赎方向」走 `mcp__china-invest-query-intraday__query_etf_fund_daily` 的 `fund_share_wan`(全部场内 ETF · iFinD · DEC-230)/ 旗舰四档 PG `etf_quote_daily.fd_share`
```

## D8.3 · 知识库引用

- `knowledge-base/historical-traps/ariston_28_analogs/`(28 张联储/全球宏观历史类比卡 · 极端市场对照 · DEC-122 复审 SKZIP-4:KB 无 A股 2015 专档 · 2015 行情数据走 `query_daily_quotes` 历史 K 线)
- 2007 / 2015 大牛市对照:走 `query_benchmark_quotes`(上证 000001 自 1990 · 创业板 399006 自 2010)+ WebSearch(KB 无 2007 / 2015 专档 · DEC-122 复审 SKZIP-4 删死承诺)
- `knowledge-base/mental-models/`(反人性 + 极端样本)
- `knowledge-base/data_freshness_windows.md`(L9 政策窗口期失效警示)

**永久不引**:EMBA / 商业教学框架 / 个人投资沉淀。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 9 维度 2015 vs 2026 对照真核(2026-05-09)

### A · 9 维度对照表 hard-code(真核)

| 维度 | 2015 杠杆牛真核 | 2024-2026 现状 | 命中? |
|---|---|---|---|
| **1. 融资余额** | 2015-06-18 峰值 2.27 万亿(联网核 ✅) | **2026-09-03 2.63 万亿**(06-25 峰 3.01 万亿 · PG `margin_summary_daily`) | ✅ 绝对额已超 2015 峰 |
| **2. 两融比(融资 / 总市值)** | 2015 顶峰约 3.2%(2.27 万亿 ÷ 总市值约 71 万亿;旧「4.0%」是流通市值口径 · 待证) | **2026-09-03 2.0%**(2.63 万亿 ÷ 129.8 万亿 · PG) | ❌ 未达 |
| **3. 公募爆款** | 2015 单日新基金 + 2014-2016 公募规模翻倍 | 无 PG 表 · WebSearch 现查(基金业协会月报) | 待证 |
| **4. 估值分化** | 创业板指 2015-06 峰 PE(TTM)130 ~ 135 倍(联网核;旧「75 / 120x」两处不一已订正)/ 沪深 300 待证 | **2026-09-04 创业板 pe_ttm 37.7 / 沪深 300 13.7 = 比 2.76**(2023 起分位 68% / 72% · PG `index_valuation_daily`) | ❌ 未达 |
| **5. 跨境资金(南向/两融)** | 2015 沪港通刚开 · 北向小 | 2024 北向单日峰值 200-300 亿(北向 daily 流向 2024-08-19 退役·历史对照) | ⚠️ 不可比 |
| **6. 政策刺激** | 2014-2015 央行降息 + 国企改革 + 一带一路 | 2024 9-24 三部委 + SFISF | ✅ 部分相似 |
| **7. 题材狂热** | 2015 互联网 + + 大众创业 全民炒股 | 2024 AI + 半导体 + 商业航天 | ⚠️ 部分 |
| **8. 开户数** | 2015 单周新增百万级(「1.06 亿账户峰值」待证) | 无 PG 表 · WebSearch 现查(中登月报) | 待证 |
| **9. 媒体疯狂** | 2015 央视 / 微信 / 论坛全民炒股氛围 | 2024 抖音 / 雪球 / 央视有但温和 | ⚠️ 部分 |

→ **真信号**:
- 0-2 维度命中 = no_risk
- 3-4 维度命中 = early_signs
- 5-6 维度命中 = similar
- 7-8 维度命中 = strong_resemblance
- 9 维度命中 = extreme_match

→ **当前(2026-09-04 PG 现查)**:维度 1 绝对额命中、维度 6 部分相似,维度 2 / 4 未达,维度 3 / 8 待证 ⇒ 2 ~ 3 / 9 · early_signs;**每次调用现查,不引本文数**(两融 2026-06 起只有一个季度)

### B · 2015 真核数据(✅ 真核)

#### 2014-2015 杠杆牛历史

- **2014-06-19 起涨**:上证收盘 2024 → 2015-06-12 收 5166(**+155%** · 盘中高 5178 · PG `benchmark_quotes`)
- **创业板 2014-07-24 起涨**:收盘 1272 → 2015-06-03 收 3982(**+213%** · 盘中高 4038 · PG)
- **融资余额历史**:
  - 2014-06: 4000 亿
  - 2014-12: 1.0 万亿
  - 2015-06-18 峰值: 2.27 万亿(联网核 ✅ · 一年扩 5 倍;场外配资约 1 万亿 4-5 倍杠杆 + 伞形信托 7,000 亿另计)
- **暴跌**:
  - 上证 2015-06-12 收 5166 → 2016-01-28 收 2656 = **−48.6%**(收盘口径 · PG;06-29 已 −21.6%)
  - 创业板 2015-06-03 收 3982 → 09-15 收 1798 = **−54.9%**(旧「4037 → 2304 · −43%」已订正)

→ **真核**:杠杆牛真信号 = 融资余额翻倍 + 创业板 PE > 50 + 散户狂热

### C · 5 档 → 读法(方法约定 · 动作归庭)

| 等级 | 命中维度 | 读法 |
|---|---|---|
| **no_risk(0-2)** | 0-2 | 市场级背景正常 |
| **early_signs(3-4)** | 3-4 | 研判场方向背景写明;持仓 `cycle_phase` 依据里加一条市场级拥挤读数 |
| **similar(5-6)** | 5-6 | 市场级拥挤读数写进研判场背景句(写明量级与日期 · 不进票级段位 · DEC-313);主攻线不只凭题材热度定 |
| **strong_resemblance(7-8)** | 7-8 | 市场级拥挤形状(背景读数 · 段位只在票级 · DEC-313):票级段位与派发确认由庭按本线线状态答;持仓法庭段 A 逐仓答终态 |
| **extreme_match(9)** | 9 | 同上 + skill-stress-test 必跑(2015 样本:上证 −48.6% / 创业板 −54.9%) |

旧「减仓杠杆 / 下调成长仓位 10pp / 减仓 30%+ / 70%+ / 全清」动作列已剥:仓位、撤防与现金线归 AGENT_IDENTITY §5 与裁决庭,本方法只给等级与读数。

### D · 真信号 · 不允许"杠杆牛在路上"凭感觉

❌ **禁止凭感觉判断"杠杆牛"**:
- 仅看大盘连涨 3 周就喊"杠杆牛"
- 仅看创业板涨幅就喊"2015 重演"
- 不看真融资余额 / 真两融比 / 真估值分化数据

✅ **必查真数据**:
- 融资余额(MCP `get_china_macro` 或券商数据)
- 两融比(融资余额 / A 股总市值)
- 创业板 / 沪深 300 PE 比(MCP `get_consensus_eps`)
- 公募新发数据(基金业协会)

### E · 跟历史 6 周期对照(quant-regime-comprehensive 联动 · 2026-09-05 PG 收盘口径)

| 历史周期 | 杠杆牛信号命中 | 真后果 |
|---|---|---|
| 2007 大牛 | 7-8 维 | 上证 2007-10-16 → 2008-11-04 −72.0%(收盘 · PG) |
| 2015 杠杆牛 | 8-9 维 | 上证 −48.6% / 创业板 −54.9%(收盘 · PG) |
| 2018 熊市 | 4-5 维 | 上证 2018-01-24 → 12-27 −30.2%(PG) |
| 2020 牛市 | 3-4 维 | 结构性牛市 |
| 2024-9-24 政策牛 | 1-2 维 | 上证 09-23 → 10-08 +27% / 创业板 +67%;10-17 自峰 −9.2% / −20.3%(PG) |

→ **真信号**:杠杆牛 9 维度模型 + quant-regime-comprehensive 24 年周期对照 = 历史复刻识别 · 防过度悲观也防「这次不一样」

## 本方法的判断字段与反方问题

1. **明确反方判断**:9 维度命中 X/9 + leverage_bull_grade 5 档之一(no_risk / early_signs / similar / strong_resemblance / extreme_match · 不允许"也许")+ 市场级 `cycle_phase` 形状一句(供每票依据引用)
2. **反方证据**(写到读数说完为止):每条命中维度的具体数据 + 来源(如"融资余额 2.63 万亿 · 占总市值 2.0% [PG:margin_summary_daily@2026-09-03]" / "创业板 pe_ttm 37.7 · 沪深 300 13.7 · 比 2.76 [PG:index_valuation_daily]")
3. **反方证伪条件**:一句机器可判 · 量化 · 明确"什么数据出现就推翻反方判断 · 让杠杆牛警示失效"(如"6 个月内融资余额占总市值 <2% 且创业板 pe_ttm <40 且人气榜 top 10 首日 t20 胜率回到 40% 以上 → 警示失效")
4. **本方法特有的反方问题**:① 用的是绝对额还是占比 —— 绝对额超 2015 峰、占比只有 2015 的六成,哪个是「杠杆」?② 2015 的两融之外还有场外配资 1 万亿(4-5 倍),今天有没有等价物?③ 估值分化的分子分母是 pe_ttm 吗;④ 「这次不一样」和「这次一样」各拿了几条数据;⑤ 等级判出来以后,每票的段有没有真的引用它

## 输出格式

```markdown
[Skill 101 · L4-L7 · 杠杆牛重演警示]

---
challenge:
  skill: skill-101-leverage-bull-warning
  evaluation_window: "90d"

  leverage_bull_grade: "early_signs"
  confidence: 7

  9_dimensions_compare:
    - {dim: "融资余额", 2015: "2.27 万亿(06-18 峰)", 当前: "2.63 万亿(2026-09-03 · 06-25 峰 3.01)[PG:margin_summary_daily]", hit: true}
    - {dim: "两融比", 2015: ">30:1", 当前: "约 25:1", hit: false}
    - {dim: "公募爆款", 2015: "+500 亿/日", 当前: "+200 亿/日", hit: false}
    - {dim: "创业板估值 PE", 2015: "130-135x(TTM 峰)", 当前: "37.7x(2023 起分位 68%)[PG:index_valuation_daily]", hit: false}
    - {dim: "跨境南向/两融(北向 daily 退役)", 2015: "北向月度 +500 亿", 当前: "南向/两融参考", hit: false}
    - {dim: "政策驱动", 2015: "国务院 + 央视 + 注册制", 当前: "国务院级 + 央视(中特估)", hit: true}
    - {dim: "题材集中度", 2015: ">30% AI 算力", 当前: "AI 算力 + 中特估 共 35%", hit: true}
    - {dim: "散户开户数", 2015: "月 +500 万", 当前: "月 +180 万", hit: false}
    - {dim: "媒体狂热度", 2015: "全 ≥9 三源", 当前: "9 / 9 / 9 三源命中", hit: true}
    total_match_pct: 44  # 4/9 命中(示例 · 现查为准)

  extreme_warning: "early_signs · 重演风险低 · 但题材集中度 + 政策 + 媒体狂热 3 维度命中需警惕"

  falsification: "若 6 个月内出现:① 融资余额 +50%(突破 2.4 万亿)+ ② 创业板 PE >100x + ③ 成交额月均 >1.2 万亿(放量) + ④ 散户开户月 +400 万 → 6/9 命中升级 strong_resemblance · 市场级拥挤读数写进背景句(不进票级段位 · 动作归庭)"

  citations:
    - "[MCP:china-invest-macro.get_china_macro]"
    - "[MCP:china-invest-china-market.get_consensus_eps 创业板]"
    - "[WS:媒体 / 新闻联播文字稿@<date>]"
    - "[KB:macro/]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## Dependencies + 真投资规则锚点

- 不出 action · 只挑战
- 9 维度 hard-code · 不允许凭感觉判
- "这次不一样"幻觉防护 · 历史极端样本对照
- 不识别个人状态 · 永久禁止

