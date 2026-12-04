> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `regulatory-specialty-comprehensive`(入口已降 reference · 留档)迁来,现住 `limit-move-comprehensive`;读法入口见本簇 SKILL.md 方法表。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 75 · 注册制深度(创业板 / 科创板的估值坐标与硬科技四维度 · 指路件)

> 类型:数据类 · 本文是**指路件**:板块级估值坐标本文给,行业级估值锚归 `valuation-comprehensive`(`query_sw_industry_valuation` / Comps),产业地位与研发质量归 `company-fundamentals-comprehensive`;不出 `registration_grade` 四档、「优质硬科技 / 题材炒作」判、板块仓位。

## 一句话定位

> 先认板块坐标(市值 / PE / 亏损占比),再把「这家是不是硬科技」拆成四个可查的事实维度交给对应 cluster;旧的行业 PE 区间表是 2025 快照,一律现查。

## 输入契约

- `stock_code`(必需 · 300 / 301 / 688 / 689)· `eval_date`(可选)

## 输出契约(判断字段)

- `board_coordinates`:总市值 / pe_ttm / 亏损占比 在板块分布里的位置(PG)
- `subtrack_facts`:细分赛道(主营 · `query_main_business_segment`)· 同业列表(`get_industry_members`)
- `hard_tech_facts`:研发费用率 · 研发人员占比(若披露)· 专利(公告 / 年报)· 客户结构 —— 四个事实,不合成分数
- `route`:估值锚 → valuation;产业地位 → company-fundamentals;连板 / 一字板 → limit-move
- **不出 registration_grade / 估值区间表 / 「4 维度全达标 = 优质」**

## 板块坐标(方法论 · PG `daily_quotes` 2026-09-03)

| 板块 | 总市值 p10 / p50 / p90(亿) | pe_ttm 中位 | 亏损或无 PE 占比 | 读法 |
|---|---|---|---|---|
| 创业板(1,408) | 24.5 / 50.8 / 192.3 | 58.3 | 33.1% | 三分之一无 PE,「创业板 PE 25 ~ 40x 中枢」是 2025 印象 |
| 科创板(617) | 24.6 / 75.5 / 464.7 | 73.4 | 35.0% | PE 200+ 的「故事板块」看 PS / EV-Revenue(valuation) |
| 主板(3,192) | 27.2 / 73.2 / 451.1 | 31.6 | 28.1% | 对照 |
| 北交所(340) | 10.0 / 16.5 / 44.4 | 37.2 | 17.4% | 对照(skill-74) |

行业级(「科创板半导体设备 PE 60x · 创业板锂电 25x · 创新药 80x …」)是 2025 快照且无表源,已删;现查 `query_sw_industry_valuation(industry)` / `query_index_valuation` / valuation Comps,带日期。

## 硬科技四维度(方法论 · 只作事实维度,不设阈值)

| 维度 | 查什么 | 读口 | 旧阈值为什么删 |
|---|---|---|---|
| 研发强度 | 研发费用 / 营收(近 4 季)· 资本化比例 | `query_financial_statements(code, n_quarters=8)` | 「≥10% / 行业中位 ≥5%」无行业分布表源;行业中位现查 |
| 研发人员占比 | 年报披露数 | `search_announcement(code, keyword="研发人员")` / 年报 | 「≥40%」无出处 |
| 专利 | 发明专利数与占比 · 年报 / 公告 | `search_announcement` · WebSearch | 「同业前 5 · 发明 >60%」无出处 |
| 客户结构 | 前五大客户占比 · 头部 / 海外客户 | `query_main_business_segment` · 年报 | 「头部 + 全球 = 真竞争力」是描述 |

四维度产出四个事实句,不合成「优质 / 良好 / 一般 / 题材炒作」;产业地位与竞争格局归 company-fundamentals(CR3 / CR5 · 国产替代度)。

## 规则与读数的家(指路)

- 涨跌停 ±20% · 新股前 5 日不设 · 门槛:skill-31(带日期);「±20% = 风险 2 倍」「一字板概率 30 ~ 50%(首日)/ 20 ~ 40%(利好)」「封单 / 流通市值 >5% 强一字 · <1% 弱一字」:一字板与封单读数在 limit-move cluster(PG 已算),本文不写概率。
- 「2024 某科创板半导体股一个月 −45% · 2025 某创业板 AI 股 PE 200 → 50 亏 −75%」:匿名案例无出处,删;要案例走 `historical-traps/2024-2026/INDEX.md` 已核条目。
- 「科创板外资 / 公募持仓敏感 · 北向」:北向 daily 已退役(DEC-113);机构持仓走 `query_fund_crowding` / `query_shareholders_history`。

## 数据面(2026-09-05 核)

- `query_daily_quotes`(市值 / PE)· `query_financial_statements`(研发 · 营收增速)· `query_main_business_segment`(主营 · 2025Q4 top1 占比口径疑重复,留待)· `get_industry_members` / `query_sw_industry_valuation`(同业与行业 PE)· `get_research_reports` / `query_consensus_revision`(卖方)· `search_announcement`。

## 历史决策对照(D8.4)

`decisions` 无 `exchange` 字段,按 300 / 688 前缀筛;单票走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`;会话里临时 SQL 算的数不作依据(DEC-309)。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`board_coordinates` · `subtrack_facts` · `hard_tech_facts`(四个事实句)· `route`。
- 本方法特有的反方:① 板块 PE 中位差是行业构成差,拿「科创板 73 vs 主板 32」说贵是错读;② 研发费用率高可能是营收小,先看营收量级;③ 「国产替代度」是 company-fundamentals 的题,本文别顺手打分;④ 无 PE 的三分之一公司用 PE 分位会被静默剔除,报分位时写 n。

## 输出格式

```markdown
[Skill 75 · 注册制深度 · 指路]

registration_deep:
  stock: "<code name>"
  date: "YYYY-MM-DD"
  board_coordinates: {board: "star", mcap_yi: <x>, mcap_pctile: "<对 p50 75.5>", pe_ttm: <x>, pe_pctile: "<对中位 73.4 · n 含 PE 者>"}
  subtrack_facts: "主营 <…>(占比 <%>)· 同业 <…>"
  hard_tech_facts: ["研发费用率 <%>(近 4 季)", "研发人员占比 <%>(年报 <年>)", "发明专利 <n>(<来源>)", "前五大客户 <%> · 海外 <%>"]
  route: "估值锚 → valuation(query_sw_industry_valuation <行业>)· 产业地位 → company-fundamentals · 连板 → limit-move"
  citations: ["[PG:daily_quotes@<date>]", "[PG:financial_statements@<期>]", "[MCP:china-invest-china-market.search_announcement@<date>]"]
```

## Dependencies

- MCP:`mcp__china-invest-query-intraday__*` / `mcp__china-invest-china-market__get_industry_members` / `search_announcement` / `get_research_reports`
- PG 表:`daily_quotes` · `financial_statements` · `main_business_segment` · `sw_industry_daily`
- 知识库:`historical-traps/2024-2026/INDEX.md`

## 读法锚点

- **板块坐标本文给,行业锚现查** · 创业板 PE 中位 58.3 · 科创板 73.4 · 三分之一无 PE
- **硬科技四维度是事实不是分数**
- **一字板 / 封单 / 连板归 limit-move** · 估值归 valuation · 地位归 company-fundamentals
- **不出档、不出配比**
