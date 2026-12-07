<!-- ⭐ DEC-163 批 4 重定位(2026-07-12):从「每日 5/6 维重评 + health_score 阈值触发卖出」重写为「kill 条件核对器」· 6 维检查方法论保留但降级为 kill 信号源 · 卖出议案权 = 持仓法庭(daily_council)(kill 命中 → 议案带 evidence_tag)· 删 health_score < X 触发卖出类阈值裁决 -->

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 40 · 持仓 kill 条件核对器(原持仓健康监控)

> 类型:挑战类(每只持仓 kill 条件核对 + 6 维 kill 信号源 · 不出 action)

## 一句话定位

> 对照 `holding_thesis`(list_holding_theses)逐条核对每只持仓的 kill 条件命中与否 · 6 维健康检查降级为 kill 信号源(每维产出的是「是否触发某条 kill 条件」的证据 · 不是重新打分触发卖出)· 输出 kill 证据包 + health_score 参考 · 不出 action。

## ⭐ DEC-163 重定位(2026-07-12 批 4 · 裁决一次成庭)

> 病根实证:每日 5/6 维重评 = 持仓被反复重定价 = 裁决权碎片化(reduce_30 方向感知胜率 32% · 怯懦修剪在持续亏钱)。本 skill 6 维检查方法论**原样保留**,但职责换位:
>
> 1. **kill 条件核对器**:每只持仓的论点(thesis 一句话 + kill 条件清单 `[{condition, metric, threshold, note}]`)在成交那一刻由机器从执行官的买入五行种下(DEC-338)、持仓法庭每晚重判 · 落 PG `holding_thesis`(读 `list_holding_theses` / 写 `upsert_holding_thesis`)。本 skill 的核对 = 用可核数据逐条对照 kill 条件命中与否,**不重新判断"thesis 还成立吗"**(kill 没命中 = thesis 成立)。
> 2. **6 维降级为 kill 信号源**:每维检查产出的是「该维证据是否触发 holding_thesis 某条 kill 条件」的映射证据,不是独立的卖出评分。health_score 保留为**信号强度参考聚合**,**不再是裁决阈值**——已删「health_score < X 触发卖出」类阈值裁决。
> 3. **卖出议案权 = 持仓法庭(daily_council)**(scheduled 链):kill 命中 → 段 A 出议案(带 `evidence_tag` 五选一 [structure_break / thesis_falsified / valuation_excess / target_reached / distribution] + 数据 · 闸门 14;`target_reached` 不施反证与资金腿,`distribution` 不施资金腿)+ `upsert_holding_thesis(status='killed')`;**无信号 = 维持**(默认输出 · 不是省略)。对话场景本 skill 输出 kill 证据包供用户拍板(Authority Level B),议案质量可联动 sell-strategy cluster。
> 4. **不做每日例行重评**:每日例行持仓核对由 持仓法庭(daily_council)承载(它不加载本 skill 跑 6 维重评);本 skill 6 维全跑的场景 = 事件触发(突发公告/大跌/异动)/ 周会检视(`weekly_review`)/ 用户主动问。每仓另答 `cycle_phase`(DEC-218 D0:持仓法庭每仓必答 · 派发段必出终态)。
> 5. **论点修订不现场改**:核对中发现 kill 条件本身过时/缺失 → 输出**修订建议**(经用户拍板走 `upsert_holding_thesis` 登记 + 当晚 daily_council 重新裁定),不现场改写论点。

## 输入契约

- `holdings`(必需):持仓清单(stock_code 列表)
- `holding_theses`(⭐ 核心输入):`mcp__china-invest-ledger-read__list_holding_theses(status='active')` 拿每只持仓的 thesis + kill_conditions;缺口(持仓在 holdings 但无 thesis 行)→ 显式标「无论点档 · 按最小纪律版核对(止损 / 一致看多是否失效 · 持有不挂日历 · DEC-314 A-5)」并建议补建
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `kill_check_results`:⭐ 主输出 · per stock × per kill 条件:命中 / 未命中 / 数据缺失未核对(每条附数据证据)· 汇总行格式 `<code> · kill 0/N 命中 → 维持证据` 或 `<code> · kill 命中第 k 条(<condition> · <数据>)→ 议案证据 + evidence_tag 建议(structure_break / thesis_falsified / valuation_excess / target_reached / distribution 五选一)`
- `cycle_phase` + `cycle_phase_basis`:每仓一格(四态 · 依据 ≥2 条 D0 读数:人气榜 / 融资变动 / 连板与炸板 / 游资出口 / 超大单派发 / 股东户数);`distribute` = 第五类离场证据
- `position_health_report`:per stock · 6 维 kill 信号源证据(每维标注映射到哪条 kill 条件)+ health_score 参考
- `health_score`:加权 0-10(⭐ DEC-163:信号强度参考 · **非裁决阈值** · 不直接触发卖出)
- `color`:🟢/🟡/🔴(kill 证据强度分层参考)
- `warnings`:警示信号清单
- `thesis_revision_suggestions`:kill 条件修订建议(如有 · 经用户拍板走 upsert_holding_thesis · 不现场改)
- `next_action_recommendation`:kill 命中 → 供 持仓法庭(daily_council)出议案(evidence_tag);对话场景联动 sell-strategy cluster 出议案质量参考(⭐ 议案权不在本 skill)
- `confidence`:1-10 · 落库不上卡(DEC-171)· (五件套要件 · Q2a:不上卡面)
- `reasons`:反方理由(每条同一行带来源标签)(挑战版)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(kill 证据包供 持仓法庭(daily_council)议案 + 用户拍板)

## 前 5 维健康度锚点(第 6 维治理黑天鹅见下 · ⭐ DEC-163:kill 信号源 · 每维产出映射到 kill 条件的证据)

| # | 维度 | 评估 | 0-10 锚点 | 权重 | ⭐ kill 信号映射(典型) |
|---|---|---|---|---|---|
| 1 | thesis 一致性 | 当前数据 vs holding_thesis(thesis 一句话 + kill 条件)· 买入时 thesis-tracker 9 字段辅证 | 完全 9-10 / 部分偏差 6-8 / thesis 已破 1-3 | 0.25 | thesis_falsified 类 kill 条件(逻辑证伪) |
| 2 | 估值偏离 | 当前价 vs valuation-comprehensive 三档合理价中枢(`pe_ttm` 口径) | < +20% 9-10 / 20-50% 5-7 / > 50% 1-4 | 0.20 | valuation_excess 类 kill 条件(估值上限) |
| 3 | 板块趋势 | 题材生命周期 + 板块联动(theme-comprehensive)· 涨停潮顶次日集体跌停 = 线状态 B + L 同日成立(线待分流 · 次日仍成立 = 派发确认 · DEC-312)| 主升 9-10 / 分化 5-7 / 退潮 1-4 | 0.20 | structure_break 类 kill 条件(主线退潮/结构破坏) |
| 4 | 个股催化 | pillars 兑现 vs risks 触发 | 兑现 9-10 / 中性 5-7 / risks 触发 1-3 | 0.20 | 买入决策与论点行的 risks 对应条目直核 |
| 5 | 流动性 | 30 天日均成交额 + 跑路成本 | > 5 亿 9-10 / 1-5 亿 5-7 / < 1 亿 1-4 | 0.15 | 流动性类 kill 条件 / 无对应条即警示行 |

**health_score**:见下文「health_score 综合」6 维公式(0.20×thesis + 0.18×估值 + 0.18×板块 + 0.18×催化 + 0.13×流动 + 0.13×治理黑天鹅);本表只给前五维的锚点,第 6 维治理黑天鹅见「治理黑天鹅监控 4 类」—— 分数是 kill 信号强度参考,不是裁决阈值(DEC-163)

**证据强度分层(⭐ DEC-163:参考分层 · 非裁决阈值 · 已删「health < X 触发卖出」)**:
- health < 5 → 🔴 强 kill 证据包(通常伴随 ≥1 条 kill 条件命中/临近)· 供 持仓法庭(daily_council)出议案(evidence_tag);对话场景联动 sell-strategy-comprehensive 出议案质量参考
- health 5-7 → 🟡 中等证据 · 持续监控(kill 未命中 = 维持)
- health ≥ 7 → 🟢 健康(kill 0 命中 → 维持是正确输出)
- ⚠️ **无论 health 几分,卖出议案必须引用命中的 kill 条件或 evidence_tag 五选一 + 数据**;「health 分数低」本身不是卖出理由(裁决权在 daily_council(买入=机会法庭/卖出=持仓法庭) · 哲学1 用户拍板)

## D8.2 · MCP 必查

```
mcp__china-invest-china-market__get_realtime_quote_extended(active_holdings)               # 实时价
mcp__china-invest-query-intraday__query_daily_quotes(active_holdings, limit=30)          # 30d 成交额
mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)        # 板块成员
mcp__china-invest-china-market__search_announcement(active_holdings, days=30)  # 30d 公告
mcp__china-invest-china-market__get_lhb_detail(active_holdings, days=7) # 7d LHB
```

## D8.3 · 知识库引用

- `knowledge-base/companies/<code>/dossier.md`(机械渲染 · 只读)+ `list_holding_theses(status='active')`(thesis + kill 清单 · 唯一真值;`profile.md` 与 thesis-tracker 字段已退役)
- `knowledge-base/industries/<industry>/profile.md`(lifecycle 段 · 13 个行业目录各一份 profile.md;旧路径 `lifecycle_stage` 不是文件 · 2026-09-05 核)

**KB 静态字段引用前必先 MCP 真验证**

**永久不引**:EMBA / 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:per-holding kill 核对结论(`kill 0/N 命中 → 维持证据` / `kill 命中第 k 条 → 议案证据 + evidence_tag 建议` · 不允许"还行/再看看")+ health_grade 4 档参考(健康 / 警示 / 不健康 / 危险)+ 6 维各 0-10(kill 信号源 · 总分为参考聚合非裁决阈值)+ `cycle_phase`(四态 · 依据 ≥2 条)
2. **具体证据**:每条覆盖 6 维中具体数据(如"thesis 一致性 8/10:Q1 业绩兑现度 95% [MCP:query_financial_statements]" / "估值偏离 4/10:pe_ttm 60x vs 行业中位 30x · 历史 80% 分位" / "板块趋势 3/10:板块涨停股从 12 → 4(分化)[PG:limit_cpt_daily]" / "流动性 8/10 · 30d 日均成交 8 亿 [PG:daily_quotes]")
3. **证伪条件**:一句机器可判 · 量化 · 明确"什么数据出现就推翻健康度判定"(如"30 天内 ≥2 维反向(估值再偏离 + 板块涨停股 <3)+ 业绩公告负面(thesis 破)+ 人气榜进 top 10 → health_grade 降档 · 卖出读数(段写 distribute 只认本线线状态 · DEC-312)")
4. **本方法特有的反方问题**:① kill 条件本身过时了吗(修订建议,不现场改)?② 「health 分数低」有没有被当成卖出理由 —— 理由只能是命中的 kill 条件或 evidence_tag;③ 段答了吗:派发段的持仓必须出终态,不能只写「警示」;④ 数据缺失的那几条 kill 是「未核对」还是被当成「未命中」?⑤ 无论点档的持仓按最小纪律版核了没(止损 / 一致看多是否失效 · 没有时间止损)

## 治理黑天鹅监控 + 持仓真案例通用方法论(2026-05-09 全审计 ship · P0 类 11 中国市场特色补全)

> 底座:5 维度健康度 + 治理黑天鹅扩展第 6 维 · 红警示 health_score < 5 = 强 kill 证据 → 联动 skill-41 / skill-61(本 cluster)与 sell-strategy-comprehensive 的**反方挑战**(挑战与议案素材 · 非卖出裁决 · ⭐ DEC-163 议案权在 持仓法庭(daily_council))

### 持仓 5 维度健康度 + 治理黑天鹅扩展(2026-05-09 真核细化)

A 股持仓健康度需在传统 5 维度外 · **必加治理黑天鹅扩展维度**(权重 0.10):

| 维度 | 评估 | 0-10 锚点 | 真核数据源 |
|---|---|---|---|
| **6 治理黑天鹅扩展** | 实控人 / 质押 / 财务 / 突发停牌 4 类(governance-risk-comprehensive) | 0/4 命中 9-10 / 1+ 命中 1-5 | mcp__china-invest-china-market__* + governance-risk-comprehensive |

**修正后的 health_score**:
```
health_score = 0.20 × thesis + 0.18 × 估值 + 0.18 × 板块 + 0.18 × 催化 + 0.13 × 流动 + 0.13 × 治理黑天鹅
```

### 持仓真案例(若有 · 引用 KB)

**真案例引用**:LLM 真用本 Skill 时 · 必查 `knowledge-base/user_personal_decisions/{{stock_code}}_*/`(D8.3 强制引用 · 防 in-context 偏好微调污染)

**真核 6 维度健康度模板**(通用 · 不带个人持仓数据):

| 维度 | 真核数据来源 | 评分锚点 | 警示触发 |
|---|---|---|---|
| **1 thesis 一致性** | KB profile thesis_statement + 真核情况对照 | 0-10 | 偏离 ≥3 → 警示 |
| **2 估值偏离** | comps + DCF + 历史 PE/PB 分位 | 0-10 | 偏离 50% 分位 → 警示 |
| **3 板块趋势** | 板块指数同期 + theme-comprehensive 板块联动 | 0-10 | 板块退潮 / 分化 → 警示 |
| **4 个股催化** | 公告 + 财报 + 题材状态 | 0-10 | 催化延后 / 未兑现 → 警示 |
| **5 流动性** | 换手率 + 涨跌幅限制 + 流通市值 | 0-10 | 流动性陷阱 → 警示 |
| **6 治理黑天鹅** | governance-risk-comprehensive 4 类(实控人/质押/财务/突发) | 0-10 | 任 1 命中 → 治理 RED(最强离场证据) |

**health_score 综合**:0.20×thesis + 0.18×估值 + 0.18×板块 + 0.18×催化 + 0.13×流动 + 0.13×治理黑天鹅

**警示等级**:🔴 红警示(< 5)/ 🟡 黄警示(5-6.5)/ 🟢 安全(>6.5)· ⭐ DEC-163:红警示 = 强 kill 证据包 → 供 持仓法庭(daily_council)出卖出议案(evidence_tag 五选一 + 数据);联动 sell-strategy-comprehensive(议案质量参考)+ skill-41 资金曲线守护 + skill-61 反死扛(均为挑战/证据 · 非卖出裁决)。

**真核操作通用(⭐ DEC-163 议案语义 · 非自动执行)**:
- kill 命中必出议案素材(skill-41 多档触发 = 资金曲线 kill 信号 · 议案经 持仓法庭(daily_council)/用户拍板 · **不自动减仓** · 哲学1)
- 留底 vs 清仓推演(sell-strategy-comprehensive · 议案质量参考 · 留几成归段 A)
- 反死扛挑战(skill-61 5 死扛偏见识别)
- 浮亏多档触发更严档**反方挑战与议案证据**(非自动强制减仓 · 减仓幅度用目标权重语义进议案)

**真核教训通用**:
- ST/*ST 持仓 health_score 极少超过 6 分
- 治理黑天鹅维度是 ST/*ST 持仓最强警示信号
- 不允许"凭感觉留仓等催化" · 必须按真核数据动态评估

**真核数据来源**:用户真用 + KB `user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_st_holding_health_check.md` + MCP 实时验证(R36 L9 数据淘汰窗口期 · DEC-054 钦定)

## 治理黑天鹅监控 4 类(skill-42 联动)

持仓股治理黑天鹅 4 类 · 任 1 类命中 = 持仓必反方挑战:

> **总注**:下 4 表「操作」列 = **证据强度**(治理 RED 最强离场证据 · 强 kill · kill · 观察 —— AGENT_IDENTITY §5「红旗与治理」:治理 RED 是最强离场证据并标 reason,普通瑕疵 YELLOW = 警示 + 严格止损 · 不冷却)· 目标权重与终态由持仓法庭段 A 出 / 紧急场景走盘中作战台执行官(持仓剧本卖出条款 · DEC-283)或对话议案 · 用户拍板 · 本 skill 不直接触发卖出、不出减仓比例。治理黑天鹅命中 = 典型 kill 条件命中(买入决策 / 论点行的 risks 数组通常已含对应条目 · 无对应条目时同步输出 kill 条件修订建议)。

### 类 1 · 实控人涉案 / 留置 / 失联

| 信号 | 评分(治理维度)| 操作 |
|---|---|---|
| 实控人留置 / 立案 / 失联 | 1-2/10 | ⚫ 治理 RED · 最强离场证据 · 段 A 终态 |
| 实控人配偶 / 子女涉案 | 3-4/10 | 🔴 强 kill 证据 · 段 A 议案 |
| 高管(财务总监 / CFO)涉案 | 4-5/10 | 🔴 kill 证据 · 段 A 议案 |
| 多名独董集体辞职 | 5-6/10 | 🟡 黄警示 · 观察 |

### 类 2 · 高比例质押 + 强平线临近

| 质押率 / 距强平线 | 评分(治理维度)| 操作 |
|---|---|---|
| 实控人持股质押率 >70% + 距强平线 <10% | 1-2/10 | ⚫ 治理 RED · 最强离场证据 · 段 A 终态 |
| >50% + 距强平线 <20% | 3-4/10 | 🔴 红警示 |
| >30% + 距强平线 <30% | 5-6/10 | 🟡 黄警示 |
| <30% + 安全 | 8-10/10 | 🟢 安全 |

### 类 3 · 财务造假 / 监管立案 / ST / 退市风险

| 信号 | 评分 | 操作 |
|---|---|---|
| 监管立案 / 财务造假认定 | 1/10 | ⚫ 治理 RED · 最强离场证据 · 段 A 终态(业绩造假坐实 = RED) |
| 4 年亏损线临近(2-3 年亏损) | 3/10 | 🔴 红警示 |
| 审计意见非标 / 保留意见 | 4/10 | 🔴 红警示 |
| ST 警示 | 5/10 | 🟡 黄警示 |

### 类 4 · 突发停牌 + 重组失败 + 单股事故

| 信号 | 评分 | 操作 |
|---|---|---|
| 重大资产重组失败 | 3/10 | 🔴 kill 证据 · 复牌日段 A 议案 |
| 突发安全事故 / 工厂爆炸 | 3/10 | 🔴 红警示 |
| 大股东集中减持公告(>5% 流通股) | 4/10 | 🔴 红警示 |
| 业绩暴雷(预告下修 >50%) | 3/10 | 🔴 红警示 |
| 商誉减值预警(单期 >30% 净资产)| 4/10 | 🔴 红警示 |

## 持仓监控触发频率(⭐ DEC-163 批 4 修订:事件驱动 + 周度 · 删每日例行 6 维重评)

```
日内事件触发(kill 核对 · 非重评):
- 当日跌幅 >-5% → 立即跑 skill-40(kill 条件核对)+ skill-41
- 突发公告 / 利空 → 立即跑 skill-40(kill 条件核对)

日间事件触发(每小时观察窗):
- 板块异动 ±3% → 跑 skill-40(结构类 kill 条件核对)
- LHB 异动 → 跑 skill-40

每日例行(⭐ DEC-163):
- 持仓例行核对 = 持仓法庭 = `daily_council` 段 A(夜链 · 庭日 `court_day()` · 它不加载本 skill 跑 6 维重评);盘中作战台两场 `endgame_plan_am` / `endgame_plan`(时刻见 spec)= 执行官(按段 A 写的持仓明日剧本给卖出 / 减半 / 上移止损指令 · 止损只升不降 · 夜里已答 `distribute` 的不能降回 · DEC-283),不是第二个庭
- EOD 机器扫 = position_risk_watch(stop_loss / 方向到期 `time_stop_date`〔研究方向到期 · 研判场去留 · 不是已撤的剧本时间止损〕/ ambush_age)喂当晚段 A
- 🔴 禁每日 6 维全量重评(重评 = 持仓反复重定价 = 裁决权碎片化)

每周检视(周末 / 周一盘前):
- 周会检视(`weekly_review` · 论点是否仍成立 + kill 条件修订建议)
- 6 维全跑合法场景:事件触发 / 周度检视 / 用户主动问
```

## 跟本 cluster 与其他 cluster 联动

- **skill-41 资金曲线守护 / skill-61 反死扛 / skill-62 反贪婪 / skill-43 相关性**(本 cluster)
- **governance-risk-comprehensive**(治理黑天鹅 4 类 · 大宗接盘方)
- **company-fundamentals-comprehensive**(管理层评估 · 减持烟雾弹)
- **governance-risk-comprehensive** skill-32(退市风险 7 类触发器 · DEC-287 L-6 迁入)
- **theme-comprehensive**(题材生命周期 · 板块退潮 / 涨停潮顶)
- **valuation-comprehensive**(估值偏离维度的三档合理价)
- **sell-strategy-comprehensive**:health < 5(强 kill 证据)→ 议案质量参考(议案权在持仓法庭段 A · 非本 skill 触发卖出)

## 工作流

### Phase 0: 论点读取(⭐ DEC-163 核心前置)· `list_holding_theses(status='active')` 拿 thesis + kill_conditions(缺口标注最小纪律版)
### Phase 1: 持仓数据收集(MCP 5 调用)
### Phase 2: kill 条件逐条核对 + 6 维 kill 信号源评分(每维标注映射到哪条 kill 条件)
### Phase 3: 综合输出 + 反方挑战(kill 证据包 · 议案权在 持仓法庭(daily_council))

## 输出格式

```markdown
[Skill 40 持仓 kill 条件核对 · L1+L4+L7]

---
position_health:
  evaluation_date: "2026-04-29"
  per_stock:
    - stock: "<*ST 示例标的>"
      position_pct: 7.97
      kill_check:  # ⭐ DEC-163 主输出 · 对照 holding_thesis kill_conditions 逐条核对
        thesis: "摘帽 + 业绩反转(论点行原文)"
        conditions:
          - {condition: "摘帽公告未在 2026Q2 出", hit: false, evidence: "年报披露窗口 6 月 · 未到期 [MCP:search_announcement@2026-04-29]"}
          - {condition: "主力 5 日净流出 >2 亿", hit: false, evidence: "5d 净流入 +0.6 亿 [PG:individual_capital_flow_daily]"}
          - {condition: "板块退潮(连板梯队断 3 天)", hit: false, evidence: "梯队完整 [PG:limit_list_daily]"}
        summary: "kill 0/3 命中 → 维持证据"
      health_score: 6.5  # 参考聚合 · 非裁决阈值
      cycle_phase: "early_markup"  # 段 A 每仓必答 · 依据:人气榜第 140 位 [PG:hot_rank_daily];融资 5 日 −1% · 60 日分位 35 [PG:margin_detail_daily]
      color: 🟡
      dimensions:  # 6 维 kill 信号源(每维标注映射的 kill 条件)
        thesis_consistency: 7  # 部分偏差 → 对应 kill 条 1(未命中)
        valuation_deviation: 6  # 当前 PE 80 / IV 75 · +7% 偏离 → valuation_excess 类(未近阈)
        sector_trend: 8        # 主线 lifecycle 主升 3 → 对应 kill 条 3(未命中)
        catalyst: 5            # ST 摘帽预期未明确 → 对应 kill 条 1(临近需盯)
        liquidity: 7           # 日均 1.2 亿 · 无对应 kill 条 → 警示行
      warnings:
        - "thesis 时间点接近临界(6m horizon · 已 4m)→ 建议 kill 条件修订:把时间点换成一条可机器判的失效读数(持有不挂日历 · DEC-314 A-5 · 经用户拍板 upsert_holding_thesis)"
        - "ST 摘帽催化未兑现 · kill 条 1 临近(未命中)"
      next_action_recommendation: "kill 0 命中 → 维持;若命中 → 供 持仓法庭(daily_council)议案(evidence_tag)· 对话场景联动 sell-strategy cluster 出议案质量参考"

  citations_summary:
    mcp_count: 5
    kb_count: 4
    hist_count: 6
    training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-ledger-read__*`(⭐ DEC-163:list_holding_theses = 论点核心输入)
- PG 表:holdings / decisions / **holding_thesis**(0095 · 论点状态机载体 · 读 list_holding_theses / 写 upsert_holding_thesis[经用户拍板])
- 知识库:companies/ + industries/

## 真投资规则锚点

- **kill 核对先于一切**(⭐ DEC-163):先对照 holding_thesis kill 条件逐条核对 · 不允许只看价格涨跌就下结论
- **6 维全跑(事件/周度场景)**:不允许只看价格涨跌就给 health_score;health_score = 参考聚合非裁决阈值
- **thesis-tracker 一致性**:核心维度 · 不允许漏;kill 没命中 = thesis 成立(不重新判断"还成立吗")
- **不替决策**:挑战类输出 kill 证据包 · 议案权在 持仓法庭(daily_council)(evidence_tag)/ 裁决权在 daily_council · 用户拍板
- **流动性是关键**:跑路成本真核 · 不允许凭训练数据编

