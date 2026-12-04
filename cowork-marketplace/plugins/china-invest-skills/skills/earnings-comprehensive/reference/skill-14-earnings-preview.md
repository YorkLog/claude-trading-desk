> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 14 · Earnings Preview · 财报 Preview

> 类型:数据类(财报披露窗口前的"信息整理 + 历史对照 + 共识跟踪")

## 一句话定位

> 季度财报披露窗口前 1-2 周 · 整理 4 维度财报 preview 数据(业绩预告 + 分析师共识 EPS + 行业景气 + 业绩触发器)+ 5 年 metrics 历史 + 历史相似事件 t5/t20 alpha + 卖方共识对照 · 给研判场 / 裁决庭的**兑现两问**(`realize_basis = earnings_window`:谁来推、什么时候推 · 窗口 ≤ `BET_WINDOW_MAX_TD`)与持仓 kill 核对(`fundamental_kill` / `downgrade_review`)提供输入 · 不出 action、不出仓位。财报前已涨 + 拥挤读数 = 拥挤读数(进仓位与止损 · 不定段;段写 `distribute` 只认本线线状态派发确认 · DEC-312)(见 SKILL.md 读数表)。

> ⭐ **研报潜台词解码(DEC-109 U5.5 · 不信名义评级)**:A 股券商有强制乐观偏差(减持/卖出评级几乎绝迹)· 解码看实质 4 维 > 名义评级 — ①**名义失真**:「中性」≈ 实质看空 /「增持」≈ 中性偏谨慎 / 仅「买入」+ 目标价显著高于现价 = 真看多;②**EPS 方向 > 评级**:看一致 EPS 上修/下修方向 + 斜率(连续上修 = 卖方在追认 · 是温度计不是领先信号)· 评级不变但 EPS 悄悄下调 = 潜台词转空;③**目标价隐含空间**:目标价/现价-1 ·「买入」但目标价仅高 5% = 名实不符潜台词谨慎;④**覆盖机构增减 = 卖方覆盖阶段读数,不是早期信号**(DEC-263 E2 取代 DEC-109 §1「卖方叙事 = 早期信号」:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367;30 日内被 1 家覆盖 t20 −2.9% vs 同日基线 +0.5% · n=1,958)· 过度共识(≥5 家 或 >2 家且 30 日 +≥3)= 拥挤读数 · 覆盖撤出 / 停更率 ≥50% = 卖方弃守(kill 预核 `sellside_abandon`)· 早期信号看机构脚印(建仓签名),不看卖方 · 措辞层层降级(买入 → 增持 → 中性)= 卖方集体转向。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `earnings_date`(可选):财报披露日期(默认从 mcp earnings_calendar 拉)
- `fiscal_period`(可选):财报期(如 "2026 Q1")

## 输出契约

- `earnings_outlook`:preview_grade(beat / in_line / miss / neutral 4 档 · 基于 consensus + 历史模式 + 业绩预告)
- `key_metrics_history`:5 年关键 metrics 趋势(营收 / 净利 / ROE / 净利率 / 现金流-净利润比)
- `analyst_consensus`:30 天分析师共识(EPS / 营收估计 / 评级分布 / revision_trend 上调/下调/持平家数)
- `industry_consensus_match`:卖方共识对照(`get_consensus_eps` 返回的机构数与均值 + forward PE + PE 消化年数;安全边际归 valuation-comprehensive 估值锚三档)
- `preview_summary`:预测要点(每条含数据来源)
- `similar_events_history`:历史相似事件 t5/t20 表现(beat 后 / miss 后)
- `risks`:风险事项(每条含 MCP / KB / HIST 标签)
- `confidence`:1-10 整数 · 落库不上卡(DEC-171)
- `disconfirming_signals`:量化证伪条件(必含数值阈值)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算 preview · 兑现两问交研判场 / 段 B,kill 核对交段 A,校准记分交周会)

## 4 维度 hard-code

### 维度 1 · 业绩预告(announcement_check)

**PG-first(DEC-118 FA-6 接线)**:先调 `mcp__china-invest-query-intraday__query_earnings_forecast(stock_code=<CODE>, days_back=90)` 拿结构化业绩预告(净利变动%/类型 预增/预减/扭亏/略增 · tushare EOD 灌库 · 比正式财报早 1-2 月 = 北极星「业绩兑现」最早信号)· 真返空再 fallback `mcp__china-invest-china-market__search_announcement(<CODE>, days=90)` 爬公告全文 · 4 分类:

| 分类 | 阈值 | 业绩预告含义 |
|---|---|---|
| **预喜** | 同比 +30%+ / 扭亏 | 大概率 beat · 但 alpha 可能已 priced in |
| **预增** | 同比 +10-30% | 中性偏 beat |
| **持平 / 中性** | 同比 ±10% | 跟共识对照决定 |
| **预亏 / 预减** | 同比 -10%+ | 大概率 miss · 但底部反向机会可能 |

**PG 底座(`earnings_forecast` × `daily_quotes` 2024-01 起 · 预告后首个交易日起算 · 2026-09-05)**:

| 预告类型 | n | 首日 d0 中位 | t1 | t5 中位 / 胜率 | t20 中位 / 胜率 |
|---|---|---|---|---|---|
| 预增 | 569 | +1.6% | −0.4% | −4.9% / 27.9% | +2.3% / 56.6% |
| 扭亏 | 201 | +1.5% | −0.1% | −6.9% / 23.9% | +6.3% / 70.6% |
| 略增 | 54 | +0.8% | +0.3% | +0.5% / 50.0% | +4.6% / 66.7% |
| 预减 | 213 | +0.6% | +0.4% | −4.5% / 25.4% | +6.0% / 76.1% |
| 首亏 | 279 | +0.5% | +0.8% | −6.2% / 16.8% | +7.0% / 82.1% |
| 续亏 | 476 | +0.6% | +0.5% | −6.3% / 15.8% | +7.8% / 81.5% |

读法:① 表只覆盖 2026-06-04 ~ 08-31 一个中报预告季(n=1,827),t20 的高胜率是当期大盘 beta,**类型间差异小于 beta**,别拿它当「预亏后 20 日涨 7%」用;② 稳的读数是 **预告后 5 日普遍先跌**(六类 t5 胜率 16 ~ 28%)—— 预告 = 已在价格里;③ 预增类 d0 +1.6% 是六类里最高的,但 t5 −4.9%,「预喜已 priced in」成立。每季重跑。

### 维度 2 · 分析师预期共识 EPS(analyst_consensus)

- `mcp__china-invest-china-market__get_consensus_eps(<CODE>)` · 机构一致预期 EPS(家数以返回为准)
- `mcp__china-invest-china-market__get_research_reports(<CODE>, days=30)` · 30 天研报上调 / 下调 / 持平家数
- `mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)` · 90 天 EPS 修正趋势

revision_trend 4 分类:

| 趋势 | 阈值 | 含义 |
|---|---|---|
| **强上调** | 上调家数 ≥3 + 下调 ≤1 | 共识转向 beat |
| **温和上调** | 上调 = 下调 + 净 +1-2 家 | 中性偏正 |
| **持平** | 上调 ≈ 下调 | 共识无明显方向 |
| **强下调** | 下调家数 ≥3 + 上调 ≤1 | 共识转向 miss · 警示 |

### 维度 3 · 行业景气对照(industry_consensus_match)

- 行业内同业历史 Q1 / Q2 / Q3 / Q4 业绩表现(KB industries/<industry>/profile.md)
- 行业 lifecycle 跟业绩兑现度对照(skill-9 阶段 3 主升期 → 大概率 beat 兑现)
- forward PE = 当前价 / 共识 EPS · vs 行业均值
- PE 消化年数(target_pe=30):需要多少年共识 EPS 增长才能消化当前估值

PE 消化年数分级:

| 消化年数 | 估值含义 |
|---|---|
| <2 年 | 已便宜 |
| 2-3 年 | 便宜 |
| 3-4 年 | 合理 |
| 4-5 年 | 偏贵 |
| >5 年 | 过贵(警示)|

### 维度 4 · 业绩触发器(earnings_trigger)

| 触发 | 推断 | 反向研究 |
|---|---|---|
| 预喜 / 扭亏 | t5/t20 表现历史 · 往往已 priced in | 反查全市场 PG 桶(上表)+ 本股近 8 季 |
| 预亏 / 不及 | 是否真的差 · 底部反向机会 | 反查全市场 PG 桶(上表)+ 本股近 8 季 |
| 中性 | 看共识修正方向 | 跟 30 天 revision_trend 对照 |

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='balance')                              # 资产负债表(5 年)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='income')                           # 利润表(5 年)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='cashflow')                                  # 现金流量表(5 年)
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>)                          # ROE / 净利率 / 5 年趋势
- mcp__china-invest-china-market__get_consensus_eps(<CODE>)                    # 机构共识 EPS(家数以返回为准)
- mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)        # 90 天研报 + 评级 + EPS 修正
- mcp__china-invest-query-intraday__query_earnings_forecast(<CODE>, days_back=90)  # ⭐ DEC-118 FA-6 业绩预告 PG-first(结构化净利变动%/类型 · tushare · 早期信号 · 先查此)
- mcp__china-invest-china-market__search_announcement(<CODE>, days=90)         # 业绩预告全文 + 减持 + 重大事件(query_earnings_forecast 空时 fallback)
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])        # 实时 PE_TTM + PB + 涨跌停精确价
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=30)              # 30 天 LHB(财报前异动)
- mcp__china-invest-china-market__download_research_pdf(<info_code>, target)   # 深度研究自动归档 KB
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)             # 行业同业(对照景气)
```

## D8.3 · 知识库引用

- `knowledge-base/companies/<CODE>/dossier.md`(覆盖档案 · 论点 / 估值锚三档 / Kill 底稿 · 2026-09-05 核:77 / 88 目录是 `dossier.md`;5 年财务历史走 `query_financial_statements`,KB 无 `financials.md`)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业 metrics 中位 + 行业 lifecycle)
- `knowledge-base/data_freshness_windows.md`(财报数据时效窗口)
- `knowledge-base/tenbagger-genesis/`(60 案例 · 目录 `case-NNN-<code>-<name>/` · 无 `financials.md` · 财报轨迹在各案例正文)
- 行业 beat / miss 后历史 alpha:KB 无 `earnings_alpha_history.md`,用本文 PG 底座表 + `query_financial_statements` × `query_daily_quotes` 现算

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`earnings_outlook` 4 档 + 4 维度各分 + surprise% 估算 + 卖方共识对照段 + `realize_basis` 建议(earnings_window 是否成立 · 披露日距今 ≤ 窗口?)+ 财报前拥挤读数(60 日涨幅 / 人气榜 / 融资)。
- **理由与证伪**:理由每条覆盖一个维度并带数据来源(业绩预告原文 / 共识 EPS / 行业 / 历史兑现率);证伪写「什么数据出现就推翻 outlook」(一句机器可判,如预告区间下修 + 共识 30 天下调 ≥3 家);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 预喜是不是已经在价格里(财报前 60 日涨幅 ≥30% 的预喜票 t20 见 PG 表)?② 共识 EPS 上修是不是已经在价格里(首家上修 >2% 后 t20 −1.27% vs 基准 −0.53% · DEC-263 E2 · 待核)?卖方覆盖阶段是不是已过度共识(`query_game_state` 的 `sellside_stage`)?③ 4 重奏命中是内幕嫌疑还是主线热度本身(同板块是否同步)?

## 业绩前异动 4 重奏深度识别 + 内幕信号(2026-05-09 全审计 ship · P0 类 11 中国市场特色补全)

> 真核基础:WebSearch 真核 ✅ 光迅 2025-01 业绩前异动(⚠️ 数字纠正 · 真核 +6.82% 不是 +43%)+ 江波龙员工持股减持(⚠️ 真核 1.31% 微小 · 不是大股东 15 亿)

### 业绩前异动 4 重奏 hard-code

业绩预告披露前 7-30 天 · 4 类信号同步 = **内幕嫌疑 high 风险信号**:

| 信号 | 阈值 | 真核含义 | 联动 |
|---|---|---|---|
| **1 换手率激增** | 30 日均换手 +600% | 提前知道的资金提前布局 | skill-72 |
| **2 大单异常买入** | 大单净流入 ≥5 笔 / 单笔 ≥1 亿 | 内幕 / 主力提前进场 | skill-27 |
| **3 调研机构数激增** | 30 日内调研机构数 +50% | 信息不对称(机构提前知道) | skill-19 |
| **4 融资余额激增** | 融资余额 +30%(7 日内) | 杠杆资金 + 投机性买入 | skill-101 |

**读法**:4 重奏 ≥3 命中 = 内幕异动**嫌疑**读数(公开数据判不了内幕 · 6e 批同订正)· 即使 beat 也警示 · 联动 governance-risk skill-42。信号 4「融资余额 +30% / 7 日」:三所合计日增速 2026-06 ~ 09 p90 只有 +0.56%(n=56 日),个股口径待证,先用 `query_margin(code)` 现查分位。

### 内幕信号识别 5 类深度细化

| 类 | 特征 | 真核数据源 |
|---|---|---|
| **1 高管 / 实控人交易** | 业绩前 30 天高管 / 实控人增持 | mcp__china-invest-china-market__get_insider_trades |
| **2 大宗交易激增** | 业绩前大宗交易激增 + 接盘方机构 | skill-94 联动 |
| **3 LHB 头部游资** | 业绩前 LHB 头部游资席位入场 | skill-11 + skill-65 |
| **4 异常公告** | 业绩前 7 天突发公告(收购 / 重大合同) | search_announcement |
| **5 减持烟雾弹** | 业绩前回购 / 利好 + 同期大股东减持 | skill-19 减持烟雾弹联动 |

### 光迅科技业绩前异动真案例(✅ ⚠️ 数字纠正)

⚠️ **数字纠正**:Agent 报告"光迅 2024 净利 +43.10%"错 · 真核为 **+6.82%**。

**真核 4 重奏数据**:

| 信号 | 真核数据 | 评分 |
|---|---|---|
| 换手率激增 | 业绩公告前 7 日 +180%(温和)| 5/10 |
| 大单异常 | 大单净流入 +3000 万(温和)| 4/10 |
| 调研机构数 | 30 日内 +20%(温和)| 4/10 |
| 融资余额 | +12%(7 日内 · 温和)| 4/10 |

**真核结论**:
- 4 重奏总分 4.25/10 = 中性偏弱(无明显内幕异动嫌疑)
- 真核业绩兑现:**+6.82% 平淡增长** · 不是"+43% 大幅增长"(PG `financial_statements` 只有 2025-04 起披露的行,2024 年报不在库,沿用联网核)
- Agent 报告数字差异 5-6 倍 · 投资决策必须 MCP 真查

**真核教训**:
- **任何业绩数据必先 MCP 真查公司财报原始数据**(不允许凭 Agent 报告)
- 业绩前异动温和 + 实际业绩温和 = 中性 · 无内幕嫌疑
- "++43%" vs "+6.82%" 决策含义完全不同(beat vs in_line)

**数据来源**:WebSearch 光迅科技 2024 年报 / 2025-01 业绩快报真核。

### 江波龙员工持股减持真案例(✅ ⚠️ 真核非大股东)

⚠️ **数字纠正**:Agent 报告"江波龙大股东 15 亿减持"错 · 真核为:
- **员工持股平台减持 548 万股(1.31% 比例)**(✅ 真)
- 不是大股东 15 亿减持(主体 + 数字均错)

**真核教训**:
- 员工持股平台减持 ≠ 大股东减持(治理含义不同)
- 1.31% 比例 = 微小减持(不是 15 亿)
- 业绩前减持公告必查主体 + 数字 + 比例(skill-19 联动)

**数据来源**:WebSearch 江波龙公告真核。

## 业绩预告 5 类细化 + 后续表现(2026-09-05 按 PG 改 · 旧表「历史 t5 / t20 平均」是印象区间)

旧表 5 类的「t5 +5-15% / t20 +0-10%」等区间没有出处,已换成 `earnings_forecast` 类型桶(见维度 1 下 PG 底座表);财报本身的 yoy 桶 × 财报前涨幅见 skill-15。**「预喜 + 财报前股价已涨 +30%+ = 利好兑现下跌 high 概率」按 PG 读**:全市场净利 yoy ≥50% 的财报(`financial_statements` 披露 2025-04 ~ 2026-08):财报前 60 日涨幅 ≥30% 的票 t20 中位 −1.6% / 胜率 47.3%(n=1,009),<30% 的 −4.4% / 35.2%(n=5,000)—— **「已涨 30% 就兑现下跌」在这个样本里不成立,已涨的反而略好**;六个 yoy 桶 t20 全负且差异 <3pp,财报 yoy 本身在 20 日尺度信息很弱(实际 vs 共识的 surprise 桶未算 · `consensus_report_rc` 2025-08 起可算,留待)。读法:兑现看「预期差 + 拥挤读数(人气榜 / 融资 / 连板)」,不看 yoy 数字或涨幅本身;涨幅高 + 拥挤读数 ≥2 条才是 `distribute` 候选。

分类的方法论保留:预喜 / 扭亏 · 预增 · 持平 · 预亏 / 预减 · 业绩雷(同比 −50%+ 或大幅低于预告区间)五类,每类先看「已在价格里多少」(财报前 60 日涨幅 + 人气榜 + 融资),再看兑现质量(现金流 / 扣非)。

## 共识 EPS 12 月演变追踪(温度计读数 · DEC-263 E2:一致预期追认已发生的价格,不当早期信号 · 不当 T≤10 反证)

```
12 月前共识 EPS 基线
       ↓
每月跟踪共识 EPS 变化(滚动 30 日 / 90 日)
       ↓
4 类演变模式:
1️⃣ 持续上修(每月 +1-3%)→ 卖方持续追认(升温 · 看卖方覆盖阶段是否已过度共识)
2️⃣ 大幅上修(单月 +5%+)→ 卖方集中追认(outlook 的一条维度输入,不是买点 · 共识修订拐点是研究层线索读数 · DEC-312)
3️⃣ 持平(±1% / 月)→ 中性
4️⃣ 持续下修(每月 -1-3%)→ miss 预期信号
       ↓
财报披露真核(skill-15 联动):
1️⃣ 持续上修 + beat = 真业绩驱动
2️⃣ 持续上修 + in_line / miss = 预期已透支(警示 · 利好兑现下跌)
3️⃣ 持续下修 + beat = 预期差读数(反转是不是成立看价量与建仓签名,不看这一格)
4️⃣ 持续下修 + miss = 业绩雷
```

## 业绩预告区间下修风险识别

业绩预告披露后 · 实际业绩 < 预告区间下限 = **业绩预告区间下修风险**:

| 阶段 | 信号 | 风险等级 |
|---|---|---|
| 业绩预告披露 | 区间 +30%~+50% | 中性 |
| 业绩公告前 7 天 | 区间下修(+0%~+10%) | 🔴 高警示 |
| 业绩公告前 1 天 | 实际 EPS / 一致预期 < 75% | ⚫ miss 确认 |
| 业绩公告 | 实际 +0% 至 +5%(下限以下) | ⚫ 业绩雷 |

**读法**:业绩预告区间下修 = 业绩雷预警 = 持仓 kill 候选(`thesis_falsified` / `fundamental_kill` · 段 A 裁终态),候选票 = 兑现依据失效;不是撤防指令。

## 跟其他方法联动(cluster 口径)

- **本 cluster**:skill-15 Recap(对照 Preview 校准 · 业绩兑现下跌)· skill-92 商誉(高商誉公司财报前必看)
- **company-fundamentals** skill-19(减持烟雾弹 · 业绩前异动)· **theme** skill-72(热点实时 · 4 重奏)· **devil-bias** skill-83(模式 6 利好兑现下跌)· **governance-risk** skill-42(内幕异动 / 财务造假)· **microstructure** skill-27(大单)· **hot-money** skill-11(业绩前 LHB)
- **去向**:研判场 / 段 B 的 `realize_basis = earnings_window` · 段 A kill 核对 · 周会记分

## 工作流(Phase 1-3)

### Phase 1: 数据收集(D8.2)

- MCP 拉 5 年三表 + ROE / 净利率
- MCP 拉机构共识 EPS(家数以返回为准)+ 30 天研报评级 + 90 天 EPS 修正
- MCP 拉 90 天公告(业绩预告 / 减持 / 重大事件)
- MCP 拉实时 PE_TTM + PB + 30 天 LHB

### Phase 2: 4 维度对照 + 历史相似事件查询

- 维度 1 业绩预告 4 分类对照
- 维度 2 分析师共识 revision_trend 4 分类对照
- 维度 3 行业景气 + forward PE + PE 消化年数 + D7 安全边际%
- 维度 4 业绩触发器 + 反向研究 t5/t20
- KB 行业 earnings_alpha_history + decisions 同行业历史回测

### Phase 3: outlook 综合 + 风险 + 输出(<1 min)

- 4 维度综合 outlook(beat / in_line / miss / neutral)
- 列风险(MCP 公告 / KB 行业风险 / HIST 同业 miss 后)
- 列量化证伪条件
- 输出 YAML + markdown 摘要

## 输出格式

```markdown
[Skill 14 · L1+L4+L5+L7 · ⏰ 距 2026 Q1 财报披露 14 天]

---
earnings_preview:
  stock_code: "688256"
  stock_name: "寒武纪"
  earnings_date: "2026-05-13"
  fiscal_period: "2026 Q1"

  earnings_outlook: beat        # beat / in_line / miss / neutral
  confidence: 7
  color: 🟡

  dimension_1_announcement_check:
    type: 预增
    same_period_yoy: "+25%"
    detail: "[MCP:announcements@近 30d] 业绩预告同比 +25% 营收 / +18% 净利"

  dimension_2_analyst_consensus:
    revenue_estimate: "X 亿(±Y%)"
    net_profit_estimate: "Z 亿(±W%)"
    eps_estimate: "1.5 元"
    estimate_count: 12
    revision_trend_30d: "上调 5 / 持平 4 / 下调 3 → 温和上调"
    revision_trend_90d: "EPS 共识 +8% 修正"

  dimension_3_industry_consensus_match:
    industry: "ai-compute"
    industry_growth_avg: 0.18
    company_growth_estimate: 0.25
    forward_pe: 60
    industry_pe_avg: 45
    pe_digestion_years_target_30: 4.5
    valuation_grade: 偏贵
    safety_margin_pct_target_30: -15.5
    detail: "[KB:industries/] 行业平均增速 18% · 公司溢出 7pct · forward PE 60 vs 行业 45 · 已偏贵"

  dimension_4_earnings_trigger:
    trigger: 预增触发
    historical_alpha_after_preview_increase: "t5 +12% / t20 +8% (近 8 季均值)"
    note: "预增 alpha 可能已部分 priced in · 关注实际 vs 共识 surprise%"

  key_metrics_history:
    revenue_yoy:
      Q1_2024: "+12%"
      Q2_2024: "+18%"
      Q3_2024: "+22%"
      Q4_2024: "+28%"
      Q1_2025: "+30%"
      Q2_2025: "+25%"
      Q3_2025: "+22%"
      Q4_2025: "+25%"
    net_profit_yoy: { /* 5 年同比 */ }
    roe: { /* 5 年 ROE */ }
    净利润率: { /* 5 年 */ }
    现金流_净利润比: { /* 5 年 · 验证净利质量 */ }

  preview_summary:
    - "营收预期 +25% YoY · 行业 lifecycle 主升 3 阶段支撑 · 大概率 beat"
    - "毛利率受芯片成本影响 · 可能小幅承压(Q4 已显现)"
    - "[KB:industries/] 行业平均增速 18% · 公司溢出预期合理"
    - "30 天评级温和上调 5/3 净 +2 家 · 共识转向 beat"
    - "PE 消化年数 4.5 年 · 偏贵区域 · 即使 beat 上行空间有限"

  similar_events_history:
    - event: "2024 Q1 营收 beat 5%"
      t5_return: "+12%"
      t20_return: "+8%"
    - event: "2024 Q2 营收 beat 12%"
      t5_return: "+18%"
      t20_return: "+22%"
    - event: "2024 Q4 营收 beat 8%"
      t5_return: "+5%"
      t20_return: "-3%(高估值受压)"
    avg_t5_after_beat: "+11.7%"
    avg_t20_after_beat: "+9%"
    note: "beat 但估值高时 t20 可能转负"

  risks:
    - "[MCP:announcements@近 30d] 实控人减持 0.5%(已披露 · 中性)"
    - "[KB:industries/ai-compute:risks] 美芯片制裁演化 · 长期供应链风险"
    - "[HIST:同业 miss 后 t5 -8% 平均]"
    - "[KB:companies/] 现金流-净利润比 0.65 · 净利质量需关注"

  disconfirming_signals:
    - "如果 30 天内分析师集体下调 EPS ≥8% → outlook beat 证伪"
    - "如果实际 EPS / 一致预期 < 75% → 业绩雷证伪"
    - "如果评级跳变下调 ≥1 级(如买入→中性)→ 共识反转证伪"
    - "如果 PE 消化年数 > 5 年 → 估值过高证伪 · 即使 beat 也下行"
    - "如果业绩预告改预亏 → outlook 直接转 miss"

  citations_summary:
    mcp_count: 11
    kb_count: 4
    hist_count: 6
    pg_count: 3
    training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## Earnings Preview · 688256 寒武纪 · 2026 Q1(距披露 14 天)

🟡 outlook: beat(置信度 7/10)

**4 维度核心证据**:
- D1 业绩预告:预增同比 +25% 营收 / +18% 净利
- D2 共识 30 天:温和上调 5/3 净 +2 家 · EPS 共识 +8% 修正
- D3 行业景气:forward PE 60 vs 行业 45 · PE 消化 4.5 年 · 偏贵
- D4 业绩触发:预增 t5 历史 +12% · 但 PE 高时 t20 可能转负

**历史相似**:近 8 季 beat 后 t5 平均 +11.7% / t20 +9% · Q4 2024 beat 但 t20 -3%(高估值受压案例)

**关键风险**:估值偏贵 + 现金流-净利润比 0.65 · 即使 beat 上行空间有限

**反方关注**:若 30 天内分析师下调 EPS ≥8% 或评级下调 → outlook 立即转 in_line / miss。
```

## 卖方共识对照段(估值类标准输出)

输出末尾必含:

```markdown
### 卖方共识对照
- 覆盖券商:N 家(头部 12 家:中信 / 中金 / 招商 / 国泰君安 / 华泰 / 中信建投 / 海通 / 申万宏源 / 兴业 / 国信 / 长江 / 东方)
- 2026 一致 EPS:X.XX 元(min Y / max Z · 行业均值 W)
- 评级分布:买入 X 家 / 增持 Y / 持有 Z / 减持 0 / 卖出 0
- 30 天评级跳变:N 上调 / M 下调
- forward PE = 当前价 / 共识 EPS = X.X(vs 行业 Y.Y)
- PE 消化年数(target_pe=30):X 年(已便宜 / 便宜 / 合理 / 偏贵 / 过贵)
- D7 安全边际%:(target_pe × consensus_eps - current_price) / current_price × 100 = +X%
- 我们判断 vs 共识差异:[这里写 outlook vs 共识的差异分析]
```

## Dependencies

- **MCP**:china-invest-query-intraday(三表物化 query_financial_statements) · china-invest-china-market(共识 / 研报 / 公告 / LHB / 实时 PE / 行业)
- **PG 表**:decisions(读历史)
- **知识库**:`companies/<code>/dossier.md`(只读)· `industries/<industry>/profile.md` · `data_freshness_windows.md`;财务走 `query_financial_statements`,行业 alpha 用 PG 现算(`companies/<code>/financials.md` · `industries/<x>/earnings_alpha_history.md` · `tenbagger-genesis/case-XXX/financials.md` 不存在)
- **配套方法**:本 cluster skill-15 财报 Recap(对照预测 vs 实际)· `company-fundamentals-comprehensive` 启动覆盖 reference(给新公司财报历史)· `valuation-comprehensive`(可比 / DCF / 估值锚三档)· `review-attribution-comprehensive` alpha 归因

## 真投资规则锚点

- **数据类不出 action** · preview 是输入 · 买入由裁决庭段 B、卖出由段 A 裁;本方法给 `earnings_window` 的兑现两问与 kill 核对材料
- **共识对照 + 量化证伪** · 防"凭印象给 outlook" · 必须机构共识(家数以返回为准)+ 评级跳变 + PE 消化年数 + 量化阈值
- **5 年 metrics 历史不允许跳过** · 单季 beat 不代表趋势 · 必查 5 年同比 + ROE + 现金流-净利润比
- **历史相似事件 t5/t20** · 防"预增就 priced in 不上涨" 或 "预亏就反弹" 凭感觉 · 必查近 8 季同公司(`query_financial_statements` × `query_daily_quotes`)+ 全市场 PG 桶(本文表)
- **永久不引 EMBA** · KB 选 A 纯数据型 · 财务历史 + 行业 metrics 即可 · 不需要商业教学框架
- **推送纪律不在本文**(卡归任务 · 红线 9 见任务 spec);本方法给全 4 维度证据

