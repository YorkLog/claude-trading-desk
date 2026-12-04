> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 46 · 季度复盘

> 类型:决策类

## 一句话定位

> 季度复盘 = 周会季末档(宿主 `weekly_review` · 时刻见 spec):季度归因(skill-50)+ 持仓 PnL + 能力圈季度节(competence · 方向 / 源 / 环境三维)+ 风格漂移检测 + 财报 wave 影响 + 投资框架审视 + 下季度展望 + 季度对账读数(成交回报与账本逐笔对账 · 只念差额与未能对账项 · 费用 / 分红偏差不吸收、不登记 · DEC-220 §3)= `knowledge-base/quarterly-attribution/<YYYY-QX>.md`。产出是归因、描述与提案(交用户拍板);行业配置(略)与仓位集中度只写展望与议案,不给动作。

## 输入契约

- `quarter`(必需):YYYY-Q1/Q2/Q3/Q4(如 "2026-Q1")
- `last_quarter_grade`(可选):上季度评级(对照趋势)

## 输出契约

- `quarterly_grade`:A++/A/B/C/D(季度综合评级)
- `confidence`:1-10 整数(全弹卡 · 落库不上卡)
- `quarterly_pnl`:季度组合 PnL + 跟基准对照
- `sector_attribution`:行业贡献(top5 + bottom5)
- `competence_circle_identification`:能力圈识别
  - `core_cells`:本季 core 格(t20 alpha 胜率 >70% + matured_n ≥20 · 维 = direction_key / candidate_source / regime)
  - `exit_cells`:exit 格(<40% + matured_n ≥20 · 同维)
  - `circle_evolution`:跟上季度对照(进入 / 退出 / 维持)
- `style_factor_stability`:风格因子稳定性
  - `current_style`:成长 / 价值 / 动量 / 质量 / 规模 占比
  - `last_quarter_style`:上季度风格占比
  - `drift_pct`:风格漂移度(%)
  - `drift_warning`:漂移 >30% 警示(可能风格混乱)
- `earnings_wave_analysis`:季度财报 wave 影响
  - `holdings_eps_realization`:持仓 EPS 兑现度(超 / 达 / 不及 预期)
  - `industry_earnings_wave`:行业财报 wave 趋势(向上 / 向下 / 分化)
  - `consensus_revision`:卖方共识 EPS 季度调整
- `investment_framework_audit`:投资框架自我审视
  - `working_well`:做得好的方面(具体 + 数据)
  - `needs_improvement`:需改进的方面(具体 + 教训)
  - `rfc_recommendations`:策略改进 RFC 建议
- `next_quarter_outlook`:下季度展望(描述 · 议案)
  - `macro_outlook`:下季度宏观展望
  - `direction_notes`:哪些方向该进研判场重研 / 哪些格子是 exit(competence)
  - `style_note`:风格背景一句(成长 vs 价值 · 对着因子代理读)
  - 不写仓位集中度策略(组合侧 · 以损定仓)
- `tenbagger_potential_review`:十倍股潜力季度审视
  - `tracking_count`:跟踪十倍股数量
  - `successful_breakouts`:本季成功 doubled+ 的标的
  - `near_term_candidates`:下季度候选 5+ 只
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML(供调用方持久化)

## 读口(证据包 / 一季产物先 · 缺才调 · 时刻见 spec)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d · 季末档由 spec 触发)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  # 季度大盘 + 宏观
  - mcp__china-invest-external-markets__get_china_macro()
  - mcp__china-invest-external-markets__get_fred_series(["DFF", "DGS10", "VIXCLS", "NASDAQCOM"], days=90)

  # 季度板块 + 主线
  - mcp__china-invest-china-market__get_sector_rotation(period_days=90)
  - mcp__china-invest-china-market__get_top_tier_list(date=last_day_of_quarter)

  # 持仓季度 + 历史
  - mcp__china-invest-china-market__get_realtime_quote_extended([<each_holding>])
  - mcp__china-invest-query-intraday__query_daily_quotes(<each_holding>, limit=90)
  - mcp__china-invest-china-market__get_main_capital_flow(<each_holding>)

  # 季度财报 wave
  - mcp__china-invest-query-intraday__query_financial_statements(<each_holding>, n_quarters=4)
  - mcp__china-invest-china-market__get_financial_statement(<each_holding>, statement_type='balance', periods=4)
  - mcp__china-invest-china-market__get_financial_statement(<each_holding>, statement_type='cashflow', periods=4)
  - mcp__china-invest-china-market__get_consensus_eps(<each_holding>)
  - mcp__china-invest-china-market__get_research_reports(<each_holding>, days=90)

  # 港股 + 美股季度
  - mcp__china-invest-external-markets__get_southbound_flow()
  - mcp__china-invest-external-markets__get_us_stock_daily(["SPX", "NDX"], days=90)

  # 治理黑天鹅(季度审计)
  - mcp__china-invest-china-market__get_actual_controller(<each_holding>)
  - mcp__china-invest-china-market__get_share_pledge_status(<each_holding>)
  - mcp__china-invest-china-market__get_insider_trades(<each_holding>)
  - mcp__china-invest-china-market__get_block_trade_history(<each_holding>, days=90)

Step 3: VERIFY THE DATE
Step 4: CHECK CROSS-REFERENCE(月度 / 季度 / 海外 三源交叉)
```

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/quarterly-attribution/README.md` + 上季 `<YYYY-QX>.md`(若有 · 2026-09-05 核:目录只有 README)
- `knowledge-base/monthly-attribution/<YYYY-MM>.md` × 3(本季三份月末档)
- `knowledge-base/user_personal_decisions/competence_circle/evolution.md`(能力圈季度演化)
- `knowledge-base/industry-supply-chain/<key>/chain.md` · `industries/<x>/profile.md`(13 目录 · v1)· `companies/<code>/dossier.md`(只读)· `narrative-cases/<年份_题材>.md`(平铺)· `tenbagger-genesis/INDEX.md`(60 案例对照 · 只排序不换算倍数)· `mental-models/INDEX.md`

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 季度复盘真核 + 能力圈识别(2026-05-09)

### A · 季度大盘真核数据(2024 Q3 真案例 · ✅ 真核)

#### 2024 Q3(7-9 月)单季表现

- **上证综指**:06-28 → 09-30 **+12.44%**(9 月 +17.39%)
- **创业板指**:**+29.21%**(旧「+22.67%」错记)
- **沪深 300**:**+16.07%** · 科创 50 +22.51% · 中证 1000 +16.60%
- **来源**:PG `benchmark_quotes` 2026-09-05 复算
- **季度董事会必识别**:Q3 是 2024 全年最强季度 · 9-24 政策催化 · 我配置防御/中字头 是不是错过

#### 2024 Q4(10-12 月)单季表现

- **上证综指**:09-30 → 12-31 **+0.46%** · 沪深 300 −2.06% · 创业板 −1.54% · 科创 50 +13.36%(PG)
- **真信号**:9 月暴涨后 Q4 震荡消化 · 配置必偏防御 · 不允许"再赌一波 9-24 复刻"

### B · 季度归因 7 大块真核(月度董事会 5 维度的扩展)

| 维度 | 数据点 | 分析方法 |
|---|---|---|
| **1. 季度大盘归因** | 上证 / 沪深 300 / 创业板 / 科创 50 / 北证 50 季度涨跌 | Brinson-Fachler 简化版 · AE + SE + IE |
| **2. 季度持仓 PnL** | 每持仓季度% + 加权组合% | 跟基准对照超额 alpha |
| **3. 季度主线题材** | 当季主线 + 退潮 + 切换 + 错过 | 知识库 narrative-cases 季度对照 |
| **4. 季度行业表现** | 28 行业季度涨跌 + 持仓占比对照 | 高胜率行业识别 |
| **5. 季度能力圈** | 高胜率(>70%)/ 低胜率(<40%)/ 中性 / 探索期 4 等级 | 决策档案统计 |
| **6. 季度风格漂移** | 成长 / 价值 / 周期 / 防御 4 风格仓位变化 | 风格固定 vs 漂移识别 |
| **7. 季度风险事件** | 黑天鹅 + 政策 + 治理 + 业绩雷 | 事件清单 + 应对评估 |

### C · 4 等级能力圈识别 hard-code

| 等级 | 阈值 | 行动 |
|---|---|---|
| **core**(>70%) | t20 alpha 胜率 >70% + matured_n ≥20 | 标注「圈内」· 研判场重研优先级参考 |
| **edge**(50-70%) | 50-70% | 标注「边缘」· 反方加题 |
| **exit**(<40%) | <40% + matured_n ≥20 | 标注「圈外」· 卡面如实写 · 喂反方「这次为什么不一样」;不降仓不否决 |
| **样本积累中** | matured_n <20 | 只报趋势 |

→ 分层维 = `direction_key` / `candidate_source` / `regime`(`decisions` 无行业列);PG 2026-09-05:方向维无 core 格,候选源 system 63.3% vs leader_channel 29.5%。旧「连续 2 季 <40% 必砍 + 知识库不再做该行业」删(DEC-181 / 193:温度计不是闸)。

### D · 风格漂移识别真核

#### 4 风格定义

| 风格 | 典型标的 | 季度收益特征 |
|---|---|---|
| **成长** | 创业板 / 科创板 / AI / 创新药 | 高 β · 大盘强时跑赢 · 弱市跑输 |
| **价值** | 银行 / 保险 / 公用事业 / 高股息 | 低 β · 弱市抗跌 · 强市跑输 |
| **周期** | 煤炭 / 石化 / 钢铁 / 化工 | 跟商品周期 · PMI / 油价主导 |
| **防御** | 食品饮料 / 医药 / 必需消费 | 中 β · 历史相对稳健 |

#### 风格漂移真信号

- 季初成长 60% / 季末防御 60% = 风格大漂移 · 是不是 chasing
- 季初固定一种风格 / 季末仍然该风格 = 风格固定 · 检验是不是真"价值投资人 / 成长投资人"

→ **真投资规则**:风格固定优于风格漂移 · 漂移多次说明缺乏自己的方法论

### E · 季度风险事件清单(必查)

每季董事会必扫:
- 持仓股出现的所有公告 / 业绩预告 / 治理事件
- 每事件应对评估:预案有 / 没有 / 应对正确 / 错失
- 事件应对错失 ≥ 2 次 / 季 = 风险管理失败 · 必复盘

## 本方法的判断字段与反方问题

- **判断字段**:`quarterly_grade`(描述性)+ `quarterly_pnl` + `sector_attribution` + 能力圈季度节(方向 / 源 / 环境 · n)+ `style_factor_stability`(漂移度)+ `earnings_wave_analysis` + `investment_framework_audit`(working / needs / 提案)+ `next_quarter_outlook`(描述 · 议案)+ 季度对账读数;通用五件套口径见 AGENT_IDENTITY §4;数字 echo 工具返回值,n<20 标「样本积累中」。
- **本方法特有的反方问题**:① 能力圈格子是能力还是 β(创新药链 64.5% 的季度里板块涨了多少)?② 风格漂移是主动选择还是被动应付(对着因子代理看)?③ 「错过的主线」写进覆盖债了吗?④ 季度对账读数有没有念(成交回报 vs 账本逐笔 · 差额只念不吸收)?

## 季度复盘 7 大块框架

### Block 1: 季度大盘归因 5 维度

| 维度 | 数据点 | 输出 |
|---|---|---|
| 指数表现 | 上证 / 深证 / 创业板 / 科创 / 北证 季涨跌幅 | 各指数 90d% + 跟历史 5y 同期对照 + 跟海外对照 |
| 板块涨幅 | 28 个一级行业季涨跌幅排名 | top5 + bottom5 + 季度归因 |
| 主线表现 | 季度内主线变迁 + 龙头股表现 | 主线生命周期阶段总结 |
| 资金流向 | 南向季度累计 + 主力 + 散户(北向 daily 退役) | 4 类资金季度净额 |
| 宏观环境 | M2 / 信贷 / PMI / CPI / 美元 / 美债 季度变化 | 趋势 + 拐点识别 |

### Block 2: 季度持仓归因(完整 Brinson)

调用 `skill-50-alpha-attribution` 详细 Brinson 4 维归因:
- 配置效应(allocation_effect)· 板块超 / 低配
- 选股效应(selection_effect)· 板块内选股
- 交互效应(interaction_effect)
- 风格因子归因(growth / value / momentum / quality / size)
- 总 alpha 跟基准对照

### Block 3: 能力圈识别(季度核心 · 温度计不是闸 · Munger lattice)

**core 格**(t20 alpha 胜率 >70% + matured_n ≥20 · 按 `direction_key` / `candidate_source` / `regime`):
- 格名 + n / matured_n + 胜率 + 平均 t20 alpha · 跟上季度对照(进入 / 维持)· 去向:标注「圈内」,研判场重研优先级参考(不写增配)

**exit 格**(<40% + matured_n ≥20):
- 格名 + n + 胜率 + 平均 alpha · 跟上季度对照(退出 / 维持)· 去向:标注「圈外」,卡面如实写、喂反方「这次为什么不一样」;不降仓、不否决、不暂停(温度计不是闸)

**Munger lattice 应用**(认知模型多元):
- 多个学科交叉验证(经济 + 心理 + 历史 + 物理)
- 防一根筋的"高胜率行业 = 永远高胜率"幻觉

### Block 4: 风格因子稳定性(季度漂移检测)

| 风格因子 | 上季度占比 | 本季度占比 | 漂移 |
|---|---|---|---|
| Growth(成长)| 35% | 25% | -10% |
| Value(价值)| 25% | 35% | +10% |
| Momentum(动量)| 20% | 15% | -5% |
| Quality(质量)| 15% | 20% | +5% |
| Size(规模 · 小盘 vs 大盘)| 5% 大盘 / 95% 小盘 | 30% 大盘 / 70% 小盘 | 大盘 +25% |

**漂移度计算**:`drift_pct = sum(abs(本季_i - 上季_i)) / 2`

**漂移警示**:
- <15% → 风格稳定 ✅
- 15-30% → 主动调整 / 中性 ⚠️
- >30% → 风格混乱 / 失控 🔴(可能是被动应付市场而不是主动选择)

### Block 5: 季度财报 wave 影响

**持仓 EPS 兑现度**:
- 超预期(>10%)· 达预期(±10%)· 不及预期(<-10%)
- Surprise 值 = (实际 EPS - 共识 EPS) / 共识 EPS

**行业财报 wave 趋势**:
- 行业整体 EPS 同比增速
- 业绩反转行业(底部 wave)
- 业绩衰退行业(头部 wave)

**卖方共识 EPS 季度调整**:
- 持仓股 30 天评级跳变(上调 / 下调 N 家)
- 共识 EPS 季度修正幅度

### Block 6: 投资框架自我审视

**Working Well**:
- 哪 3-5 个具体决策 / 流程做得好(数据支撑)

**Needs Improvement**:
- 哪 3-5 个具体决策 / 流程出错(教训)
- 改进措施(具体 RFC 建议)

**Strategy RFC**(若有):
- 哪些 Skill 工作流需调整
- 哪些机械触发器/告警阈值需修(trigger_scan/constant_registry 登记面)
- 哪些 KB 字段需新增 / 升级
- 哪些跨 Skill 联动需新建

### Block 7: 下季度战略

**宏观展望**:
- 美联储利率路径
- 中国货币 / 财政政策
- 国际地缘风险

**方向笔记**(不是配置动作):
- 哪些方向格子是 core / edge / exit(competence)· 哪些方向该进研判场重研位(ICR 配方 · DEC-287 C′-1)· 哪些持仓该进段 A 重核

**风格背景**:
- 对着因子代理读(SMB = 中证 1000 − 沪深 300 · HML = 上证 50 − 创业板 · 2025:+9.8 / −39.4 = 成长年)
- 漂移 >30% 写进反方与 RFC 提案,不写「必须主动调」

**仓位集中度**:组合侧一格(以损定仓 · `solo_size` / `size` 并排 · DEC-206),不写「Beta 上行期集中 / 下行期分散」

**研究层候选**:下季度该起底 / 重研的方向与票(company-fundamentals skill-13 · small-cap-tenbagger 60 案例对照 · 相似条数只排序);不写「候选 5+ 只 P0 / P1」

## 工作流(Phase 1-7)

### Phase 1: 数据收集

#### Step 1-4: D8.2 MCP 4 步必走
CHECK DATE → SEARCH LATEST(大盘 + 宏观 + 板块 + 持仓 + 财报三表 + 共识 + 港美 + 治理 8 类 MCP)→ VERIFY DATE → CROSS-REFERENCE

#### Step 5: KB 历史叙事案例 + 跨季度对照
```
Read knowledge-base/quarterly-attribution/<上季度>.md(若有)+ 本季三份 monthly-attribution
Read knowledge-base/narrative-cases/<年份_题材>.md · tenbagger-genesis/INDEX.md(对照 · 不换算倍数)
```

#### Step 6: PG 直读 + 季度统计
- `query_decisions(days_back=90)` 季度全集 · `query_winrate_strata` 三维 · `query_decision_aggregates(days_back=90)` · `query_reflections(days_back=90)`
- `list_active_holdings` 季末快照 · `list_candidate_pool` · 季度对账读数:`query_cash_ledger` / `record_execution` 成交回报 vs 账本逐笔

### Phase 2: Block 1-7 逐块分析

按 7 大块框架逐块分析 · 输出每块数据 + Citations

### Phase 3: 季度评级

按以下规则给 quarterly_grade(描述性评级 · 不触发动作;「决策准确率」= 买入 / 持有臂 t20 alpha 胜率 · 卖侧不计入):
- A++:季度 PnL >+25% + alpha >+10% + 准确率 >80% + 风格稳定 + 框架审视优秀
- A:季度 PnL >+10% + alpha >+5% + 准确率 >70% + 风格稳定
- B:季度 PnL ±10% + alpha ±5% + 准确率 50-70%
- C:季度 PnL -10%~-25% + alpha 负 + 准确率 30-50%
- D:季度 PnL <-25% / 治理 hard 旗命中 / 准确率 <30% / 风格漂移 >50%

### Phase 4: 反方
由任务 spec 派 `devil-bias-comprehensive`(本文不 invoke)。

### Phase 5: 综合输出
按下方结构输出;不 `record_decision` 买卖类

### Phase 6: 知识库写入(季度复盘独有)

更新:
- `knowledge-base/quarterly-attribution/<YYYY-QX>.md`(本季归因档案 · 长期沉淀)
- `knowledge-base/user_personal_decisions/competence_circle/evolution.md`(能力圈跨季度演化追加)

### Phase 7: 决策档案

输出含 `decision_archive` YAML

## 输出结构

```
## 季度复盘 · <YYYY-QX> · 断点标注
- 季度大盘 5 维 · 持仓 PnL(卖侧带回吐 / post_exit)· 行业贡献 top / bottom
- 归因:skill-50 Brinson AE / SE / IE + 因子代理 + 4 类 + 风险指标
- 能力圈季度节:方向 / 候选源 / 环境 三维 core / edge / exit(n · 窗口)+ 演化
- 风格漂移:上季 vs 本季 5 因子占比 · drift_pct · 对着因子代理读
- 财报 wave:持仓 EPS 兑现度 · 行业 wave · 共识修正(earnings-comprehensive 口径)
- 框架审视:working well / needs improvement / RFC 提案(只提案)
- 下季度展望:宏观 · 方向笔记 · 风格背景 · 组合侧一格
- 季度对账读数:成交回报 vs 账本逐笔差异归因(只念 · 不吸收)
- quarterly_grade(描述)· 反方 · 证伪(一句机器可判 · 带数字)· Citations
- 落库:knowledge-base/quarterly-attribution/<YYYY-QX>.md + competence_circle/evolution.md
```

## 组合侧一格(不在本方法裁)

板块 / 题材分布、单股上限(SYSTEM_NOW §2)、风格漂移软上限 30% 都是描述与反方素材,不触发「强制再平衡」;议案给段 A / 研判场。

## Dependencies

- MCP(广):`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 表:decisions(全季查询·季度评级从 decisions 聚合)/ holdings / candidate_pool / actions
- 知识库:companies/ + industries/ + narrative-cases/ + tenbagger-genesis/ + monthly-attribution/(读)+ quarterly-attribution/(写)+ competence-circle/(写)
- 联动:本 cluster skill-50(完整 Brinson)· competence(能力圈节)· skill-45(三份月末档)· skill-71(覆盖债)· **small-cap-tenbagger**(60 案例对照)· **company-fundamentals** skill-13(起底)· **earnings**(财报 wave)· **devil-bias**(反方 · spec 派)

## 真投资规则锚点(方法 · 不是闸)

- **季度复盘是月度的深度版,不是配置会**:增配 / 减配 / 集中度不在这里裁
- **能力圈按方向 / 源 / 环境**,圈外 = 标注 + 反方,不砍
- **风格漂移检测防混乱**:对着因子代理(SMB / HML)读,漂移 >30% 进反方与提案
- **框架审视必列 3-5 个 needs improvement**,产出 1-3 个 RFC 提案(只提案)
- **季度对账读数必念**:成交回报与账本逐笔对账(差额只念不吸收 · 券商可用资金与 `accounts.cash` 差 >1% 才是记账错误)
- **不识别个人状态**;名字 MCP 真核;数字 echo 工具返回值

