# skill-81-bayesian-decision-update · 原 standalone 入口 · DEC-218 第 6 批(2026-09-05)并入 `devil-bias-comprehensive` reference

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 81 · 贝叶斯决策更新(posterior 留在概率域)

> 类型:决策类 · 判断材料(DEC-218 第 6e 批整份重写 · 贝叶斯方法论一字不减;旧「posterior → 信心换算表」「posterior 数值 → action 阈值表」早已随 DEC-163 删,本次再剥去旧闸与 EV 重算的去向)

## 一句话定位

> 市场结构先验(全市场同类形态的基率 · 证据包「板位基率」等 · 不用本系统自己的历史胜率)+ 新证据 → 贝叶斯后验;Annie Duke「决策思维」+ Bridgewater「持续概率更新」;防「锚定原 thesis 不更新」与「过度更新」双向陷阱。**posterior 留在概率域**:不换算回 1-10 信心、不出交易档位、不出仓位。三去向:① **对照卡面保本胜率** —— RR 只印卡面(DEC-218 D7),保本胜率 = 1/(1+RR);posterior < 保本胜率 = 这笔几何要求的胜率给不出,是一条天然的 disconfirming evidence;posterior 显著高于保本胜率 = 几何有裕度(买不买仍由白天执行官按三个机械事实 + 段位 + 五行判 · DEC-338 · 段位规则见 `phase.must_answer_not_gate`);② **`holding_thesis` kill 对照** —— 大幅削弱 / strong_against → 对照该持仓 kill 清单逐条核,命中 → 持仓法庭段 A 议案(`evidence_tag='thesis_falsified'`);③ **校准记录** —— prior / posterior 由调用 task 经 `record_decision` 落 `decisions.prior_confidence / posterior_confidence`,供复盘与防来回反转。另加一格:**新证据有没有改变 `cycle_phase`**(strong_against 只是卖出 / 拥挤读数,写 `distribute` 须引 ≥2 类本线线状态读数 · DEC-312;strong_for 不自动等于 `early_markup`)。

## 输入契约

- `original_decision_id`(必需):原决策档案 ID(`query_decisions` / `get_decision`)
- `new_evidence_text`(必需):新证据文本
- `new_evidence_source`(必需):MCP / WebSearch / KB / HIST / 朋友圈 / 大 V(后两类先过信息分类,似然上限 weak)

## 输出契约

- `prior`:先验概率(0-1 · 全市场结构基率优先 · 无合适基率 ⇒ 0.5 并标「无可信先验」· 🔴 不用本系统历史胜率 / `query_decision_prior`)
- `posterior`:后验概率(0-1 · 留在概率域)
- `prob_delta`:后验 − 先验,按幅度五档描述(大幅强化 / 轻微强化 / 不变 / 轻微削弱 / 大幅削弱)
- `evidence_strength_grade`:strong_for / weak_for / neutral / weak_against / strong_against
- `bayesian_calculation`:prior · likelihood_if_true · likelihood_if_false · evidence_pct · posterior
- `action_revision`:hold_original / strengthen / weaken / reverse(方向修正 · 不是交易档位)
- `cycle_phase_revision`:新证据后的段判断 + 依据 ≥2 条(不变则写「继承上轮」)
- `breakeven_check`:posterior vs 卡面保本胜率 1/(1+RR)(有 RR 才填;差值与结论一句)
- `falsification_update`:证伪条件 原 → 新
- `reasons` / `falsification` / `citations`

## 完整贝叶斯公式(方法 · 一字不减)

```python
# P(thesis | evidence) = P(evidence | thesis) × P(thesis) / P(evidence)

# 步骤 1 · 先验(prior)· 🔴 2026-10-07 DEC-272(用户拍板):判断类任务不用本系统自己的历史胜率当先验
#   (`query_decision_prior` / 分层胜率 / 实测赔率 —— 样本跨策略更替与缺陷期,同日量尺体检查出基准 / 起算点错)
#   ① 有全市场结构基率可对上本 thesis 的形态 ⇒ prior = 该基率(例:首板次日涨停率 17.5% · 证据包「板位基率」行 · 带样本口径)
#   ② 对不上任何结构基率 ⇒ prior = 0.5 并在输出标「无可信先验 · 只看证据方向」(不用 confidence / 10 循环论证)
prior = market_structural_base_rate if matched_structural else 0.5

# 步骤 2 · 似然(证据若 thesis 正确会出现的概率)· 5 类强度
likelihood_table = {"strong_for": 0.9, "weak_for": 0.7, "neutral": 0.5, "weak_against": 0.3, "strong_against": 0.1}
likelihood_if_thesis_true = likelihood_table[evidence_strength]

# 步骤 3 · 似然(若 thesis 错误)· 一般取互补,可按情境调整(strong_for 不代表 thesis 错时绝不出现)
likelihood_if_thesis_false = 1 - likelihood_if_thesis_true

# 步骤 4 · 证据基础概率(全概率)
evidence_pct = likelihood_if_thesis_true * prior + likelihood_if_thesis_false * (1 - prior)

# 步骤 5 · 后验
posterior = likelihood_if_thesis_true * prior / evidence_pct

# 步骤 6 · 留在概率域 · 三去向:保本胜率对照(卡面 RR)/ kill 对照 / 校准记录;不换算信心、不出档位
```

**先验口径(2026-10-07 DEC-272)**:先验只取全市场结构基率(证据包「板位基率」等 · 大样本 · 不随本系统换策略而变),对不上就 0.5;**不拿本系统历史胜率当先验** —— 那组数归周会评估系统用。

## 5 类证据强度评级

| 等级 | 似然 | 例子(thesis = 「买 X · 兑现窗内到目标位」) |
|---|---|---|
| **strong_for** | 0.9 | 业绩超预期 +50% / 政策原文级利好 / 点火后方向内最强票确认 |
| **weak_for** | 0.7 | 行业普遍上涨 / 板块轮动到位 |
| **neutral** | 0.5 | 大盘平淡 / 无新信息 |
| **weak_against** | 0.3 | 行业景气向下 / 回调 5% 但结构位未破 |
| **strong_against** | 0.1 | 治理黑天鹅 / 业绩雷 / 涨停潮顶次日线内集体跌停(本线派发确认 · DEC-312 · 线状态读数) |

资金流方向不单独构成 strong_for / strong_against(单子大小的资金流是意图读数之一,和价格 · 筹码一起读 · AGENT_IDENTITY §4 · DEC-312);资金身份读数(画像 / 20 日买方身份 / 龙虎榜强手席位)的似然读前瞻校准表 `forward_calibration_daily` 徽章(同类历史 T+5 超额 · n · t · 5 日尺度 · 先验不是闸 · DEC-289 P6),不按印象;大 V / 朋友圈来源似然上限 weak。

## 后验更新 5 种典型情景(概率域)

| 情景 | 先验 | 证据 | 后验 | 变化与去向 |
|---|---|---|---|---|
| 大幅强化 | 0.7 | strong_for | 0.95 | +0.25 · 对照卡面保本胜率;`cycle_phase` 另核(强化 ≠ 拉升早段) |
| 轻微强化 | 0.7 | weak_for | 0.85 | +0.15 |
| 不变 | 0.7 | neutral | 0.7 | 0 |
| 轻微削弱 | 0.7 | weak_against | 0.5 | −0.2 · 证伪条件加严 |
| 大幅削弱 | 0.7 | strong_against | 0.21 | −0.49 · kill 对照 + 持仓法庭段 A 议案(可能反转) |

**方向路由(不是交易档位)**:大幅强化 → `strengthen`(加不加仓由裁决庭裁);大幅削弱 → `weaken` + 强制 kill 清单逐条核;新证据实质证伪原 thesis(kill 命中)→ `reverse`(`evidence_tag='thesis_falsified'`);高后验(≥0.9)必配更严 falsification(防过度自信)。

## Annie Duke 4 维(《Thinking in Bets》)

| 维度 | 要点 | 例 |
|---|---|---|
| Decision quality vs Outcome quality | 好决策 ≠ 好结果 | 一笔好决策可能因运气亏 |
| Probabilistic thinking | 用概率不用确定性 | 「我 70% 觉得对」 |
| Update on evidence | 新证据 → 更新后验 | 反 thesis 的证据必须降后验 |
| Skill vs luck | 重复多次的成功才是技能 | 1 次成功不升 prior |

## 防贝叶斯偏见 4 大铁律(方法)

❌ 禁止:prior 凭感觉拉满(0.95)· 看到反方证据不更新 · posterior 在 0.3 ~ 0.7 来回跳 · 一次成功把 prior 拉到 0.9。
✅ 必做:prior 起点走真基率(现值四成上下)· 每次重大新证据必跑公式 · 同一票 30 天内 posterior 波动 <±0.15(超了先问是不是证据分级漂了)· 5+ 次同款成功才升 prior 起点。

## 案例(2026-09-05 PG 并排核 · 旧数字已订正)

**案例 1 · 某股 XXXXXX(方法示例 · 数字按 PG)**:旧文「入场 2024-Q3 prior 0.65 → 2024-12 AI 服务器订单实证 → posterior 0.89 → +61% 兑现」。PG `daily_quotes`:2024-09-30 40.16 → 2024-12-31 39.65(**−1.3%**,「+61% 兑现」在 2024-12 对不上);2024-09-30 → 2025-09-30 73.47(+83%);2025-04-01 → 12-31 +124%,EPS(TTM)+33%,PE(TTM)24.3 → 40.7。公式演示保留:P(E|thesis)=0.85 · P(E|¬thesis)=0.20 · prior 0.65 → posterior 0.89;结论「大幅强化 → strengthen,加仓由裁决庭裁」。教训:thesis 兑现的是 2025 年的业绩与估值双击,不是 2024-12 的订单新闻 —— 后验强化与「什么时候兑现」是两个问题(兑现两问归庭)。

**案例 2 · AI 概念股 thesis 死亡(匿名示例 · 无 PG 锚 · 待证)**:prior 0.50 · Q3 真实算力收入 < 预期 30% · P(E|thesis)=0.10 / P(E|¬thesis)=0.70 → posterior 0.13 → kill 对照命中 → `reverse` · 段 A 议案(`thesis_falsified`)。数字只作公式演示。

## 跟其他方法联动

| 方法 | 联动 |
|---|---|
| skill-38(机会评估)| thesis 来源;prior 走全市场结构基率(对不上 ⇒ 0.5),**不用综合分 / 信心换算 prior,也不用本系统历史胜率** |
| sell-strategy-comprehensive · position-health-comprehensive | 大幅削弱 / kill 命中 → 段 A 议案材料(`evidence_tag`) |
| skill-39(本 cluster)| 更新前必跑:反方证据进 P(E∣¬thesis) |
| skill-49(本 cluster)| 更新前必扫:防「凭感觉拉满 prior」与「锚定不更新」 |
| skill-84(本 cluster)| 反身性阶段切换 ≥3 信号 = 必触发一次更新 |

## 本方法的判断字段与反方问题

1. **明确判断**:`action_revision`(4 档)+ posterior(概率 · 三去向)+ `cycle_phase_revision`(四态 · 依据 ≥2 条或「继承上轮」)+ `breakeven_check`(有 RR 时)
2. **具体证据**:每条含 prior 来源(结构基率名称与样本口径,或「无可信先验 = 0.5」)+ 新证据数据(「Q1 净利 +35% [MCP:search_announcement@…]」)+ 似然估算(P(E|thesis) vs P(E|¬thesis))+ posterior 计算
3. **证伪条件**:一句机器可判 · 量化 · 明确「什么数据出现就推翻更新后的 posterior」(如「7 天内:业绩公告修正 +35% → +5% + 共识 EPS 下修 ≥2 家 + 结构位破 → posterior 跌破 0.3 · `reverse`」)
4. **本方法特有的反方问题**:① prior 是全市场结构基率还是自评 / 本系统历史胜率(后两者都不许)?② 这条「新证据」是新的,还是价格涨了以后回头找的?③ P(E|¬thesis) 有没有被压得太低(thesis 错时这条证据会不会照样出现)?④ posterior 变了,`cycle_phase` 变了吗 —— 强化的 thesis 也可能已在派发段;⑤ 30 天内这是第几次更新,方向一致吗?

## 工作流(Phase 1-4)

### Phase 1:读原档案
`get_decision(original_decision_id)` / `query_decisions`:原 thesis(reasons + falsification)、prior 来源、上次 posterior。

### Phase 2:证据分级 + 真核
5 类强度;新证据先 MCP 真核(`search_announcement` / `get_cls_telegraph` / `query_financial_statements` / `get_consensus_eps`;大盘 `get_china_macro`;题材 `get_theme_sentiment`),三源交叉。

### Phase 3:计算 + 三去向 + 段
公式 → posterior;对照卡面保本胜率(若有 RR);kill 对照(持仓);`cycle_phase_revision`。

### Phase 4:输出
主分析 → 反方(庭主会话的反向最强证据(DEC-316):后验是不是过度更新 / 锚定不更新)→ 综合;prior / posterior 交调用 task 经 `record_decision` 落库。

## 输出格式

```markdown
[Skill 81 · 贝叶斯更新]

---
bayes:
  original_decision_id: "<decision_id>"
  original_summary: "2026-04-15 buy <示例标的 · MCP 真核> · realize_basis=earnings_window · realize_window_td=8"
  new_evidence_text: "04-29 公告:Q1 净利扭亏 +500 万 · 订单同比 +80%"
  new_evidence_source: "MCP search_announcement + 巨潮原文"
  prior: 0.5         # 无可对上的全市场结构基率 ⇒ 0.5 · 标「无可信先验」(DEC-272)
  evidence_strength_grade: "strong_for"
  bayesian_calculation: {prior: 0.5, likelihood_if_thesis_true: 0.9, likelihood_if_thesis_false: 0.1, evidence_pct: 0.5, posterior: 0.9}
  posterior: 0.9
  prob_delta: "+0.40(大幅强化)"
  action_revision: "strengthen"
  cycle_phase_revision: "early_markup · 依据:距点火 3 td [PG:evidence_pack_daily@…];人气榜第 120 位未进 top 50 [PG:hot_rank_daily@…]"
  breakeven_check: "卡面 RR 1.8 → 保本胜率 0.357;posterior 0.872 高于保本胜率 0.52 · 几何有裕度(裁决归庭)"
  falsification_update:
    原: "若 5 月底前公告被否 / 财务造假传闻 → 段 A 议案"
    新: "若 5 月底前:① 扭亏被审计否定 + ② 共识 EPS 下修 ≥2 家 + ③ 结构位破(前低)→ posterior 降至 ≈0.32 · kill 对照 · reverse"
  reasons:
    - "Q1 扭亏 +500 万 = strong_for · 似然 0.9 [MCP:search_announcement@2026-04-29]"
    - "prior 0.5:本 thesis(业绩窗)对不上任何全市场结构基率 ⇒ 无可信先验(DEC-272 · 不用本系统历史胜率)"
    - "posterior 0.872 · 高后验 → falsification 加严(防过度自信)"
    - "cycle_phase 继续 early_markup(依据 2 条)· 不因强化自动升段"
  falsification: "若新证据被推翻(公告被否 / 造假)→ prior 0.9 + strong_against 0.1 → posterior 0.5 · kill 对照 → 段 A 议案(thesis_falsified)"
  citations: ["[MCP:search_announcement@2026-04-29]", "[HIST:decisions.id=<id>]", "[KB:mental-models/INDEX.md:贝叶斯更新]", "[PG:hot_rank_daily@…]"]
---

## 主分析(公式 + 5 类强度)
## 反方(庭主会话的反向最强证据(DEC-316):过度更新 / 锚定不更新)
## 综合
posterior 0.872(概率域)· strengthen · cycle_phase early_markup · 去向:保本胜率对照 / 校准记录;加不加仓由裁决庭裁,本方法不出仓位
```

## Dependencies

- MCP:`mcp__china-invest-ledger-read__*`(`query_decisions` / `get_decision` —— 🔴 `query_decision_prior` / `query_winrate_strata` 不作先验 · DEC-272)· `mcp__china-invest-china-market__*` · `mcp__china-invest-external-markets__*`
- PG:`decisions`(prior_confidence / posterior_confidence 由调用 task 经 `record_decision` 写入)
- 知识库:`mental-models/INDEX.md`(贝叶斯更新 · 双系统)· `companies/<CODE>/dossier.md`(只读)
- 联动:skill-39 / skill-49 / skill-84(本 cluster)· skill-38 · sell-strategy / position-health cluster
