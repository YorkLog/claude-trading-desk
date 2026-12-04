> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `regulatory-specialty-comprehensive`(入口已降 reference · 留档)迁来,现住 `governance-risk-comprehensive`;读法入口见本簇 SKILL.md 方法表。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 32 · Delisting Risk · 退市新规四类指标与 ST 读数

> 类型:数据类 · ST / 退市在系统里是**机械红旗**:`redflag_daily` hard① `st_delist` 按名前缀(ST / *ST / S*ST / SST 或含「退」)亮旗,hard② 审计意见(`audit_opinion_annual` · 覆盖不足期用 ST 代理);红旗怎么影响买入见 AGENT_IDENTITY §4。本文只解释红旗为什么亮、离哪条线多远、摘帽怎么算;不出 `delisting_grade` 五档、`recommend`、「强制清仓」。

## 一句话定位

> 用退市新规(2024-04-30 发布 · 财务类适用 2024 年报)的四类指标给一只票算「距离」,用 PG 的 ST 桶读数说「左尾多宽」,用面值线计数说「这条路多快」。

## 输入契约

- `stock_code`(必需)· `evaluation_date`(可选)

## 输出契约(判断字段)

- `flag_state`:`st_delist` / 审计红旗 亮 / 灭 + 名前缀
- `distance`:四类指标各一格(命中 / 距离 / 数据缺位)
- `st_bucket_reading`:ST / *ST 桶 t20 与左尾(PG)
- `delist_path_facts`:面值 / 市值 / 财务 / 违法 四条路的机制与节奏(退市风险警示 → 退市整理期 15 日 → 摘牌)
- `relist_facts`:摘帽条件与公告节奏(事实 · 不写涨幅)
- **不出 level / recommend / 强制减仓 / 清仓**

## 退市新规四类指标(方法论 · 联网核 ✅ 沪深交易所 2024-04-30 · 2024-10-30 · 新浪 2025-01-10 · 时代周报 / 21 经济)

| 类别 | 指标(现行) | 旧文错在哪 | 怎么算距离 |
|---|---|---|---|
| 财务类(年报触发 · 先 *ST · 次年仍触即退) | 主板:净利润为负 ∧ 营收 <**3 亿**(原 1 亿);创业板 / 科创板:亏损 ∧ 营收 <**1 亿**;净资产为负;审计保留 / 否定 / 无法表示意见;半数以上董事无法保证年报真实 | 「4 年连续亏损退市」是 2020 前旧规;「主板 <1 亿 / 创科 <3,000 万」是 2024 前口径 | `query_financial_statements(code, n_quarters=8)`:最近年报净利 / 扣非、营收 vs 线、净资产;审计意见走 `search_announcement` |
| 交易类(20 个交易日连续 · 直接退,无 *ST 缓冲) | 面值:收盘 <1 元;市值:主板 <**5 亿**(2024-10-30 起 · 原 3 亿)· 创 / 科 / 北 <3 亿;成交量与股东人数指标按各板细则 | 「市值主板 3 亿 / 创业板 5 亿」写反;「流通股 <100 万股」不是现行指标 | `query_daily_quotes(code, limit=25)`:收盘 / 1 元 − 1 · 总市值 / 线 − 1 · 连续日数 |
| 规范类 | 资金占用 / 信披重大缺陷 / 内控否定或无法表示意见 / 未按期披露 → *ST,限期未整改即退 | 旧「ST 警示 = 1 项审计无保留」混淆 | `search_announcement(code, days=730, keyword="资金占用|内控|监管函|立案")` |
| 重大违法类 | 财务造假(造假金额与占比按细则分档)· 欺诈发行 · 危害国家 / 公共安全 | 旧「主营 50%+ 虚假」不是细则口径 | 证监会立案 / 行政处罚事先告知书公告 |

节奏:年报披露后 → *ST(退市风险警示)→ 次年年报仍触 → 终止上市 → 退市整理期 15 个交易日(名带「退」)→ 摘牌;交易类无缓冲;主动退市(吸收合并等)另计。

## PG 读数(2026-09-05 · `daily_quotes` × `stocks`)

| 读数 | 数字 | 读法 |
|---|---|---|
| ST 桶 → t20(2024-09-01 ~ 2026-08-05) | *ST(108 只 · n=45,427)+1.69 / 48.4% · p10 −18.5 / p90 22.9;ST(109 只)+1.91 / 50.2% · p10 −15.8;非 ST(5,370 只)+2.73 / 53.0% · p10 −13.6 | 均值差 1pp、左尾宽 5pp;红旗挡在下注面外,不是「必退」 |
| 存量与退市 | ST 109 · *ST 97 · 名含「退」15(退市整理);2024 起退市 82 只里带 ST 名 46;`decisions` ST 名样本 13 | — |
| 面值线 | 2024 起曾连续 20 日收盘 <1 元 39 只 → 34 只已退(87%)· 5 只仍在;2026-09-03 收盘 <1 元 1 只 · <1.5 元 26 · <2 元 60 | 面值退是最硬的路;<1.5 元且下跌趋势 = 最先看的距离 |
| 退市数 | 2024 52(主板 46 · 创业板 6 · 近九成主板 · 面值退主力)· 2025 29(主板 24 · 创业板 5 · 媒体 29 ~ 31 · 主动退市 6:海通 / 中航产融 / 中国重工等)· 2026 至 09-04 3(德邦股份 03-31 主动 · 东通退 01-22 · 广道退 920680 01-05 北交所) | 旧「2025 ~ 2026 进一步加严」→ 数量反而降,结构转向主动退市 |

「死扛 *ST 6 次平均回撤 −45%」「摘帽前 30 天 +10 ~ 15% · 公告日 +5 ~ 8% · 后 30 天 +5 ~ 15% · 摘帽后反弹概率 60%+」「摘帽 = 短期反弹机会 · skill-7 / skill-9 联动」:无摘帽事件表,全部删;摘帽只写条件与节奏。

## 摘帽事实(方法论 · 交易所规则)

- *ST 撤销:年报后不再触及财务类情形(净利 / 营收 / 净资产 / 审计意见同时达标),公司申请、交易所审核;ST 撤销:规范类事项整改完成经核查。
- 节奏:年报披露 → 申请 → 交易所同意 → 停牌一日 → 复牌去前缀;`stocks.name` 前缀随之变,`redflag_daily` 次日自动灭旗。
- 与本系统的关系:摘帽只是红旗灭,不是下注理由;进不进候选面看方向与点火(D6 / D7)。

## 数据面(2026-09-05 核)

- `get_realtime_quote_extended(code)`(name 前缀就是状态)· `query_financial_statements(code, n_quarters=8)`(净利 / 营收 / 净资产)· `query_daily_quotes(code, limit=25)`(面值 / 市值距离)· `search_announcement(code, days=730)`(审计意见 / 立案 / 处罚 / 摘帽申请)· `get_company_profile`(板块 → 用哪条线)。
- 机械面:`redflag_daily` hard① / hard②(`audit_opinion_annual` 覆盖 < 阈值期用 ST 代理并标 proxy);红旗宇宙 = `stocks.delist_date IS NULL`。

## 历史决策对照(D8.4)

`decisions` 无 `delisting_grade` 字段;ST 名样本 13 行按 `stock_code` 查;单票走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`;会话里临时 SQL 算的数不作依据(DEC-309)。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`flag_state` · `distance`(四类各一格 · 带数据日期)· `st_bucket_reading` · `delist_path_facts` · `relist_facts`。
- 本方法特有的反方:① 财务类要年报才触,季报的「亏损 + 营收不足」只是趋势;② 面值线是 20 个交易日连续,反弹一天就重算,但 34 / 39 的退出率说明极少救回;③ 红旗亮着的票任何「摘帽预期」都不是下注理由;④ 旧退市线(1 亿 / 3,000 万 / 3 亿 / 5 亿)与现行相反,算距离前先核板块与日期。

## 输出格式

```markdown
[Skill 32 · 退市读数]

delisting_reading:
  stock: "<code name · 前缀即状态>"
  date: "YYYY-MM-DD"
  flag_state: {st_delist: "亮 · *ST", audit: "灭 / 代理期"}
  distance:
    financial: "最近年报 净利 <x> · 营收 <x> vs 线 <3 亿 / 1 亿> · 净资产 <x> · 审计 <意见>"
    trading: "收盘 / 1 元 <x> · 总市值 / 线(5 亿 / 3 亿)<x> · 连续 <n> 日"
    compliance: "<公告 / 无>"
    fraud: "<立案 / 处罚 / 无>"
  st_bucket_reading: "*ST 桶 t20 +1.69 / 48.4% · p10 −18.5(非 ST −13.6)"
  delist_path_facts: "<适用的路与节奏一句>"
  relist_facts: "<摘帽条件 · 年报后申请 · 不写涨幅>"
  citations: ["[PG:daily_quotes@<date>]", "[PG:financial_statements@<期>]", "[MCP:china-invest-china-market.search_announcement@<date>]", "[WS:交易所退市细则@2024-04-30]"]
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-query-intraday__query_financial_statements` / `query_daily_quotes`
- PG 表:`stocks` · `daily_quotes` · `financial_statements` · `audit_opinion_annual`(红旗腿)
- 知识库:`policy-cases/a-share-policy-history/README.md`(退市新规在政策史里的位置)· `historical-traps/2024-2026/INDEX.md`

## 读法锚点

- **红旗是机器的,本文只解释** · 名前缀即状态
- **四类指标按现行线** · 主板 3 亿 / 5 亿 · 创科 1 亿 / 3 亿 · 面值 20 日 <1 元
- **ST 桶左尾宽 5pp** · 不是必退
- **摘帽只写条件与节奏** · 不写涨幅 · 不当下注理由
