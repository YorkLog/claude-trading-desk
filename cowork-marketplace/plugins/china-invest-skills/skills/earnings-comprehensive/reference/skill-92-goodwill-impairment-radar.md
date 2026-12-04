> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 92 · 商誉减值预警

> 类型:挑战类 · 数据支持(商誉暗雷预警 · 不出 action;机械面 = `redflag_daily` 的 `goodwill` 硬红旗,本方法是它背后的 LLM 读法 + 另外 4 个信号)

## 一句话定位

> 5 警示信号扫描 + 财务暗雷防御 · 历史商誉减值案例对照 · 给"避雷"反方挑战 · 不出 action。**机械红旗档位(`redflag_daily._flag_goodwill` · 2026-09-05 核)**:商誉 / 净资产 ≥100% 或资不抵债 = hard(买入侧怎么处理见规则 `redflag.hard_no_bet` · AGENT_IDENTITY §4);50~100% 默认 hard 带降档通道(OCF > 净利 ∧ 负债率 <50% ∧ 三年无大额减值 → advisory;`goodwill` 历史仅 2025Q4 起,数据不足不降档);30~50% = advisory(上桌必答,推翻附反证);<30% = pass;无财报行 = no_data(hard)。本方法不重做这条闸,只把 30% 以上的票读深。

## 输入契约

- `stock_code`(必需)
- `evaluation_window`(可选 · 默认 365d)

## 输出契约

- `impairment_risk_grade`:low / medium / high / extreme(4 档)
- `confidence`:1-10
- `5_warning_signals`:5 警示信号触发清单
- `goodwill_to_equity_ratio`:商誉 / 净资产 比例
- `acquisition_premium`:历史收购溢价倍数
- `earnings_commitment_status`:业绩对赌期完成度
- `industry_lifecycle`:被收购标的所在行业 lifecycle
- `insider_selling_pattern`:实控人 / 高管减持模式
- `historical_similar_cases`:同类商誉雷案例对照
- `disconfirming_evidence`:5 警示证据
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻)
- `citations`:4 类标签
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**

## 5 警示信号 hard-code

### 信号 1 · 商誉 / 净资产 >30%(高商誉风险)
- **数据**:`get_balance_sheet` goodwill / total_equity
- **阈值**(与机械红旗对齐):
  - <10%:正常
  - 10-30%:中等(pass)
  - 30-50%:高风险(advisory)
  - 50-100%:极端(旗表照标严重度 · 买入时是必答读数,不拦 · `redflag.hard_no_bet`)
  - ≥100%:同上(必答读数);**资不抵债(净资产 ≤0 · `basis=insolvent`)**归退市 / ST 那一面,是走不掉类硬旗(`src/db/redflag_gate.py:7`)
- **PG 分布**(`financial_statements` 最新报告期 · 候选池宇宙 · 2026-09-05):n=2,860 有商誉科目的票:>10% 548(19.2%)· >30% 137(4.8%)· >50% 60(2.1%)· 中位 1.73% · p90 18.3%(2025-04 起入库 · 候选池宇宙)—— 30% 以上是全市场约 5% 的票,advisory 档上桌必答

### 信号 2 · 收购溢价 >5x(收购时高估)
- **数据**:历史收购公告 + 标的净资产 + 收购价
- **阈值**:
  - <2x:正常
  - 2-5x:中等
  - 5-10x:高风险
  - >10x:极端(明显高估)

### 信号 3 · 业绩对赌期未达标
- **数据**:`search_announcement` 业绩对赌完成情况公告
- **状态**:
  - 在对赌期 + 累计完成 ≥100%:安全
  - 在对赌期 + 累计完成 80-100%:警示
  - 在对赌期 + 累计完成 <80%:高风险
  - 对赌期已结束 + 业绩跳水:极端(典型商誉雷场景)

### 信号 4 · 行业景气向下(被收购标的所在行业)
- **数据**:`knowledge-base/industries/<acquired_industry>/profile.md` lifecycle_stage
- **风险**:阶段 5 / 6 衰退 / 死亡 → 商誉减值概率上升(「+30%」是印象数 · 待证;翻成主力周期段 = 被收购标的所在方向已 `distribute`)

### 信号 5 · 实控人减持(信息不对称的关键信号)
- **数据**:`get_insider_trades` + `get_share_pledge_status` + `get_actual_controller`
- **阈值**:
  - 12 个月 0 减持:安全
  - 6 个月减持 ≤2%:警示
  - 6 个月减持 2-5%:高风险
  - 6 个月减持 >5% / 高比例质押 / 实控人涉案:极端

## 4 档商誉减值风险

```
任 1 信号 extreme → impairment_risk_grade = extreme
任 2 信号 high+ → high
任 1 信号 high+ + 任 1 medium+ → high
任 1 信号 high → medium
0 信号 high+ → low
```

## D8.2 · MCP 反向数据

```
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='balance', periods=4)        # 商誉 / 净资产
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=8)    # 业绩对赌跟踪
- mcp__china-invest-china-market__search_announcement(<CODE>, days=730)  # 历史收购 + 业绩对赌公告
- mcp__china-invest-china-market__get_insider_trades(<CODE>)          # 实控人减持
- mcp__china-invest-china-market__get_share_pledge_status(<CODE>)     # 质押
- mcp__china-invest-china-market__get_actual_controller(<CODE>)       # 实控人状态
```

## D8.3 · 知识库引用

- `knowledge-base/companies/<CODE>/dossier.md`:L3 治理维 / Kill 底稿(2026-09-05 核:77 / 88 目录是 `dossier.md`,不是 `profile.md`)
- `knowledge-base/historical-traps/2024-2026/`(2026-09-05 核:目前只有 GDP / 北向两个宏观陷阱 + `ariston_28_analogs`,**没有商誉雷案例**;本文引的暴风 / 神雾 / 海伦哲三例来自训练数据,引用前 WebSearch 核)
- `knowledge-base/industries/<acquired_industry>/profile.md`

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`impairment_risk_grade` 4 档(不允许"也许")+ 5 信号各档(带数据来源)+ 机械红旗现值(`redflag_daily` 的 `goodwill` 行:state / severity / ratio)+ `cycle_phase`(被收购标的所在方向的段,若可判)。
- **理由与证伪**:理由每条命中信号的具体数据(商誉 / 净资产 % · 收购溢价倍数 · 对赌完成度 · 行业 lifecycle · 实控人减持 %);证伪写「什么数据出现就撤回警示」(一句机器可判,如对赌超额完成 + 减持停止并增持 + 年报商誉测试 0 减值);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 商誉高但 OCF > 净利 且负债率低,是不是爱尔眼科型「并购滚雪球但现金流真实」(机械红旗为此设了降档通道)?② 对赌「累计完成 75%」是节奏问题还是标的失速 —— 分季度看;③ 实控人减持的原因(偿还贷款 / 个人资金)与规模 %,别把 1% 员工持股平台减持读成大股东出逃(江波龙例 · skill-14)。

## 输出格式

```markdown
[Skill 92 · L5 + L7 · 商誉减值预警]

---
challenge:
  skill: skill-92-goodwill-impairment-radar
  stock_code: "300XXX"
  evaluation_window: "365d"

  impairment_risk_grade: "high"
  confidence: 8

  5_warning_signals:
    商誉_to_equity: {ratio: 45, grade: "高"}
    收购溢价: {multiple: 7x, grade: "高"}
    业绩对赌: {completion: 75, grade: "高"}
    行业景气: {lifecycle: "阶段 5 退潮", grade: "高"}
    实控人减持: {6m_pct: 3.5, grade: "中"}
    high_count: 4
    extreme_count: 0

  goodwill_to_equity_ratio: 45    # 商誉 18 亿 / 净资产 40 亿
  acquisition_premium: 7    # 收购 12 亿 vs 标的净资产 1.7 亿
  earnings_commitment_status: "对赌 3 年累计 75% · 第 4 年压力大"
  industry_lifecycle: "被收购 SaaS 标的 · 阶段 5 退潮"
  insider_selling_pattern: "6 个月减持 3.5% + 高管 2 人减持"

  historical_similar_cases:   # 示例格式 · 三例出自训练数据 · 暴风集团 2018 年报联网核:归母净利 −10.9 亿 · 商誉账面 1.62 亿 · 减值准备 2,727 万 · 保留意见 —— 「商誉减值 65 亿」不成立;神雾环保 / 海伦哲两例未核,引用前 WebSearch
    - {case: "2018 暴风集团商誉减值 65 亿", pattern: "类似 7x 收购溢价 + 对赌跳水", outcome: "股价 -90%", verified: false}
    - {case: "2019 神雾环保 70 亿减值", pattern: "类似 4 信号", outcome: "退市", verified: false}
    - {case: "2020 海伦哲 12 亿减值", pattern: "类似 3 信号", outcome: "股价 -50% / 持续 2 年", verified: false}

  disconfirming_evidence:
    - "[MCP:get_balance_sheet] 商誉 / 净资产 45% = 高风险"
    - "[MCP:search_announcement 730d] 收购溢价 7x · 标的当时净资产 1.7 亿 vs 收购 12 亿"
    - "[MCP:get_financial_metrics] 业绩对赌累计 75% · 第 4 年压力极大"
    - "[KB:industries/] 阶段 5 退潮 · 被收购标的所在行业景气下行"
    - "[MCP:get_insider_trades] 6 个月实控人 + 高管减持 3.5% = 内部信息不对称信号"

  falsification: "若 6 个月内出现:① 业绩对赌第 4 年超预期完成 +20% + ② 实控人停止减持 + 增持 + ③ 行业景气拐点向上(政策催化)+ ④ 商誉测试通过(年报商誉减值 0)→ impairment_risk_grade 修正为 low / medium · 警示削弱"

  citations:
    - "[MCP:get_balance_sheet 4 季度]"
    - "[MCP:search_announcement 730d 收购公告]"
    - "[MCP:get_financial_metrics 8 季度]"
    - "[MCP:get_insider_trades]"
    - "[MCP:get_share_pledge_status]"
    - "[KB:companies/]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## 商誉读数(供裁决庭红旗门 / 段 A / 反向最强证据)

**high 档**(4/5 警示触发):
- 商誉 45%(机械红旗 advisory 档 · 上桌必答)+ 收购溢价 7x + 业绩对赌压力 + 行业 5 阶段退潮
- 实控人 6m 减持 3.5% = 信息不对称读数(看原因与规模 %)
- **去向**:候选票 → 段 B 红旗门(advisory / hard 各怎么处理见 AGENT_IDENTITY §4);持仓 → kill 核对(`fundamental_kill` / 治理)· 段 A 出终态;不出减仓比例、不写「不建议持仓」

---
```

## Dependencies + 真投资规则锚点

- 不出 action · 只挑战
- 5 警示信号 hard-code · 不允许凭感觉判
- 实控人减持 = 信息不对称的读数(规模 % / 原因 / 与利好同窗 · 减持烟雾弹 5 类见 sell-strategy skill-59)
- 机械红旗管「能不能买」(规则见 AGENT_IDENTITY §4),本方法管「读多深」;两者都不裁持仓终态(段 A)
- 不识别个人状态 · 永久禁止
