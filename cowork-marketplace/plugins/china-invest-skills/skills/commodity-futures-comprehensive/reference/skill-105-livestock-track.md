> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 105 · 生猪周期读数(能繁母猪 vs 正常保有量 · 猪价 vs 成本线 · PSY 修正 · 六段观察链)

> 类型:数据类 · 生猪在本系统是**农业链的上游节点读数**(`industry-supply-chain/agri_supply_chain/chain.md` 2026-08-30 用能繁母猪 + 现货价把「生猪养殖周期」判成不立项,就是这条用法),不是 LH 期货交易对象(账户无期货通道 · DEC-214)。本文先写现行事实与数据面,再写六段观察链怎么读;不出「建仓期 / 观察期 / 持仓期 / 减仓期」四档、不出多空。

## 一句话定位

> 用国家统计局季度能繁母猪、农业农村部正常保有量、搜猪现货价、牧原 / 行业完全成本四个数定「产能位置 + 现货 vs 成本」,再按 PSY 修正老规律,给农业链一句上游读数。

## 输入契约

- `as_of`(可选):读数日期(默认今日)
- `chain_key`(可选):`agri_supply_chain` · 有则先读该链 `chain.md` 已引数字,缺才现查

## 输出契约(判断字段)

- `capacity_position`:能繁母猪(万头 · 季末)/ 正常保有量 3,750 · 同比 · 环比 · 与「稳定在 3,750 左右」的距离
- `price_vs_cost`:全国均价(口径 + 来源)vs 牧原 / 行业完全成本
- `stage_chain`:六段观察链各段读数与数据面(有 / 联网 / 缺)
- `psy_note`:传导窗口修正(老规律 12 ~ 14 月 → 约 10 月)
- `lh_market`:LH 主连 close · 20 日 % · 月度 · 基差分位
- `policy_events`:收抛储 / 方案修订 / 疫病(联网 · 带日期)
- `upstream_line`:农业链上游读数一句
- 不出 action / 阶段档位 / 仓位

## 现行事实(联网核 ✅ 国家统计局 2026-07-16 · 农业农村部 2026-05-14 · 大商所 · 2026-09-06)

| 项 | 事实 | 旧文 / 旧 KB 错处 |
|---|---|---|
| 能繁母猪 | **2026Q2 末 3,780 万头**(同比 −263 万 / −6.5% · 环比 −124 万 / −3.2% · 降幅较 Q1 扩大 3.2pp) | 「2026-Q1 末 3,904 · 同比 −3.3%」已过季 |
| 正常保有量 | **3,750 万头**(《生猪产能综合调控实施方案(2026 年修订)》2026-05-14 · 从 3,900 下调);2024 修订 4,100 → 3,900;2021 方案 4,100 | KB 写「2024 红线 3,650」错,由此算出的「107% 产能扩张边界」与更早的「95.2% 去化中后期」都错 |
| 位置 | 3,780 / 3,750 = **100.8%**,「稳定在 3,750 左右」= 到点即止,去化空间已写在政策里 | 「<3,800 去化深度触底反弹 / >4,300 产能扩张」四档梯子的门槛是旧红线时代的数 |
| 现货 | 2026-09-04 全国外三元约 10.95 元/kg(行业汇总);搜猪当日 10.58 · 搜猪年度序列 11.82(两口径都在 `swine_spot_archive`,引用带 source);7 月高 11.27 · 8 月高 10.92 后震荡 | 「9.50 元/kg · 跌穿成本 −32%」是 2026-05-07 快照 |
| 完全成本 | 牧原 2026-09 **11.6 元/kg**(较 1 月 −1.5);行业普遍约 13 | 「完全成本 ~14」过时 |
| LH 合约 | 大商所 · 2021-01-08 上市 · 16 吨/手 · 最小变动 5 元/吨 · 交易所保证金 8%(2026-09 现行;2023-10-10 曾 12% / 涨跌停 6%;春节等节假日临时上调,2026-02-12 起临时 8% / 10%) | 「4% 涨跌停 / 8% 保证金 ~13 倍」是上市初期数 |
| 传导 | 老规律能繁拐点 → 价格 12 ~ 14 月;PSY 革命(行业 24 ~ 25 · 牧原 29 ~ 32)后约 10 月 · 同等母猪出栏 +35 ~ 40%(KB `cycle-statistics.md` §3) | 旧文「PSY 中国平均 16 ~ 18」是 2018 前的数 |

## 数据面(2026-09-05 真调)

| 段 | 数据 | 实况 | 读口 |
|---|---|---|---|
| ① 能繁母猪 | 国家统计局季度 / 农业农村部月度 | **历史序列在库 · 当期数联网**:`query_hog_inventory`(`hog_inventory_monthly` · 2026-09-08 起)有 `sow_inventory_10k` 能繁存栏(源 `ak.futures_hog_supply` · 滞后约 10 个月)· `total_inventory_10k` 生猪存栏 · `slaughter_count_10k` 出栏;批发价另列 `pork_price_yuan_kg`;`get_hog_inventory` 真返 LH 仓单(手) | 历史 `[PG:hog_inventory_monthly]` · 当期季度数 WebSearch 国家统计局 / 农业农村部,标 `[WS]` 与 as_of,两者不混引 |
| ② 仔猪 / 二元母猪价 | 搜猪 `spot_hog_three_way_soozhu` / `spot_hog_crossbred_soozhu` | 系统侧未接 | 用户侧 akshare 或联网 |
| ③ 出栏均重 / 压栏 | 涌益 / 卓创周度 | 未接 | 联网 |
| ④ 屠宰量 / 屠企毛利 | 卓创 / 农业农村部 | 未接 | 联网 |
| ⑤ 冻品库容比 | 卓创 / 行业调研 | 未接;`get_futures_inventory('LH')` 返空 | 联网 |
| ⑥ 现货 / 期货 / 基差 | `get_swine_spot_prices(days)` ✅ · `swine_spot_archive`(2026-05-08 起 · soozhu + soozhu_year)· `query_futures_daily('LH0')` ✅(2025-01-02 起)· `query_futures_basis('LH')` ✅(2026-03-19 起) | 真返 | PG / MCP |
| 持仓榜 | 大商所 LH | `get_dce_position_rank` BadZipFile · 归档 0 行 | 联网大商所官网 · 106 |

六段里只有第 ⑥ 段在库,①~⑤ 全靠联网;写不出的段写 `unknown`,不许拿旧 KB 快照凑。

## 六段观察链(方法 · 每段只写「看什么 · 意味着什么」,不写档位)

| 段 | 看什么 | 怎么读 |
|---|---|---|
| ① 能繁母猪 | 季末存栏 / 3,750 · 同比 · 环比 · 连续几季降 | 比值 <100% 且同比双位数降 = 产能收缩已到政策线;>105% = 扩张;100% 附近看政策措辞(「稳定在」= 到点即止) |
| ② 仔猪价 | 涨快于商品猪 = 补栏意愿 / 中期产能扩张;跌 = 收缩 | 领先能繁 → 价格 6 ~ 9 月(KB §2.1) |
| ③ 出栏均重 | >120 ~ 130 kg 压栏(后置供给)· <110 提前出栏 | 同步信号,单独不定拐点 |
| ④ 屠宰 / 屠企毛利 | 屠宰同比 · 毛利正负 | 毛利负 = 上游紧;毛利高 = 供给宽 |
| ⑤ 冻品 | 库容比 · 入出库速度 | 库容比高 = 中期压制(数字待联网) |
| ⑥ 现货 / 期货 | 均价 vs 成本线;LH 主连 vs 现货基差分位 | 现货 < 行业成本 = 自发出清期;基差 p50 −1.2%(期货常态小幅升水,远月定价复苏) |

拐点三重确认(KB `cycle-statistics.md` §2.4):领先(①②)+ 同步(④⑥ · 头部企业盈亏)+ 政策 / 催化;缺一写「未三重确认」。

## PG 底座(2026-09-06 复算)

### LH0 月度涨跌(`futures_daily_archive` · 月首 → 月末 close)

| 2025 | 01 −0.4 · 02 −2.7 · 03 +0.9 · 04 +5.1 · 05 −2.5 · 06 +2.7 · 07 +1.5 · 08 −2.1 · **09 −5.9** · 10 −2.9 · 11 −4.1 · **12 +5.3** |
|---|---|
| 2026 | 01 −0.1 · 02 −1.3 · **03 −12.9** · **04 +18.1** · 05 −5.1 · 06 +1.9 · **07 −13.0** · 08 +3.1 · 09(至 04)+0.7 |

读法:两年样本里「9 月次高」没出现(−5.9%),「12 月年高」出现一次,「6 ~ 7 月年低」2026 出现;**季节性 5 年规律待证**,复算路径 akshare `futures_main_sina('LH0')`(2021-01-08 起)或搜猪 `spot_hog_year_trend_soozhu`;正文只写「历史同月」,不写「必」。

### LH 基差(`futures_basis_daily` · basis = 现货 − 期货 · 2026-03-19 ~ 09-03 · 116 日)

basis_rate p10 −7.7% / p50 −1.2% / p90 +5.4%(极值 −12.1 / +10.9);2026-09-03 lh2609 现货 10,950 vs 期货 11,090 = −1.3%。旧「现货 > 期货 +2 元/kg = 期货低估 · 多 LH」是方向句,删;基差只写分位与符号。

### 期货域决策档案

`decisions` `lh_pig` 3 条(2026-05-18 / 05-20 / 05-21 · LH2509 · 全 hold · t5 / t20 空)是封存 Project 的对话产物,无记分,不作对照。

## 输出格式

```markdown
[Skill 105 · 生猪周期读数]

hog_cycle:
  as_of: "YYYY-MM-DD"
  capacity_position: {sow_10k: 3780, quarter: "2026Q2", normal_10k: 3750, ratio: 1.008, yoy: -6.5, qoq_10k: -124, policy: "2026-05-14 方案 · 稳定在 3,750 左右"}
  price_vs_cost: {spot: 10.95, spot_source: "行业汇总 09-04(搜猪当日 10.58 / 年度序列 11.82)", cost_muyuan: 11.6, cost_industry: 13}
  stage_chain: {"①": "…", "②": "unknown(未联网)", "③": "…", "④": "…", "⑤": "unknown", "⑥": "LH0 11,765 · 20d +x% · 基差 −1.3%(p50 −1.2%)"}
  psy_note: "传导约 10 月(老规律 12 ~ 14)· 同等母猪出栏 +35 ~ 40%"
  policy_events: ["2026-05-14 方案修订 3,900 → 3,750 [WS]", "…"]
  upstream_line: "能繁到政策线 · 现货低于行业成本 · 期货小幅升水 —— 农业链上游:出清期未见拐点三重确认"
  citations: ["[WS:国家统计局 2026-07-16]", "[MCP:china-invest-futures-market.get_swine_spot_prices@<date>]", "[PG:futures_daily_archive@<date>]", "[KB:commodity-cycles/livestock_pig/cycle-statistics.md §2 / §3]"]
```

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`capacity_position` · `price_vs_cost` · `stage_chain` · `psy_note` · `lh_market` · `policy_events` · `upstream_line`。
- 本方法特有的反方:① 红线是哪一年的?3,650 / 3,900 / 3,750 三个数算出来的位置差 10pp;② 能繁 −6.5% 经 PSY 修正后出栏量降多少?③ 现货口径是外三元均价还是年度序列?两口径差 1 元/kg;④ 「跌穿成本」用的是牧原 11.6 还是行业 13?⑤ 六段里几段是 `unknown`?只凭第 ⑥ 段不许定周期位置。

## Dependencies

- MCP:`mcp__china-invest-external-markets__get_swine_spot_prices`(当日)/ `get_swine_spot_archive`(🔴 写方已停 · 只有历史 · 返回带 `writer_status` 写明表里最新日)/ `get_futures_main_quotes('LH0')` / `mcp__china-invest-query-intraday__query_futures_daily` / `query_futures_basis` / `mcp__china-invest-china-market__get_cls_telegraph`;WebSearch(国家统计局 / 农业农村部 / 华储网)
- PG 表:`futures_daily_archive` · `futures_basis_daily` · `swine_spot_archive`(写方已停)· `hog_inventory_monthly`(写方已停 · 返回带 `writer_status`;2026-09-08 重灌 · 能繁 / 存栏 / 出栏历史序列 · 滞后约 10 个月)
- 知识库:`commodity-cycles/livestock_pig/cycle-statistics.md`(五轮周期统计 · PSY 专题 · 拐点三重确认)· `profile.md` / `lifecycle.md`(历史区间 · 2026-09-06 核段有现行数)· `data-coverage.md`(动静态边界)· `industry-supply-chain/agri_supply_chain/chain.md`(2026-08-30 立项判断)

## 读法锚点

- **红线用 3,750(2026-05-14)** · 能繁只有联网,系统内两张「存栏」表都不是存栏
- **PSY 修正必带** · 老规律「母猪 −10% 看多」在新规律下要 −20%
- **六段能写几段写几段** · 其余 `unknown`
- **只出上游读数一句** · 不出四档 / 多空 / 仓位
