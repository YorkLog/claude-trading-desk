> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 36 · HK Unique · 港股独有标的(类型识别 + 流动性档 + 结构风险描述)

> 类型:数据类 · 宿主:用户对话(略)· 沿链海外节点里的港股成员(佐证)· AH 对子的 H 侧;账户只做 A 股,港股标的只作映射 / 佐证 / 背景,不出买卖。

## 一句话定位

> 识别港股独有特色标的(细价股 / SPAC / VIE 中资股 · 红筹 / B 股 vs H 股)+ 流动性档(对当年港股日均 2,307 亿港元与港股通日均 1,259 亿定)+ 估值锚(现查)+ 结构性风险描述 · 不出 action。

## 输入契约

- `hk_code`(必需):港股 5 位代码(如 0700.HK)
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约(判断字段 · 不出 action)

- `classification`:primary_type + sub_type(四类之一)
- `liquidity`:日均成交(港元 · 30 日现查)+ 档(对当年市场日均与港股通日均的相对位置)+ 港股通标的与否 + 南向持股(macro-info skill-76 读口)
- `valuation_anchor`:pe_ttm / pb(现查带日期)+ 历史区间(有数据才写,否则标缺)
- `structural_risk`:VIE / 红筹 / 监管史 / 数据安全(描述)
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);**不出 action**

## 港股 4 大独有特色 hard-code

| 特色 | 描述 | 风险 / 机会 |
|---|---|---|
| **细价股**(< 1 港币) | 港股不强制 1 港币最低价 · 大量 0.1-1 HKD 票 | 流动性极差 · 仙股风险 · 偶有暴拉 / 出货陷阱 |
| **SPAC**(2022 港交所新机制) | 特殊目的收购公司 · 上市后并购实体 | 类似美股 SPAC · 需查并购方 |
| **中资股**(VIE / 红筹 / 中概股回港) | 阿里 / 腾讯 / 美团 / 京东 / 网易 / 百度 等 · VIE 协议控制 | 港股通独有 · 可买 · VIE 监管风险 |
| **B 股 vs H 股**(罕见) | 同公司 A 股 / B 股 / H 股三重上市 · B 股折价深 | 套利机会 · 但 B 股流动性差 |

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- `get_hk_stock_daily(code, start, end)`(iFinD · 成交量股 / 成交额港币 · 指数别名 `HSI` / `HSTECH`)· `get_ah_premium(a_code)`(A+H 才用)· 南向 `query_southbound_flow(days_back)`(全市场 · 归 skill-76;个股持股比例 MCP 无读口,标缺)· 港股 name / 实时报价:`get_realtime_quote_extended` 只收 A 股代码,港股 name 用 `get_hk_stock_daily` 返回 + WebSearch 港交所页真核。

## 知识库引用(现役路径)

- `knowledge-base/cross-mapping/INDEX.md`(§6 平台科技 / 中资股对子)· `cross-mapping/node_supply_chain_mapping.md`(港股节点成员);`knowledge-base/INDEX.md` 无细价股 / SPAC / VIE 清单;不存在:`companies/<HK_CODE>/profile.md` · `hk_market_special/` · `hk_market/4_unique_features`。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- 判断字段:`classification` · `liquidity`(档对当年日均)· `valuation_anchor`(现查带日期)· `structural_risk`(描述);每条依据带 `[MCP:hk-market.get_hk_stock_daily@…]` / `[WS:hkex.com.hk@date]` / `[KB:cross-mapping/INDEX.md]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 细价股的「暴拉」是不是庄股出货形态(港股无涨跌停);② VIE 风险是结构常态还是有新监管事件;③ 流动性档用的是当年日均还是旧数(旧「83.67 亿」量级错 30 倍);④ 港股通标的调整日历有没有核。

## 工作流(Phase 1-2)

### Phase 1: 港股代码识别 + 特色分类
读 hk_code → 识别细价股 / SPAC / VIE / B-H 4 类。

### Phase 2: 流动性 + 估值锚 + 结构性风险 + 输出

## 输出结构

```markdown
[Skill 36 HK Unique · 港股独有]

---
hk_unique:
  date: "YYYY-MM-DD"
  hk_code: "<5 位 name(港交所真核)>"
  classification: {primary_type: "cheap_stock / spac / vie_zhongzi_stock / b_h_pair", sub_type: "…"}
  liquidity: {daily_avg_amount_hkd_yi_30d: <现查>, grade: "对 2025 日均 2,307 亿 / 港股通 1,259 亿的相对档", stock_connect: true/false, southbound_holding_pct: "<无读口 · 标缺 / WebSearch>"}
  valuation_anchor: {pe_ttm: <现查>, pb: <现查>, asof: "<日期 · 来源>", history_range: "<有数据才写>"}
  structural_risk: {vie: "…", regulation_history: "…", data_security: "…"}
  reasoning: "类型 · 流动性档 · 估值锚 · 结构风险"
  falsification: "流动性骤降 / VIE 监管事件 / 港股通调出 → 档位与风险描述重写(一句机器可判 · 带数字)"
  citations: ["[MCP:hk-market.get_hk_stock_daily@…]", "[WS:…]", "[KB:cross-mapping/INDEX.md]", "[HIST:decisions]"]
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

旧例里腾讯「日均 152 亿 / 日 · PE 18.5 · pb 4.2 · 5y PE 12 ~ 65 · 南向持股 8.2%」是占位数字,已删;一律现查。

## 联动读口

- MCP:`mcp__china-invest-external-markets__*`;PG:`ah_premium_daily`(A+H 对)· `southbound_flow_daily`(全市场)· `decisions`(D8.4)。
- 同 cluster:skill-34(AH 对子)· skill-35(映射)· skill-33(定价);跨 cluster:`macro-info-comprehensive`(skill-76 南向)· `governance-risk-comprehensive`(结构风险的事实核)。

## 锚点

- **细价股**(< 1 HKD)= 流动性极差 · 仙股 / 出货陷阱形态(港股无涨跌停);**SPAC** 必查并购方;**VIE 中资股** 港股通可买 · 监管风险描述;**B-H** 罕见 · B 股流动性差。
- **流动性档对当年市场日均**(2025 年 2,307 亿港元 · 港股通 1,259 亿),不抄旧数。
- **「南向 5d 净流出 >100 亿 = 港股通退潮信号」改为描述**:PG `southbound_flow_daily` 5 日累计 ≤ −100 亿(2021 起 n=57)对沪深 300 t5 +0.13 / 61.4% · t20 −0.83 / 36.8%,方向不一致;南向读法归 skill-76。
- **不出 action**:港股标的只作映射 / 佐证 / 背景。

