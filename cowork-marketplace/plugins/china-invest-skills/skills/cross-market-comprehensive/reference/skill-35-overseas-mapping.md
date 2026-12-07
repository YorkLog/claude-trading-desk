> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 35 · Overseas Mapping · 海外映射识别(A 股 → 全球同业 1:N 的估值锚坐标)

> 类型:数据类 · 宿主:valuation Comps 海外 peer 估值锚(skill-16)· ICR / 研判场沿链海外节点佐证(`node_supply_chain_mapping.md` · DEC-120 佐证不是主入口)· 周末美股扫底关键映射股 · 用户对话(略);映射表是「凭感觉首版」,代码与财报一律运行时真核。

## 一句话定位

> 输入 1 只 A 股 → 输出 N 只全球同业(美股 / 港股 / 全球)的对照:关系(同业 / 客户 / 供应商)· 可比红线(同主营 / 同客户结构 / 同技术代际)· PE / ROE / 增速对照(**现查带日期**,不抄快照)· 给 Comps 估值锚与沿链佐证提供海外坐标 · 不出 action。同业偏离没有落库面可回测,只作坐标。

## 输入契约

- `a_share_code`(必需):A 股 6 位代码
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `primary_target`:A 股代码 + 名称
- `industry`:9 大行业之一
- `peer_mapping`:N 同业(market + ticker + relation + pe_ttm + roe_3y_avg + growth_yoy)
- `comparison_summary`:A 股 PE vs peer 平均 PE + premium_pct + growth_advantage
- `confidence`:1-10 · 落库不上卡(DEC-171)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算映射)

## 9 大行业映射(`cross-mapping/INDEX.md` 首版 · 代码订正 · 运行时 MCP 真核)

| 行业 | A 股代表 | 美股映射 | 港股映射 | 全球映射 |
|---|---|---|---|---|
| **白酒** | 600519 茅台 / 000858 五粮液 | BUD / DEO(类比 · 非同业) | — | RI.PA(Pernod) |
| **消费电子** | 002475 立讯 / 002241 歌尔 | AAPL(客户 · 非同业) | 02382 舜宇;鸿海台股 2317(旧「2317.HK」错) | 6758.T Sony |
| **新能源车** | 002594 比亚迪 / 300750 宁德 | TSLA(主营结构差 >30% · 不可比) | 01211 比亚迪 H · 03750 宁德 H | 7203.T Toyota / VOW3.DE |
| **半导体** | 688981 中芯 / 002371 北方华创 | NVDA(fabless · 不可比)/ AMAT / KLAC | **00981 中芯 H**(旧「0660.HK」错) | 005930.KS 三星 · TSM |
| **生物医药** | 600276 恒瑞 / 603259 药明 | MRK / PFE / JNJ | **01276 恒瑞 H** · 01093 石药 | NVO |
| **平台科技** | — | META / GOOG / AMZN | 00700 腾讯 · 09988 阿里 | — |
| **银行保险** | 601398 工行 / 601318 平安 | JPM / BRK.B | HSBC 00005 · 01398 工行 H · 02318 平安 H | ALV.DE Allianz |
| **地产** | 000002 万科 | SPG | 02202 万科 H · 01109 华润置地 · 00688 中海 | VNA.DE Vonovia |
| **半导体设备** | 002371 北方华创 / 002129 中环(硅片 · 非设备) | AMAT / KLAC / LRCX | — | ASML.AS |

`search_us_peers(a_code)` 解析的就是这张表(0 命中返 [] · 可能 A 股不在 9 大行业);节点级镜像(美股 CPO 激光节点 ↔ A 股光芯片节点)见 `node_supply_chain_mapping.md`。

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = valuation Comps 的海外 peer 行 / 证据包 seg5 估值段**;缺再走:`search_us_peers(a_code)`(映射清单)· `get_us_stock_daily(ticker, period)`(iFinD 前复权 · ADR / 美股 · 指数 `^GSPC`)· `get_sec_filings(ticker, filing_type, limit)`(10-K / 10-Q · 需 UA 环境变量)· `get_hk_stock_daily(code, start, end)`(含 `HSI` / `HSTECH`) · `get_ah_premium(a_code)`;A 侧 `get_realtime_quote_extended([a_code])`(name · `pe_ttm` · `mcap_yi`)· `query_financial_statements(code, n_quarters)` / `get_financial_statement(code)` · `get_consensus_eps(code)`。
- 海外 PE / ROE 现查后带日期与来源;南向持仓走 macro-info skill-76(`query_southbound_flow`),本方法不重复调。

## 知识库引用(现役路径)

- `knowledge-base/cross-mapping/INDEX.md`(9 大行业 1:N 表 · 首版)· `cross-mapping/node_supply_chain_mapping.md`(节点级镜像 · DEC-120)· `cross-mapping/transmission/README.md`(路径 1 美股 → A 股同行业 · 占位);不存在:`cross-mapping/<industry>/INDEX.md` · `<industry>/template.md` · `companies/<a_code>/profile.md`(`dossier.md` 只读)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 港股流动性事实 + 案例 + 可比红线(2026-05-09 首版 · 2026-09-05 按联网核 / PG / MCP 订正)

### A · 港股市场流动性(联网核 ✅ 港交所 2025 年度回顾 · 旧数量级错)

| 指标 | 值 | 来源 | 含义 |
|---|---|---|---|
| 港股现货日均成交 | **2,307 亿港元**(2025 前 11 月 · +43%)· 上半年 2,402 亿(+118%) | 港交所 / 证券时报 | 旧「83.67 亿港币 · 约 A 股 1/14」量级错 30 倍;A 股日均以 `daily_quotes` 当日现查 |
| 港股通日均成交 | 1,259 亿港元(2025 前三季度) | 港交所 | 南向读法归 skill-76 |
| 主板 / GEM 日均 · AH 流动性比 | 旧「主板 75 亿 / GEM <5 亿 / A÷H ≈ 5 ~ 8 倍」**待证** | — | 单票流动性档对当年市场日均定(skill-36) |

「单日成交 <1000 万 HKD = 流动性陷阱」是档位提示,对当年日均重标;港股通 vs 非港股通「差 5 ~ 10 倍」待证。

### B · 1:N 映射案例(PG `daily_quotes` · `get_hk_stock_daily` · 联网核 ✅)

#### 案例 1 · 宁德 300750 / 03750 H 上市(2025-05-20)

- H 发行价 263 HKD · 开 296 · 收 306.2(+16.43%);A 收 263 CNY · HKD/CNY 0.9222(FRED)→ H 折 282.4 → **A 比 H 便宜 6.9%**(旧「H 开 263 收 280 · A 245 · −6.3%」价格错);「12 个月港股流动性观察」「套利窗口可执行」删。

#### 案例 2 · 美的 000333 / 02390 H 上市(2024-09-17)

- 发行价 54.8 HKD ✅ · **净筹 306.68 亿港元**(旧「配股 100 亿」错)· 首日收 59.10(+7.85%);A 09-13 收 63.51 CNY(旧「65」)→ 发行折价约 21.9%(H 发行价折 CNY 约 49.6)。「12 个月内收敛速度参考茅台、招行」无出处(茅台无 H 股),删。

### C · 全球同业基本面对照(2025 快照 · 一律现查带日期)

旧表(立讯 PE 18.5 / AAPL 28.5 / 鸿海 8.0 / Sony 16.5 · 中芯 56 / TSM 22 / 三星 18)是 2025 某时点快照,**不当今天的数**;对照维度保留:PE TTM · ROE 3y · 营收增速 · 净利率 · 制程 / 客户结构。结论句「立讯估值溢价合理」「中芯 PE 必修复回 25 ~ 30」是当时判断不是规则,删。

### D · 行业不可比红线(防训练数据偏见 · 保留)

❌ 不允许跨主营业务对比:比亚迪(整车)≠ Tesla(自动驾驶 + 储能 · 业务结构差 >30%);中芯(Foundry)≠ NVDA(Fabless);立讯(代工)≠ AAPL(品牌 + 服务 · 利润率结构差 5 倍)。
✅ 可比前提:同主营(Foundry vs Foundry)· 同客户结构(全球 vs 全球 / 大陆 vs 大陆)· 同制程 / 同技术代际。

## 本方法的判断字段与反方问题

- 判断字段:`industry` · `peer_mapping`(market / ticker / relation / pe_ttm / roe_3y / growth · 现查带日期)· `comparison_summary`(PE gap · 增长差)· `mapping_grade`(强 1:N≥3 / 中 1:2 / 弱 1:1 / 无 · 描述);每条依据带 `[MCP:us-market.get_us_stock_daily@…]` / `[MCP:hk-market…]` / `[KB:cross-mapping/INDEX.md]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 「同业」是客户还是竞争对手(立讯 vs AAPL);② 主营结构差是否 >30%;③ 海外 PE 是 TTM 还是 forward,货币与会计准则差多少;④ 联动相关性有没有算过(PG 无落库面,「0.75 历史 90% 分位」是占位)。

## 工作流(Phase 1-4)

### Phase 1: 输入解析
读 a_code → 查 knowledge-base/cross-mapping/INDEX.md 找 9 大行业归类 + N 同业。

### Phase 2: 多市场实时
并行调 us_market.search_us_peers / get_us_stock_daily + hk_market.get_hk_stock_daily → N 同业实时数据。

### Phase 3: 基本面对照
P/E / ROE / 净利润率 / 营收增长率 / 护城河 / 历史 5y 走势 对照表 + 估值差距(中国 vs 海外)。

### Phase 4: 输出 + Citations

## 输出结构

```markdown
[Skill 35 Overseas Mapping · 1:N 同业映射]

---
overseas_mapping:
  date: "YYYY-MM-DD"
  primary_target: "<code name(MCP 真核)>"
  industry: "<9 大行业之一>"
  peer_mapping:
    - {market: "us", ticker: "<ticker>", relation: "客户 / 同业 / 供应商", pe_ttm: <现查>, roe_3y_avg: <现查>, growth_yoy: <现查>, asof: "<日期 · 来源>"}
    - {market: "hk", ticker: "<5 位>", relation: "…", pe_ttm: <现查>, asof: "…"}
  comparability: "同主营 / 同客户 / 同代际 三问逐项答 · 不可比原因"
  comparison_summary: {a_pe_ttm: <x>, peer_avg_pe: <x>, a_premium_vs_peer_pct: <x>, growth_gap: "…"}
  mapping_grade: "strong / medium / weak / none"
  reasoning: "关系 · 可比 · 估值差距 · 增长差"
  falsification: "主营 / 客户结构变化 ≥30% · 监管脱钩 · 汇率剧烈波动 → 同业不成立(一句机器可判 · 带数字)"
  citations: ["[KB:cross-mapping/INDEX.md]", "[MCP:us-market.search_us_peers@…]", "[MCP:…]", "[HIST:decisions]"]
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## 联动读口

- MCP:`mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-query-intraday__*`;PG:`daily_quotes` · `financial_statements` · `decisions`(D8.4)。
- 跨 cluster:`valuation-comprehensive`(skill-16 Comps · skill-55 护城河全球同业)· `company-fundamentals-comprehensive`(竞争格局 CR · 国产替代度)· ICR 沿链佐证。

## 锚点

- **映射表是首版,代码与财报运行时真核**(中芯 H 00981 · 恒瑞 H 01276 · 鸿海台股 2317)。
- **N ≥ 3 同业才有对照意义**;客户关系与同业分开标。
- **同主营 / 同客户 / 同代际才可比**;不可比就写不可比,不硬凑估值差。
- **港股日均 2,307 亿(2025)**,流动性档对当年市场日均定。
- 北极星:把研究优势转化为可度量的超额收益;海外映射给估值锚一个坐标、给沿链一个佐证,不是买点。

