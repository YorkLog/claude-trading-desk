> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `regulatory-specialty-comprehensive`(入口已降 reference · 留档)迁来,现住 `microstructure-comprehensive`;读法入口见本簇 SKILL.md 方法表。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 74 · 北交所深度(市值 / 估值 / 专精特新 / 龙头现查)

> 类型:数据类 · 「白名单四档 + 15% 板块上限 + 龙头池死名单」已出钱路(候选看方向 D6 · 仓位以损定仓 DEC-193);本文的产出是把一家北交所公司放回北交所分布里的三个坐标(市值 · PE · 成交)+ 专精特新事实 + 龙头现查快照,供研判场沿链看北交所成员时用。

## 一句话定位

> 北交所内的市值 / PE / 成交三坐标 + 专精特新与转板事实 + 成交前 10 现查;不出白名单档、板块上限、`board_constraint_check`。

## 输入契约

- `stock_code`(必需):920 开头
- `eval_date`(可选)

## 输出契约(判断字段)

- `bse_coordinates`:总市值(亿 · 北交所分位)· pe_ttm(北交所分位)· 20 日均成交(亿 · 分位)
- `specialized_facts`:国家级小巨人(批次 · 公告)/ 省市级 / 无 · 来源日期
- `leader_snapshot`:北交所成交前 10(现查 · 带日期 · 剔「N」新股)里有没有它、行业内北交所同业有谁
- `growth_facts`:近 8 季营收 / 净利增速(`query_financial_statements`)· 机构持股(`query_shareholders_history` 若有)
- **不出 whitelist_grade / board_constraint_check / 「不允许进 P0」**

## 北交所分布坐标(方法论 · PG 2026-09-05 · 见 skill-30 表)

| 坐标 | 北交所分布 | 读法 |
|---|---|---|
| 总市值(2026-09-03) | p10 10.0 / p50 16.5 / p90 44.4 亿;最大 蘅东光 920045 约 502 亿 | 「流通市值 >50 亿核心 / 20 ~ 50 优选 / 10 ~ 20 次主流 / <10 避免」四档没有数据面,改报分位 |
| pe_ttm(2026-09-03) | 中位 37.2 · 亏损或无 PE 17.4%(主板 31.6 / 28.1% · 创业板 58.3 / 33.1% · 科创板 73.4 / 35.0%) | 「北交所估值天花板低 / PE 15 看似低估」是印象;估值贵不贵归 valuation cluster 现查 |
| 20 日均成交(2026-08-06 ~ 09-03) | p50 0.246 / p90 1.20 亿;前 10 见 skill-30 | 分位 + 可执行性,不分档 |
| 30% 板与爆量 | 30% 板 n=748 t20 +5.71 / 45.0%;3 ~ 10 亿桶 t20 −5.20 / 29.2% | 爆量出货读数见 skill-102 |

## 专精特新与规模事实(联网核 ✅ 工信部 / 北交所 / 新京报 / 央广 · 2026-09-05)

- 国家级专精特新小巨人六批:2019 第 1 批 248 · 2020 第 2 批 1,744 · 2021 第 3 批 2,930 · 2022 第 4 批 4,357 · 2023 第 5 批 3,671 · 2024 第 6 批 3,012;累计公示 15,962 家 · 现存 14,704 家(复核未通过的被移出)。
- 北交所:2026-07-24 上市公司 330 家 · 年内新股 51 只(08-19)· 2026 前 7 月受理 102 家;国家级小巨人占比 55.33%(近六成)· 省市级专精特新 >80% · 2026 新股专精特新占比 90%。
- 读法:专精特新在北交所是**常态标签**(六成),不是稀缺资质;「双重身份 = 估值溢价」无数据面,删。转板(北交所 → 沪深)按公告事实写,不写预期。
- 旧「北交所约 240 家 · 专精特新 40 ~ 50% · 4 批小巨人 · 龙头池:七丰精工 873169 / 纳科诺尔 832522 / 骏创科技 833533 / 派特尔 836871」全部过时(代码段作废),已删;龙头现查走 PG 成交前 10 + `get_small_cap_ranking(min_mcap_bn=0)`(小盘工具默认区间 50 ~ 200 亿总市值,不传 0 会把多数北交所票筛掉)。

## 数据面(2026-09-05 核)

- `query_daily_quotes(code, limit=65)`(成交 / 市值 / PE)· `query_financial_statements(code, n_quarters=8)`(营收 / 净利增速)· `query_shareholders_history` / `get_actual_controller`(股东结构 · 若有北交所行)· `search_announcement(code, days=365, keyword="专精特新|小巨人|转板")`(资质与转板公告)· `get_small_cap_ranking(min_mcap_bn=0)`(小盘榜 · 调用时传 `min_mcap_bn=0`:默认区间 50 ~ 200 亿会把多数北交所票筛掉 · 北交所是否在内按返回值)。
- 证据包资金行缺北交所;`decisions` 北交所 0 行;`get_industry_members("北交所")` 不是板块读口。

## 历史决策对照(D8.4)

`decisions` 按 `stock_code like '92%'` 筛当前 0 行(无同板历史对照,如实写);单票走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`;会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`bse_coordinates` · `specialized_facts`(带公告日期)· `leader_snapshot`(带日期)· `growth_facts`。
- 本方法特有的反方:① 成交前 10 里「N」新股是首日不设涨跌幅的量,不是龙头;② 专精特新六成是常态,拿它当「稀缺资质」是把标签当论点;③ 北交所 PE 中位 37 与主板 31 相近,「便宜」要拿行业 PE 现查;④ `decisions` 无北交所样本,任何「历史同档 t60」都无出处。

## 输出格式

```markdown
[Skill 74 · 北交所深度]

bse_deep:
  stock: "<920xxx name · MCP 真核>"
  date: "YYYY-MM-DD"
  bse_coordinates: {mcap_yi: <x>, mcap_pctile: "<对 p10 10.0 / p50 16.5 / p90 44.4>", pe_ttm: <x>, pe_pctile: "<对中位 37.2>", amt20_yi: <x>, amt_pctile: "<对 p50 0.246 / p90 1.20>"}
  specialized_facts: "国家级小巨人 第 N 批(公告 <日期>)/ 省级 / 无"
  leader_snapshot: "北交所 20 日均成交前 10(<日期>):… · 本票 <在 / 不在> · 同业北交所:<…>"
  growth_facts: "近 8 季营收 <%> · 净利 <%> · 机构持股 <% · 若有>"
  citations: ["[PG:daily_quotes@<date>]", "[PG:financial_statements@<期>]", "[MCP:china-invest-china-market.search_announcement@<date>]", "[WS:北交所 / 工信部@<date>]"]
```

## Dependencies

- MCP:`mcp__china-invest-query-intraday__*` / `mcp__china-invest-china-market__search_announcement` / `get_small_cap_ranking` / `mcp__china-invest-china-market__*`
- PG 表:`daily_quotes` · `stocks` · `financial_statements`
- 知识库:`tenbagger-genesis/case-030-835185-贝特瑞-负极材料/profile.md`

## 读法锚点

- **三坐标报分位** · 市值 p50 16.5 亿 · PE 中位 37.2 · 成交 p50 0.246 亿
- **专精特新是常态标签** · 55.33% · 不当稀缺资质
- **龙头现查带日期** · 前 10 快照 · 剔新股
- **不出白名单档与板块上限**
