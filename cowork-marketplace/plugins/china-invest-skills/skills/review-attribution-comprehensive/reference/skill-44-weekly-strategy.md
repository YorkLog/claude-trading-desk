<!-- DEC-218 第 6h 批(2026-09-05):周战略改为周复盘结构方法 —— 上周 5 维 + 判断对照 + 本周 4 维 + 论点周度检视;目标权重 / 候选池 / 资金安排三段动作已归段 A / 研判场 / 以损定仓 -->

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 44 · 周战略会议

> 类型:决策类

## 一句话定位

> 周复盘结构:上周复盘 5 维(大盘 / 板块 / 主线 / 持仓 / 归因)+ **上周判断对照**(方向预判记分卡的前身:上周说的主攻与展望 vs 实际)+ 本周展望 4 维(宏观日历 / 主线 / 财报 / 风险)+ 持仓论点周度检视(只出 kill 修订建议与议案)。宿主 = `weekly_review`(周日 · 时刻见 spec)。主线判断归 `industry_chain_research` / `mainline_review`,持仓目标权重归段 A,候选池归研判场名单轮出与周末扫底 `watch_add`,资金安排归以损定仓 —— 本方法不给「作战图」里的动作,只给复盘与对照。

## 定位边界(DEC-218 · D2 / D3 / D6)

1. **论点周度检视 = 读不是裁**:`list_holding_theses(status='active')` + 证据包持仓页(D0 行 · 「机械预核」kill verdict)→ 每仓答「论点是否仍成立 · 哪条 kill 临近 · `cycle_phase` 读数」;环境实质变化 → **kill 条件修订建议**(经用户拍板走 `upsert_holding_thesis`)+ 议案 `record_decision(action='observe', parent_decision_id=…)` 交段 A;不给 `target_position_pct`、不写「上调 / 下调 / 清零」。
2. **裁决权**:买入唯一在裁决庭段 B,卖出在段 A,方向图在研判场 / ICR,名单轮出在 `mainline_review`;周复盘只出记分卡与对照。
3. **阈值与线的权威源** = `SYSTEM_NOW §2` + `AGENT_IDENTITY`;本文不复制数字。

## 输入契约

- `week_start_date`(可选 · 默认本周一):本周开始日期
- `holdings_snapshot`(可选):当前持仓清单(MCP 拉)
- `candidate_pool_snapshot`(可选):当前候选池清单(MCP 拉)
- `last_week_pnl_summary`(可选):上周持仓盈亏摘要

## 输出契约

- `weekly_outlook`:weak / neutral / strong / bullish / bearish(5 档大盘展望)
- `confidence`:1-10 整数(全弹卡 · 落库不上卡)
- `last_week_review`:上周复盘
  - `market_pnl`:上证 / 深证 / 创业板 / 科创 50 周涨跌幅
  - `sector_top5`:板块涨幅前 5
  - `sector_bottom5`:板块跌幅前 5
  - `holdings_pnl_pct`:持仓总加权 PnL%
  - `holdings_per_stock`:每持仓 PnL% + 归因(主线 / 个股 / 板块)
  - `main_line_attribution`:上周主线归因(哪条主线驱动 + 真假主线判断)
- `this_week_outlook`:本周展望
  - `macro_events`:本周重大宏观事件(美联储 / CPI / PMI / 政治会议)
  - `market_calendar`:本周交易日历(财报 / 政策窗口 / 解禁)
  - `index_target`:本周大盘指数目标区间(上沿 / 下沿)
- `this_week_main_line`:本周主线判断
  - `current_main_line`:当前主线(延续上周 / 新切换)
  - `main_line_score`:主线强度(0-10)
  - `secondary_lines`:次主线候选(写到读数说完)
  - `theme_lifecycle_stages`:每主线生命周期阶段(萌芽 / 试探 / 共识 / 狂热 / 退潮 / 死亡)
- `last_week_forecast_check`:上周判断对照(上周 weekly_outlook / 主攻 vs 实际 5d;对 / 错 / 半对 + 一句为什么)→ 方向预判记分卡
- `holdings_thesis_review`:每持仓论点周度检视
  - `stock_code` + `stock_name`(MCP 真核)
  - `thesis_still_holds`:yes / no / 待核(引 kill 预核 verdict)
  - `kill_hits` / `kill_near`:命中 / 临近的 kill 条目 + 数据
  - `cycle_phase_inputs`:≥2 条读数(持仓页 D0 行)
  - `kill_revision_suggest`:修订建议(经用户拍板 `upsert_holding_thesis`)
  - `motion`:议案(`record_decision(action='observe', parent_decision_id=…)` → 段 A)或「维持一句话」
- `candidate_notes`:周末扫底浮现的票(`watch_add` 入池 · 在 active 方向内的加 `[weekend]` delta)与名单轮出建议(交 `mainline_review` 三条「或」)
- `risk_alerts`:本周风险预警(地缘 / 政策 / 宏观)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML(供调用方持久化)

## 读口(证据包 / 一周产物先 · 缺才调 · 时刻见 spec)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d · 周会周锚日照跑 · fire 条件在 spec)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  # 大盘 + 宏观环境
  - mcp__china-invest-external-markets__get_china_macro()                               # 大盘指数(北向 daily 退役) + PMI / CPI
  - WebSearch(本周美联储 / 统计局 / 央行日程 · 官方页)                          # 本周国际事件(联网 · 标源)
  - mcp__china-invest-external-markets__get_fred_series(["DFF", "DGS10", "VIXCLS"])     # 美联储 / 10y / VIX

  # 上周板块 + 主线
  - mcp__china-invest-china-market__get_sector_rotation()                    # 板块轮动表
  - mcp__china-invest-china-market__get_top_tier_list(date=last_friday)      # 上周五涨停梯队
  - mcp__china-invest-china-market__get_lhb_detail(<leader_codes>, days=7)   # 上周 LHB
  - mcp__china-invest-china-market__get_theme_sentiment(<main_themes>)       # 主线题材热度

  # 持仓 + 候选池实时
  - mcp__china-invest-china-market__get_realtime_quote_extended([<each_holding>])                  # 每持仓实时
  - mcp__china-invest-china-market__get_main_capital_flow(<each_holding>)    # 主力资金流
  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<each_holding>], hours=168)       # 7 天新闻

  # 本周日历(财报 + 公告 + 解禁)
  - mcp__china-invest-china-market__search_announcement(<each_holding>, days=7)  # 7 天公告
  - mcp__china-invest-china-market__get_consensus_eps(<each_holding>)          # 卖方共识

  # 港股 + 美股(周末 + 盘前)
  - mcp__china-invest-external-markets__get_southbound_flow()                       # 南向资金
  - mcp__china-invest-external-markets__get_us_stock_daily(["SPX", "NDX"], days=7)  # 美股周末

  # 治理黑天鹅(持仓 + 候选必查)
  - mcp__china-invest-china-market__get_actual_controller(<each_holding>)
  - mcp__china-invest-china-market__get_share_pledge_status(<each_holding>)
  - mcp__china-invest-china-market__get_block_trade_history(<each_holding>, days=14)

Step 3: VERIFY THE DATE(数据时间戳必须最近 7 天内)

Step 4: CHECK CROSS-REFERENCE(大盘 / 主线 / 持仓 / 海外 四源交叉)
```

MCP 调用失败处理(软失败 · 不阻断):
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · 维度 <X> 数据缺失 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许"用旧数据糊弄"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/industry-supply-chain/<key>/chain.md`(方向名实 · 2026-09-05 核)
- `knowledge-base/companies/<each_holding>/dossier.md`(历史底稿 · 只读 · 无 `profile.md`)
- `knowledge-base/industries/<each_industry>/profile.md`(13 目录 · v1 训练数据)
- `knowledge-base/narrative-cases/<年份_题材>.md`(平铺 · 无 `<theme>/` 目录)
- `knowledge-base/mental-models/INDEX.md`(认知模型)
- `knowledge-base/monthly-attribution/` · `quarterly-attribution/`(月末 / 季末档 · 现在只有 README)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架(SWOT / 五力等理论)
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):
- 引用 narrative-cases 历史案例对照前 · 必先 MCP `get_theme_sentiment` + `get_news_data(7d)` 真核对当前主线最新走势

**知识库缺失处理**:
- 持仓档案空 → 标缺位;起底走 company-fundamentals skill-13(研究层 · 不在周会里跑)
- 题材档案空 → 输出"⚠️ 知识库无 <theme> narrative-cases 档案 · data_gap(点名缺的源 · DEC-287 E-4)"

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 周战略真核数据 + regime 切换真案例(2026-05-09)

### A · 周线指数收益分布(PG `benchmark_quotes` · 上周五收 → 本周五收 · 2026-09-05 复算)

| 指数 | 窗口 | 周 mean | 周 σ | p10 / p90 | 极端周(带日期) |
|---|---|---|---|---|---|
| 沪深 300 | 2002 起 · n=1,254 | +0.03% | 2.82% | −3.04 / +3.28 | +16.39%(2008-04-25)/ −11.98%(2015-08-21) |
| 创业板指 | 2010 起 · n=833 | +0.04% | 3.50% | −3.97 / +4.20 | +23.19%(2024-09-27)/ −17.62%(2024-10-11) |
| 科创 50 | 2020 起 · n=342 | +0.03% | 4.17% | −4.34 / +4.57 | +26.90%(2020-02-07)/ −16.18%(2020-07-17) |
| 中证 1000 | 2014 起 · n=609 | −0.06% | 3.23% | −3.38 / +3.24 | +16.31%(2024-02-08)/ −14.19%(2015-07-03) |
| 中证 500 | 2005 起 · n=1,104 | +0.02% | 3.33% | −3.64 / +3.81 | +15.73%(2024-09-27)/ −16.83%(2007-06-01) |
| 中证 2000 | 2023-08 起 · n=158 | +0.02% | 3.73% | −3.91 / +3.87 | +12.76%(2024-09-27)/ −13.78%(2024-02-02) |

读法:上涨 >1σ / 下跌 >1σ 是「上周大盘」维的强弱背景,不翻成「加进攻 / 偏防守」动作;旧「上证 5d σ 1.8% / 创业板 3.2%」偏小,以本表为准,引用时现查(`query_benchmark_quotes`)。

### B · 周战略 regime 切换真案例(✅ 真核)

#### 案例 1 · 2024-09-23 周(9-24 政策)regime 切换(✅ 真核)

- **周一(2024-09-23)盘前**:上证 2748 · 周战略应判 weak / bearish(连续 2 个月跌)
- **周二(2024-09-24)上午**:三部委记者会 · 降准降息 + SFISF + 房贷利率下调
- **周内表现(PG `benchmark_quotes` · 2026-09-05 复算)**:09-24 上证 +4.15% · 09-30(节前)+8.06%;**09-20 → 09-30 累计:上证 +21.91% · 沪深 300 +25.52% · 创业板 +41.55% · 科创 50 +34.55%**(旧「+12.81% / 沪深 300 +15.7%」是错记)
- **读法**:周复盘的「上周判断对照」要写出 09-23 周一的展望为什么错、哪一条读数(政策记者会)在周内就该改判;盘中改判本身归作战台执行官(剧本内)/ 研判场,不是周复盘的动作

→ **教训**:周战略遇政策超预期 · 必须中盘紧急修正 · 不能死守周一盘前判断

#### 案例 2 · 2025-04 关税升级周(待复算)

- 旧文以「北向单日 +224 亿」为底部信号,北向 daily 已随 DEC-113 退役(2024-08-19),这条读数现在没有源;当周指数走势可用 `query_benchmark_quotes` 复算(路径:2025-04-03 → 04-11 各指数),跨境读南向 / 两融。案例保留为「政策冲击周的判断对照」模板,数字待证。

### C · 周内重大事件日历(本周展望的风险维 · 不翻成动作)

| 事件 | 时点(概数 · 日程联网查官方页 · 数值看 `get_china_macro`) | A 股反应窗 |
|---|---|---|
| 美联储 FOMC | 一年 8 次 · 北京时间次日凌晨 | T+1 开盘 · 一般 ±1% 内 |
| 美国 CPI | 每月中旬 · 北京时间晚间 | T+1 开盘 · 一般 ±0.5% |
| 中国 PMI | 每月月末 / 月初上午 | T+0 |
| 中国 GDP | 每季 1 / 4 / 7 / 10 月中旬 | T+0 · 多已 priced in |
| 春节 / 国庆前最后一周 | 季节性 | 流动性收紧 · 震荡偏弱(印象 · 待 PG 复算) |

读法:事件密度进「本周展望 · 风险」维与 `cycle_phase` 背景;不写「≥2 个事件 = 减仓」「节前不加仓」这类动作(资格与仓位在段 B / 以损定仓)。

### D · 上周复盘五问(必填 · 不允许「上周不重要 · 直接看本周」)

① 上周大盘归因:沪深 300 / 上证 / 创业板周度涨跌 + 板块涨跌前 3(对着 A 表的 σ 读)② 上周持仓:每仓 5d% + 组合加权;卖侧只念回吐与 `post_exit`,不念「卖对方向」③ **上周判断对照**:上周展望 / 主攻 vs 实际 5d(对 / 错 / 半对 + 为什么)→ 方向预判记分卡 ④ 上周主线归因:主线 / 个股 α / 板块 β 三分(示例 60 / 25 / 15 · 简化 Brinson)⑤ 错在哪:凭感觉还是数据缺位;失败条目进 `record_reflection`(12 值)

不诚实复盘 = 重蹈错误 · 直接打回

## 本方法的判断字段与反方问题

- **判断字段**:`weekly_outlook` 5 档(背景 · 不是动作)+ `last_week_forecast_check` + 上周复盘五问 + 本周展望 4 维 + `holdings_thesis_review`(每仓 thesis_still_holds / kill / 段读数 / 议案)+ `candidate_notes`;通用五件套口径见 AGENT_IDENTITY §4;数字 echo 工具返回值,n<20 标「样本积累中」。
- **本方法特有的反方问题**:① 上周判断对照写了没有,还是只写本周?② 持仓检视有没有偷偷给了目标权重?③ 「上周主线归因 60 / 25 / 15」是算的还是套的模板?④ 卖侧有没有单独念胜率?

## 周战略会议核心框架

### 上周复盘 5 维度

| 维度 | 数据点 | 数据来源 | 输出 |
|---|---|---|---|
| 大盘 | 上证 / 深证 / 创业板 / 科创板 50 / 北证 50 周涨跌幅 | `get_china_macro` | 各指数 5d% + 跟历史 5y 同期对照 |
| 板块 | 28 个一级行业涨跌幅排名 | `get_sector_rotation` | top5 + bottom5 + 主线归因 |
| 主线 | 当前主线题材 5d 表现 + 龙头连板情况 | `get_theme_sentiment` + `get_top_tier_list` | 主线延续 / 走弱 / 切换 |
| 持仓 | 每持仓 5d PnL + 加权组合 PnL | `get_realtime_data` × N + 算 | 每股 PnL + 组合 + alpha 跟大盘 |
| 主线归因 | 持仓盈亏归因到 主线 / 个股 / 板块 | Brinson 简化版 | "60% 来自 AI 主线 + 25% 个股 alpha + 15% 板块 β" |

### 本周展望 4 维度

| 维度 | 数据点 | 数据来源 |
|---|---|---|
| 宏观 | 美联储 / CPI / PMI / 央行 / 财政部 本周日程 | 联网查官方日程(标源)+ `get_china_macro` |
| 主线 | 当前主线生命周期阶段 + 切换信号 | `classify_stage` + 题材轮动 5 信号扫描 |
| 财报 | 本周持仓 + 候选 财报披露 / 业绩预告 | `search_announcement(days=7)` + `get_consensus_eps` |
| 风险 | 地缘 / 政策 / 解禁 / 减持 | `get_cls_telegraph`(含路透 / 彭博)+ 公告 |

### 持仓论点周度检视(只出议案 · 不给目标权重)

每仓先读 `list_holding_theses` 的 thesis + kill 清单与证据包持仓页(D0 行 · 机械预核 verdict),答三格:

| 格 | 答什么 | 去向 |
|---|---|---|
| 论点是否仍成立 | kill 0 命中 = 成立(维持是正确输出 · 一句话);命中 / 临近逐条写数据 | 段 A 核对 |
| `cycle_phase` 读数 | ≥2 条(人气 / 融资 / 连板 / 龙虎榜出口 / 户数 / 研报密度);段 `distribute` 只在本线派发确认时写(`phase.line_state` · DEC-312)→ 段 A 必出终态 | 段 A |
| kill 修订建议 | 环境实质变化(结构 / 逻辑 / 估值 · 对应 `evidence_tag` 五选一)→ 建议改阈值或加条,经用户拍板 `upsert_holding_thesis` | 段 A / 持仓法庭 |

议案写法:`record_decision(action='observe', parent_decision_id=<该仓最近决策>, reasons=[…带数据], falsification=…)`;「浮亏 X%」不是理由(闸门 14);加仓想法 = 新下注,归段 B。旧「维持 / 上调目标 / 下调目标 / 清零 / 观察 + target_position_pct」表删。

### 候选池与名单(不在本方法裁)

- 周末扫底浮现的票:`record_decision(action='watch_add', candidate_source='sunday_briefing' | 'user_self' …)` 入池;在 active 方向内的加 `append_direction_delta(delta_type='note', text='[weekend] …')` 给周一研判场;不 `mark_fast_track`
- 名单轮出:`mainline_review` 每链三条「或」(到期未兑现 / `ebb_tail` 无独立证据 / 四价失效);周复盘只把「上周轮出命中 N / 未命中 M」写进研究记分卡
- 起底:company-fundamentals skill-13(研究层);旧「综合分 ≥7.0 进 P1 · 6 个月未启动 <5 下架」删

## 工作流(Phase 1-7)

### Phase 1: 数据收集(穷尽 MCP 调用)

#### Step 1-4: D8.2 MCP 4 步必走
先读一周产物(四任务 decisions · 研判场终稿首行 · 证据包持仓页)→ 缺的再 SEARCH LATEST(大盘 + 宏观 + 板块 + 持仓 + 港美股)→ VERIFY DATE → CROSS-REFERENCE

#### Step 5: KB 历史叙事案例真匹配
```
Read knowledge-base/industry-supply-chain/<key>/chain.md(方向名实)
Read knowledge-base/narrative-cases/<年份_题材>.md(同类题材历史周)
```

#### Step 6: PG + 知识库
- `query_decisions(task_id=…, days_back=7)` 一周四任务 · `list_active_holdings` · `list_holding_theses` · `query_reflections(days_back=7)`
- 知识库:`industry-supply-chain/` + `industries/` + `monthly-attribution/`(若已有)

### Phase 2: 上周复盘 5 维度

按 5 维度(大盘 / 板块 / 主线 / 持仓 / 主线归因)逐项分析 · 输出每维度数据 + Citations

### Phase 3: 本周展望 4 维度

按 4 维度(宏观 / 主线 / 财报 / 风险)逐项分析 · 输出 weekly_outlook + macro_events + market_calendar

### Phase 4: 主线对照 + 持仓检视 + 候选笔记

#### 4.1 主线对照
上周研判场 / 深研的「预判下周轮动」与主攻 vs 实际(theme-comprehensive 生命周期口径只作背景)→ `last_week_forecast_check`;主线判断本身归研判场 `mainline_review` / ICR

#### 4.2 持仓论点周度检视
每仓三格(成立否 / 段读数 / kill 修订建议)→ `holdings_thesis_review` + 议案

#### 4.3 候选笔记
周末扫底 `watch_add` + `[weekend]` delta · 名单轮出对照 → `candidate_notes`

### Phase 5: 判断对照表

上周展望 / 主攻 / 议案 逐条对照实际 5d(对 / 错 / 半对 + 为什么)→ 方向预判记分卡输入;资金安排不在本方法(以损定仓 · 组合侧另答一格)

### Phase 6: 反方
由任务 spec 派 `devil-bias-comprehensive`(本文不 invoke)。

### Phase 7: 综合输出
按下方结构输出;不 `record_decision` 买卖类;议案走 observe + `parent_decision_id`。

## 输出结构

```
## 周复盘 · <上周窗口> · 断点标注
- 上周复盘五问:大盘(对 σ 读)· 板块 top / bottom · 主线归因三分 · 持仓 5d(卖侧带回吐 / post_exit)· 错在哪
- 上周判断对照:展望 / 主攻 / 议案 逐条 对 / 错 / 半对 + 为什么 → 方向预判记分卡
- 本周展望 4 维:宏观日历 · 主线(背景)· 财报 / 公告 · 风险
- 持仓论点周度检视:每仓 成立否 · kill 命中 / 临近 · cycle_phase 读数 ≥2 · kill 修订建议 · 议案 / 维持一句话
- 候选笔记:watch_add · [weekend] delta · 名单轮出对照
- 反方 · 证伪(一句机器可判 · 带数字)· Citations 4 类(数字 echo 工具返回值)
```

## 组合侧一格(不在本方法裁)

板块 / 题材分布(DEC-068 不硬约束)只作组合侧描述一格,与建议侧并排(DEC-206);单只上限(`SINGLE_CAP` 与个股成交额容量取小 · `sizing.single_cap`)与持仓只数上限(随资金动态 · `sizing.holdings_count_dynamic`)是程序底线(只管买入侧 · 现值 SYSTEM_NOW §2);周复盘不给现金 / 新建仓 / 减仓三向数字。

## Dependencies

- MCP:`mcp__china-invest-ledger-read__*`(一周 decisions · reflections)/ `mcp__china-invest-ledger-read__*`(`list_active_holdings` · `list_holding_theses`)/ `mcp__china-invest-query-intraday__*`(指数 · 板块 · 概念流)/ `mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions / holdings / holding_thesis(修订建议经用户拍板走 `upsert_holding_thesis`)
- 知识库:industry-supply-chain/ + industries/ + narrative-cases/ + mental-models/INDEX.md + monthly-attribution/
- 联动:**theme**(skill-12 主线生命周期 · 只作背景)· **company-fundamentals** skill-13(起底 · 研究层)· **position-health**(kill 核对)· **devil-bias**(反方 · spec 派)· 本 cluster skill-50(归因)/ competence(月末)

## 真投资规则锚点(方法 · 不是闸)

- **周复盘是记分卡与对照,不是作战图**:买卖在庭,方向在研判场 / ICR,名单在 `mainline_review`
- **上周判断对照必先于本周展望**:不诚实复盘 = 重蹈错误;错的地方要写出是凭感觉还是数据缺位
- **卖侧不单独念胜率**(PG 2026:sell 建议后 20 日标的仍涨 69.4%);卖侧四个数并列
- **周线 σ 现查**(`benchmark_quotes` · 沪深 300 2.82 / 创业板 3.50 / 科创 50 4.17),极端周带日期
- **主线切换判断归研判场**;周复盘只记「上周预判下周轮动」打分
- **不识别个人状态**;名字 MCP 真核;数字 echo 工具返回值

