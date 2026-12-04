> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 41 · 资金曲线守护

> 类型:挑战类(回撤档位反方挑战 · 不出 action)

## 一句话定位

> 当持仓回撤穿过 -10/-15/-20% 阈值时强制找反对证据(disconfirming evidence)· 让用户必须在"原论点是否还成立"和"是不是死扛"之间做明确判断 · 联动 skill-40 kill 核对 + skill-61 反死扛(本 cluster)· 留底 vs 清仓推演只作挑战素材(sell-strategy-comprehensive)· 议案与终态在持仓法庭段 A。回撤档 = 挑战强度分层,不是卖出理由(闸门 14)。

## 输入契约

- `stock_code`(必需):股票代码(单股) / Project 类型(组合维度)
- `holdings_snapshot`(可选):当前持仓快照

## 输出契约

- `alert_level`:1 黄警示 / 2 红警示 / 3 黑警示
- `alert_emoji`:🟡 / 🔴 / ⚫
- `drawdown_calculation`:回撤计算(from_high / from_cost / 取较大者)
- `challenge_judgment`:论点削弱但仍成立 / 论点不成立 / 论点完全失败
- `confidence`:1-10(反方论点强度)
- `disconfirming_evidence`:5 条反方证据(每条含 Citations)
- `challenge_falsification`:一句机器可判 · 让原论点重新成立的条件
- `cycle_phase_counter`:反方对该持仓段的读数(四态 · 依据 ≥2 条;`distribute` = 第五类离场证据)
- `recommended_skill_chain`:触发联动建议(skill-40 kill 核对 / skill-61 / sell-strategy-comprehensive 推演 / devil-bias-comprehensive)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(只供决策类综合)

## 3 档 max drawdown 触发逻辑

### 档位 1 · 黄警示(回撤 -10% ~ -14.99%)

**触发动作**:
- 输出反方挑战:"回撤 10%+ · 主分析的评分是否还成立?"
- **建议联动**:skill-40 kill 核对一次(对照 holding_thesis)
- 不强制用户决策 · 留观察

**反方核心问题**:
- 论点削弱信号:基本面 / 题材 / 资金流 中是否有反方证据
- 财务质量 / 催化剂维度是否变化(买入决策与论点行的 pillars / risks 直核)

### 档位 2 · 红警示(回撤 -15% ~ -19.99%)

**触发动作**:
- 输出反方挑战:"回撤 15%+ · 论点是否真不成立?是不是在死扛?"
- **强制联动**:skill-61 反死扛 + skill-40 kill 核对
- 段判断:`cycle_phase` 是否已 `distribute`(第五类离场证据)

**反方核心问题**:
- 论点完全失败信号:基本面恶化 / 题材彻底退潮 / 主力资金净流出 / 板块崩
- 是不是用户锚定效应

### 档位 3 · 黑警示(回撤 -20% 以上)

**触发动作**:
- 输出反方挑战:"回撤 20%+ · 几乎确认论点失败 · 触发底仓 vs 清仓判断"
- **强制联动**:skill-61 反死扛 + skill-40 kill 核对;留底 vs 清仓推演作挑战素材(sell-strategy-comprehensive)· 议案与终态在持仓法庭段 A

**反方核心问题**:
- 论点是否完全死亡:kill 清单逐条核(不是「80% 概率」印象)
- 留底仓的合理性:财务质量与催化维度仍成立 + `cycle_phase` 不是 `distribute`;PG(`daily_quotes` 2024-01 ~ 2026-09 全市场):距 60 日高点回撤 ≤−30% 的票 t20 中位 +3.2% / 胜率 58.6% · t60 +3.5% / 55.7% · t60 再跌 >10% 只占 27.5%(n=325,913)—— **回撤本身不预示继续跌,结构破没破才是**;档案里系统 hold 决策 t5 已 <−10% 的 t20 胜率 15.1% · 中位 −15.9%(n=232)—— 结构已破的票才继续跌

## D8.2 · MCP 必查(反方版本)

```
mcp__china-invest-ledger-read__list_active_holdings()                       # 当前持仓 + 历史买入价
mcp__china-invest-china-market__get_realtime_quote_extended(["<CODE>"])                       # 当前价
mcp__china-invest-query-intraday__query_daily_quotes("<CODE>", limit=180)                 # 6m 历史 high
mcp__china-invest-china-market__get_cls_telegraph(keywords=["<CODE>"], hours=168)            # 突发利空
mcp__china-invest-china-market__get_lhb_detail("<CODE>", days=14)       # 资金流反转
mcp__china-invest-query-intraday__query_financial_statements("<CODE>", n_quarters=4)        # 财报恶化
mcp__china-invest-china-market__search_announcement("<CODE>", days=365) # 重大公告
mcp__china-invest-external-markets__get_china_macro()                              # 大盘 / 板块 beta
```

## D8.3 · 知识库引用(反方视角)

- `knowledge-base/companies/<code>/dossier.md`「Kill 底稿」段 / `dossier.yaml.kill_conditions` + PG `query_redflags(<CODE>)`(`profile.md` 的 risk_factors / red_flags 段已随档案家族退役)
- `knowledge-base/industries/<INDUSTRY>/profile.md` 中 cyclical_risks / lifecycle_decline
- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺 · 历史叙事退潮案例;`<THEME>/` 子目录不存在)

**KB 静态字段引用前必先 MCP 真验证**

**永久不引**:EMBA / 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确反方判断**:drawdown_alert 4 档之一(无警示 / -10% 一档 / -15% 二档 / -20% 三档 · 不允许"再看看")+ 触发的死扛偏见类型 + 反方挑战论点 yes/no + `cycle_phase_counter`(四态 · 依据 ≥2 条)
2. **反方证据**(写到读数说完为止):每条含回撤档 + 死扛偏见类型 + 数据(如"成本锚定:跌破成本价 [MCP:current_price vs entry]" / "沉没成本:已亏 −15% + thesis 已破 [MCP:query_financial_statements 反向]")+ 全市场同回撤桶 PG 对照(距 60 日高点 ≤−30% 桶 t60 +3.5% / 55.7%)与档案对照(hold 决策 t5 <−10% 的 t20 胜率 15.1%)
3. **反方证伪条件**:一句机器可判 · 量化 · 明确"什么数据出现就推翻死扛挑战 · 让继续持有合理"(如"30 天内 thesis 重新成立(业绩超预期 +30%+)+ 板块共振重启 + kill 零命中 + cycle_phase 回到 early_markup → 警示削弱 · 可继续持有")
4. **本方法特有的反方问题**:① 回撤是 from_high 还是 from_cost,取的是较大者吗?② 「浮亏 X%」有没有被写成理由 —— 理由只能是 kill 条件或 evidence_tag;③ 这只票是「回撤但结构没破」(全市场那类 t60 为正)还是「结构已破」(档案那类继续跌)?④ 治理 4 类查了没(任一命中 = 最强离场证据);⑤ 段 A 的终态写了吗,「再观察 1 周」不算

## -10/-15/-20% 3 档反方挑战 + 联动 Skill 38/61/63 通用方法论(2026-05-09 全审计 ship · P0 类 11 中国市场特色补全)

> 真核基础:3 档 max drawdown 触发 → 强制反方挑战 5 证据 → skill-61 反死扛 → skill-38 主决策类复核 → 综合决策

### 持仓真案例(若有 · 引用 KB)

**真案例引用**:LLM 真用本 Skill 时 · 必查 `knowledge-base/user_personal_decisions/{{stock_code}}_*/`(D8.3 强制引用 · 防 in-context 偏好微调污染)

**真核 -15% 档反方挑战通用流程**:

```
浮亏档位触发(-10/-15/-20%)
       ↓
Step 1: 计算 max drawdown(from_high vs from_cost · 取较大值)
       ↓
Step 2: 强制反方挑战 5 证据(disconfirming evidence)
   1️⃣ 催化预期反方(题材 / 摘帽 / 财报)
   2️⃣ 板块趋势反方(板块同期表现对照)
   3️⃣ 主力资金反方(5d 净流入/出 + LHB 头部游资席位)
   4️⃣ 治理黑天鹅反方(skill-42 联动 4 类)
   5️⃣ 历史回测反方(全市场同型决策真后视镜回测)
       ↓
Step 3: 强制联动 skill-61 反死扛(5 死扛偏见识别)+ skill-40 kill 核对
       ↓
Step 4: 段判断:`cycle_phase` + ≥2 条读数(派发段 = 第五类离场证据 `distribution`)
       ↓
Step 5: 输出挑战与证据(kill 命中 → 段 A 议案材料带 evidence_tag;零命中 → 维持理由落盘)· 仓位与终态归段 A
```

**真核教训通用**:
- 任何 -15% 档触发 = 必须反方挑战 + 反死扛 + 主决策类复核
- 不允许"凭感觉留仓等催化" · 必须按 5 反方证据动态评估
- skill-41 + skill-61 + skill-40 kill 核对 = 完整反死扛闭环

**真核数据来源**:用户真用 + KB `user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_*.md` + MCP 实时验证(R36 L9 数据淘汰窗口期 · DEC-054 钦定)

### 3 档反方挑战 hard-code 完整版

#### 档位 1 · 黄警示(回撤 -10% 至 -14.99%)

```
触发场景:
- 单股回撤 -10% 至 -14.99%
- 组合 max drawdown -10% 至 -14.99%

强制反方挑战 5 维度:
1️⃣ thesis 一致性反方:基本面是否变化(+财报变化 / 公告利空)
2️⃣ 估值偏离反方:估值是否偏高(PE 历史 80% 分位 → 估值膨胀盲点)
3️⃣ 板块趋势反方:板块是否退潮(theme-comprehensive 生命周期 · 涨停潮顶次日集体跌停)
4️⃣ 个股催化反方:催化剂是否兑现 / 延后
5️⃣ 流动性反方:流动性是否恶化(microstructure-comprehensive)

建议联动:
- skill-40 kill 核对一次
- 不强制用户决策 · 留观察 · 不强制反死扛
```

#### 档位 2 · 红警示(回撤 -15% 至 -19.99%)

```
触发场景:
- 单股回撤 -15% 至 -19.99%
- 组合 max drawdown -15% 至 -19.99%

强制反方挑战 5 维度 + 治理黑天鹅:
1-5 同档位 1
6️⃣ 治理黑天鹅反方:实控人 / 质押 / 财务 / 突发停牌(governance-risk-comprehensive)

强制联动:
- skill-61 反死扛(5 偏见识别)+ skill-40 kill 核对
- `devil-bias-comprehensive`(偏见检查 · 单路挑战)

强制用户写出"为什么还不砍"理由:
- 锚定 / 沉没成本 / 处置效应 / 过度乐观 / FOMO 反向
- 5 偏见识别 + kill 零命中 = 维持理由落盘(无信号 = 维持);命中 → 段 A 议案证据
```

#### 档位 3 · 黑警示(回撤 -20% 以上)

```
触发场景:
- 单股回撤 -20% 以上
- 组合 max drawdown -20% 以上

强制反方挑战 5 维度 + 治理黑天鹅 + 系统性风险:
1-6 同档位 2
7️⃣ 系统性风险反方:大盘 / 板块 / 行业系统性风险(quant-regime-comprehensive · regime 是背景不是闸 · 环境档只是顺势账的预算表(见规则 `env.gear_system_new_only`)· DEC-283)

强制联动:
- skill-61 反死扛 + skill-40 kill 核对
- sell-strategy-comprehensive 留底 vs 清仓推演(挑战素材)
- governance-risk-comprehensive 治理黑天鹅扫描

议案在持仓法庭段 A(本方法只给证据):
- kill 命中 → 议案带 evidence_tag + 数据;零命中 → 维持理由落盘
- 「再观察 1 周」不是终态(段 A 语言)· 留几成归段 A 与 AGENT_IDENTITY §5
```

### 治理黑天鹅触发档位升级铁律

任何档位下 · 治理黑天鹅 4 类命中 = 升级到下一档:

| 治理黑天鹅信号 | 升级 | 真核操作 |
|---|---|---|
| 实控人涉案 / 留置 | 黄 → 黑 | 治理 RED · 最强离场证据 · 段 A 终态 |
| 高质押 + 强平线 | 黄 → 红 | 强 kill 证据 · 段 A 议案 |
| 财务造假 / 立案 | 任何档 → 黑 | 治理 RED · 最强离场证据 · 段 A 终态 |
| 突发停牌 / 重组失败 | 任何档 → 红 | kill 证据 · 复牌日段 A 议案 |

**读法**:治理 RED(实控人减持 ≥30% / 业绩造假坐实 / 重大事故)= 最强离场证据并标 reason(AGENT_IDENTITY §5「红旗与治理」),不存在「等等看 / 抄底」;终态在段 A。旧「立即清仓 100% / ≥80% / ≥50%」动作档已剥。

## A 股回撤计算特殊性(T+1 + 涨跌停限制)

A 股回撤计算需考虑:
- T+1 限制:当日买入次日才能卖(影响快速止损)
- 主板 ±10% / 创业板科创板 ±20% / 北交所 ±30% 涨跌停限制(影响日内止损 · 主板 ST / *ST 2026-07-06 起 ±10%〔之前 ±5%〕· 未股改 S*ST / SST 仍 ±5% · 创 / 科 / 北 ST 同本板)
- 一字板限制:一字板封板 / 跌停板封板 = 当日无法卖出

```
回撤计算(2026-05-09 真核细化):
1️⃣ from_high:60d 高点累计回撤
2️⃣ from_cost:成本累计回撤
3️⃣ 实际可实现回撤(考虑涨跌停限制):
   - 跌停一字板:实际回撤 = 账面回撤(无法卖出)
   - 普通跌停:实际回撤 = 账面回撤(可挂跌停板卖)
   - 中阴跌:实际回撤 = 账面回撤
4️⃣ 取较大值作 max_drawdown
```

## 跟本 cluster 与其他 cluster 联动

- **skill-61 反死扛 / skill-40 kill 核对 / skill-62 反贪婪(对称)**(本 cluster)
- **devil-bias-comprehensive**(偏见检查 · 5 维 disconfirming evidence · 单路挑战)
- **governance-risk-comprehensive**(治理黑天鹅 4 类升级触发)
- **company-fundamentals-comprehensive**(管理层评估 · 减持烟雾弹)
- **governance-risk-comprehensive** skill-32(*ST / 重大违法退市 · DEC-287 L-6 迁入)
- **sell-strategy-comprehensive**:-20% 黑警示 → 留底 vs 清仓推演(挑战素材 · 议案在段 A)

## 工作流

### Phase 1: 数据收集 + 回撤计算
计算 drawdown_from_high + drawdown_from_cost · 取较大者

### Phase 2: 多档判断 + 反方论点
按 3 档触发逻辑

### Phase 3: 触发联动建议 + 决策档案附加

## 输出格式

```markdown
[Skill 41 资金曲线守护 · L1 实时 · 档位 X 反方挑战]

---
challenge:
  skill: skill-41-equity-curve-guard
  stock_code: "<示例代码>"
  
  drawdown_calculation:
    current_price: 18.50
    six_month_high: 24.80
    avg_cost: 22.00
    drawdown_from_high: -0.254
    drawdown_from_cost: -0.159
    max_drawdown_pct: -25.4
  
  alert_level: 3
  alert_emoji: "⚫"
  cycle_phase_counter: "unknown"  # 段写 distribute 只认本线线状态派发确认(DEC-312);依据:板块系统性回撤 −8% + 主力 5 日净流出(单子大小的资金流是意图读数之一,和价格 · 筹码一起读 · DEC-312;身份读数另读前瞻校准表)
  confidence: 8
  
  challenge_judgment: "论点完全失败"
  
  disconfirming_evidence:
    - "财务质量恶化 [MCP:china-invest-query-intraday.query_financial_statements@2026-04-29] 2025Q4 净利润 -1200 万"
    - "催化剂消失 [MCP:china-invest-china-market.search_announcement@2026-04-28] 摘帽公告未出"
    - "主力资金 5 日净流出 -3.5 亿 [MCP:china-invest-china-market.get_lhb_detail@2026-04-29]"
    - "板块系统性回撤 [MCP:china-invest-macro.get_china_macro@2026-04-29] 卫星通信 -8%"
    - "[PG:daily_quotes 2024-01~2026-09] 距 60 日高点 ≤−30% 桶 t60 中位 +3.5% / 胜率 55.7%(回撤本身不预示继续跌)· [HIST:decisions 2026] 系统 hold 决策 t5 已 <−10% 的 t20 胜率 15.1%(结构已破才继续跌)"
  
  challenge_falsification: "若 *ST 摘帽公告突然在 5 月底出来(<7d)+ 主力资金回流(连续 3 日净流入 >1 亿)+ 板块整体反转(卫星通信指数 7 日内 +5%+)→ 反方论点削弱 · 重新支持原买入论点 · 挑战整体撤回(证伪成立=挑战撤回,不残留减仓建议;'-25% 浮亏'本身不是卖出理由 · 反怯懦③/闸门 14)"
  
  recommended_skill_chain:
    - skill: skill-40 kill 核对
      priority: 1
      reason: "档位 3 黑警示 · 对照 holding_thesis 逐条核"
      action: forced
    - skill: skill-61-anti-stubborn
      priority: 2
      reason: "回撤 25%+ · 强制反死扛"
      action: forced
    - skill: sell-strategy-comprehensive 留底 vs 清仓推演
      priority: 3
      reason: "挑战素材 · 议案与终态在段 A"
      action: suggested
  
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG:holdings + actions + decisions
- 知识库:companies/<CODE>/risk_factors + industries/<INDUSTRY>/cyclical_risks
- 联动 Skill:38 / 61 / 63

## 真投资规则锚点

- **3 档 max drawdown**:-10% / -15% / -20% 真量化
- **取较大者**:from_high vs from_cost · 防"凭感觉算回撤"
- **不替决策**:挑战类输出反方挑战 + 触发联动 · 哲学层第 1 条
- **量化证伪**:必含具体数字 + 量化关键词
- **强制联动 Skill**:不允许"凭感觉死扛"

