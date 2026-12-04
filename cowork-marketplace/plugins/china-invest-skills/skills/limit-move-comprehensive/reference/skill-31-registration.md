> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `regulatory-specialty-comprehensive`(入口已降 reference · 留档)迁来,现住 `limit-move-comprehensive`;读法入口见本簇 SKILL.md 方法表。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 31 · Registration · 四板规则事实与板幅

> 类型:数据类 · 规则是事实,板幅是段 B 与止损宽度的输入;「板块仓位约束 <30 / 25 / 25 / 15%」「次新仓位 ≤1 / 2 / 3%」「流动性溢价 −10 / −15 / −30%」是动作规则与无出处数字,已出钱路。

## 一句话定位

> 按代码段认板块,把该板的涨跌停、新股规则、门槛、生效日期写清,翻成「一个板幅 = D7 默认目标」与「止损最坏跳空」;一字板 / T 字板 / 连板读数指路 limit-move cluster。

## 输入契约

- `stock_code`(必需)· `evaluation_date`(可选)

## 输出契约(判断字段)

- `exchange_board`:main / chinext / star / bj(按代码段 + `stocks.board` 真核)
- `listed_facts`:上市日 · 距今交易日 · 是否在新股前 5 日(不设涨跌幅)
- `rule_facts`:涨跌停 · 新股规则 · 门槛 · 生效日期
- `band_width`:一个板幅 % · 止损最坏跳空 %
- **不出 position_constraint / can_add_pct / 流动性溢价**

## 四板规则事实表(方法论 · 联网核 ✅ 沪深北交易所 / 证监会 · 2026-09-05)

| 板块 | 代码段(PG `stocks.board` · 未退市数) | 涨跌停 | 新股 | 投资者门槛 | 生效日期 |
|---|---|---|---|---|---|
| 主板 | 600 / 601 / 603 / 605 / 000 / 001 / 002 / 003(沪 1,708 · 深 1,500) | ±10%;风险警示股(ST / *ST)2026-07-06 起 ±10%(之前 ±5% · 按生效日分段;未股改 S*ST / SST 与「S 打头不带 ST」如 S佳通 仍 ±5%) | 注册制新股(2023-04-10 起上市)前 5 日不设,第 6 日起 10%;23 倍 PE 限价取消 | 无 | 2023-02-17 全面注册制(首批主板注册制新股 2023-04-10 上市)· 2026-07-06 风险警示股 ±10% |
| 创业板 | 300 / 301(1,408) | ±20%(ST 同本板幅度) | 前 5 日不设 | 10 万 + 24 个月 | 2020-08-24 注册制 |
| 科创板 | 688 / 689(617) | ±20%(ST 同本板幅度) | 前 5 日不设 | 50 万 + 24 个月 | 2019-07-22 开板 |
| 北交所 | 920(342 · 2025-10-09 全切) | ±30%(ST 同本板幅度) | 首日不设 · 盘中较开盘价 ±30 / ±60% 各临停 10 分钟 | 50 万 + 24 个月 | 2021-11-15 开市 |

PG 实测(`daily_quotes` 2025-09-01 起 · 非 ST):单日涨幅 ≥9.9% 主板 1.94% 的日子 · 创业板 ≥19.8% 0.40% · 科创板 0.38% · 北交所 ≥29.7% 0.21%;单日最大 主板 +21.2%(新股前 5 日)· 创业板 +40.9% · 科创板 +28.0% · 北交所 +30.0%;最大跌幅 主板 −95.8% / 创业板 −92.8%(退市整理与除权)。

## 板幅怎么用(方法论)

- **一个板幅 = D7 点火票默认兑现目标**(庭可改):主板 10% · 创 / 科 20% · 北交所 30%;方向票默认方向图内十天可达位。
- **止损最坏跳空**:止损宽度低于板幅的部分可能被一字跳过;新股前 5 日无板幅,最坏跳空无上限。
- **新股 5 日**:`stocks.list_date` 距今 ≤5 个交易日 ⇒ 位置门与止损宽度都按「无限制」写。
- 「注册制 ±20% = 风险 2 倍」「5+ 连板平均跌幅 −45 / −50 ~ −60%」「一字板概率 <1% / 2 ~ 3%」「T 字板接力 70 / 40 ~ 50 / <20」这些没有本 cluster 的数据面;连板 / 炸板 / T 字板 / 接力读数在 limit-move cluster(PG 已算:T 字板 T+1 涨停率 26.2% · 2 → 3 板晋级率 32.9% 等),本文指路不复写。

## 板块级估值坐标(PG `daily_quotes` 2026-09-03 · 供 skill-75 与 valuation 用)

| 板块 | 总市值 p10 / p50 / p90(亿) | pe_ttm 中位 | 亏损或无 PE 占比 |
|---|---|---|---|
| 主板 | 27.2 / 73.2 / 451.1 | 31.6 | 28.1% |
| 创业板 | 24.5 / 50.8 / 192.3 | 58.3 | 33.1% |
| 科创板 | 24.6 / 75.5 / 464.7 | 73.4 | 35.0% |
| 北交所 | 10.0 / 16.5 / 44.4 | 37.2 | 17.4% |

「流动性溢价 vs 主板 −10 / −15 / −30%」无出处,删;板块 PE 差是行业构成差,贵不贵归 valuation cluster。

## 数据面(2026-09-05 核)

- `get_company_profile(code)`(上市日 · 板块)· `get_realtime_quote_extended`(name 真核)· `query_daily_quotes(code, limit=10)`(前 5 日判定)· `stocks.board`(main / chinext / star / bj)。
- `realization` / `position_sizing` 不按板块取板幅:板幅由庭按本表填;止损下限是 A 类底线(DEC-291 · DEC-338 · DEC-341:执行官写的结构止损不改写;机器另挂灾难止损,宽度 = max(2 × ATR20, 结构止损宽度 + 0.5 × ATR20),股数按灾难止损宽度算 · `stop.two_kinds` · `stop.floor_atr`)。

## 历史决策对照(D8.4)

`decisions` 无 `exchange` 字段,按代码前缀筛;单票走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`;会话里临时 SQL 算的数不作依据(DEC-309)。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`exchange_board` · `listed_facts` · `rule_facts`(带日期)· `band_width`。
- 本方法特有的反方:① 规则半年一变(2023-02 / 2024-04 / 2024-10 / 2025-10 / 2026-07),引用前看日期;② 主板新股前 5 日也不设涨跌幅(2023-04-10 起上市的注册制新股),别只记创 / 科;主板 ST 2026-07-06 起 ±10%(之前 ±5%),跨这一天的回看按生效日分段;③ 「±20% 风险 2 倍」是幅度不是概率,hit20 只 0.4% 的日子;④ 板幅是默认目标不是预测。

## 输出格式

```markdown
[Skill 31 · 四板规则]

registration_facts:
  stock: "<code name · MCP 真核>"
  exchange_board: "chinext"
  listed_facts: {list_date: "YYYY-MM-DD", trading_days_since: <n>, in_first_5_days: false}
  rule_facts: ["±20%(2020-08-24 起)", "新股前 5 日不设涨跌幅", "门槛 10 万 + 24 个月"]
  band_width: {one_board_pct: 20, worst_gap_note: "止损宽度 <20% 的部分可能被一字跳过"}
  citations: ["[MCP:china-invest-china-market.get_company_profile@<date>]", "[PG:stocks@<date>]", "[WS:交易所规则@<日期>]"]
```

## Dependencies

- MCP:`mcp__china-invest-china-market__get_company_profile` / `get_realtime_quote_extended` / `mcp__china-invest-query-intraday__query_daily_quotes`
- PG 表:`stocks` · `daily_quotes`
- 知识库:`policy-cases/a-share-policy-history/README.md`(注册制 / 退市新规在政策史里的位置)

## 读法锚点

- **代码段 + `stocks.board` 双核** · 920 = 北交所 · 300 / 301 创业板 · 688 / 689 科创板
- **板幅 = 一个板 = D7 默认目标** · 10 / 20 / 30%
- **新股前 5 日无板幅** · 四板都是(主板 = 2023-04-10 起上市的注册制新股)
- **不出配比 / 溢价 / 次新仓位**
