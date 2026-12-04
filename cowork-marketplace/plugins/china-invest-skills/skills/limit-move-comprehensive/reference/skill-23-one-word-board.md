> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 23 · One-Word Board · 一字板分析

> 类型:数据类

> 本方法产出一字板的类型、封单极限与**打开条件**;打开条件写成观察腿条件建议(above / below · confirm · invalidate · valid_window)供裁决庭,挂不挂、挂哪种腿由庭裁;方法论(6 类分类 / 封单极限 / T 字板 / PG 样本)完整保留。
## 一句话定位

> 解析一字板封单极限 + T+1 打开概率结构(PG 全样本一字板 × 封单 / 流通 × 连板数)+ 接力难度 · 产出打开条件的观察腿条件建议供裁决庭 · 挂不挂单的裁决权在裁决庭 · 不在本方法。一字板的 T+1 收益属于昨天持有的人(gap 中位 +9.97% · 竞价买胜率 24.2%),本方法答的是「开板第 1 笔怎么看」,不是「接不接」。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `one_word_date`(可选):一字板日期(默认今日)

## 输出契约

- `one_word_at`:一字板时点(集合竞价撮合即封)
- `type`:6 类一字板分类
- `seal_extreme`:封单极限金额 + seal_pct_market_cap + expected_T1_open_pct
- `industry_resonance`:板块涨停股 + 主升阶段
- `historical_samples`:180 天 + 同行业 + 同类型样本胜率
- `leg_condition_suggest`:观察腿条件建议 `{type: above|below, value: <价位 · 0.01 元>, confirm: <承接确认>, invalidate: <失效>, valid_window: t+1_auction|session|today}` · 供裁决庭(挂不挂 / advisory 还是 executable 由庭裁)
- `grade`:strong / medium / observe / reject(封单结构 + 共振 + PG 同形状读数综合 · 结构评估 · 非入场裁决)
- `cycle_phase` + `cycle_phase_basis`(≥2 条读数 · 高位一字掉头是本票赔率读数,不单独定段 · DEC-312)
- `judgment_reason`
- `risk_signals`
- `citations`:4 类标签清单
- **不出 action**(只算结构 · 不做入场裁决)

## 一字板类型 hard-code

| 类型 | 描述 | T+1 表现 | 历史样本胜率提示(旧印象数 · 逐行待证;全样本一字板 T+1 涨停率 60.9% / 过夜胜率 79.5% / 竞价买胜率 24.2% · 6d PG;按类型分桶复算路径:`limit_list_daily` first_time = 竞价撮合时点(边界值见复算脚本)∧ open_times=0 × 公告类型)|
|---|---|---|---|
| **重大利好型一字板** | 突发并购 / 重组 / 政策落地 / 大订单 | 多板概率极高 | 历史 t1 +5% 胜率 70%+ · 多板可达 5-7 板 |
| **次新股一字板** | 上市后 N 日内自然换手不足 | 多板概率高 · 但易炸 | 历史 t1 +3-5% / 但首次开板大概率 -10%+ |
| **题材龙头一字板** | 主升期龙头一字 | 中等 · 取决于题材阶段 | 主升期 ≥5 板概率 50% / 分化期开板大概率 |
| **小盘股博弈一字** | 流通市值 <30 亿 / 游资抱团 | 高博弈性 | t1 高开 +3-5% 后炸板概率 60% |
| **ST 借壳一字** | ST 类 / 借壳预期 / 概念博弈 | 不可预测 | 历史样本散度极大 · 胜率难定 |
| **重大利空型一字跌停** | 退市风险 / 财务暴雷 / 被立案 | 多日跌停概率极高 | 历史 t5 -25%+ · 不建议持仓死扛 |

「历史样本胜率提示」列是方法印象,**待证**(类型标签不在 PG;复算路径:`limit_list_daily` 一字行 × 公告类型人工标注)。PG 能算的是一字板 × 封单 / 流通与 × 连板数:

| 一字板(竞价封 · 未开板 · 2024-01 ~ 2026-08) | n | T+1 涨停率 | 次日 gap 中位 | 过夜胜率 | 竞价买胜率 | T+1 跌停率 | t5 中位 |
|---|---|---|---|---|---|---|---|
| 封单 / 流通 >10% | 233 | 85.4% | +10.01% | 88.4% | 8.2% | 1.3% | +20.2% |
| 封单 / 流通 5-10% | 496 | 73.6% | +9.99% | 86.9% | 21.8% | 2.2% | +6.2% |
| 封单 / 流通 2-5% | 834 | 55.9% | +9.93% | 77.2% | 26.2% | 2.9% | +1.0% |
| 封单 / 流通 <2% | 374 | 40.1% | +5.87% | 69.5% | 33.2% | 3.7% | −0.9% |
| 第 1 板一字 | 679 | 47.3% | +9.05% | 77.6% | 28.6% | 1.5% | +2.1% |
| 第 2 板一字 | 578 | 63.8% | +9.97% | 78.9% | 21.3% | 1.7% | +4.2% |
| 第 3-4 板一字 | 511 | 69.7% | +9.98% | 80.0% | 22.5% | 4.9% | +0.5% |
| 第 5+ 板一字 | 172 | 78.5% | +10.00% | 87.2% | 21.5% | 4.1% | +5.9% |

读法:封单比越高、板位越高,明天越可能**还是一字**(买不到);跌停率随板位从 1.5% 升到 4-5%;一字掉头(连续一字转开板)是见顶强信号(本票赔率 / 拥挤读数 · 进仓位与止损、不单独定段;段写 `distribute` 只认本线线状态派发确认 · DEC-312)。

## 封单极限 hard-code

| 维度 | 极强 | 强 | 中 |
|---|---|---|---|
| 封单金额 / 流通市值 | >10% | 5-10% | 2-5% |
| 封单 / 当日预估成交 | ∞(零成交) | >100% | 50-100% |
| T+1 集合竞价 高开幅度提示 | +9-10%(预期一字) | +3-7%(预期高开 · 可能开板) | +0-3%(预期低开开板) |

## T+1 打开条件 → 观察腿条件建议(供裁决庭 · 不是挂单指令)

```
IF (一字板类型 ∈ [重大利好型 / 题材龙头-主升期]) AND (方向内)
   AND (封单 / 流通市值 > 5%)          # PG:5-10% 桶 T+1 涨停率 73.6% · >10% 85.4%
   AND (板块涨停股 ≥ 10 只)
THEN grade=strong · 观察腿条件建议:
     type=above · value=涨停价上沿区间(0.01 元精确 · 最终由裁决庭定)
     confirm=T+1 竞价撤单率 <30% + 开板第 1 笔大单买向 · invalidate=竞价低开 <−1% · valid_window=t+1_auction
     (挂不挂 / advisory 还是 executable / 买多大 全由裁决庭裁;能不能买的三个机械事实 + 段位 庭核)

ELSE IF (一字板类型 ∈ [次新股 / 小盘博弈] OR 封单 / 流通市值 < 2%)
THEN grade=observe · 只写打开条件(<2% 桶 T+1 涨停率 40.1% · 开板概率高)

ELSE IF (一字板类型 = 重大利空型一字跌停)
THEN grade=reject · 不产买入侧建议;
     持仓侧 = 离场证据(重大利空 ⇒ kill 核对 / 逻辑证伪 · 一字跌停 T+1 再跌停率 34.3% · 过夜胜率 24.8%)交执行官按持仓剧本 + 持仓法庭段 A · 卖出裁决不在本方法(利空一字不是派发判据 · 段 `distribute` 只认本线线状态派发确认 · DEC-312)
```

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])                        # 一字板实时盘口
- mcp__china-invest-china-market__get_board_trade(date=today)            # 全市场一字板池
- mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=180)                  # 180 天历史(本股一字板记录)
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)       # 板块涨停股
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])  # 涨停精确价 + 量比
- mcp__china-invest-china-market__get_auction_snapshot(<CODE>)           # 集合竞价
```

## D8.3 · 知识库强制引用

至少引用:
- PG `query_limit_list_daily(stock_code, limit_status='U')`(`first_time` 为竞价时刻且 `open_times`=0 = 一字;KB 公司档只有 dossier.md / dossier.yaml,无一字板记录字段)
- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺 · 题材一字板样本;`<theme>/` 子目录不存在)
- `knowledge-base/data_freshness_windows.md`

**永久不引**:
- ❌ EMBA 课件
- ❌ 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## T 字板 3 细分 + T+1 读数(2026-09-05 PG 复算 · 旧文封单比档「40-60% / 20-30% / <15%」与胜率表已订正)

### A · T 字板(竞价封 · 盘中开过板 · 收涨停)× 封单 / 流通市值

| 类型 | 封单 / 流通市值 | n | T+1 涨停率 | 次日 gap 中位 | 过夜胜率 | T+1 跌停率 | t5 中位 |
|---|---|---|---|---|---|---|---|
| **强 T 字板** | >5% | 27 | 43-50% | +4~7% | 61-75% | 0-9% | 小样本 · 待扩 |
| **中 T 字板** | 2-5% | 208 | 37.5% | +2.58% | 59.6% | 7.2% | −3.3% |
| **弱 / 烂 T 字板** | <2% | 715 | 22.2% | 0.00% | 48.0% | **11.9%** | **−6.1%** |
| 全部 T 字板 | — | 950 | 26.2% | +0.02% | 50.9% | 10.7% | −5.7% |

旧文的「40-60% / 20-30% / <15%」封单比档在 PG 里几乎不存在(>10% 只有 4 笔);T 字板整体 T+1 跌停率 10.7% 是所有涨停形状里最高,**它是分歧板不是趋势板**。

→ **真信号**:T 字板分类 = 接力胜率核心 · 不允许"看见 T 字就追"

### B · T+1 接力胜率分级(**待证** · 板块 × 龙头 / 跟风拆分未算)

旧文「强 T 字 + 主线龙头 70-80% / 烂 T 字 20-30%」等九格无 PG 支持,整表标待证;复算路径:上表 × `limit_cpt_daily` 概念涨停家数(主线 / 跟风)× 板块代码首位(主板 / 创业 / 科创)。在拆分算出前,只引上表 A 的四行。

### C · 6 类一字板真核

| 类型 | 真信号 | 真应对 |
|---|---|---|
| **重大利好一字板** | 公告 / 政策利好 + 一字封死 | T+1 高开但谨慎 |
| **次新股一字板** | IPO 后涨幅有限 | T+1 高开 + 题材发酵 |
| **题材龙头一字板** | 主线龙头连板 | T+1 看主线持续性 |
| **小盘博弈一字板** | 流通 < 50 亿 + 题材炒作 | T+1 易炸 · 谨慎 |
| **ST 借壳 / 重组一字板** | 摘帽 / 重组预期 | T+1 看政策落地 |
| **重大利空跌停一字** | 业绩雷 / 治理黑天鹅 | 必避 · 多日跌停 |

### D · 真案例(防回归)

❌ **不允许引用**:
- "腾茂科技 +115% 出货"(❌ Agent 编造)
- "2025-09 黄昏星"(❌ 编造)
- 任何具体日期 T 字板凭感觉数字

✅ **真核方法**:
- 每个 T 字板必查 MCP `get_realtime_quote_extended` 真核封单 / 流通市值
- 跟历史同类 T 字板 t1-t5 表现对照
- 跟 skill-100 T+1 接力策略联动

## 本方法的判断字段与反方问题

1. **明确判断**:one_word_signal 6 类之一(一字涨停 / 一字跌停 / 一字开板 / 一字 T 字 / 假一字 / 极强一字)+ 观察腿条件建议(above / below + confirm + invalidate + valid_window)+ `grade`(strong / medium / observe / reject)+ 接力难度档(高 / 中 / 低 / 不可)+ `cycle_phase` 四态 + PG 同形状对照
2. **具体证据**:每条含一字板具体数据(如「一字涨停:竞价封 + 全天未开 [PG:limit_list_daily]」/「封单 5 亿 / 流通市值 3% = 2-5% 桶 · T+1 涨停率 55.9% · 竞价买胜率 26.2%」/「成交 5,000 万 / 流通 1.2% = 真一字(<2% 健康)」/「集合竞价撤单率 <30% = confirm 成立 [MCP:get_auction_cancel_rate]」)+ 板块同步性
3. **证伪条件**:一句机器可判 · 量化 · 明确「什么数据出现就推翻 one_word_signal / grade」(如「次日竞价:撤单率 >60%(假一字)+ 中小单占比 >60% + 同板块涨停股 <3 + 主力 开盘首 5 分钟 净流出 1 亿 → grade 降 observe / reject,观察腿条件建议撤回」)
4. **本方法特有的反方问题**:① 明天大概率还是一字 —— 我答的是「买得到吗」还是「会不会涨停」?② 它第几板了:一字 × 5+ 板 T+1 涨停率 78.5%,但跌停率 4.1%、掉头就是见顶;③ 它在不在 active 方向内?④ 封单大是主力坚定,还是成交近零造成的假高封成比?

## 工作流(Phase 1-2)

### Phase 1: 实时数据
MCP 拉一字板实时 + 全市场一字板池 + 180 天样本 + 板块涨停。

### Phase 2: 类型判定 + 打开条件 → 观察腿条件建议
按 6 类一字板分类 + PG 同形状对照 + 打开条件逻辑(上节)产出 leg_condition_suggest + grade + cycle_phase → 输出(供裁决庭 · 不做挂单裁决)。

## 输出格式

```markdown
[Skill 23 One-Word Board · L1 实时 + L4 历史 · 打开条件 → 观察腿条件建议]

---
one_word_board:
  stock_code: "<示例代码>"
  stock_name: "<*ST 示例标的>"
  one_word_at: "2026-04-29T09:25:01"             # 集合竞价直接封板
  type: theme_leader_main_rally        # major_news / new_listed / theme_leader_main_rally / theme_leader_diff / small_cap_play / st_shell / one_word_limit_down

  seal_extreme:
    seal_amount_yuan: 580_000_000
    seal_pct_market_cap: 6.8           # 5-10% 强
    expected_T1_open_pct: "+5% to +7%"

  industry_resonance:
    industry_limit_up_count: 12
    industry_main_rally_stage: 4_differentiation

  historical_samples:                  # 180 天 · 同行业 + 同类型(本股)
    sample_count: 28
    t1_win_rate: 0.64                  # 同类型 t1 多板概率 64%(小样本 · 附注)
    t1_open_then_close_low_pct: 0.21   # 开板回落概率 21%
  pg_reference: "一字 · 封单/流通 5-10% 桶:T+1 涨停率 73.6% · gap 中位 +9.99% · 竞价买胜率 21.8% [PG:limit_list_daily×daily_quotes 2024-01~2026-08 n=496]"

  cycle_phase: unknown                 # 线分歧 ⇒ 票级默认 unknown;人气 / 融资是拥挤读数(进仓位与止损 · 不定段);段写 distribute 只认本线线状态(DEC-312)
  cycle_phase_basis: ["题材分化期 · 板块涨停 12 只但龙头连板 5 [PG:limit_cpt_daily]", "人气榜前 10 · 融资 5 日 +18% [PG:hot_rank_daily / margin_detail_daily]"]

  leg_condition_suggest:               # 供裁决庭 · 挂不挂 / 哪种腿由庭裁
    type: above
    value: 19.48                       # 价位建议(涨停价 +5% 区间上沿 · 0.01 元精确 · 最终由裁决庭定)
    confirm: "T+1 竞价撤单率 <30% + 开板第 1 笔大单买向 ≥3000 万"
    invalidate: "竞价低开 <−1% 或 早盘炸板 ≥3 次"
    valid_window: "t+1_auction"
  grade: observe                       # strong / medium / observe / reject(结构评估 · 非入场裁决;线分歧 + 拥挤读数极端 → 不进 strong)
  judgment_reason: "封单 6.8% 强 · 板块涨停 12 只共振 · 但题材分化期 + 高位一字 → cycle_phase unknown(拥挤读数照印 · 派发看本线线状态)· 只写打开条件(挂单裁决权在裁决庭)"

  precise_prices:
    limit_up_price: 18.55              # 涨停精确价(`get_realtime_quote_extended` 的 `limit_up` · iFinD 实时)
    quantity_ratio: 0.0                # 一字封死 · 量比为 0

  risk_signals:
    - "板块进入分化阶段 · 龙头继续 / 跟风分化 · T+1 高开后接力压力大"
    - "[KB:knowledge-base/narrative-cases/2024_商业航天_减肥药.md] 类似主升分化期一字板 · 21% 高开后回落"

  falsification: "若 T+1 集合竞价低开 ≥ 2%(跟预期高开背离)/ T+1 早盘炸板 ≥ 3 次(强势判定崩)/ 板块涨停股 T+1 从 12 减到 < 7(共振瓦解)→ grade 降 reject · 观察腿条件建议撤回;持仓侧写卖出读数交段 A(派发只认本线线状态 · DEC-312)"

  citations:
    - "[MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29T09:25]"
    - "[MCP:china-invest-china-market.get_board_trade@2026-04-29T09:25]"
    - "[MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29T09:25]"
    - "[PG:limit_list_daily stock_code=<示例代码> limit_status=U]"
    - "[HIST:decisions one_word_chase 28]"

---

## 一字板类型:题材龙头-分化期 · 封单 6.8% 强 · grade observe · cycle_phase unknown · 打开条件建议 above 19.48 / t+1_auction
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 读口:`query_limit_list_daily` / `query_daily_quotes` / `query_limit_cpt_daily` / `query_decisions`
- 知识库:companies/ + narrative-cases/

## 真投资规则锚点

- **一字板 6 类分类先于 T+1 判定** · 重大利空一字跌停永远 NO
- **封单 / 流通市值 > 5%** = 强一字 · 多板概率高
- **板块涨停股 ≥ 10 只** = 板块共振 · 一字接力健康
- **次新股 + 小盘博弈** = 易炸警示 · 高开追入风险大
- **涨停精确价** = 观察腿条件建议的 above / below 价位(0.01 元 · 挂单裁决在裁决庭)
- **PG 同形状读数摆在旁边**(封单 / 流通桶 × 连板数桶)· 本股 180 天样本 <10 只只入附注
- **本方法产出 = 打开条件 + grade + cycle_phase,不是入场裁决**(能不能买 / 买多大 / 谁更好归裁决庭)

