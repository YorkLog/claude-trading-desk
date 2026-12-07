> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 33 · Cross-Market Pricing · 跨市场定价对比(同标的三地定价的事实层)

> 类型:数据类 · 宿主:valuation Comps 海外锚 · 证据包 seg5 AH 行 · 周末美股扫底关键映射股 · 用户对话(略);账户只做 A 股、无港股通交易通道(DEC-214),「套利」在本系统里不是动作,偏离只翻成估值锚与拥挤背景。

## 一句话定位

> 单标的在美股 / 港股 / A 股的定价用**同日汇率**(FRED `DEXCHUS` / `DEXHKUS`)换算到同一货币,报偏离度档(描述)+ 相对自身历史的位置 + 三地流动性差距 + 摩擦成本事实 · 不出 action。偏离度本身不预测方向:AH 对内偏离 20 日强回归(ρ −0.70 · skill-34),跨市场同业(非同股)的偏离没有落库面可算,只作估值锚坐标。

## 输入契约

- `a_share_code`(必需):A 股 6 位代码
- `peer_codes`(可选):跨市场对照清单(us / hk / global)
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约(判断字段 · 不出 action)

- `primary_target`:A 股代码 + name(MCP 真核)+ CNY 价 · `cross_market_peers`:US / HK / 全球同业 + 价格 + 市场 + 关系(同股 / 同业 / 客户)
- `fx`:USD/CNY · HKD/CNY(FRED 同日 · 标日期;不写死 0.93 / 7.18)
- `pricing_comparison`:同股 → A 相对 H / ADR 溢价 %(与 `ah_premium_daily` 自身均值 / σ 对照);同业 → 市值 / PE 对照(现查 · 带日期)
- `deviation_band`:弱(<±10%)/ 中(±10 ~ 30%)/ 强(>±30%)· **描述档**,不带「套利机会 / 高估 / 低估」动作
- `liquidity_gap`:三地日均成交(A 股 `daily_quotes` 现查 · 港股对 2025 年日均 2,307 亿港元 · 美股 `get_us_stock_daily` volume(iFinD))
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);**不出 action**

## 跨市场偏离度档(描述 · 不是触发表)

| 档 | 偏离度(同股:A 相对 H / ADR;同业:市值或 PE 比对自身历史) | 读法 |
|---|---|---|
| **强偏离正向** | ≥ +30% | A 股相对贵;先问「相对自身常态在哪」(AH 横截面中位本就 ~20% · 汽车 / 煤炭常年 50 ~ 160%) |
| **强偏离反向** | ≤ −30% | A 股相对便宜;同业口径先核可比(同主营 / 同客户 / 同代际) |
| **中等偏离** | ±10 ~ 30% | 常态区间,报相对自身均值的 z |
| **弱偏离** | < ±10% | 跨市场同步 |

旧表「触发动作:警示 · 套利机会」列删;能回归的是对内偏离不是水平(skill-34 PG:z>1 后 20 日 −6.0pp · z<−1 后 +8.2pp)。

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = 证据包 seg5 估值段 AH 行**「AH 溢价 X%(窗内分位 Y)」(iFinD 两地上市全集 · 其余票空是正常);缺再走:
- A 侧:`get_realtime_quote_extended([a_code])`(name 真核 · `mcap_yi` · `pe_ttm`)· `query_daily_quotes` / `get_stock_daily(a_code, start, end)`。
- H 侧:`get_ah_premium(a_code)`(iFinD 问财当日 + 港币现价 · 未出读 PG)· `get_hk_stock_daily(code, start, end)`(iFinD · 成交额港币)· PG `ah_premium_daily`(iFinD 单写 · 自身均值 / σ / z 自算)。
- US 侧:`search_us_peers(a_code)`(解析 `cross-mapping/INDEX.md` 首版 · 0 命中返 [])· `get_us_stock_daily(ticker, period)`(iFinD 前复权 · ADR / 指数 `^GSPC`)。
- 汇率:`get_fred_series('DEXCHUS', start)` · `get_fred_series('DEXHKUS', start)`(HKD/CNY = DEXCHUS ÷ DEXHKUS · 2025-03-18 = 0.9302 · 2025-05-20 = 0.9222)。

## 知识库引用(现役路径)

- `knowledge-base/cross-mapping/INDEX.md`(9 大行业 1:N 表 · 「凭感觉首版」· 代码以 MCP 真核为准)· `cross-mapping/node_supply_chain_mapping.md`(节点级镜像 · DEC-120 · 佐证不是主入口)· `cross-mapping/transmission/README.md`(传导路径占位 · 北向路径已退役)。
- 不存在:`cross-mapping/<industry>/INDEX.md` · `companies/<a_code>/profile.md`(`dossier.md` 只读)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## AH 摩擦成本事实 + 案例(2026-05-09 首版 · 2026-09-05 按 PG / MCP / 联网核订正)

### A · AH 摩擦成本(事实 · 联网核 ✅ 上交所 2023-11-16 通知)

| 成本项 | 港股侧 | 费率 | 来源 |
|---|---|---|---|
| 印花税 | 买卖双向 | **0.1% × 2 = 0.2%**(2023-11-17 起由 0.13% 下调) | 港交所 / 上交所港股通通知 |
| 交易征费 | 双向 | 0.0027% × 2 | 港交所规则 |
| 港股通组合费 | 港交所收 | 0.005% | 港交所规则 |
| 汇兑点差 | HKD/CNY 双向 | 0.3 ~ 0.5%(银行牌价 · 待核) | 银行 |
| 时差 | T+0(港)vs T+1(A) | 不可量化 | 规则事实 |
| **合计** | | **约 0.6 ~ 1%** | |

旧「偏离 <1.5% 不可执行 / 1.5 ~ 3% 仅大资金 / >3% 散户可做」是套利动作句,已删:本系统账户只做 A 股,摩擦成本只作「偏离读数里有多少是费用」的事实。

### B · 案例(PG `daily_quotes` 收盘 · `get_hk_stock_daily` · FRED 同日汇率 · 2026-09-05 复算)

#### 案例 1 · 招行 600036 / 03968 倒挂(联网核 ✅ 方向 · 数字按收盘重算)

- 2025-03-18:A 收 45.14 CNY · H 收 50.55 HKD · HKD/CNY 0.9302 → H 折 47.02 CNY → **(A−H)/H = −4.0%**;媒体口径「H 高于 A 0.76%」(新浪 / 中证网 03-19)用的是另一日 / 另一汇率;旧文「A 35.20 / H 41.80 / −9.45%」不是收盘口径。
- 倒挂自 2025-02-10 起(A 40.60 vs H 43.40 · 媒体)· 2024-12-31 A 溢价 +6.10% · 恒生 AH 溢价指数 03-18 收 128.51(年内 −10.13%);2026 窗内(`ah_premium_daily` 05-18 ~ 09-04)招行均 −11.9%(−14.6 ~ −8.0)—— 倒挂是持续状态;21 经济 2026-02-24「AH 倒挂增至 8 只,多为行业龙头」。
- 旧「9 天后收敛回 +3% 溢价(t9 +12.45%)」无出处,待证;窗内数据说的是没有收敛。

#### 案例 2 · 宁德 300750 / 03750 H 上市(联网核 ✅)

- 2025-05-20 H 发行价 263 HKD · 开 296 · 收 306.2(+16.43%)· 05-21 收 337.4;A 05-20 收 263 CNY · HKD/CNY 0.9222 → H 折 282.4 → **A 比 H 便宜 6.9%**(旧「H 开 263 收 280 · A 245 · −6.3%」价格错、方向对)。
- 读法:新 H 股首日的溢价 / 折价是发行定价与流动性机制事实,不是「12 个月收敛」承诺。

### C · 9 大跨市场行业映射(peer search 用 · 代码订正)

| 行业 | A 股龙头 | H 股 peer | 美股 peer |
|---|---|---|---|
| 白酒 | 600519 茅台 | -- | BUD / DEO(类比 · 非同业) |
| 消费电子 | 002475 立讯 | 02382 舜宇 · 02317 鸿海(台股 2317 为主) | AAPL · TSM |
| 新能源车 | 002594 比亚迪 | 01211 比亚迪 H | TSLA · NIO |
| 互联网 | -- | 09988 阿里 · 00700 腾讯 | BABA · TCEHY |
| 半导体 | 688981 中芯 · 002371 北方华创 | **00981 中芯 H**(旧 0660 错) | TSM · ASML |
| 银行 | 600036 招行 · 601398 工行 | 03968 招行 H · 01398 工行 H | -- |
| 保险 | 601318 平安 | 02318 平安 H | AIG · PRU |
| 医药 | 600276 恒瑞 | **01276 恒瑞 H**(旧 601607 错)· 01093 石药 | JNJ · PFE |
| 地产 | 000002 万科 | 02202 万科 H · 01109 华润置地(旧 03988 是中国银行,已删) | -- |

代码一律运行时 MCP 真核;同业可比红线见 skill-35。

### D · 偏离的收敛速度(PG · 2026-09-05)

- **同股(AH)**:对内 z 与后 20 日溢价变化 ρ −0.702(n=1,655 · 4 个月小窗);水平自相关 0.979 —— 相对自身常态的偏离会回归,水平不会。
- **同业(A vs US / HK 非同股)**:PG 无落库面,「A 股流动性溢价收敛 t30+」「散户不建议」待证,只作估值锚坐标。

## 本方法的判断字段与反方问题

- 判断字段:`pricing_comparison`(同日汇率 · 三地价格 / 市值)· `deviation_band`(描述档)· 相对自身均值的 z(同股)· `liquidity_gap` · 摩擦成本事实;每条依据带 `[MCP:hk-market.get_ah_premium@…]` / `[MCP:macro.get_fred_series@…]` / `[PG:ah_premium_daily@…]` / `[KB:cross-mapping/INDEX.md]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 汇率是不是同日(旧写死 0.93 会把 −4% 算成 −0.76%);② 同业是不是同主营(立讯 vs AAPL 是客户关系不是同业);③ 偏离是横截面惯常水平还是相对自身的偏离;④ 三地流动性差几个量级,估值差多少是流动性折价。

## 工作流(Phase 1-3)

### Phase 1: 跨市场实时数据
并行调 china_market + us_market + hk_market + macro(汇率)。

### Phase 2: 偏离计算
汇率换算 USD 基准 → 计算 A vs US / A vs HK / US vs HK 偏离度 → 跟 30 天历史均值对比 σ。

### Phase 3: 模式判定 + 输出
按 4 模式表对照 → 输出 + Citations。

## 输出结构

```markdown
[Skill 33 Cross-Market Pricing · 跨市场定价]

---
cross_market_pricing:
  date: "YYYY-MM-DD"
  primary_target: {a_share: "<code name(MCP 真核)>", price_cny: <x>, mcap_cny_yi: <x>}
  cross_market_peers:
    - {market: "hk", ticker: "<5 位>", relation: "同股 / 同业", price_hkd: <x>}
    - {market: "us", ticker: "<ticker>", relation: "客户 / 同业", price_usd: <x>, mcap_usd_yi: <x>}
  fx: {usd_cny: <DEXCHUS 同日>, hkd_cny: <DEXCHUS ÷ DEXHKUS>, date: "<FRED 日期>"}
  pricing_comparison: {ah_premium_pct: <x>, own_window_mean: <x>, own_sigma: <x>, z: <x>, peer_pe_gap_pct: <x>}
  deviation_band: "weak / medium / strong"
  liquidity_gap: {a_daily_amount_yi: <x>, hk_daily_amount_yi: <x>, us_daily_volume: <x>}
  reasoning: "同日汇率 · 偏离档 · 相对自身常态 · 流动性差距"
  falsification: "汇率单日 ≥1% / 监管事件 / 同业口径改变 → 偏离档重算(一句机器可判 · 带数字)"
  citations: ["[MCP:…]", "[PG:ah_premium_daily@…]", "[KB:cross-mapping/INDEX.md]", "[HIST:decisions]"]
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## 联动读口

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*`;PG:`ah_premium_daily` · `daily_quotes` · `decisions`(D8.4)。
- 同 cluster:skill-34(AH 对内 z)· skill-35(同业可比)· skill-36(港股流动性档)· skill-37(隔夜镜像);跨 cluster:`valuation-comprehensive`(skill-16 Comps 海外锚)· `macro-info-comprehensive`(skill-76 南向)。

## 锚点

- **同日汇率换算**,不写死;**偏离度是描述档**,不是触发表。
- **能回归的是对内偏离不是水平**(AH z 与 Δ20 ρ −0.70);同业偏离无落库面,只作估值锚坐标。
- **摩擦成本是事实**(港股印花税 0.1% × 2 · 合计约 0.6 ~ 1%),套利不是本系统动作。
- **案例按收盘 + 同日汇率重算**:招行 2025-03-18 −4.0% · 宁德 2025-05-20 A 比 H 便宜 6.9%。
- **流动性差距进读数**:三地日均成交对照当年市场日均。
- 北极星:把研究优势转化为可度量的超额收益;跨市场定价给估值锚一个海外坐标,不给下注一张套利单。

