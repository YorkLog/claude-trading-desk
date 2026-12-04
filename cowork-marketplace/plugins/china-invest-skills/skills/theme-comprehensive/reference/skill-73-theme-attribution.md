> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 73 · 单题材归因复盘

> 类型:决策类

## 一句话定位

> 单题材完整生命周期归因复盘 · 6 阶段表现 + 龙头 vs 跟风胜率 + 时点 alpha + 总收益归因 + 错过 / 跟错教训沉淀 + KB narrative-cases 写入。

## 输入契约

- `theme_name`(必需):题材名(如 "AI 算力" / "低空经济" / "中特估")
- `start_date`(必需):题材起点(萌芽 / 启动)
- `end_date`(可选):题材终点(若已 死亡 · 否则截当前日期)
- `our_decisions`(可选):本人在此题材的决策档案清单

## 输出契约

- `theme_overall_grade`:A++/A/B/C/D(题材整体表现 + 我的应对评级)
- `confidence`:1-10 整数(口径见 AGENT_IDENTITY · 只落库不上卡)
- `theme_lifecycle_summary`:题材完整生命周期摘要
  - `phase_1_seedling`:萌芽期(数据 + 时长)
  - `phase_2_testing`:试探期
  - `phase_3_consensus`:共识期
  - `phase_4_mania`:狂热期
  - `phase_5_fading`:退潮期
  - `phase_6_dead`:死亡期(若已死)
- `leader_winrate`:龙头胜率(领头股 t60/t120 收益)
- `follower_winrate`:跟风胜率(二线 / 跟风股 t60/t120 收益)
- `entry_timing_alpha`:本人入场时点 alpha
- `exit_timing_alpha`:本人出场时点 alpha
- `total_return_decomposition`:总收益归因(行业 β + 公司 α + 时点 alpha + 选股 alpha)
- `our_decisions_audit`:本人决策审计(对 vs 错 · 早入 / 晚入 / 早出 / 晚出 / 卖飞 / 留太久)
- `lessons_learned`:教训沉淀(下次同类题材避免)
- `historical_similar_themes`:历史相似题材对照(后视镜 6/12 月 表现)
- `kb_narrative_case_update`:KB narrative-cases 更新建议
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次复盘完整 YAML

## 6 阶段归因 hard-code

### Phase 1 · 萌芽期(seedling)
- **数据**:首批异动 1-3 只 + 涨停占比 <2% + 题材热度极低
- **时长**:典型 1-2 周
- **关键事件**:政策 / 新闻 / 公司公告触发萌芽
- **本人应对评估**:是否在萌芽期识别 + 入场?(本 cluster skill-8 叙事雷达 + `company-fundamentals-comprehensive` 启动覆盖)

### Phase 2 · 试探期(testing)
- **数据**:涨停占比 2-5% + 龙头 1-3 板 + 跟风 3-5 只
- **时长**:1-3 周
- **关键事件**:头部游资进场 + LHB 显示头部席位
- **本人应对评估**:是否在试探期入场?(skill-12 题材轮动)

### Phase 3 · 共识期(consensus)
- **数据**:涨停占比 5-15% + 龙头 5+ 板 + 二线 3+ 板
- **时长**:2-4 周
- **关键事件**:机构跟进 + 主流认可
- **本人应对评估**:是否在共识期持有?加仓?

### Phase 4 · 狂热期(mania)
- **数据**:涨停占比 15-30% + 龙头 8+ 板 + 散户大量入场
- **时长**:1-2 周
- **关键事件**:雪球热搜 + 抖音财经 + 央视报道
- **本人应对评估**:是否识别狂热?开始减仓?

### Phase 5 · 退潮期(fading)
- **数据**:涨停占比下滑 + 龙头连板被打开 + 主力净流出
- **时长**:1-2 周
- **关键事件**:切换信号 ≥3 命中
- **本人应对评估**:是否及时减仓?切换到下一主线?

### Phase 6 · 死亡期(dead)
- **数据**:涨停占比 <2% + 题材指数破位 120 日均线
- **时长**:N 个月持续衰减
- **关键事件**:政策反转 / 业绩雷 / 行业景气下行
- **本人应对评估**:是否完全退出?

## D8.2 · MCP 实时数据强制查(4 步必走)

```
Step 1: CHECK TODAY'S DATE

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  # 题材完整历史
  - mcp__china-invest-query-intraday__query_daily_quotes(<theme_index_code>, limit=<theme_lifespan>)
  - mcp__china-invest-china-market__get_industry_members(<theme>)

  # 龙头 + 跟风历史
  - mcp__china-invest-query-intraday__query_daily_quotes(<each_leader_code>, limit=<theme_lifespan>)
  - mcp__china-invest-query-intraday__query_daily_quotes(<each_follower_code>, limit=<theme_lifespan>)

  # 资金动作链 + LHB 历史
  - mcp__china-invest-china-market__get_main_capital_flow(<each_code>)
  - mcp__china-invest-china-market__get_lhb_detail(<each_code>, days=<theme_lifespan>)

  # 题材热度 + 阶段历史
  - mcp__china-invest-china-market__get_theme_sentiment(<theme>)
  - mcp__china-invest-china-market__classify_stage(<theme>)

  # 大盘环境(算 alpha 用)
  - mcp__china-invest-external-markets__get_china_macro()

Step 3: VERIFY THE DATE
Step 4: CHECK CROSS-REFERENCE(题材热度 / 资金 / LHB / 大盘 四源交叉)
```

## D8.3 · 知识库强制引用

- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺)(主用 · 写入更新)
- `knowledge-base/narrative-cases/`(同类历史题材)
- `knowledge-base/companies/<each_leader_code>/profile.md`
- `knowledge-base/companies/<each_follower_code>/profile.md`
- `knowledge-base/data_freshness_windows.md`
- `knowledge-base/tenbagger-genesis/INDEX.md`(若题材出十倍股)
- `knowledge-base/mental-models/`(防归因偏见)

**永久不引**:EMBA / your-philosophy / 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 单题材完整生命周期归因 + 错失/正确两段复盘(2026-05-09)

### A · 6 阶段完整生命周期 hard-code

| 阶段 | 真信号 | 历史天数 |
|---|---|---|
| **1. 萌芽** | 政策刚出 / 概念刚提 + 散户搜索 < 50% 分位 | 5-10 天 |
| **2. 试探** | 龙头 / 主力小幅介入 + 涨停股 1-2 只 | 5-10 天 |
| **3. 共识** | 主力大单 + 卖方一致看多 + 涨停股 ≥ 5 | 5-15 天 |
| **4. 狂热** | 散户全民跟风 + PE > 100x + 二线 / 三线普涨 | 5-15 天 |
| **5. 退潮** | 主力净流出 + 连板梯队断 + 涨停股 < 3 | 10-20 天 |
| **6. 死亡** | 板块跌幅 -10%+ + 资金完全撤离 + 题材切换 | 15-30 天 |

→ 完整生命周期约 50-90 天(印象数 · 待用 `query_theme_index` 按题材复算)· 跟本 cluster skill-9 / skill-99 与 `devil-bias-comprehensive`(skill-84 反身性)联动

### B · 案例 · 商业航天题材周期(2024 轮待证 · 2026 轮已 PG 复算)

#### 时间线

- **2024-10 末-11-15(萌芽)**:政策窗口期 + 概念升温 + 散户搜索初步
- **2024-11-16-11-30(试探)**:14 股商业航天进候选池 + 主力试探
- **2024-12 全月(共识 + 狂热)**:14 股普涨 +30-50% + 二线小盘跟风
- **2025-01 起(退潮)**:连板梯队断 + 题材切换至 PCB / AI 算力 + 商业航天回调

#### alpha 累计

- **待证**:「14 股平均 +30-50% · 龙头 +60%+」是 2024-11 候选池的复盘印象,名单在 `list_candidate_pool` / `query_decisions` 历史里可复算(`query_daily_quotes` 2024-11-16 → 2024-12-31);同花顺「商业航天」概念 2024-12 涨停最多的一天是 12-05 的 16 只,跌停最多 6 只 —— 温和轮
- **2026-01 第二轮(PG)**:涨停潮顶 01-12 52 只 → 01-13 集体跌停 33 只 / 01-15 30 只 · 龙头中国卫星最高 4 连板 · 峰值后回吐 −38%;全文见本 cluster skill-12 案例段
- **alpha 来源**:政策 / 资金共识 / 散户接力 / 业绩四类(「40 / 30 / 20 / 10」是印象分配 · 待用 Phase 4 四维归因复算)

### C · 错失 / 正确两段复盘 hard-code

#### 错失复盘(若已 ship 但未参与)

| 阶段 | 错失原因 | 教训 |
|---|---|---|
| 萌芽期 | "概念早 · 等共识" | 错过 50% 涨幅 · 应试探仓 |
| 试探期 | "还没主线 · 不进" | 错过 30% 涨幅 |
| 共识期 | "估值已贵" | 错过狂热期 +20% |
| 狂热期 | "晚了" | 错过 · 但 chasing 风险高 |

#### 正确复盘(若已参与)

| 阶段 | 正确决策 | 真 alpha |
|---|---|---|
| 萌芽期进 + 共识期持 | t30 +50%+ | 顶级 alpha |
| 共识期进 + 狂热期持 | t30 +30%+ | 中等 alpha |
| 狂热期进 + 退潮期持 | -10% 至 -30% | 真亏损 |

### D · alpha 主要来源 4 类

| 类型 | 真核 |
|---|---|
| **政策驱动** | 9-24 政策 / 国九条 / 互换便利 / 新版 ETF |
| **业绩兑现** | 财报超预期 + 真现金流 |
| **资金共识** | 南向 + 主力 + 卖方一致看多(北向 daily 退役) |
| **散户接力** | 题材狂热末期 散户净流入 +30%+ |

→ **真投资规则**:政策 + 业绩 + 资金 三者同向 = 真主线 · 散户主导 = 假主线

### E · 防 chasing 复盘检查项(动作纪律住在 AGENT_IDENTITY §5 · 本段只列复盘时核什么)

❌ **禁止**:
- 主升期末才进场(chasing 高位)
- 死扛狂热期不减仓
- 死亡阶段抄底
- 凭"题材好"忽视生命周期阶段

✅ **复盘时核**:
- 萌芽 / 试探期(线还没起或刚启动 · 研究方向关系 `lead` 先手)没点火的研究票有没有挂观察腿等点火
- 点火后 `early_markup` 有没有下注;兑现腿到 `realize_target` 有没有走复核点(`holding.realize_checkpoint` · AGENT_IDENTITY §5)
- 狂热 / 退潮(本线待分流 / 派发确认 · DEC-312)持仓有没有收紧 / 出终态(段 A)

## 本方法的判断字段与反方问题

1. **明确判断**:theme_phase 6 阶段之一(萌芽 / 试探 / 共识 / 狂热 / 退潮 / 死亡 · 不允许"中间态")+ 当前 alpha 累计% + 主要 alpha 来源(政策 / 业绩 / 资金 / 散户接力)+ 教训点(若已退潮 / 死亡)
2. **具体理由**:每条含 6 阶段切换数据(如"试探→共识切换:LHB 头部游资 ≥ 3 席 + 板块涨停股 ≥ 8 只 + 卖方研报 ≥ 5 篇 [MCP:get_lhb_detail + research_reports]" / "共识→狂热切换:东财热搜 top 5 + 央视 命中 [PG:hot_keywords_daily]" / "狂热→退潮:涨停股 ≥30 只 → ≤5 只 + 主力 5d 净流出 +10 亿 [MCP]")+ 历史同类题材完整生命周期对照
3. **证伪条件**:一句机器可判 · 量化关键词必含 · 明确"什么数据出现就推翻题材阶段判定"(如"30 天内出现:① 阶段切换信号反向(共识阶段 LHB 头部游资 ≥ 3 席减少为 ≤ 1 席)+ ② 板块涨停股 vs 历史同阶段偏离 > 50% + ③ 卖方共识 EPS 同质化破裂 → theme_phase 必须重审")
4. **本方法特有的反方问题**:6 阶段切分是不是用了后视镜(切分点必须由当时可得的读数定义);龙头 vs 跟风胜率差是不是被一只票拉出来的;时点 alpha 归因有没有把「运气」算成「能力」;教训是不是放大了单一案例;KB 写入的内容有没有可复核的数字和表源

## 工作流(Phase 1-6)

### Phase 1: 题材数据收集
- 题材指数 + 龙头 + 跟风历史
- 涨停占比 + 资金 + LHB

### Phase 2: 6 阶段切分 + 时点标记
- 量化指标对照切阶段
- 标本人入场 / 出场时点

### Phase 3: 龙头 vs 跟风胜率
- 龙头股 t60/t120 收益 vs 题材指数
- 跟风股 t60/t120 收益 vs 题材指数

### Phase 4: 总收益归因 4 维
- 行业 β(题材指数贡献)
- 公司 α(龙头超额)
- 时点 alpha(本人入场 / 出场)
- 选股 alpha(选龙头 vs 选跟风)

### Phase 5: 教训沉淀 + KB 写入

### Phase 6: 反方 + 综合输出(反方庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`)

## 输出格式

```markdown
[Skill 73 · L5+L6 月度 + 季度 · 单题材归因复盘]

---
decision:
  skill: skill-73-theme-attribution
  theme_name: "AI 算力"
  start_date: "2025-12-15"   # 萌芽期开始
  end_date: "2026-04-29"      # 当前 · 退潮中

  theme_overall_grade: "B"
  confidence: 7

  theme_lifecycle_summary:
    phase_1_seedling: {start: "2025-12-15", end: "2025-12-30", duration_days: 15, theme_index_change: "+8%", leader_top_board: 2}
    phase_2_testing: {start: "2025-12-30", end: "2026-01-20", duration_days: 21, theme_index_change: "+25%", leader_top_board: 5}
    phase_3_consensus: {start: "2026-01-20", end: "2026-02-25", duration_days: 35, theme_index_change: "+45%", leader_top_board: 8}
    phase_4_mania: {start: "2026-02-25", end: "2026-03-20", duration_days: 23, theme_index_change: "+30%", leader_top_board: 12, retail_sentiment: "极度狂热"}
    phase_5_fading: {start: "2026-03-20", end: "2026-04-29", duration_days: 40, theme_index_change: "-25%", leader_top_board_max: 4}
    phase_6_dead: {status: "未死 · 仍在 fading 中"}

  leader_winrate:
    leader_codes: ["688256(寒武纪)", "603019(中科曙光)", "688041(海光信息)"]
    avg_t60_pnl_pct: +85    # 龙头平均 60d 收益 +85%
    avg_t120_pnl_pct: +120  # 120d +120%(主升期高峰)

  follower_winrate:
    follower_codes: ["000977(浪潮信息)", "601138(工业富联)"]
    avg_t60_pnl_pct: +35
    avg_t120_pnl_pct: +28   # 跟风 120d 输龙头 92%

  entry_timing_alpha: -0.10   # 本人 2026-01-25 入(共识期早段)· 比试探期最佳点晚 5d 错过 +10%
  exit_timing_alpha: -0.15    # 本人 2026-04-25 减仓(退潮期晚段)· 比阶段 4 末最佳点晚 35d 错过 -15%

  total_return_decomposition:
    industry_beta: +50        # AI 算力题材指数贡献 +50%
    company_alpha: +30        # 龙头 alpha 超额 +30%
    timing_alpha: -25         # 入场早段 + 出场晚 = -25%
    selection_alpha: +15      # 选龙头 不选跟风 +15%
    total_our_return: +70     # 总收益 +70%(vs 题材指数 +50%)
    alpha_vs_theme: +20       # alpha +20%

  our_decisions_audit:   # 示例内 buy 5% / trim_50 为历史档案原文(存量原样引用)· 新决策的动作语义见裁决庭 spec
    入场:
      - {date: "2026-01-25", code: "688256", action: "buy 5%", scenario: "共识期早段", evaluation: "晚 5d · 错过最佳点"}
      - {date: "2026-02-10", code: "603019", action: "buy 4%", scenario: "共识期中段", evaluation: "中性"}
    持有: "2026-02 ~ 2026-04 · 共识 → 狂热 · 持有正确 +60% 期间"
    出场:
      - {date: "2026-04-25", code: "688256", action: "trim_50", scenario: "退潮期晚段", evaluation: "晚 35d · 错过最佳点 + 浮盈回吐 -15%"}
      - {date: "2026-04-29", code: "603019", action: "trim_50", scenario: "退潮期晚段", evaluation: "更晚"}
    主要错误: "退潮期识别太晚 · 阶段 4 末已狂热但未减仓 · 阶段 5 早识别但执行慢"

  lessons_learned:
    - "AI 算力 4 阶段狂热末期(雪球热搜第 1 + 抖音 + 央视)= 拥挤读数 · 下次同类看本线线状态,派发确认 24h 内段 A 出终态(兑现腿上移 / 减仓议案)"
    - "退潮期切换信号 ≥3 命中 = 24h 内必须执行 · 不允许再观察一周"
    - "龙头 vs 跟风胜率差 50%+ · 选龙头不选跟风(题材内 alpha 来源)"
    - "入场时点:共识期早段 OK · 试探期入场赚更多 · 下次同类提早 5-7 天观察"
    - "周会(`review-attribution-comprehensive` 周战略 reference)4-22 应改 partial_rotation · 实际 4-29 才执行 · 滞后 1 周 = 错过 -15%"

  historical_similar_themes:
    - {theme: "区块链 2017", phase_pattern: "类似 6 阶段 · 主升 4 个月", final_outcome: "死亡"}
    - {theme: "5G 2019", phase_pattern: "类似 6 阶段 · 主升 6 个月", final_outcome: "缓慢退潮 · 复活 2023"}
    - {theme: "新能源 2020-2021", phase_pattern: "主升 18 个月", final_outcome: "缓慢回归正常"}
    relevance: "AI 算力 vs 5G / 新能源 长周期可能复活 · 不全死"

  kb_narrative_case_update:
    file: "knowledge-base/narrative-cases/2023_AI_chatGPT.md"
    new_content: |
      AI 算力题材 2025-12 ~ 2026-04 主升期 +120% · 6 阶段完整复盘
      龙头胜率 85% / 跟风胜率 35%
      狂热末期信号:雪球热搜 + 抖音财经 + 央视
      下次同类:试探期入 + 狂热末期减 30% + 退潮期 24h 出
      (本人 alpha +20% · 时点 alpha -25% 拖累)

  reasons:
    - "总收益 +70% vs 题材指数 +50% · alpha +20% · 主要来自选龙头 [HIST:decisions theme=AI 算力]"
    - "时点 alpha -25% · 入场晚 5d + 出场晚 35d = 主要错误来源 [对照 skill-12 阶段判定历史]"
    - "退潮期识别太晚 · 阶段 4 末已 4 信号触发但持仓不动 · 阶段 5 早 5 个信号才执行 [HIST:decisions]"
    - "龙头 vs 跟风胜率差 50%+ · 选龙头是核心 alpha 来源"
    - "[KB:narrative-cases 同类 5G/新能源] 长周期可能复活 · 留 30% 跟踪票合理"

  falsification: "若 6 月内 AI 算力出现:① 政策再加码(国务院级 AI 战略 2026)+ ② 龙头重新连板 ≥5 板 + ③ 主力 5 日净流入 +20 亿 + ④ 题材指数突破 60 日均线 → 题材未死 · 复活 · 当前 grade B 升 A · 主要错误 = 出场太晚 → 反向变成"应该留底仓"·留 30% 决策合理"

  citations:
    - "[MCP:china-invest-query-intraday.query_daily_quotes 题材指数] 5 个月 +120%"
    - "[MCP:china-invest-china-market.get_top_tier_list 历史] 6 阶段连板"
    - "[MCP:get_main_capital_flow] 资金动作链"
    - "[KB:narrative-cases/] 历史对照"
    - "[KB:narrative-cases/historical_similar 5G/区块链/新能源]"
    - "[HIST:decisions theme=AI 算力 N 历史]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "2026-04-29T17:00:00+08:00"
    full_decision_yaml: <整段 YAML>
    kb_narrative_case_updated: "knowledge-base/narrative-cases/2023_AI_chatGPT.md"
---

## 主分析(本 Skill 6 阶段 + 龙头/跟风/时点/选股 4 维归因)

[完整阶段切分 + 4 维归因 + 我决策审计 + 每段 cycle_phase 事后标注]

## 反方(庭主会话的反向最强证据)

[归因 +20% alpha 是不是运气 · 教训是不是放大单一案例 · 自利偏见 / 后视镜偏见 / 归因错误]

## 综合判断

最终评级:**B**
- 总收益 +70% / alpha +20% · 选股对了 / 时点错了
- 5 教训沉淀 · KB 写入
- 下次同类题材:试探期进方向图 + 点火后下注 + 本线派发确认 24h 内出终态
- 不替决策

---
```

## 边界

- 单题材归因不替决策 · 只复盘
- KB 写入是闭环(narrative-cases 后续 skill-12 / skill-72 调用);写入的数字必带表源与复算路径

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 读口:`query_decisions`(本题材决策)/ `list_candidate_pool`(龙头 vs 跟风分类)/ `query_theme_index` / `query_daily_quotes` / `query_limit_list_daily`
- 知识库:narrative-cases/<年份>_<题材>.md(写入)+ companies/<code>/dossier.md(只读)+ tenbagger-genesis/ + mental-models/
- 方法联动:本 cluster skill-12(本题材实时决策)· `review-attribution-comprehensive`(skill-46 季度复盘 · skill-50 alpha 归因深化)
- 反方:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`

## 真投资规则锚点

- **6 阶段归因 hard-code** · 不允许凭感觉切阶段
- **龙头 vs 跟风胜率必算** · 「龙头 70%+ / 跟风 30-50%」是印象数(待用 `query_decisions` × `query_daily_quotes` 按题材复算)
- **时点 alpha 是题材成败核心** · 示例里的「早入 + 晚出 = -25% / 早出 + 晚入 = -50%」是单案例数,不是通则
- **教训沉淀 ≥3 条 · KB 写入** · 否则下次同类题材重蹈错误
- **北极星**(吃透产业链 · lead-lag 找早期 · 动态估值十倍=尾部结果)驱动研究层 · 单题材复盘是抓十倍股的复盘工具;复盘时每段事后标 `cycle_phase`,量「判的段对不对」

