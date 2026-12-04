> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 104 · 商品品种读数(旧「11 维度科学分析框架」改成「维度 → 数据面 → 读法」)

> 类型:数据类 · 单一商品品种(LH / m / c / cu / i / SC / au …)的主连 / 现货 / 基差 / 库存 / 持仓 / 国际六类读数的事实层。本文不产 `action_type` / 评分 / 仓位 / 止损(账户无期货通道 · DEC-214;以损定仓 DEC-193 且不对期货生效),每个维度先写数据面有没有,再写读法与去向 —— 去向只有一种:产业链上游价格一句 + 供需拐点四问的证据(`industry_chain_research` §5.7)。

## 一句话定位

> 给一个品种拼一张读数表(价格 · 基差 · 供需 · 持仓 · 国际 · 数据面),翻成研判场 / 沿链深研能用的上游读数;19 个期货工具里 5 个坏 / 空、2 个描述反向,先写缺位再写读法。

## 输入契约

- `symbol`(必需):新浪主连代码(`LH0` / `m0` / `cu0` / `SC0` / `IF0` · `get_futures_main_quotes(symbol='')` 返目录 · PG `futures_daily_archive` 在库 33 主连 + CFFEX 逐合约)
- `variety`(可选):基差 / 持仓榜品种码(基差表大写 `LH` / `M` / `CU`;持仓榜合约 `CU2610` / `CF611` · `get_position_rank_history(list_symbols=True)` 先确认写法)
- `chain_key`(可选):所属链(`agri_supply_chain` 等)· 有则先读该链 `chain.md` §2 已引的上游读数,缺才现查

## 输出契约(判断字段)

- `price`:主连 close · 5 / 20 日 % · 月度涨跌;现货价 + 来源口径
- `basis`:值 · 符号口径(商品表 basis = 现货 − 期货 · basis_rate 小数)· 品种内分位 · spot 是否静态(连续几日不变)
- `supply_demand`:库存 / 产能 / 政策(联网来源 + 日期)
- `position`:持仓榜结构读数(读 skill-106 · 大商所缺位)
- `international`:CBOT / LME / COMEX / NYMEX 价(传导与汇率归 cross-market)
- `data_face`:本次哪些工具坏 / 空 / 反向
- `upstream_line`:链上游价格一句(方向 + 幅度 + 与分位 / 成本线的距离)+ 拐点四问用得上的证据
- 不出 action / 评分 / 仓位 / 止损 / 目标价

## 维度 → 数据面 → 读法(旧 D1 ~ D11 保留维度名 · 2026-09-05 逐个真调)

| 维度 | 数据面 | 读法 / 去向 |
|---|---|---|
| D1 供需(库存 / 产能) | `get_futures_inventory('cu')` **返空**;交易所库存 / 社会库存走联网(交易所周报 · 钢联 · 卓创);生猪产能 = 国家统计局季度能繁(skill-105) | 库存分位对品种自己算;写「去库 / 累库 + 幅度」 |
| D2 政策(收抛储 / 进口 / 关税) | `get_cls_telegraph` · WebSearch;`get_futures_news_archive('LH')` **返空**(央视新闻归档 1,154 行不按品种) | 政策事件 = 拐点四问的「变化时间线」 |
| D3 宏观 | `query_china_macro` / `get_fred_series`(macro-info) | 指路,不在本文重算 |
| D4 新闻 / 突发 | `get_cls_telegraph` · WebSearch | 24h 事件 · 带链接与时点 |
| D5 资金(持仓榜) | skill-106:SHFE / CZCE 真返 · **DCE `BadZipFile`** | 结构读数,不是方向 |
| D6 技术(主连 / 基差) | `query_futures_daily(symbol)` ✅(2025-01-02 起)· `query_futures_basis(variety)` ✅(2026-03-19 起 · spot 静态全表 23.5% · 极端桶 ≥2 日 37.6% · `get_basis_anomaly_check` 带 `spot_stale_days`)· `get_futures_minute_quotes` ✅(500 根) | 5 / 20 日 % · 月度 · 基差分位与符号 |
| D7 国际联动 | `get_global_futures_spot(keyword)` ✅(88 品种 · CBOT 玉米 / 大豆 / 豆粕 · COMEX / LME / NYMEX)· **`get_cftc_cot('corn')` 真返外汇 COT**(美元 / 日元 / 欧元 …)· EIA / USDA 服务器已随 DEC-265 退役 ⇒ 联网现查官方页 | 中美 / 内外价差一句;传导归 cross-market |
| D8 季节性 | LH0 只有 2025-01 起 → 两年(skill-105 月度表);5 年规律待证(akshare `futures_main_sina` 2021 起) | 只写「历史同月」,不写「必」 |
| D9 上下游 / 替代 | 饲料(c / m)· 豆粕 ↔ 豆油 · 从主连价格比算 | 比价与利润(如猪粮比) |
| D10 持仓结构 | 同 D5 | CR4 · 净多比 · 席位 |
| D11 5 因子 | carry(近远月 · 只 CFFEX 逐合约在库,商品只主连)· basis(表)· momentum(主连 12 月不够,库只 20 个月)· basis-momentum(表 116 日)· hedging-pressure(商品 COT 缺) | 两个可算、三个待证;不做「单因子 >80% 分位 = 强信号」 |

「11 维度 0 ~ 110 评分 → strong_buy / buy / hold / trim / sell → 80% 多单 / 全清反向做空」「4 阶段主升 / 顶部 / 退潮 / 底部 → strong_buy / trim / sell / buy」「期货仓位 ≤50% 保证金」「散户 5 误区强制提示 · 13 倍杠杆 5% 反向爆仓」整段没有家:账户无通道、以损定仓、判断归庭。删,不改写。

## PG 底座(2026-09-06 复算 · 数字带表源)

### 商品基差桶 → 期货 t5 / t20(`futures_basis_daily` · 54 品种 pooled · 2026-03-19 ~ 09-03 · 快照日 lead · n=5,184 · 基线 t20 +0.13 / 47.5%)

| basis_rate | <−5% | −5 ~ −1% | ±1% | +1 ~ +5% | +5 ~ +15% | >+15% |
|---|---|---|---|---|---|---|
| n | 362 | 789 | 1,357 | 1,464 | 964 | 248 |
| t5 | −1.69 | −0.76 | −0.11 | −0.04 | +0.62 | +1.17 |
| t20 / 胜率 | −1.30 / 44.2% | −1.60 / 35.0% | −0.28 / 48.3% | −0.52 / 45.9% | +1.95 / 53.6% | **+6.78 / 72.6%** |

读法:方向是「期货向现货收敛」(期货深升水 → 后 20 日跌 · 期货深贴水 → 后 20 日涨),但**极端桶混着静态现货**:现货价与前一日相同的行全表占 23.5%,而 `|basis_rate| > 0.15` 的极端桶里 ≥2 日静态占 37.6%(分品种 A 78.6% · PX 58.1% · J 53.8% · JM 56.4% · 2026-09-08 `#470` 口径,`get_basis_anomaly_check` 返 `spot_stale_days`);FU +38% / JM +31% / JD +21% / SH −180%(2026-09-03)多半是静态现货配着期货独跌 —— 先核 spot 连续几日不变,再决定能不能引;**只写方向,不当信号**。

### 品种基差常态(表内 116 日 basis_rate 均值 · 不设统一阈值)

FU +36% · JM +31% · JD +13% · CF +9.6% · CY +9.4% · FG +9.1% · MA +3.7% · M +3.4% · L +3.1% · BR +2.8% · OI +2.6% · EG +2.6% · HC +1.2% · EB +1.1% · CU +0.1% · AU 0 · AL −0.2% · C −1.2% · LH −1.5% · BU −1.6% · I −3.2% · J −4.2% · A −6.0%。`get_basis_anomaly_check` 默认 2% 阈值会把半数品种判「异常」,阈值按品种常态取(该工具 `interpretation` 里的「Citadel 套利空间」是文案,不是判断)。

### 主连目录(`futures_daily_archive` · 2024-07-22 ~ · 397 日 / 主连)

DCE `c0 i0 j0 jm0 LH0 m0 p0 PP0 v0 y0` · SHFE `ag0 al0 au0 cu0 fu0 hc0 ni0 rb0 ru0 sn0 zn0` · CZCE `AP0 CF0 MA0 OI0 RM0 SR0 TA0` · INE `SC0` · CFFEX `IF0 IH0 IC0 IM0` + 逐合约(IF2501 …);`futures_quotes_archive` 5 分钟归档只 12 主连 × 79 行(停更 · `get_futures_quotes_archive('LH0')` 返空)。

## 输出格式

```markdown
[Skill 104 · 商品读数]

commodity_readings:
  symbol: "LH0" · variety: "LH" · date: "YYYY-MM-DD"
  price: {close: 11765, chg5: x, chg20: x, month_chg: x, spot: {value: 10.95, source: "行业汇总 · 搜猪当日 10.58"}}
  basis: {value: -140, rate: -0.0128, sign: "spot-futures", pctile_in_variety: "p50 −1.2%", spot_stale_days: 0}
  supply_demand: {inventory: "WS <来源 · 日期>", capacity: "能繁 3,780 / 3,750(skill-105)", policy: "…"}
  position: {exchange: "DCE", note: "BadZipFile · 缺位(skill-106)"}
  international: {cbot_corn: "…", note: "传导归 cross-market"}
  data_face: ["DCE rank BadZipFile", "inventory 返空", "news_archive 返空", "cftc 返外汇"]
  upstream_line: "…(方向 + 幅度 + 与分位 / 成本线距离)"
  citations: ["[PG:futures_daily_archive@<date>]", "[PG:futures_basis_daily@<date>]", "[MCP:china-invest-futures-market.get_global_futures_spot@<date>]", "[WS:…]", "[KB:industry-supply-chain/agri_supply_chain/chain.md]"]
```

## 历史决策对照(D8.4)

期货域 `decisions`(`commodity_futures` 10 条 · `lh_pig` 3 条 · 2026-05-18 ~ 05-22 · 全 hold · `stock_code` NULL · t5 / t20 空)是封存 Project 的对话产物,无记分,不作对照;会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。`query_winrate_strata` 只对股票 setup 分桶,不对期货。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`price` · `basis` · `supply_demand` · `position` · `international` · `data_face` · `upstream_line`。
- 本方法特有的反方:① 现货价动了吗?静态现货配期货独跌就是「极端基差」;② 基差符号引对了吗(商品表现货 − 期货 · 期指表期货 − 现货)?③ 库存是交易所库存还是社会库存,分位对谁算?④ 国际价换算了汇率与增值税吗?⑤ 数据面缺了几处,写进 `data_face` 了吗?

## Dependencies

- MCP:`mcp__china-invest-external-markets__*`(先看 SKILL.md 数据面实况表)· `mcp__china-invest-query-intraday__query_futures_daily` / `query_futures_basis` · `mcp__china-invest-china-market__get_cls_telegraph`;WebSearch(库存 · 政策)
- PG 表:`futures_daily_archive` · `futures_basis_daily` · `futures_position_rank_archive`
- 知识库:`commodity-cycles/livestock_pig/`(只有生猪一个品种)· `industry-supply-chain/<chain>/chain.md`;`industries/<commodity>/fundamentals.md` · `commodity-cycles/<品种>/triggers.md`(非生猪)不存在

## 读法锚点

- **先看数据面实况表** · 坏 / 空 / 反向的写缺位
- **基差先核 spot 静态 · 符号带表名 · 阈值按品种常态**
- **只出上游读数一句 + 拐点四问证据** · 不出评分 / 多空 / 仓位
