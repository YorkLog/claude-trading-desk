> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 45 · 月度董事会

> 类型:决策类

## 一句话定位

> 月度董事会 = 周会月末档(宿主 `weekly_review` · 时刻见 spec):月度大盘复盘 + 持仓归因(Brinson 简化)+ 主线三类复盘(成功 / 失败 / 错过)+ 行业表现 + 板块结构一格 + 下月展望 + 能力圈月度节 = `knowledge-base/monthly-attribution/<YYYY-MM>.md`。产出是归因与描述,仓位结构只写「现占比 vs 展望差」与议案(段 A / 研判场裁),不给 rotation_plan 动作;能力圈按方向 / 候选源分层(competence reference),不发明行业胜率。

## 输入契约

- `month`(必需):YYYY-MM(如 "2026-04")
- `holdings_snapshot`(可选):月末持仓清单
- `last_month_decisions_count`(可选):本月决策档案数

## 输出契约

- `monthly_grade`:A++/A/B/C/D(月度综合评级)
- `confidence`:1-10 整数(全弹卡 · 落库不上卡)
- `monthly_pnl`:月度组合 PnL + 跟基准对照(超额 alpha)
- `holdings_attribution`:每持仓贡献(stock_code + pnl_pct + weight + contribution_pct)
- `brinson_attribution`:Brinson 简化归因
  - `allocation_effect`:配置效应(板块超 / 低配带来的 PnL)
  - `selection_effect`:选股效应(板块内选股能力)
  - `interaction_effect`:交互效应
  - `total_alpha`:= 配置 + 选股 + 交互
- `main_line_review`:本月主线复盘
  - `success_cases`:成功主线 + 入场时点 + 退出时点 + 收益
  - `failure_cases`:失败主线 + 误判原因
  - `missed_cases`:错过的主线 + 未入场原因
- `industry_performance`:本月 28 行业涨跌幅 + 持仓占比对照
- `board_constraint_audit`:板块仓位结构审视
  - `main_board_pct` / `chinext_pct` / `star_market_pct` / `bse_pct`
  - `mom_change`:与上月变化(pp · 只描述 · 不设参考上限 · DEC-206)
- `next_month_outlook`:下月展望
  - `macro_calendar`:下月重大宏观事件
  - `main_line_forecast`:下月主线判断(延续 / 切换)
  - `earnings_wave`:下月财报披露 wave 影响
- `position_structure_note`:仓位结构一格(组合侧)
  - `current_structure`:成长 / 价值 / 周期 / 防御 4 类占比(描述)
  - `outlook_gap`:与下月展望的差(描述 · 议案给段 A / 研判场 · 不写 rotation_plan)
- `competence_circle_update`:能力圈月度节(competence reference · 按 `direction_key` / `candidate_source` / `regime` 分层 · core / edge / exit 标注 · 追加 evolution.md)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML(供调用方持久化)

## 读口(证据包 / 一月产物先 · 缺才调 · 时刻见 spec)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d · 月末档由 spec 触发)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  # 大盘 + 宏观月度
  - mcp__china-invest-external-markets__get_china_macro()                               # 大盘指数(北向 daily 退役) + PMI / CPI / M2
  - WebSearch(本月议息 / 数据发布日程 · 官方页)                                  # 月度国际事件(联网 · 标源)
  - mcp__china-invest-external-markets__get_fred_series(["DFF", "DGS10", "VIXCLS"], days=30)

  # 月度板块表现
  - mcp__china-invest-china-market__get_sector_rotation(period_days=30)      # 28 行业月度涨跌
  - mcp__china-invest-china-market__get_top_tier_list(date=last_day_of_month)  # 月末连板梯队

  # 持仓 + 候选池月度
  - mcp__china-invest-china-market__get_realtime_quote_extended([<each_holding>])                  # 月末实时
  - mcp__china-invest-query-intraday__query_daily_quotes(<each_holding>, limit=30)             # 30 天历史(算月度 PnL)
  - mcp__china-invest-china-market__get_main_capital_flow(<each_holding>)    # 主力资金流
  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<each_holding>], hours=168)      # 30 天新闻

  # 财务 + 财报 wave(月末若涉及业绩披露)
  - mcp__china-invest-query-intraday__query_financial_statements(<each_holding>, n_quarters=4)
  - mcp__china-invest-china-market__search_announcement(<each_holding>, days=30)

  # 港股 + 美股月度
  - mcp__china-invest-external-markets__get_southbound_flow()
  - mcp__china-invest-external-markets__get_us_stock_daily(["SPX", "NDX"], days=30)

  # 治理黑天鹅(月度审计每持仓)
  - mcp__china-invest-china-market__get_actual_controller(<each_holding>)
  - mcp__china-invest-china-market__get_share_pledge_status(<each_holding>)
  - mcp__china-invest-china-market__get_block_trade_history(<each_holding>, days=30)

Step 3: VERIFY THE DATE(数据时间戳必须最近 7 天内)

Step 4: CHECK CROSS-REFERENCE(月度大盘 / 板块 / 持仓 / 海外 四源交叉)
```

MCP 调用失败处理(软失败 · 不阻断):
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · 维度 <X> 数据缺失 · data_gap(点名缺的源 · DEC-287 E-4)"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/monthly-attribution/README.md` + 上月 `<YYYY-MM>.md`(若有 · 2026-09-05 核:目录只有 README)
- `knowledge-base/user_personal_decisions/competence_circle/evolution.md`(能力圈月度节)
- `knowledge-base/industry-supply-chain/<key>/chain.md` · `industries/<x>/profile.md`(13 目录 · v1)
- `knowledge-base/companies/<each_holding>/dossier.md`(只读 · 无 `profile.md`)· `narrative-cases/<年份_题材>.md`(平铺)· `mental-models/INDEX.md`

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · Brinson 4 维归因真核 + 月度 regime 真案例(2026-05-09)

### A · Brinson-Fachler 4 维归因公式 hard-code(真核 · 不允许凭感觉)

**总 alpha = 配置效应(AE)+ 选股效应(SE)+ 交互效应(IE)+ 残差**

#### 公式真核

| 维度 | 公式 | 解读 |
|---|---|---|
| **配置效应(AE)** | Σ(w_p,i - w_b,i) × R_b,i | 板块超配 / 低配带来的 PnL · 例:超配中特估 5% · 中特估当月 +5% → +0.25% AE |
| **选股效应(SE)** | Σ w_b,i × (R_p,i - R_b,i) | 板块内选股能力 · 例:基准持工行 100% · 我持招行 100% · 招行 +6% / 工行 +4% → +2% × w_b SE |
| **交互效应(IE)** | Σ(w_p,i - w_b,i) × (R_p,i - R_b,i) | 配置 × 选股交叉项 · 一般 < AE/SE |
| **残差** | -- | 现金 + 费用 + 时机 |

→ **真信号**:
- AE 主导(>60% 总 alpha) = 我擅长板块配置 · 长期看好继续做 top-down
- SE 主导(>60%) = 我擅长选股 · 长期 bottom-up
- 持续 3 个月 AE/SE 都为负 = 真能力圈外 · 月度董事会必告警

#### 简化版(无基准时)

总 alpha = 组合 PnL - 沪深 300 涨跌幅

→ 拆解:60% 主线归因(主线题材)+ 25% 个股 alpha + 15% 板块 β

### B · 月度 regime 切换真案例(✅ 真核)

#### 案例 1 · 2024-09 单月 +21.8%(✅ 真核 · 9-24 政策驱动)

- **2024-09 上证全月**:从 2748 → 3336 · **当月 +17.39%**(实证 9-24 政策驱动)
- **沪深 300 当月 +20.97%**
- **创业板指当月 +37.62%**(旧「+21.81%」错记)· 科创 50 +25.67% · 中证 1000 +23.32%
- **来源**:PG `benchmark_quotes` 2026-09-05 复算(08-30 → 09-30)
- **月度董事会必识别**:2024-09 是过去 3 年最强月度 + regime 切换 · 必查"我配置中特估 / 防御 没踩对"是不是 selection 错

#### 案例 2 · 2024-10 ~ 12(暴涨后的季度)

- **2024-Q4(09-30 → 12-31)**:上证 +0.46% · 沪深 300 −2.06% · 创业板 −1.54% · 科创 50 +13.36%(PG `benchmark_quotes`)
- **读法**:9 月暴涨后的三个月指数横盘而科创分化 —— 月度归因里「配置效应」会被 9 月的 β 主导,10 ~ 12 月要单独看 selection;旧「2024-04 北向 +500 亿」案例随北向退役删

### C · 板块仓位结构审视真核(月底必查)

| 板块 | 月底典型偏高场景 | 含义(组合侧一格 · 只描述 · 板块上限已随 DEC-206 整删;单只上限 / 持仓只数上限是程序底线 · `sizing.single_cap`) |
|---|---|---|
| 主板 | 长期重仓白马股 → 单月 35% | 描述 · 集中度与相关性由 position-health skill-43 算 |
| 创业板 | AI 算力 + 创新药 + 锂电 同月主升 → 单月 30% | 同上 · 是否 chasing 进反方 |
| 科创板 | 半导体 + 创新药 同月主升 → 单月 28% | 同上 |
| 北交所 | 可执行性(microstructure skill-30 / 102 · DEC-287 L-6 迁入)· 单股 5%+ → 单月 18% | 可执行性是事实性风险,进 kill 核对 |

→ **月底必查**:板块占比与上月变化只描述(不设参考上限 · DEC-206);板块仓位变化 / 月初 > 5% = 主动配置变化,「是不是 chasing」交反方;议案归段 A;旧「trim 5% / 严格 trim」动作删。

### D · 能力圈月度节(温度计 · competence reference)

按 `query_winrate_strata(stratum_dim='direction_key' | 'candidate_source' | 'regime')` 标 core(>70%)/ edge(50 ~ 70%)/ exit(<40%),每格带 n 与窗口;PG 2026-09-05 底座:方向维无 core 格,innovative_drug 64.5% / +24.4(n=113)是唯一 edge,ai_compute 31.5% / −6.2(196)是 exit;候选源 system 63.3% / +10.5(143)vs leader_channel 29.5% / −7.6(141)。圈外命中 = 标注 + 喂反方,**不写「下月 +20% 倾斜 / −50% 仓位 / 必砍」**(DEC-181 / 193);连续 2 ~ 3 月 exit 的格子写进 evolution.md 的演化段,起底新方向走 skill-13。

## 本方法的判断字段与反方问题

- **判断字段**:`monthly_grade`(描述性 · 见 Phase 3)+ `monthly_pnl` + `brinson_attribution`(AE / SE / IE)+ 主线三类复盘 + `board_constraint_audit`(一格)+ `position_structure_note` + `competence_circle_update` + `next_month_outlook`;通用五件套口径见 AGENT_IDENTITY §4;数字 echo 工具返回值,n<20 标「样本积累中」。
- **本方法特有的反方问题**:① 「决策准确率」用的是 t20 alpha 胜率还是把卖侧方向也算进去了?② 配置效应是不是被单月 β(如 2024-09)主导而被当成能力?③ 错过的主线有没有写进覆盖债(skill-71)而不是只道歉?④ 能力圈有没有写成「行业」而不是方向 / 源?

## 月度董事会 6 大块框架

### Block 1: 月度大盘复盘 5 维度

| 维度 | 数据点 | 输出 |
|---|---|---|
| 指数表现 | 上证 / 深证 / 创业板 / 科创 50 / 北证 50 月涨跌幅 | 各指数 30d% + 跟历史 5y 同期对照 |
| 板块涨幅 | 28 个一级行业月涨跌幅排名 | top 5 + bottom 5 + 主线归因 |
| 主线表现 | 当前主线 30d 表现 + 龙头连板 + 切换历史 | 主线延续 / 走弱 / 切换 |
| 资金流向 | 南向月累计 + 主力资金 + 散户(北向 daily 退役) | 4 类资金月度净额 + 跟历史均值对照 |
| 宏观环境 | M2 / 信贷 / PMI / CPI / 美元指数 / 美债收益率 | 月度变化 + 趋势 |

### Block 2: 月度持仓归因(Brinson 简化 4 维)

```python
# Brinson-Fachler 简化版
allocation_effect = sum(
  (portfolio_weight_industry_i - benchmark_weight_industry_i) *
  (benchmark_return_industry_i - benchmark_total_return)
  for i in industries
)

selection_effect = sum(
  benchmark_weight_industry_i *
  (portfolio_return_industry_i - benchmark_return_industry_i)
  for i in industries
)

interaction_effect = sum(
  (portfolio_weight_industry_i - benchmark_weight_industry_i) *
  (portfolio_return_industry_i - benchmark_return_industry_i)
  for i in industries
)

total_alpha = allocation_effect + selection_effect + interaction_effect
total_return = benchmark_total_return + total_alpha
```

**4 类归因**:
- **配置效应**:超配跑赢板块 + 低配跑输板块 = 配置正贡献
- **选股效应**:板块内选对个股(板块均值之上)
- **交互效应**:配置 + 选股的交互
- **总 alpha**:= 三者之和

### Block 3: 月度主线题材回顾(成功 + 失败 + 错过)

**成功主线**:
- 入场时点 + 退出时点 + 收益 + 关键决策档案
- 跟主线生命周期阶段对照(在哪个阶段入 / 出)

**失败主线**:
- 误判原因(锚定 / FOMO / 切换太晚)
- 教训(下月避免)

**错过主线**:
- 未入场原因(数据缺 / 候选池漏 / 错过黄金窗口期)
- 改进(下月扫描更频)

### Block 4: 月度行业表现分析

28 一级行业 + 持仓行业占比对照:
- 持仓 vs 行业涨幅相关性(高 = 跟随板块 β)
- 超额 alpha 行业(选股能力强)
- 落后 alpha 行业(选股错)

### Block 5: 板块仓位结构(组合侧一格 · 只描述)

| 板块 | 当前占比 | 与上月变化 | 主要持仓 |
|---|---|---|---|
| 主板 / 创业板 / 科创板 / 北交所 | X% | ±pp | code name(MCP 真核) |

**读法**:组合侧描述,与建议侧并排(DEC-206);不设参考上限、不打状态灯、不写超限警示;集中度与相关性由 position-health skill-43 算,议案归段 A。

### Block 6: 下月展望 + 仓位结构调整

**下月展望**:
- 宏观日历(美联储 / CPI / PMI / 财政部 / 政治局)
- 主线判断(延续 / 切换)
- 财报披露 wave(下月业绩披露密集期)

**仓位结构一格**:
- 现 4 风格(成长 / 价值 / 周期 / 防御)占比
- 与下月展望的差(描述)
- 议案:哪几仓该进段 A 重核、哪条方向该进研判场重研(不写具体加减动作)

## 工作流(Phase 1-7)

### Phase 1: 数据收集

#### Step 1-4: D8.2 MCP 4 步必走
CHECK DATE → SEARCH LATEST(大盘 + 宏观 + 板块 + 持仓 + 财务 + 港美 + 治理 7 类 MCP)→ VERIFY DATE → CROSS-REFERENCE

#### Step 5: KB 历史叙事案例真匹配
```
Read knowledge-base/narrative-cases/<each_main_theme>/
对照本月主线生命周期阶段
读 60+ 真十倍股 · 本月成功 / 失败案例对照
```

#### Step 6: PG 直读
- `query_decisions(days_back=30)` 本月决策 + t5 / t20(t60 未回填)· `query_decision_aggregates(group_by='action_type', days_back=30)`
- `list_active_holdings` 月末快照 · `list_candidate_pool` · `query_reflections(days_back=30)`
- 本月四张周会终稿(`weekly_review-*-final.md`)

### Phase 2: Block 1-6 逐项分析

按 6 大块框架逐块分析 · 输出每块数据 + Citations

### Phase 3: 月度评级

按以下规则给 monthly_grade(描述性评级 · 不触发动作;「决策准确率」= 买入 / 持有臂 t20 alpha 胜率,卖侧不计入):
- A++:月度 PnL >+10% + alpha >+5% + 准确率 >80% + 0 治理 hard 旗
- A:月度 PnL >+5% + alpha >+2% + 准确率 >70%
- B:月度 PnL ±5% + alpha ±2% + 准确率 50-70%
- C:月度 PnL -5%~-10% + alpha 负 + 准确率 30-50%
- D:月度 PnL <-10% / 治理 hard 旗命中 / 准确率 <30%

PG 基线(2026 · t20 alpha 胜率):05 62.6% · 06 45.6% · 07 42.5% · 08 63.2%(n 395 / 397 / 529 / 194);评级前先标跨断点(08-09 / 08-31)不同比。

### Phase 4: 反方
由任务 spec 派 `devil-bias-comprehensive`(本文不 invoke)。

### Phase 5: 下月展望 + 仓位结构一格

按 Block 6 框架输出下月展望 + 4 风格占比与展望差(描述 + 议案)

### Phase 6: 综合输出 + 决策档案

按下方结构输出;不 `record_decision` 买卖类

### Phase 7: 知识库写入(月度董事会独有)

更新 `knowledge-base/monthly-attribution/<YYYY-MM>.md`(本月归因档案 · 长期沉淀)

## 输出结构

```
## 月度董事会 · <YYYY-MM> · 断点标注
- 月度大盘 5 维(指数 · 板块 · 主线 · 资金[南向 / 两融 / 主力] · 宏观)
- 持仓归因:每仓 weight · pnl · contribution · Brinson AE / SE / IE(+ 择时残差)
- 主线三类:成功 / 失败 / 错过(错过 → 覆盖债 · skill-71)
- 行业表现 vs 持仓占比 · 板块结构一格(参考上限 · 不硬约束)
- 能力圈月度节:方向 / 候选源 / 环境 三维 core / edge / exit(n · 窗口)
- 下月展望:宏观日历 · 主线(背景)· 财报 wave · 仓位结构一格(现占比 vs 展望差 · 议案)
- monthly_grade(描述)· 反方 · 证伪(一句机器可判 · 带数字)· Citations
- 落库:knowledge-base/monthly-attribution/<YYYY-MM>.md + competence_circle/evolution.md <YYYY-MM> 节
```

## 组合侧一格(不在本方法裁)

板块 / 题材分布只作组合侧描述,与建议侧并排(DEC-206);持仓只数上限是程序底线(只管买入侧 · DEC-283 K7 恢复 · 取代 DEC-206 的整删;随资金在 4 ~ 10 之间动态算 · `sizing.holdings_count_dynamic`),单只上限(`SINGLE_CAP` 与个股成交额容量取小)现值见 SYSTEM_NOW §2;「月末超限 → 下月必须减仓」删,议案给段 A。

## Dependencies

- MCP(广):`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 表:decisions(全月查询·月度评级从 decisions 聚合)/ holdings / candidate_pool / actions
- 知识库:companies/ + industries/ + narrative-cases/ + tenbagger-genesis/ + monthly-attribution/(写入)+ data_freshness_windows.md
- 联动:本 cluster skill-44(四张周会终稿合并)· skill-50(Brinson 详细)· skill-47(月度审计同档)· skill-71(错过 → 覆盖债)· competence(能力圈节)· **devil-bias**(反方 · spec 派)

## 真投资规则锚点(方法 · 不是闸)

- **月度董事会是归因档案,不是仓位调整会**:买卖在庭,rotation 只写「现占比 vs 展望差」与议案
- **Brinson 4 维必真算**:不许凭感觉说「靠选股」;单月 β 主导的月份(2024-09 创业板 +37.62%)配置效应要单独标
- **主线三类复盘**:失败 + 错过比成功更有教训价值;错过进覆盖债与 `missed_opportunity` 反思
- **能力圈按方向 / 源 / 环境**,不按行业;圈外 = 标注不是砍
- **不识别个人状态**;名字 MCP 真核;数字 echo 工具返回值

