> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 22 · Limit Down · 跌停板分析

> 类型:数据类

## 一句话定位

> 解析单股跌停结构(类型 / 时点 / 流动性 / 杀跌资金)+ 给"闷杀确定割肉" vs "炸板下杀有反弹"判断 · 不出 action。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `limit_down_date`(可选):跌停日期(默认今日)

## 输出契约

- `limit_down_at`:跌停时点(HH:MM:SS)
- `limit_down_type`:6 类时点分类
- `seal_structure`:封单金额 + quality(strong_seal / medium / weak)
- `liquidity_depth`:5 档买盘合计 + bid_pct_market_cap + 等级
- `industry_resonance`:板块跌停股数 + sector_panic
- `selling_capital`:主力净流出 + 散户净流入
- `bounce_probability`:low / medium / high
- `next_day_low_open_estimate`
- `risk_signals`:接力难度 / 反弹提示
- `cycle_phase` + `cycle_phase_basis`:主力周期段四态 + ≥2 条读数(跌停是本票卖出 / 亏钱读数;线内跌停越过本线滚动门槛(缺省 ≥2 只)是 L 类线状态读数,段写 `distribute` 只认本线线状态派发确认 · DEC-312)
- `pg_reference`:同形状全样本 T+1 再跌停率 / 过夜胜率 / 开盘买胜率(表源 + 窗口 + n)
- `citations`:4 类标签清单
- **不出 action**(只算结构 · 卖出裁决权在持仓法庭段 A)

## 跌停类型分类 hard-code

| 类型 | 描述 | 反弹概率 | 典型场景 |
|---|---|---|---|
| **一字跌停**(集合竞价直接跌停) | 全天跌停 / 不打开 | 极低(T+1 大概率低开) | 重大利空 / 退市风险 |
| **早盘秒杀跌停**(开盘首 5 分钟) | 开盘 5 分钟内跌停 | 低(高开秒杀强势) | 题材退潮 / 利空兑现 |
| **早盘急速跌停**(开盘 5 分钟 ~ 1 小时) | 早盘半小时内跌停 | 低-中 | 高位连板炸板 / 杀跌 |
| **盘中下杀跌停**(盘中段) | 盘中震荡杀跌 | 中(可能炸板回拉) | 突发利空 / 题材分化 |
| **尾盘跳水跌停**(收盘前 1 小时 ~ 10 分钟) | 尾盘资金出逃 | 中-高(次日有回补可能) | 资金博弈 / 题材尾段 |
| **15 秒跌停**(收盘前 10 分钟) | 收盘集合竞价砸盘 | 高(博弈性 · 次日反弹概率) | 资金对赌 / 砸盘出货 |

## 跌停封单结构 hard-code

| 维度 | 闷杀(强) | 中等 | 弱跌停(可能炸) |
|---|---|---|---|
| 跌停封单金额 / 流通市值 | >2% | 0.5-2% | <0.5% |
| 跌停封单 vs 全天成交 | >30% | 10-30% | <10% |
| 板上换手率(跌停板上) | <3%(铁板) | 3-10% | >10%(高换手 · 反弹概率) |
| 板块跌停股数 | >10 只(板块共振杀跌) | 5-10 只 | <5 只(孤独跌停) |

## 流动性深度 hard-code

- **极差**:跌停 5 档买盘合计 < 流通市值 0.05% → 跑路成本极高
- **中等**:0.05-0.2%
- **正常**:>0.2% · 即使跌停也可以接力换手

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])                        # 实时盘口
- mcp__china-invest-china-market__get_stock_intraday(<CODE>, granularity="1min")  # 分钟级
- mcp__china-invest-china-market__get_board_trade(date=today)            # 全市场跌停池
- mcp__china-invest-china-market__get_main_capital_flow(<CODE>)          # 主力资金流
- mcp__china-invest-china-market__get_order_book_5levels(<CODE>)          # 5 档买盘深度
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)       # 板块跌停股
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])  # 跌停精确价 + 量比
```

## D8.3 · 知识库强制引用

至少引用:
- PG `query_limit_list_daily(stock_code, limit_status='D')` × `query_daily_quotes`(本股历史跌停与次日反弹;KB 公司档只有 dossier.md / dossier.yaml,无跌停记录字段)
- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺 · 退潮段)+ `historical-traps/2024-2026/INDEX.md`(退潮案例事实;`<theme>/decline.md` 不存在)
- `knowledge-base/data_freshness_windows.md`

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:limit_down_type 6 类之一(一字 / 早盘秒杀 / 早盘急速 / 盘中下杀 / 尾盘跳水 / 15 秒)+ 跌停封单结构(封单金额 / 流通市值 / 全天成交)+ 板块共振 / 孤独跌停 + 主力出货 vs 真恐慌两类之一 + `cycle_phase` 四态
2. **具体证据**:每条含具体跌停时点 + 封单数据(如「最后跌停时刻开盘 8 秒 · 早盘秒杀 [PG:limit_list_daily.last_time]」/「封单 −2 亿 / 流通市值 1.5% / 开板 0 次 = 闷杀」/「同板块跌停股 8 只 / 板块指数 −5% [MCP:get_industry_members]」/「主力净流出 −3.5 亿(单子大小 · 出货意图读数之一 · 和价格 · 筹码一起读 · DEC-312;身份读数另读前瞻校准表)」/「同形状 PG:封单 / 流通 >3% 桶 T+1 再跌停率 37.9% · 过夜胜率 18.2%」)
3. **证伪条件**:一句机器可判 · 量化 · 明确「什么数据出现就推翻 limit_down_type / 反弹判断」(如「次日竞价:跌停被打开(竞价撤单率 <30% + 大单买入 +1 亿)+ 板块共振反向(同板块跌停 8 → <3)+ 主力净流入 +2 亿 + 利空被证伪 → 反弹读数上调,`cycle_phase` 改 `unknown` 重判」)
4. **本方法特有的反方问题**:① 这是主力出货(强封 + 闷杀)还是散户恐慌(弱封 + 高换手)?两类的次日读数差一倍;② 我引的反弹率是过夜的还是次日开盘买的?③ 它所属的线有没有同日集体跌停 —— 线内跌停 ≥2 是线状态 L 亏钱效应一类(DEC-312),再有一类同日成立才是线待分流、连续两日才是派发确认,单独不定派发;不归任何线的跌停只是个股噩耗(线的读数不上移成方向段位 · DEC-313);④ 反弹是读数不是买点:即使最好的一桶(收盘前跌停)过夜胜率也只 56%。

## 跌停 T+1 读数(PG)+ 主力出货 vs 真恐慌识别

> 底座:PG `limit_list_daily`(D · n=13,590 · 2024-01 ~ 2026-08)× `daily_quotes`;跌停行的 `first_time` 全空,时点用 `last_time`(最后跌停时刻)代 —— 「尾盘跳水」桶因此包含「盘中曾开板、尾盘再封死」的票。商业航天 2026-01-13 集体跌停(33 只)作线级案例(见下)。

### 跌停时点 × 封单 × T+1(2026-09-05 PG 复算 · 旧文 5 档「<10% / 10-30 / 30-50 / 50-70 / 70-85%」已订正)

| 最后跌停时刻(`last_time`) | n | 次日 gap 中位 | 过夜胜率(T0 收 → T1 收) | 开盘买胜率(T1 开 → T1 收) | T+1 再跌停率 | t5 中位 | 段读法(票级读数 · 段写 `distribute` 只认本线线状态 · DEC-312) |
|---|---|---|---|---|---|---|---|
| 一字跌停(竞价封 · 未开板) | 519 | −9.93% | 24.8% | 52.7% | 34.3% | −8.2% | 强卖出读数(离场权被没收) |
| 早盘秒杀(开盘首 5 分钟) | 879 | −9.90% | 19.8% | 49.7% | 34.7% | −7.6% | 强卖出读数 |
| 早盘急速(开盘 5 分钟 ~ 1 小时) | 1,367 | −5.99% | 16.3% | 44.0% | 19.6% | −1.8% | 卖出读数 |
| 盘中下杀(开盘 1 小时后 ~ 收盘前 1 小时) | 4,137 | −2.61% | 27.6% | 45.8% | 10.8% | +1.9% | 看方向内外 + 封单 |
| 尾盘跳水(收盘前 1 小时 ~ 10 分钟) | 4,706 | −1.91% | 43.9% | 59.9% | 7.8% | +1.4% | `unknown`(要看筹码) |
| 收盘前 10 分钟 | 1,982 | −0.80% | 56.3% | 61.9% | 6.7% | +0.9% | `unknown` |

| 跌停封单 / 流通市值 | n | 次日 gap 中位 | 过夜胜率 | T+1 再跌停率 | t5 中位 |
|---|---|---|---|---|---|
| >3%(闷杀) | 1,235 | −9.96% | 18.2% | **37.9%** | −10.5% |
| 2-3% | 535 | −7.61% | 17.9% | 31.6% | −7.1% |
| 0.5-2% | 3,481 | −4.16% | 24.1% | 14.5% | −1.6% |
| <0.5%(弱封) | 8,333 | −1.47% | 44.2% | 6.6% | +2.6% |

开板次数:0 次(闷杀 · n=3,282)T+1 再跌停率 17.4% · 过夜胜率 36.4%;≥2 次(n=8,568)10.8% · 34.3%。读法:**方向对**(越晚 · 越弱封 · 越开过板 → 越可能反弹),**幅度全错** —— 最好的一桶过夜胜率 56%,没有「70-85%」;早盘三桶次日再跌停 20-35%,是「能不能走」的问题不是「亏多少」。反弹是读数,不是买点:反弹票要进庭仍须方向内 + 研究定 + `early_markup`。

### 主力出货 vs 真恐慌识别(防被诱杀 / 防错杀)

跌停背后两类资金博弈完全不同 · 操作含义反向:

#### 类 1 · 主力出货跌停(假恐慌 · 主力诱杀散户)

| 特征 | 阈值 | 含义 |
|---|---|---|
| 主力净流出 | -3 亿以上 + 5 日累计 | 主力真出货 |
| 跌停封单结构 | 强封(>2% 流通市值)+ 板上换手 <3% | 主力把封单挂死 · 散户不敢卖 |
| LHB 卖一卖二位 | 主力席位 / 机构专用 | 真出货信号 |
| 板块共振 | 同板块 8+ 只跌停 | 主力联动出货 |
| 后续走势 | T+1 仍下跌 / 弱反弹 | 主力没出完 · 继续跌 |
| 段 | 卖出读数交持仓法庭段 A(线内集体跌停 = 本线 L 类读数;`evidence_tag='distribution'` 只在本线派发确认时用 · DEC-312;单票闷杀 / 跳水走 kill 核对与 `structure_break`)| 本方法不下卖出指令 · 减仓要 evidence_tag |

**案例**:商业航天 2026-01-13 集体跌停(33 只 · 前一日涨停潮顶 52 只 · PG)= 主力联动出货 · 不是真恐慌(龙头中国卫星 01-12 首板 → 01-13 峰值 121.52 后转头 · 跟风股跟跌)。

#### 类 2 · 真恐慌跌停(散户主导 · 主力可能伺机回补)

| 特征 | 阈值 | 含义 |
|---|---|---|
| 主力净流入(只作同期事实) | 翻正 / 单日 > +5000 万 | 当日资金流转正的同期事实(按单子大小分档 · 是当日涨跌的镜像);「逢低吸筹」要靠席位与筹码读数确认 |
| 跌停封单结构 | 弱封(<0.5% 流通市值)+ 板上换手 >10% | 散户砸盘 · 不是主力 |
| LHB 买一买二位 | 主力席位 / 北向 / 机构 | 主力真买入 |
| 板块共振 | 孤独跌停(板块共振 <3 只)| 个股 alpha 反向 · 不是系统性 |
| 后续走势 | T+1 反弹是读数不是赔率:弱封(<0.5% 流通)桶过夜胜率 44.2% · 开板 ≥2 次 34.3% · 收盘前跌停 56.3% —— 最好的一桶也不到 60%(PG 2024-01 ~ 2026-08 · 见上表) | 散户割肉 vs 主力回补要看筹码脚印 |
| 段 | `unknown`(要看方向内外 + 筹码脚印);反弹是读数不是买点 | 方向内且研究定的票才进庭 |

### 案例对照:商业航天 2026-01-13 集体跌停(2026-09-05 PG 复算 · 旧文「14 股 · 2026-01 末 · 龙头 5+ 连板」已订正)

**背景**:同花顺「商业航天」(886078 · 525 成员)涨停潮顶 **2026-01-12(52 只涨停)**;**01-13 集体跌停 33 只、01-15 30 只**;01-22 / 23 反弹 26 / 30 只涨停后 01-26 再 9 只跌停。龙头中国卫星 600118:最高 **4 连板**(2025-12-24 ~ 12-29),01-12 首板(09:46 封 · 封单 12.9 亿)→ 01-13 峰值收盘 121.52 → 01-15 106.83(−12%)→ 04-07 75.40(−38%)。

| 特征 | PG 数据 | skill-22 判定 |
|---|---|---|
| 板块共振 | 01-13 跌停 33 只 · 涨停从 52 → 集体转向 | 类 1 主力出货跌停 · 线状态 B + L 同日成立(线待分流)|
| 龙头形状 | 4 连板 + 峰值日次日转头 | 一字掉头 / 高位板转头 = 见顶强信号 |
| 后续走势 | 01-15 再 30 只跌停 · 龙头 −38% 到 04-07 | 线状态连续两日成立 = 线级派发确认,不是个股噩耗 |
| 旧文错处 | 「14 股」是用户 2024-11 候选池口径 · (略)「01 末」「−50%」全不成立 | 已订正 |

**读法**:
- 本线集体跌停(线内跌停越过本线滚动门槛 · 缺省 ≥2 只 · L 类)+ 封板家数缩过半 / 没人接上高度(B / H 类)= 本线派发读数(两类成立 = 线待分流 · 次日仍成立 = 派发确认 · DEC-312;题材龙头高位板转头只是其中一个事实):派发确认 / 线待分流的段与动作见 `phase.line_state`(线内持仓减仓要 `evidence_tag='distribution'` · 线待分流时持仓收紧);本方法只给证据
- 板块共振 ≥10 只跌停 = 系统性出货 · 不是个股逻辑

### 跟本 cluster 与其他 cluster 联动

- **theme-comprehensive(skill-9 题材生命周期)**:退潮段跌停 ↔ 线状态读数(L 亏钱效应 · DEC-312;不上移成方向段位 · DEC-313)
- **skill-25 board-tier**:连板梯队龙头炸板是起点读数 → 梯队退不退潮看本线封板家数 · 有没有人接上高度 · 线内跌停 / 炸板率(线状态 · DEC-312)
- **skill-100 / skill-67**:反弹读数进接力结构评估的板块共振维度
- **position-health-comprehensive**:持仓 kill 核对(本方法给卖出读数:线内集体跌停 = 本线 L 类读数 · 单票闷杀进 kill 核对 · 减仓要 `evidence_tag` · 派发只认本线线状态 · DEC-312)

## 工作流(Phase 1-2)

### Phase 1: 实时数据
MCP 拉跌停盘口 + 5 档深度 + 跌停池 + 板块跌停 + 资金流。

### Phase 2: 阈值对照 + 输出
按 4 维度阈值表对照 → 输出跌停类型 + 反弹概率 + 流动性提示 + 接力难度。

## 输出格式

```markdown
[Skill 22 Limit Down · L1 实时 · 跌停结构 + 反弹概率]

---
limit_down:
  stock_code: "<示例代码>"
  stock_name: "<*ST 示例标的>"
  limit_down_at: "2026-04-29T09:32:15"
  limit_down_type: early_morning_5m   # one_word / early_morning_5m / early_morning_30m / midday / late_session / final_15s

  seal_structure:
    seal_amount_yuan: 280_000_000
    seal_pct_market_cap: 3.2           # %
    seal_vs_total_volume_pct: 45       # %
    on_board_turnover_pct: 1.8         # 板上换手 · 铁板
    quality: strong_seal               # strong_seal / medium / weak

  liquidity_depth:
    bid_5_levels_total_yuan: 8_000_000
    bid_pct_market_cap: 0.018          # 0.018% < 0.05% → 极差
    quality: very_poor                 # very_poor / poor / medium / normal

  industry_resonance:
    industry_code: "satellite_comm"
    industry_limit_down_count: 8
    industry_limit_down_pct: 0.09
    industry_index_3d_change: -0.12
    sector_panic: yes

  selling_capital:
    main_capital_net_outflow_yuan: -120_000_000
    main_outflow_pct_volume: 0.55      # 主力出逃占比
    retail_inflow_yuan: 35_000_000

  precise_prices:
    limit_down_price: 15.18            # 精确到 0.01 元(`get_realtime_quote_extended` 的 `limit_down` · iFinD 实时)
    quantity_ratio: 0.6                # 量比缩量
    amplitude_pct: 4.5                 # 振幅(基本不动 · 闷杀)

  bounce_probability: low
  cycle_phase: unknown               # 闷杀是强卖出读数;板块跌停 8 只只是本线 L 一类 ⇒ 未到线待分流,段写 distribute 须本线线状态派发确认(DEC-312)
  cycle_phase_basis: ["早盘秒杀 + 封单/流通 3.2% 闷杀 [PG:limit_list_daily]", "同板块跌停 8 只 · 主力 5 日净流出 5 亿(事实) [MCP:get_board_trade / get_main_capital_flow]"]
  next_day_low_open_estimate: "-3% to -6%"

  risk_signals:
    - "闷杀强 · 5 档深度极差 · 板块跌停 8 只共振(本线 L 类读数 · 再并一类即线待分流 · DEC-312)· 卖出读数交持仓法庭段 A"
    - "ST 股 + 主力 5 日累计净流出 5 亿 → 退市风险信号"
    - "[PG:limit_list_daily×daily_quotes 2024-01~2026-08] 封单/流通 >3% 桶 n=1,235 · T+1 再跌停率 37.9% · 过夜胜率 18.2%"

  falsification: "若下午炸板(打开 ≥3 次)/ 板块跌停股从 8 减到 < 4(共振瓦解)/ 5 档深度恢复到 0.1% 以上(流动性恢复)/ 尾盘主力净流入翻正 ≥ 3000 万 → 推翻闷杀判定 · 反弹概率升级到 medium"

  citations:
    - "[MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29T09:35]"
    - "[MCP:china-invest-level2-book.get_order_book_5levels@2026-04-29T09:35]"
    - "[MCP:china-invest-china-market.get_board_trade@2026-04-29]"
    - "[KB:knowledge-base/historical-traps/]"
    - "[HIST:decisions stock_code=<示例代码>]"

---

## 跌停结构:早盘秒杀闷杀 · 强 · 板块共振杀跌 · 反弹概率低 · 强卖出读数 · cycle_phase unknown(本线 L 一类 · 待并类)
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 读口:`query_limit_list_daily`(跌停行用 `last_time`)/ `query_daily_quotes` / `query_decisions`
- 知识库:companies/ + narrative-cases/ + historical-traps/

## 真投资规则锚点

- **跌停时点决定反弹概率** · 一字跌停最难(过夜胜率 24.8% · 再跌停 34.3%)/ 收盘前跌停反弹概率最高(过夜胜率 56.3%)—— 最好的一桶也不到 60%
- **闷杀 vs 烂板** · 板上换手 <3% = 铁板闷杀 / >10% = 弱板可能炸
- **5 档深度 < 0.05%** = 流动性极差 · 跑路成本 3+ 跌停
- **板块共振 vs 孤独跌停** · ≥10 只共振 = 板块杀跌 / <5 只 = 个股逻辑
- **跌停精确价** = T+1 接力策略真精确化(`limit_down` · iFinD 实时 · 不再"约 X.XX")
- **ST 股 + 主力 5 日 >5 亿净流出** = 退市风险红警示

