> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 37 · Global Macro Transmit · 全球宏观传导(SPX 隔夜镜像 + 美债 / 美元背景 + 事件日历)

> 类型:数据类 · 宿主:哨兵「美股隔夜 = 读数不拦 · 竞价腿对自己的带」是机械步(`sentinel_precheck` 读标普 / 纳指期货与现货取更差者(期货只含收盘后波动 · DEC-277 ③)· 方向 β 滚动估、预期开盘对腿带(DEC-277 ③′)· 规则与时刻住 `overnight_sentinel` spec §1 第 4 条),本方法只供「个股是不是自身传导」的判读与开盘镜像一句;周会周末扫底美股 2 天;封存期货三 Project「C · 宏观传导 + 跨市场」行;用户对话(略)。

## 一句话定位

> 全球宏观事件(FOMC / 美 CPI / 非农 / 全球指数 / 大宗 / 欧日央行)→ 传导路径(美 → 港 → A)→ **A 股开盘镜像一句** + 美债 / 美元背景 + 事件日历(只记日期)· 不出 action。PG 底座(当时 SPX 源 yfinance · 2021-09 ~ 2026-09 · n=1,166 · DEC-230 起 PG `^GSPC` = iFinD,切换回补后复核):SPX 隔夜与上证次日 gap ρ 0.408、与全天 ρ 0.19 —— 镜像在开盘,全天只剩四分之一;SPX ≤ −2% 次日低开率 92% / 收跌率 56%,≥ +2% 低开率 16% / 全天 +0.59%。

## 输入契约

- `event_type`(可选):事件类型(默认自动从 macro 拉最近事件)
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约(判断字段 · 不出 action)

- `primary_event`:类型 + 来源 + **日期**(不写时刻)+ 预期(市场定价 · 来源)
- `transmit_chain`:US → HK → A 的路径描述 + SPX 隔夜桶读数(低开率 / gap 均 / 全天 / 收跌率)
- `affected_sectors_a_share`:敏感 / 中等 / 不敏感板块(假设 · 标待证;PG 只有指数级)
- `background`:美债 10Y / 美元 / VIX 现值(FRED · 带日期)· 只作背景(quant-regime 显示标签)
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);**不出 action**

## 全球宏观传导六类(方法 · 发布时点只写「凌晨 / 晚间」与日期)

| 类型 | 来源 | 发布时点(北京时间) | 传导滞后 | 读法 |
|---|---|---|---|---|
| **美联储议息**(FOMC) | 美联储官网日程(联网查 · 标源) | 决议日次日凌晨 | T+1 开盘 | 加息 / 降息本身多已定价;看 SPX 隔夜桶 + 美债 10Y 变化 |
| **美 CPI / PPI** | BLS | 晚间 | T+1 开盘 | 超预期 → 美债 / SPX 先动,A 股看隔夜桶 |
| **美 非农** | BLS | 周五晚间 | T+1(下周一) | 同上 |
| **全球指数联动**(SPX / NDX / HSI) | iFinD `^GSPC` / `^IXIC` / `HSI`(PG `benchmark_quotes` + MCP)· 哨兵期货读数 | 隔夜 | T+0 开盘 | **PG 桶**:SPX ≤ −2% 低开率 92% · −2 ~ −1% 89% · ≥ +2% 16%(基线 61%);旧「跌 >1% → 低开概率 60%」偏低 |
| **大宗商品**(原油 / 黄金 / 铜 / 铁矿) | 24/7 | 隔夜 | T+0 / +1 | 板块假设(油涨 → 石化 / 煤炭;跌 → 航空 / 物流)· 待证;商品归 `commodity-futures-comprehensive` |
| **欧央行 / 日央行** | ECB / BoJ | 晚间 / 上午 | T+0 / +1 | 「美欧日流动性周期同步性 60 ~ 80%」无出处,待证 |

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = 哨兵预核包 `_MARKET_` 行**(小型标普 / 纳指当月连续读数 · worst_pct · degrade_level · PG `mechanical_precheck_daily(check_kind='us_shock')`);缺再走:
- 指数:`get_us_stock_daily('^GSPC' | '^IXIC', period)`(iFinD · 隔夜收盘)· 恒指 `get_hk_stock_daily('HSI', start, end)` / PG `benchmark_quotes` `HSI.HK`;A 股 `get_realtime_quote_extended(['000001'])` / PG `benchmark_quotes`。
- 宏观:议息 / 数据发布日程联网查官方页(美联储 / BLS / 统计局 · 标源 · **只记日期**)· `get_fred_series('DGS10' | 'DFF' | 'CPIAUCSL' | 'VIXCLS' | 'DEXCHUS', start)`(默认最近 1 年 · 全量显式 start;FRED 无 DXY,美元用 `DTWEXBGS` 贸易加权或 WebSearch 标源)· 中国侧 `get_china_macro(indicator, limit)`。

## 知识库引用(现役路径)

- `knowledge-base/historical-traps/ariston_28_analogs/`(28 份全球宏观类比卡 · 只 2 份有消费方标记 · 留 KB 全域体检)· `historical-traps/2024-2026/INDEX.md`(9-24 / GDP 案例事实)· `cross-mapping/transmission/README.md`(路径 4 美元 / 美债 → A 股 · 占位)· `macro/ariston_frameworks/F07`(宏观窗 / 微观窗切换 · 背景);不存在:`macro/global_transmit_history` · `macro_events/` · `cross-mapping/<industry>/INDEX.md`。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 美债 / 美元背景 + 案例 + 历史平均(2026-05-09 首版 · 2026-09-05 按 PG / FRED / 联网核订正)

### A · 美债 10Y / 美元指数(背景档 · 不是动作)

| 指标 | 档 | 读法(描述) | 数据支撑 |
|---|---|---|---|
| 美债 10Y > 4.5% | 强紧缩 | 外资情绪与高估值板块承压 | 创业板 2022-07-05 2825 → 10-10 2236 = **−20.9%**(PG · 旧「−28%」错);当时 DGS10 破 4 的日期待核 |
| 4.0 ~ 4.5% | 中性偏紧 | — | 2024 全年区间(待核) |
| < 4.0% | 中性偏宽 | 成长估值修复的背景 | 2024-09 DGS10 3.63 ~ 3.81(FRED ✅) |
| 美元指数 > 105 / 100 ~ 105 / < 100 | 强 / 中 / 弱美元 | A 股估值压制 / 平稳 / 回流的背景 | DXY 无 FRED 序列,用 `DTWEXBGS` 或 WebSearch 标源;「2022-10 DXY 114」待核 |

旧「双重紧缩 = 创业板必下杀 · 现金 / 银行优先」「双重宽松 = 成长股必反弹 · AI / 创新药优先」「单维度不立即行动」是动作句,已删;美债 / 美元只作背景,归 quant-regime 显示标签(DEC-212 §1.5)。

### B · 9-24 政策与全球宏观对照(PG `benchmark_quotes` · FRED · 联网核 ✅)

- 政策内容:降准 0.5 · 7 天逆回购 −0.2(1.7% → 1.5%)· 互换便利首期 5,000 亿 · 回购增持再贷款首期 3,000 亿 · 存量房贷利率下调(2024-09-24 国新办 · 旧「LPR 降息 20bp」是逆回购利率,已订正)。
- 指数:上证 09-24 +4.15%(2863)· 创业板 +5.54%(1615)· 09-30 上证 3336 / 创业板 2175 · **10-08 峰值 上证 3490(+26.9%)/ 创业板 2550** · 10-09 上证 −6.62% / 创业板 −10.59% · 10-24 上证 3280;旧「T+5 10-08 连续 5 涨停 +5%」「第 30 日 10-24 3358 +29% 峰值」错。
- 全球对照:美联储 2024-09-18 降 50bp ✅;DGS10 09-23 3.75 → 09-24 3.74 → 09-30 3.81(FRED ✅);「DXY 09-23 100.4 跌破 100」待证。「全球双重宽松 + 政策跟进 = regime 切换 · 必行动」删:切换识别归 quant-regime,本方法只记读数。

### C · GDP 2024-01-17 传导案例(PG · 订正)

- 2023 GDP +5.2%(预期内);上证 01-16 2894 → 01-17 2834(−2.09%)· t5 −0.45% · t10 −1.59% · t20 +5.46%;01-29 2883 → 02-05 2702(−6.28%);旧「1-17 至 2-17 −11.74%」对不上 PG(`trap-2024-01-gdp.md` 同改)。读法:利好兑现 = 方向对、幅度小(macro-info skill-77)。

### D · 六类事件 A 股传导读数(只有 SPX 行有 PG · 其余待证)

| 事件类型 | 读数 | 来源 |
|---|---|---|
| **SPX 隔夜**(当时源 yfinance ^GSPC × 上证 · 2021-09 ~ 2026-09 · n=1,166 · 切换后按 PG `^GSPC` 复核) | ≤ −2%(n=36):低开率 92% · gap −0.78 · 全天 −0.42 / 收跌 56%;−2 ~ −1%(n=117):89% · −0.32 · −0.24 / 62%;−1 ~ 0(n=397):73% · −0.13 · −0.06 / 53%;0 ~ 1%(n=445):52% · +0.04 · +0.08 / 43%;1 ~ 2%(n=139):29% · +0.15 · +0.19 / 36%;≥ +2%(n=32):16% · +0.44 · +0.59 / 34%;基线 61% · −0.05 · +0.01 / 48%;ρ(gap)0.408 · ρ(全天)0.19 | PG(当时 SPX 源 yfinance) |
| FOMC 加息 / 降息超预期 · 美 CPI 超预期 · 非农超预期 · 原油单日 >5% | 旧「T+1 −1.2% / 70% · +1.5% / 65% · −0.8% / 60% · −0.5% / 50% · 板块分化 70%」**待证**(无事件日样本;复算路径:FRED `DFEDTARU` 变动日 × `benchmark_quotes`) | 待证 |

### E · 防训练数据偏见红线(保留)

❌ 「美联储一定降息 → A 股一定涨」(忽视定价)· 「GDP 高 → A 股高」· 「美债跌 → A 股一定涨」(忽视滞后与同步性)。
✅ 必查:美债 10Y / 美元 / VIX / 南向 · 两融(北向 daily 已退役 · DEC-113)现值带日期;隔夜桶读数只说开盘;传导偏差就写偏差,不硬凑。

## 本方法的判断字段与反方问题

- 判断字段:`primary_event`(日期 · 来源)· `transmit_chain`(SPX 桶读数)· `affected_sectors_a_share`(假设 · 待证)· `background`(FRED 现值带日期);每条依据带 `[MCP:macro.get_fred_series@…]` / `[MCP:us-market.get_us_stock_daily@…]` / `[WS:federalreserve.gov@date]` / `[KB:historical-traps/…]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 隔夜镜像只到开盘(ρ 全天 0.19),把它当全天方向是不是过度外推;② 事件本身是否已定价(FOMC 决议前美债已走完);③ 「传导」是全球风险偏好共振还是个股自身传导(哨兵按方向 β 滚动估 · 回落 0.25 · DEC-277 ③′ · 2026-08-19 按 β=1 四张全错);④ 板块敏感度表有没有 PG 行业读数,没有就是假设。

## 工作流(Phase 1-2)

### Phase 1: 全球事件 + 传导路径
MCP 拉 global_events + FRED + SPX + HSI + 中国宏观对照。

### Phase 2: 6 类型判定 + 板块影响 + 输出

## 输出结构

```markdown
[Skill 37 Global Macro Transmit · 全球 → A 股]

---
global_macro_transmit:
  date: "YYYY-MM-DD"
  primary_event: {type: "fomc_meeting", source: "Federal Reserve", date: "<决议日 · 北京时间次日凌晨>", market_pricing: "<来源 · 概率>"}
  overnight: {spx_pct: <x>, ndx_pct: <x>, futures_read: "<哨兵 _MARKET_ 行 worst_pct · degrade_level>"}
  transmit_chain:
    - {market: "a_share_open", read: "SPX 桶 → 低开率 <%> · gap 均 <%>(PG n=1,166)"}
    - {market: "a_share_day", read: "全天 ρ 0.19 · 收跌率 <%> · 只作镜像不当方向"}
  affected_sectors_a_share: {hypothesis: ["AI 算力", "半导体", "创新药"], evidence: "待证 · 无行业级 PG"}
  background: {dgs10: <x>, usd_index: "<DTWEXBGS 或 WebSearch 标源>", vix: <x>, asof: "<FRED 日期>"}
  reasoning: "事件 · 隔夜桶 · 背景 · 自身传导与否"
  falsification: "开盘偏离桶读数 ≥1% / 央行对冲 / 监管干预 → 镜像失效(一句机器可判 · 带数字)"
  citations: ["[WebSearch:<官方日程页>@…]", "[MCP:macro.get_fred_series@…]", "[MCP:us-market.get_us_stock_daily@…]", "[KB:historical-traps/2024-2026/INDEX.md]", "[HIST:decisions]"]
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## 联动读口

- MCP:`mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*`;PG:`benchmark_quotes` · `mechanical_precheck_daily` · `decisions`(D8.4)。
- 同 cluster:skill-33 / 34(汇率 · AH)· skill-35(映射股);跨 cluster:`macro-info-comprehensive`(skill-77 中国宏观事件 · skill-76 南向)· `quant-regime-comprehensive`(四象限显示标签 · 切换 5 信号)· `commodity-futures-comprehensive`(大宗)。

## 锚点

- **隔夜镜像只到开盘**(ρ gap 0.408 · 全天 0.19);SPX ≤ −2% 低开率 92% / 收跌 56%,≥ +2% 低开率 16% / 全天 +0.59%。
- **哨兵美股读数是机械步**(期货与现货更差者 · 市场级不拦 · 方向 β 与对带规则住 spec);本方法只判「自身传导与否」。
- **美债 / 美元只作背景**,归 quant-regime 显示标签;「必下杀 / 必反弹 / 必行动」不写。
- **六类事件只有 SPX 行有 PG**,其余待证;日历只记日期与「凌晨 / 晚间」。
- **案例按 PG / FRED 订正**:9-24 峰值 10-08 3490 · 创业板 2022 −20.9% · GDP t5 −0.45%。
- 北极星:把研究优势转化为可度量的超额收益;全球宏观给开盘一个镜像、给估值一个背景,不是买卖信号。

