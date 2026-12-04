> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 15 · Earnings Recap · 财报 Recap

> 类型:数据类(财报披露后即时反应分析 · D+0 短版 / D+1 完整版)

## 一句话定位

> 季度财报披露后(D+0 / D+1)即时整合 5 维度 recap 数据(实际 vs 共识 + surprise% + 评级跳变 + 后续 5/20 日表现回测 + 业绩驱动 vs 估值驱动 + vs skill-14 Preview 校准)+ 板块反应 + 历史相似事件 alpha · 给持仓 kill 核对(逻辑证伪类 · 段 A)、兑现窗(`earnings_window` 到期 = 必办终态 · DEC-214 C-4)、研判场与周会归因提供 recap 输入 · 不出 action、不出目标权重。beat 但财报前已涨 + 拥挤读数 = 拥挤读数(进仓位与止损 · 不定段;段写 `distribute` 只认本线线状态派发确认 · DEC-312)。

> ⭐ **研报潜台词解码(DEC-109 U5.5 · 不信名义评级)**:A 股券商有强制乐观偏差(减持/卖出评级几乎绝迹)· 解码看实质 4 维 > 名义评级 — ①**名义失真**:「中性」≈ 实质看空 /「增持」≈ 中性偏谨慎 / 仅「买入」+ 目标价显著高于现价 = 真看多;②**EPS 方向 > 评级**:看一致 EPS 上修/下修方向 + 斜率 · 评级不变但 EPS 悄悄下调 = 潜台词转空;③**财报后评级跳变看实质**:维持「买入」但目标价下调 = 实质转谨慎;④**覆盖机构增减 = 卖方覆盖阶段读数,不是早期信号**(DEC-263 E2 取代 DEC-109 §1「卖方叙事 = 早期信号」:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367;30 日内被 1 家覆盖 t20 −2.9% vs 同日基线 +0.5% · n=1,958)· 过度共识(≥5 家 或 >2 家且 30 日 +≥3)= 拥挤读数 · 覆盖撤出 / 停更率 ≥50% = 卖方弃守(kill 预核 `sellside_abandon`)· 早期信号看机构脚印(建仓签名),不看卖方 · 措辞层层降级(买入 → 增持 → 中性)= 卖方集体转向。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `earnings_date`(必需):财报披露日期 D
- `fiscal_period`(可选):财报期(如 "2026 Q1")
- `report_version`(可选):short_d0 / full_d1(默认按当前时间自动判断 · LHB 未出时 short / LHB 公布后 full)

## 输出契约

- `beat_miss_summary`:beat / miss / in_line / mixed 4 档 + 营收 / 净利 / EPS 三项分别 verdict
- `surprise_pct`:实际 vs 共识 surprise%(每项)
- `vs_skill_14_preview`:对照 Preview 预测 + confidence_calibration(预测准确度反馈)
- `market_reaction_d0`:D+0 价格反应 + 板块反应 + LHB 异动
- `rating_revision_30d`:30 天评级跳变(上调 / 下调家数 + 共识 EPS 调整方向)
- `similar_events_history`:历史相似事件 t5/t20 alpha(同公司近 8 季 + 同行业近 1 年)
- `earnings_quality`:业绩驱动 vs 估值驱动判断(防一次性收入 beat 误判)
- `next_steps`:后续动作建议(调用哪些决策类 Skill)
- `risks`:风险事项
- `disconfirming_signals`:量化证伪条件(必含数值阈值)
- `confidence`:1-10 整数 · 落库不上卡(DEC-171)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算 recap · 买入在段 B、卖出在段 A、归因在周会;去向见「next_steps」段)

## 5 维度 hard-code

### 维度 1 · 实际 vs 共识 EPS(surprise%)

`surprise = (actual_eps - consensus_eps) / consensus_eps`

4 分类 hard-code:

| 分类 | 阈值 | 含义 |
|---|---|---|
| **超预期(beat)** | surprise > +10% | 大超预期 · d0 反应无 PG 底座(yoy 六桶 d0 中位 ≈0;surprise 桶留待复算) |
| **略超(slight beat)** | surprise +3% ~ +10% | 边际 beat · d0 反应无 PG 底座 |
| **达预期(in_line)** | surprise ±3% | 中性 |
| **略不及(slight miss)** | surprise -3% ~ -10% | 边际 miss · d0 反应无 PG 底座 |
| **严重不及(miss)** | surprise < -10% | 业绩雷 · d0 反应无 PG 底座(预告六类 t5 −4.5 ~ −6.9% 见 SKILL.md 读数表) |

营收 / 净利 / EPS 分别独立判定 · 综合 verdict:

| 综合 verdict | 三项匹配 |
|---|---|
| **beat** | 营收 + 净利 + EPS 全 beat |
| **miss** | 营收 + 净利 + EPS 全 miss |
| **in_line** | 三项均 in_line 或混合接近 |
| **mixed** | 一项 beat / 一项 miss(警示 · 业绩质量需深查)|

### 维度 2 · 评级跳变 30 天

| 跳变模式 | 阈值 | 含义 |
|---|---|---|
| **强上调** | 上调家数 ≥3 + 下调 ≤1 + 共识 EPS 调升 ≥5% | 共识强烈认可 |
| **温和上调** | 上调 = 下调 + 净 +1-2 家 | 中性偏正 |
| **持平** | 上调 ≈ 下调 | 共识无明显方向 |
| **温和下调** | 下调 - 上调 = 1-2 家 | 共识温和走弱 |
| **强下调** | 下调家数 ≥3 + 上调 ≤1 + 共识 EPS 调降 ≥5% | 共识反转(警示 · 即使 d0 涨也警觉)|

### 维度 3 · 后续 5/20 日表现(2026-09-05 PG 底座 · `financial_statements` 披露日 × `daily_quotes` 2024-01 起 · 首个交易日起算)

旧表「beat + 强上调 t5 +X% / t20 +Y%」全是占位,已换成全市场净利 yoy 桶 × 财报前 60 日涨幅的实测:

| 净利 yoy 桶 | 财报前 60 日涨幅 | n | d0 中位 | t5 中位 | t20 中位 / 胜率 |
|---|---|---|---|---|---|
| ≥50% | <30% | 5,000 | 0.0% | +1.3% | −4.4% / 35.2% |
| ≥50% | ≥30% | 1,009 | +0.5% | +0.4% | −1.6% / 47.3% |
| 30 ~ 50% | <30% / ≥30% | 1,892 / 293 | +0.3% / +0.6% | +1.1% / −0.5% | −3.9% / 35.0% · −1.6% / 46.1% |
| 10 ~ 30% | <30% / ≥30% | 3,176 / 392 | +0.1% / +0.5% | +1.0% / +0.3% | −3.6% / 35.2% · −1.8% / 46.4% |
| −10 ~ 10% | <30% / ≥30% | 4,253 / 351 | −0.1% / +0.7% | +0.6% / −0.2% | −3.6% / 33.6% · −3.7% / 41.9% |
| −50 ~ −10% | <30% / ≥30% | 4,891 / 451 | −0.6% / +0.2% | +0.9% / +0.6% | −4.0% / 32.2% · −2.0% / 44.8% |
| <−50% | <30% / ≥30% | 5,094 / 493 | −0.4% / +0.6% | +1.6% / +1.3% | −4.0% / 34.4% · −3.4% / 43.6% |

样本:`financial_statements` 披露日 2025-04-23 ~ 2026-09-02(候选池宇宙 12,449 票 · 含季报 / 半年报 / 年报)× `daily_quotes`。读法:① 六个 yoy 桶 t20 全负、桶间差 <3pp,d0 中位 ≈0 —— **财报 yoy 本身在 20 日尺度几乎没有信息**,旧「beat 通常 d0 +5 ~ 15% / miss d0 −10 ~ −20%」是印象;② 财报前已涨 ≥30% 的票 t20 反而略好(−1.6% / 47% vs −4.4% / 35%)—— **「已涨 30% = 利好兑现下跌高概率」在这个样本里不成立**;③ 真正的预期差 = 实际 vs 共识(`consensus_report_rc` 2025-08 起可算 2025Q4 年报的 surprise 桶 · 留待);④ 披露日集中在 4 月末 / 8 月末,t20 带季节效应,每季重跑。

读法:方向看 yoy 桶,幅度看「财报前涨了多少」;本股近 8 季用 `query_financial_statements` + `query_daily_quotes` 现算,同行业用 `get_industry_members` 圈成员后同法;评级跳变(维度 2)与 yoy 桶交叉时以本表为底、跳变为修正,不再写 ±X% 占位。

### 维度 4 · 业绩驱动 vs 估值驱动判断

| 类型 | 判断标准 | t20 表现倾向 |
|---|---|---|
| **业绩驱动** | 利润增长真实 + 现金流跟上(经营现金流 / 净利润 ≥ 0.7)+ 一次性收入占比 <20% | t20 持续上行 |
| **估值驱动** | 估值修复(行业 PE 提升)+ 业绩平稳 + 无重大边际变化 | t20 短期反弹后回归 |
| **两者同时** | 业绩 beat + 估值低位 + 行业景气 | 最强信号 · t20 放大 alpha |
| **一次性收入 beat** | 净利 beat 但经营现金流 / 净利润 <0.5 + 投资收益占比 >30% | t20 大概率回落(警示)|

### 维度 5 · vs Skill 14 Preview 校准

对照 skill-14 之前给出的 outlook · 计算预测准确度:

- skill_14_outlook: beat / in_line / miss
- skill_14_confidence: 1-10
- actual_match: yes / no / partial
- confidence_calibration:
  - "正确预测 + 高置信度" = 校准良好
  - "正确预测 + 低置信度" = 应提高 confidence(下次类似场景)
  - "错误预测 + 高置信度" = 校准失误(系统性偏见警示 · 下次类似场景降置信度 / 调整预测逻辑)
  - "错误预测 + 低置信度" = 谨慎成功(继续保持低 confidence)

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__search_announcement(<CODE>, days=7)          # 最新财报全文 + 7 天公告
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='balance')                              # 资产负债表(最新季度)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='income')                           # 利润表(最新季度)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='cashflow')                                  # 现金流量表(最新季度 · 验证业绩质量)
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>)                          # ROE / 净利率 / 当前 vs 5y
- mcp__china-invest-china-market__get_consensus_eps(<CODE>)                    # 机构共识 EPS(家数以返回为准 · 对照 surprise%)
- mcp__china-invest-china-market__get_research_reports(<CODE>, days=30)        # 30 天研报评级跳变
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])        # 当前价 + PE_TTM + 涨跌停精确价
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)             # 同业 + 板块反应
- mcp__china-invest-china-market__get_sector_rotation                          # 板块当日表现
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=3)               # 当日 + T-1 LHB(财报后异动)
- mcp__china-invest-china-market__download_research_pdf(<info_code>, target)   # 财报后深度研究自动归档
```

## D8.3 · 知识库引用

- `knowledge-base/companies/<CODE>/dossier.md`(覆盖档案 · Kill 底稿 `fundamental_kill` / `downgrade_review` 阈值就在这里 · 2026-09-05 核:77 / 88 目录是 `dossier.md`;5 年财务走 `query_financial_statements`)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业 metrics 中位)
- `knowledge-base/data_freshness_windows.md`(财报数据时效窗口)
- `knowledge-base/tenbagger-genesis/`(60 案例 · 目录 `case-NNN-<code>-<name>/` · 无 `financials.md`)
- `knowledge-base/historical-traps/2024-2026/trap-2024-01-gdp.md`(GDP 利好兑现案例 · 本文已按 PG 订正数字)
- 行业 beat / miss alpha 矩阵:KB 无 `earnings_alpha_history.md`,用维度 3 的 PG 表现算

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`beat_miss_summary`(overall 4 档 + 三项 verdict + surprise%)+ `earnings_quality`(业绩驱动 / 估值驱动 / 一次性)+ `vs_skill_14_preview` 校准 + `rating_revision_30d` + 财报前拥挤读数(60 日涨幅 / 人气榜 / 融资)+ `cycle_phase` 候选 + kill 对照(dossier Kill 底稿里 `fundamental_kill` / `downgrade_review` 阈值命中与否)。
- **理由与证伪**:理由每条含财报核心数据(实际 vs 共识 · 现金流 / 净利 · 扣非)带来源;证伪写「什么数据出现就推翻 verdict」(一句机器可判,如后续季度 OCF / 净利 <0.5 · 共识 7 天下调 ≥8%);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① beat 是不是一次性收入(OCF / 净利 <0.5 · 投资收益占比)?② 财报前 60 日已涨 ≥30% 的 beat,PG 里 t20 怎么走(维度 3 表)?③ Preview 判对了是运气还是方法 —— 校准记录进周会。

## 业绩兑现下跌模式 + 共识 EPS 12 月演变追踪(2026-05-09 全审计 ship · P0 类 8 中国市场特色补全)

> 案例底座(PG `benchmark_quotes` / `daily_quotes` + 联网核 2026-09-05):茅台 2024Q3 单季净利 +13.23% · GDP 2024-01-17 当日上证 −2.09%(t5 −0.45% · 低点 −4.6% · t60 +7.4%)· 沪电 2025-04 → 12 股价 +124% 对数拆分估值 64% / 业绩 36%(2024-12 案例 PG 不存在)

### A 股业绩兑现下跌模式 hard-code(skill-83 模式 6 联动)

**核心逻辑**:A 股财报披露后 · 实际业绩 ≥ 共识 ≠ 股价上涨 · 反而**利好兑现下跌**普遍。原因:
1. 预期已 priced in(机构 / 散户提前布局 + 业绩兑现后无新催化)
2. 主力借利好出货(skill-86 尾盘式 + skill-78 散户狂热)
3. 行业进入退潮期(skill-9 阶段 5)+ 业绩兑现是最后催化

### 5 类业绩兑现下跌信号(2026-05-09 真核细化)

| # | 信号 | 阈值 | 真核含义 |
|---|---|---|---|
| **1** | 共识预期 12 月持续上修 | 4Q 连续上修(每 Q +5%+) | 预期已充分定价 |
| **2** | 财报前股价已涨 +30%+ | 60 日累计涨幅 +30%+ | 大概率利好兑现 |
| **3** | 弱手接盘升温 | 人气榜进前 10(`query_hot_rank`)· 热搜词命中(`query_hot_keywords` · 东财不是雪球)· 弱手接盘度 `retail_absorb_score` 升(抖音无数据面) | 顶部反向(skill-88) |
| **4** | 主力 5d 净流出(财报前) | 主力净流出 ≥3 亿 | 主力借利好出货 |
| **5** | 板块进入退潮期 | skill-9 阶段 5 | 行业整体回调 |

**5 信号 ≥3 命中 = 业绩兑现下跌高概率读数** · 即使 beat 也警示 t20 可能负;PG 对照(维度 3 表):净利 yoy ≥50% 且财报前 60 日涨幅 ≥30% 的票 t20 中位 −1.6% / 47.3%(n=1,009),未涨的 −4.4% / 35.2%(n=5,000)—— 「已涨 30% = 兑现下跌」在 2025-04 ~ 2026-08 样本里不成立,方向对幅度反;涨幅本身不是证据,拥挤读数要并证;信号 3 / 4 是票级拥挤 / 出货读数(进仓位与止损 · 派发看本线线状态 · DEC-312);信号 4 的主力净额是单子大小的资金流,意图读数之一,和价格 · 筹码一起读;信号 3 的弱手接盘度是身份读数,5 日先验读前瞻校准表(散户类画像走 `persona_label` 维 · 接盘度 5 日跳升 = 失效信号 ⓒ 进 `fail_hits` 维 · 先验不是闸 · DEC-289 P6)。

### 大白马业绩兑现下跌通用案例(详见 KB 真案例)

> ⚠️ **持仓真案例已迁 KB**(2026-05-09 P0-3 标签生态清洗 ship · 防 in-context 偏好微调污染)· 详见 `knowledge-base/user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_*.md`

⚠️ **数字精确度警示**:Agent 报告"净利增速从 20% 降至 12%" 类粗略说法错 · 真核必 MCP 真查公司财报原始数据 · 精确到小数点(如 +13.23%)。

**真核 5 维度通用模板**:
- 营收同比:精确数字(增速放缓 / 加速 / 持平 / 下滑)
- 共识 EPS:符合预期 / 略低 / 略高 / miss / beat
- 财报前股价:60 日累计涨幅(温和 / 大幅 / 暴涨)
- 散户情绪:雪球热搜 / 抖音 / 微信群讨论度
- 主力资金:5d 净流入 / 流出 / 中性

**真核结论模板**:
- 业绩温和增长 + 增速放缓 → 财报后股价温和回调(利好兑现下跌典型)
- 不是"业绩雷" · 是"利好兑现"模式

**真核教训通用**:
- 增速放缓 ≠ miss · 但市场反应可能负
- Agent 报告数字精确度差异巨大 · 必走 MCP 财报原始数据
- 投资决策必须 MCP 真查 · 不允许凭 Agent 粗略说法

**真案例引用**:XXXXXX 茅台 2024Q3 联网核(6e 批):营收 +16.91% / 归母净利 +15.04% / Q3 单季 +13.23%;KB `user_personal_decisions/XXXXXX_maotai/2026_05_09_skill_58_dispatch_test.md` 是 skill-58 调度测试用例(**非持仓 · 无财报案例数据**,2026-09-05 核)

### GDP 2024-01 利好兑现下跌真案例(✅ WebSearch 真核)

**真背景**:2024-01-17 国家统计局公布 2023 年 GDP +5.2%(达成全年目标) · 经济企稳信号。

**真核数据**:
- 预期反应:GDP 达标 → 大盘上涨
- 真实反应:**当日上证 −2.09%**(2894.0 → 2833.6 · PG `benchmark_quotes`)· t5(01-24)−0.45% · 低点 02-05 2702.2 = 距 01-17 −4.6% · t60 +7.4%;旧文「后续 5 日 −11.74%」与 KB `trap-2024-01-gdp.md`「t30 −11.74%」都对不上 PG(无出处)

**5 信号真核命中**:
1. ✅ 共识预期已 priced in:1 月份卖方机构连续 4 周强调"GDP 达标"
2. ✅ 财报前(数据公布前)大盘已涨:2023-12 月小幅反弹
3. ⚠️ 散户讨论度:中等(GDP 数据非散户主要关注)
4. ✅ 主力资金:北向资金 2024-01 净流出 145 亿(北向 2024-08-19 退役·DEC-113·历史案例)
5. ✅ 政策真空期:GDP 公布后无新催化

**真核结论**:5 信号 ≥3 命中 = 利好兑现下跌读数成立(方向对);旧文「5 日 −11.74%」与 KB `trap-2024-01-gdp.md`「t30 −11.74%」都不是 PG 数(见上一行),数字按 PG `benchmark_quotes` 引。

**数据来源**:国家统计局 2024-01-17 公告 + PG `benchmark_quotes`。

### 业绩驱动 vs 估值驱动拆解通用模板(详见 KB 真案例)

> ⚠️ **持仓真案例已迁 KB**(2026-05-09 P0-3 标签生态清洗 ship · 防 in-context 偏好微调污染)· 详见 `knowledge-base/user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_*.md`

**通用拆解模板**:60 日涨幅 +X% · 估值贡献 % / 业绩贡献 % 拆解。

**真核 5 维度通用**:
- 60 日涨幅 +X% 拆解:
  - **估值膨胀贡献 = 估值贡献% × 涨幅%** · PE 12 月演变
  - **业绩贡献 = 业绩贡献% × 涨幅%** · 共识 EPS 12 月演变
- 同板块横向 +X% 领跑(主线龙头特征)/ 跟风(中位)/ 落后
- 共识 EPS Q 持续上修 / 持平 / 下修
- 主力资金 5d 净流入 / 流出 / 中性

**真核结论通用判定**:
- **估值膨胀 60% > 业绩贡献 40%** = 估值驱动主导 · 业绩是次要支撑(短期反弹后回归)
- **业绩贡献 60% > 估值膨胀 40%** = 业绩驱动主导 · 持续上行(t20 持续放大 alpha)
- **估值膨胀贡献 >50%** = 警示信号(skill-49 偏见检查"估值膨胀盲点")

**真案例引用**:XXXXXX 沪电「2024-12 月 +61%」PG 里不存在(2024-Q4 40.16 → 39.65 · −1.3%;+68% 那段是 2025-03-31 → 07-29 · 6f 批),KB `user_personal_decisions/XXXXXX_huidian/2026_05_06_wait_catalyst_v2.md` 只记 2026-05-06 一次候选决策(PE 35x 口径未注明);拆解模板保留,案例改「推演」

### 共识 EPS 12 月演变追踪(温度计读数 · DEC-263 E2:一致预期追认已发生的价格,不当早期信号)

```
12 个月前共识 EPS 基线
       ↓
每月跟踪共识 EPS 变化(滚动 30 日 / 90 日 / 365 日)
       ↓
4 类演变模式:
1️⃣ 持续上修(每月 +1-3%)→ 卖方持续追认(升温)
2️⃣ 大幅上修(单月 +5%+)→ 卖方集中追认(skill-14 联动 · 不是买点)
3️⃣ 持平(±1% / 月)→ 中性
4️⃣ 持续下修(每月 -1-3%)→ miss 预期信号
       ↓
财报披露真核:
1️⃣ 实际 EPS / 共识 EPS - 1 = surprise%
2️⃣ surprise% > +10% = beat
3️⃣ -10% < surprise% < +10% = in_line
4️⃣ surprise% < -10% = miss
       ↓
跟 12 月共识 EPS 演变模式对照:
1️⃣ 持续上修 + beat = 真业绩驱动(skill-15 综合 verdict beat)
2️⃣ 持续上修 + in_line / miss = 预期已透支(警示 · 利好兑现下跌)
3️⃣ 持续下修 + beat = 预期差读数(反转成不成立看价量与建仓签名)
4️⃣ 持续下修 + miss = 业绩雷(skill-15 综合 verdict miss)
```

## skill-83 模式 6 利好兑现下跌深度联动(2026-05-09 真核)

skill-83 模式 6 已 ship · skill-15 联动:

```
财报披露 D+0
       ↓
skill-15 综合 verdict:beat (positive)
       ↓
但 skill-83 5 信号检查:
1️⃣ 共识预期 12 月持续上修 ≥3% / 月? 是
2️⃣ 财报前股价已涨 +30%+ ? 是
3️⃣ 弱手接盘升温(人气榜前 10 / 弱手接盘度升)? 是
4️⃣ 主力 5d 净流出(财报前)? 是
5️⃣ 板块进入退潮期(skill-9 阶段 5)? 否
       ↓
5 信号 4 ✅ = 业绩兑现下跌 high 概率
       ↓
skill-15 读法(不出目标权重):
1️⃣ 即使 beat · 拥挤读数 ≥2 条 → 进仓位与止损、不定段(信号 2 / 3 / 4 · 段写 distribute 只认本线线状态派发确认 · DEC-312)
2️⃣ 持仓 → 段 A 每仓终态(兑现腿前移 / 上移保护位 / 减仓裁决 · 离场证据 distribution 或 target_reached);候选票 → 段 B 按本线线状态答段(派发确认的段与动作见 `phase.line_state`)
3️⃣ 周会归因 t20 大概率负(维度 3 PG 表 runup≥30 桶)
```

## 跟其他方法联动(cluster 口径)

- **本 cluster**:skill-14 Preview(校准对象)· skill-92 商誉(财报后减值测试)
- **devil-bias** skill-83(模式 6 利好兑现下跌)/ skill-49(估值膨胀盲点)· **position-health** skill-62(反贪婪 · 轴 = 目标达成度)· **review-attribution** skill-50(业绩驱动 vs 估值驱动拆解 · 周会)· **theme** skill-9 / 12(阶段 5 退潮 · 主线 vs 跟风)· **macro-info** skill-77(GDP 类宏观兑现)
- **去向**:段 A kill 核对(逻辑证伪类)· 兑现窗到期终态 · 研判场方向论点更新 · 周会校准记分

## 工作流(Phase 1-3)

### Phase 1: 数据收集(D8.2)

- MCP 拉最新季度三表 + ROE / 净利率 + 经营现金流-净利润比
- MCP 拉机构共识 EPS(家数以返回为准)+ 30 天评级跳变
- MCP 拉当前价 + PE_TTM + 板块当日反应 + 当日 LHB
- MCP 搜最新公告(财报全文 + 业绩说明 + 减持 / 重大事件)

### Phase 2: 5 维度计算 + skill-14 校准

- 维度 1 surprise% 计算 + 4 分类 + 综合 verdict
- 维度 2 评级跳变 30 天 + 5 模式分类
- 维度 3 历史相似事件 alpha 查询(本股 + 同行业)
- 维度 4 业绩驱动 vs 估值驱动判断(经营现金流 / 净利润 + 一次性收入占比)
- 维度 5 vs skill-14 Preview 校准 + confidence_calibration

### Phase 3: 综合 verdict + next_steps + 输出

- 综合 verdict + 业绩质量
- 列 next_steps:研判场 / 段 B 兑现依据 · 段 A kill 核对 · 周会归因
- 列风险 + 量化证伪条件
- D+0 短版(快报 / LHB 未出:只报三级链 + surprise + 拥挤读数)/ D+1 完整版 输出 YAML + markdown

## 输出格式(D+1 完整版)

```markdown
[Skill 15 · L1+L2+L4+L7 · ⏰ 距财报披露 18 小时]

---
earnings_recap:
  stock_code: "688256"
  stock_name: "寒武纪"
  earnings_date: "2026-05-13"
  fiscal_period: "2026 Q1"
  report_version: full_d1

  beat_miss_summary:
    revenue:
      actual: "8.5 亿"
      consensus: "7.9 亿"
      surprise_pct: 7.6
      verdict: slight_beat
    net_profit:
      actual: "2.2 亿"
      consensus: "1.95 亿"
      surprise_pct: 12.8
      verdict: beat
    eps:
      actual: "1.5 元"
      consensus: "1.3 元"
      surprise_pct: 15.4
      verdict: beat
    overall: beat                    # beat / miss / in_line / mixed
    confidence: 8
    color: 🟢

  vs_skill_14_preview:
    skill_14_outlook: beat
    skill_14_confidence: 7
    actual_match: yes
    confidence_calibration: "正确预测 · 7 分置信度合理 · 但 EPS surprise 15.4% 比预期更强 · 下次类似场景可适度提高 confidence 到 8"

  market_reaction_d0:
    price_change_d0: "+8.5%"
    industry_reaction: "板块 +1.2% · 寒武纪溢价 +7.3%"
    lhb_appearance: "今日上 LHB · 主力净流入 1.8 亿 · 头部游资赵老哥 + 量化指数席位 · [HIST:同类 beat 后 LHB 出现胜率 70%]"
    auction_t1: "T+1 集合竞价高开 +3.5% · 撤单率 18%(正常区间)"

  rating_revision_30d:
    pre_earnings_pattern: 温和上调  # 财报前 30 天
    post_earnings_pattern: 强上调    # 财报后预期
    upgrades_post: 6
    downgrades_post: 1
    consensus_eps_revision_pct: 8.5
    detail: "财报后 24h 内 6 家上调 + 1 家下调 + 共识 EPS 调升 8.5% · 强上调模式"

  similar_events_history:
    本股近8季:
      - {event: "2024 Q1 营收 beat 5%", t5: "+12%", t20: "+8%"}
      - {event: "2024 Q2 营收 beat 12%", t5: "+18%", t20: "+22%"}
      - {event: "2024 Q3 营收 in_line", t5: "+2%", t20: "-1%"}
      - {event: "2024 Q4 营收 beat 8%", t5: "+5%", t20: "-3%(高估值受压)"}
    本股_avg_t5_after_beat: "+11.7%"
    本股_avg_t20_after_beat: "+9%"
    同行业近1年_beat:
      avg_t5: "+13%"
      avg_t20: "+8%"
      n: 18
    同行业近1年_miss:
      avg_t5: "-9%"
      avg_t20: "-12%"
      n: 7

  earnings_quality:
    type: 业绩驱动               # 业绩驱动 / 估值驱动 / 两者同时 / 一次性收入_beat
    operating_cash_flow_to_net_profit: 0.78
    one_time_income_pct: 12
    organic_growth_validation: "经营现金流跟上净利 + 一次性收入占比 12% · 业绩真实"
    forward_pe: 58
    pe_digestion_years_target_30: 4.2
    valuation_grade: 偏贵
    note: "业绩驱动 + 偏贵估值 · t20 上行空间预期 +5-10% · 不会大爆发"

  next_steps:
    - "研判场 / 段 B:本次 beat 是否构成 earnings_window 的兑现依据(谁来推、什么时候推);拥挤读数并证 cycle_phase"
    - "调 skill-50 alpha 归因(本次财报 alpha 拆分:行业 β + 公司 α + 估值 / 业绩驱动)"
    - "下季 skill-14 重新预测(基于本次 beat 模式 + 行业 lifecycle)"
    - "若持仓 → 段 A kill 核对(dossier fundamental_kill / downgrade_review 阈值)+ 达成度(sell-strategy skill-59 证据强度 · position-health skill-62 反贪婪)"

  risks:
    - "[MCP:announcements@近 7d] 实控人减持 1.2% 公告(财报前 3 天披露 · 警示信号)"
    - "[KB:industries/ai-compute:risks] 美芯片制裁演化 · 长期供应链风险"
    - "[HIST:本股 Q4 2024 beat 8% 但 t20 -3%] 高估值情境下 t20 可能转负"
    - "[KB:INDEX.md] 行业当前 lifecycle 主升 4 阶段分化期 · alpha 释放空间收窄"

  disconfirming_signals:
    - "如果 7 天内分析师集体下调 EPS ≥8% → 即使 d0 涨也警示 · verdict 可能下调"
    - "如果经营现金流 / 净利润 跌破 0.5(后续季度)→ 业绩质量警示 · 转估值驱动"
    - "如果 PE 消化年数 > 5 年 → 上行空间被锁定"
    - "如果减持公告再次出现(月度)→ 内部信号警示"
    - "如果板块 skill-9 进入阶段 5 退潮 → t20 alpha 大概率为负"

  citations_summary:
    mcp_count: 12
    kb_count: 4
    hist_count: 9
    pg_count: 3
    training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## Earnings Recap · 688256 寒武纪 · 2026 Q1(D+1 完整版)

🟢 BEAT · 营收 +7.6% · 净利 +12.8% · EPS +15.4% · 置信度 8/10

**5 维度核心**:
- D1 surprise%:营收 +7.6%(slight_beat)/ 净利 +12.8%(beat)/ EPS +15.4%(beat)· 综合 beat
- D2 评级跳变:财报后 6 上调 / 1 下调 + 共识 EPS +8.5% · 强上调模式
- D3 历史 alpha:本股近 4 次 beat 后 t5 +11.7% / t20 +9% · 同业 t5 +13% / t20 +8%
- D4 业绩质量:业绩驱动(经营现金流 / 净利 = 0.78 + 一次性收入 12%) · 但估值偏贵(PE 消化 4.2 年)
- D5 vs Preview:正确预测 · skill-14 confidence 7 → 下次类似场景可调到 8

**市场反应**:D+0 +8.5% / 板块 +1.2% / 寒武纪溢价 +7.3% / LHB 主力净流入 1.8 亿(头部游资 + 量化)

**next_steps**:研判场 / 段 B 兑现依据 · 段 A kill 核对 · 周会归因 · skill-14 下季预测重启

**反方关注**:估值偏贵 + 实控人减持 1.2% · 即使 beat 也警觉 t20 可能像 Q4 2024 那样回落。
```

## D+0 短版输出格式(财报披露当日 · LHB 未出)

```markdown
[Skill 15 · L1 实时 · ⏰ 距财报披露 2 小时 · D+0 短版]

---
earnings_recap_short:
  stock_code: "688256"
  earnings_date: "2026-05-13"
  beat_miss_summary:
    overall: beat
    eps_surprise_pct: 15.4
    confidence: 7
    color: 🟢
  market_reaction_d0_partial: "+5.2%(盘中)· 板块 +0.8%"
  lhb_status: "⏰ LHB 待出(公布后齐)"
  next_full_recap: "D+1 LHB 公布后完整版触发"
  preliminary_signals:
    - "营收 + 净利 + EPS 三项均 beat"
    - "板块同步上涨 · 共振"
    - "盘中放量 1.5x"
  risks_partial:
    - "实控人减持 1.2% 公告(财报前 3 天)"
---
```

## 卖方共识对照段(估值类标准输出)

输出末尾必含:

```markdown
### 卖方共识对照
- 覆盖券商:N 家(头部 12 家:中信 / 中金 / 招商 / 国泰君安 / 华泰 / 中信建投 / 海通 / 申万宏源 / 兴业 / 国信 / 长江 / 东方)
- 财报前共识 EPS:X.XX 元(min Y / max Z)
- 实际 EPS:A.AA 元 → surprise% = +B%
- 财报后 30 天评级分布:买入 X 家 / 增持 Y / 持有 Z / 减持 0 / 卖出 0
- 跳变:N 上调 / M 下调 + 共识 EPS 调升 P%
- 当前 forward PE = 当前价 / 共识 EPS = X.X(vs 行业 Y.Y)
- PE 消化年数(target_pe=30):X 年(已便宜 / 便宜 / 合理 / 偏贵 / 过贵)
- D7 安全边际%:(target_pe × consensus_eps - current_price) / current_price × 100 = +X%
- 我们判断 vs 共识差异:[这里写 verdict vs 共识反应的差异分析]
```

## Dependencies

- **MCP**:china-invest-query-intraday(三表物化 query_financial_statements) · china-invest-china-market(共识 / 研报 / 公告 / 实时 PE / 行业 / LHB / 板块)
- **PG 表**:decisions(读历史 + skill-14 vs skill-15 校准)
- **知识库**:`companies/<code>/dossier.md`(只读)· `industries/<industry>/profile.md` · `data_freshness_windows.md`;财务走 `query_financial_statements`,行业 alpha 用 PG 现算
- **配套方法**:本 cluster skill-14 财报 Preview(对照预测 vs 实际)· `theme-comprehensive` 机会评估 reference(段 B 用)· `review-attribution-comprehensive` alpha 归因(周会 / 月度)· `sell-strategy-comprehensive` 与 `position-health-comprehensive`(段 A 用)

## 真投资规则锚点

- **数据类不出 action** · recap 是输入 · 买入由段 B、卖出由段 A 裁;本方法给 kill 核对与兑现窗材料
- **业绩质量必查经营现金流-净利润比** · 防一次性收入 beat 误判为业绩驱动 · <0.5 直接警示
- **D+0 短版 vs D+1 完整版分版** · LHB 未出时数据未齐推短版 · LHB 公布后完整推 · 不允许 D+0 推完整版
- **vs Skill 14 Preview 校准是核心** · 防系统性偏见 · 错误预测 + 高置信度写进周会 `weekly_review` 校准记录
- **mixed verdict 警示** · 营收 beat + 净利 miss(或反之)= 业绩质量需深查 · 不允许直接当 beat 处理
- **永久不引 EMBA** · KB 选 A 纯数据型 · 财务历史 + 行业 alpha 即可
- **推送纪律不在本文**(卡归任务 · 红线 9 见任务 spec);本方法给全 5 维度证据

