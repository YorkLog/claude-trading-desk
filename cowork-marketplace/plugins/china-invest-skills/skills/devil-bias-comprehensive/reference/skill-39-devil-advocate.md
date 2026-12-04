> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 39 · 魔鬼代言人

> 类型:挑战类

## 一句话定位

> "A judgment that nothing could disprove is not a judgment" — 对当前判断主动找 disconfirming evidence · 跟主分析的核心假设直接对抗 · 输出反方核心论点 + 反方证据 + 反方证伪 + 反方置信度。**不出 action**(只供决策类综合)。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `main_analysis_output`(必需):主分析输出(决策类 Skill 的评分 + reasons + falsification + action_type)

## 输出契约

- `challenge_judgment`:论点不成立 / 论点削弱但仍成立 / 论点完全成立但短期价格波动(3 档)
- `challenge_confidence`:1-10 整数(反方论点强度)
- `main_analysis_core_assumptions`:列出主分析的 3-5 个核心假设
- `disconfirming_evidence`:disconfirming evidence(每条同一行带来源标签 · 写到读数说完为止)
- `cycle_phase_counter`:反方对主力周期段的读数(四态 · 依据 ≥2 条 · 与主分析的段并排;答不出写 `unknown`)
- `challenge_falsification`:一句机器可判 · 明确"什么数据出现就推翻反方判断 · 让原论点重新成立"
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(挑战类只挑战 · 不替决策类决定 buy/sell)

## D8.2 · 反向数据强制查(挑战类版本 · 4 步必走)

```
Step 1: CHECK MAIN ANALYSIS POSITIONING
  - 读 main_analysis_output(决策类 Skill 的 reasons / confidence / target_prices)
  - 标识主分析的核心假设(可能 3-5 个 · 如"摘帽预期" / "题材主升" / "财务反转")

Step 2: SEARCH FOR DISCONFIRMING DATA(主动找推翻每个核心假设的反方证据 · MCP 真名调用):
  对每个核心假设 · 查 MCP 反向数据:
  - "摘帽预期" → 查公告平台是否有相关公告 / 业绩预告负面 / 监管警示
  - "题材主升" → 查题材近 7d 资金流 / 龙头连板梯队 / 板块涨跌停比例
  - "财务反转" → 查近 4 季财报趋势 / 应收账款 / 现金流恶化

  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<CODE>], hours=168)              # 找反向新闻
  - mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=14)          # 找资金流反向
  - mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=4)           # 反向财务证据
  - mcp__china-invest-china-market__search_announcement(<CODE>, days=365)    # 反向公告
  - mcp__china-invest-external-markets__get_china_macro()                               # 板块系统性反向
  - mcp__china-invest-china-market__get_consensus_eps(<CODE>)                # 共识 EPS 30 天下调
  - mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)    # 评级跨级跳变下调

  # 治理黑天鹅反方查询(必含):
  - mcp__china-invest-china-market__get_actual_controller(<CODE>)             # 实控人涉案 / 留置
  - mcp__china-invest-china-market__get_share_pledge_status(<CODE>)           # 股份冻结 / 高比例质押
  - mcp__china-invest-china-market__get_block_trade_history(<CODE>, days=90)  # 大宗交易反向解读

Step 3: VERIFY THE DATE(反方证据时间戳必须最近)

Step 4: CHECK CROSS-REFERENCE(三源都指向反方 → 反方论点强 / 三源矛盾 → 反方弱)
```

MCP 调用失败处理(软失败):
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · 反方挑战仅依靠主分析输入 + 知识库 + 历史决策 · 反方置信度降一档"
- 不允许"凭感觉反对"

## D8.3 · 知识库强制引用(反方视角)

重点引用反方视角文件:
- `knowledge-base/companies/<CODE>/dossier.md`(只读) 中风险 / 红旗 / 历史失败段
- `knowledge-base/industries/<INDUSTRY>/profile.md` 中 cyclical_risks / lifecycle_decline / past_bubbles 段
- `knowledge-base/narrative-cases/<THEME>/` 历史叙事死亡案例(反方查同类故事死了几个)
- `knowledge-base/data_freshness_windows.md`(L9 政策窗口期失效警示)
- `knowledge-base/consensus-tracking/<CODE>/history.md`(共识反转 5 模式 · 顶部信号)
- `knowledge-base/mental-models/`(反方思维模型 · 第二层思维 · 逆向思维)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确反方判断**:论点不成立 / 论点削弱但仍成立 / 论点完全成立但短期价格波动(3 档 · 不允许"也许")+ `cycle_phase_counter`(四态 · 依据 ≥2 条)
2. **反方证据**(写到读数说完为止):每条 disconfirming evidence + 数据来源 + 同形状 PG 对照(表源 + 窗口 + n)
3. **反方证伪条件**:一句机器可判 · 明确"什么数据出现就推翻反方判断 · 让原论点重新成立"
4. **本方法特有的反方问题**:① 主分析的核心假设里哪一条是「价格涨了以后回头找的」?② 5 维里最强的那一维,它的数据是同源同窗口的吗(资金流跨 vendor 不可比)?③ 这只票在人气榜 / 涨幅桶的哪一桶,同桶 t20 是多少?④ 治理 6 项查过没有(任一命中 = 反方 high)?⑤ 反方自己的证伪条件写清了吗 —— 反方不许变成怯懦帮凶,「可能回调」不是论点

## disconfirming evidence 5 维度 + 反方挑战置信度调整(2026-05-09 全审计 ship · P0 类 11 中国市场特色补全)

> 真核基础:WebSearch 真核 ✅ wait_catalyst v2 真用 30 分钟内二次 FOMO 反方挑战 + 商业航天 14 股集体跌停 + 50 亿伪市值反方真核
> ⚠️ **持仓真案例已迁 KB**(2026-05-09 P0-3 标签生态清洗 ship · 防 in-context 偏好微调污染)· 详见 `knowledge-base/user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_*.md`

### 5 维度 disconfirming evidence 系统化挑战

任何主分析输出 · 必从 5 个维度找推翻证据:

| 维度 | 反方挑战重点 | 真核数据源 |
|---|---|---|
| **1 量价配合反方** | 主分析说"涨" → 反方查"是不是真涨 · 量价是否健康 · 板上换手率是否过高"(「>15% 炸板风险」待证;PG 可引:开板 ≥4 次的涨停 T+1 跌停率 6.0% vs 0 次 1.5% · limit-move 批) | get_realtime_data + get_stock_intraday + `query_limit_list_daily` |
| **2 资金流反方** | 主分析说"主力流入" → 反方查"是不是高位接力 · 净流入是否伴随大单卖出对冲 · LHB 是否头部游资买入" | get_main_capital_flow + get_lhb_detail |
| **3 题材生命周期反方** | 主分析说"题材主升" → 反方查"是不是涨停潮顶(商业航天 2026-01-12 52 只 → 01-13 33 只跌停)· 板块涨停股是否在下滑 · 人气榜是否进前列(进 top 10 首日 t20 −14.0% / 25.5% · n=248)" | theme-comprehensive 生命周期 + macro-info-comprehensive 替代数据与 skill-88 散户情绪(DEC-287 L-6 迁入)+ `query_hot_rank` |
| **4 估值膨胀反方** | 主分析说"估值合理" → 反方查"估值膨胀贡献 vs 业绩贡献占比 · PE 消化年限是否过长" | get_consensus_eps + 估值拆解 |
| **5 治理反方** | 主分析说"基本面好" → 反方查"实控人 / 高管减持 + 高比例质押 + 大宗交易出货" | company-fundamentals-comprehensive 管理层 + governance-risk-comprehensive 黑天鹅 / 大宗 |

**强度读法(方法约定)**:5 维度里 ≥3 维反方证据 ≥6 分 = 反方 high;high 的去向是下节,不是撤销指令 —— 撤不撤由裁决庭 / 持仓法庭裁。

### 反方强度 → 去向(现役 · DEC-218 D0 / D7)

| 反方强度 | 去向 |
|---|---|
| ≥9(5 维都命中) | `cycle_phase_counter` 写反方段读数(拥挤读数不单独定段 · 写 `distribute` 只认本线线状态 · DEC-312);买入侧 = 反向证据门的那条 `disconfirming_evidence`;持仓侧 = 段 A 议案证据(`evidence_tag` 由庭定) |
| 7-8(3-4 维) | 质疑目标价合理性、要求止损宽度与 kill 条款具体化;段判断并排写 |
| 5-6(2-3 维) | 拥挤 / 估值读数照印(进仓位与止损 · 不定段);观察腿条件写清「回调到哪个结构位证伪」 |
| 3-4(1 维) | 记 `risk_flags`,主分析维持 |
| ≤2 | 反方失败,写明为什么(反方证伪条件已成立) |

旧「反方 ≥9 → 主分析 confidence 降至 ≤4 / action 转 hold;7-8 → 降 2-3 档」是信心档位表,已退役(DEC-198 / 218):反方证据不改信心档、不排序、不出 action,只改段判断、kill 清单与止损 / 目标价的合理性。

### wait_catalyst v2 反方挑战通用模板(详见 KB 真案例)

**通用模板**:某主升后估值膨胀股(标的 X)· 60 日 +60%+ · 12 月估值 60% / 业绩 40% 拆解 · wait_catalyst 阶段 30 分钟内二次 FOMO 反方挑战。

**5 维度 disconfirming evidence 通用真核**:

| 维度 | 反方证据 | 评分锚点 |
|---|---|---|
| **1 量价反方** | 60 日 +60%+ 后量比衰减 + 板上换手 +N% | 量比从 N → N-1 → 7/10 |
| **2 资金流反方** | 5d 主力净流入开始减速 | 单日净流入从 +N → +N/2 → 6/10 |
| **3 题材反方** | 同板块龙头开始分化 + 涨停股从 N → N-3 | 板块进入分化期 → 7/10 |
| **4 估值反方** | 12 月估值贡献 60% > 业绩 40% = **估值膨胀盲点** | 12 月 PE 抬升 60% → **8/10**(最强反方) |
| **5 治理反方** | 实控人无减持 + 财务健康 + 治理稳定(若有)| 中性 → 3/10 |

**反方挑战综合**:5 维度均值 6.2/10 = **反方中等强度**

**真核反方判定通用**:**论点削弱但仍成立**(置信度 6/10)
- 主分析"加仓"假设削弱(估值膨胀盲点最强反方)
- 但治理 / 题材仍中性偏正
-用户维持 wait_catalyst 决策(不加仓)

**真核教训通用**:
- 估值膨胀盲点是 wait_catalyst 持仓最强反方信号
- 30 分钟内二次提同股 FOMO = 即时偏置 9/10(skill-49 联动)
- 反方中等强度(6/10)→ 去向:估值膨胀读数进 `cycle_phase` 依据、观察腿条件写清回调到哪个结构位证伪;「维持 wait_catalyst」是对话方 / 庭的判断,不是本方法的档位

**案例出处(2026-09-05 核)**:KB `user_personal_decisions/XXXXXX_huidian/2026_05_06_wait_catalyst_v2.md` 只记 **2026-05-06 一次候选 wait_catalyst**(估值反方「PE 35x 已 price-in 60% Q2」· 反方置信度 6/10),**没有「30 分钟内二次 FOMO」的记录**;「60 日 +60%+」在 PG 里对不上 2024-12(2024-09-30 → 12-31 −1.3%),对得上 2025-06-30 → 09-30(+72%);2025-04-01 → 12-31 股价 +124% · EPS(TTM)+33% · 对数拆分估值 64% / 业绩 36%。模板保留,案例细节待证;档案后续:05-21 buy → 05-22 reduce_30 → 05-23 sell → 05-25 reduce_50,t20 +13% ~ +43%。

### 商业航天 14 股集体跌停反方真案例(✅ 真核)

**背景(2026-09-05 PG · theme / limit-move 批复算)**:同花顺「商业航天」(886078)涨停潮顶 **2026-01-12(52 只涨停)**,**01-13 跌停 33 只、01-15 30 只**;龙头中国卫星 2025-12-24 ~ 29 最高 **4 连板**(首封一天比一天晚),01-13 峰值收 121.52 后 −38%。旧「14 股集体跌停 · 2026-01 末 · 5+ 连板」已订正(「14 股」是用户2024-11 候选池口径)。

**反方挑战 5 维度真核**(假设主分析"加仓商业航天龙头"):

| 维度 | 反方证据 | 评分 |
|---|---|---|
| 量价反方 | 中国卫星 2025-12-24 ~ 12-29 4 连板首封 11:05 → 14:52 一天比一天晚(12-26 开板 3 次)+ 01-12 涨停潮顶 52 只 | 9/10 |
| 资金反方 | 5d 主力净流出 ≥3 亿 + LHB 主力席位卖出 | 9/10 |
| 题材反方 | theme-comprehensive 生命周期:涨停潮顶 = 退潮前一日的形状 + 人气榜前列 | 9/10 |
| 估值反方 | 题材龙头 PE 历史最高分位 | 8/10 |
| 治理反方 | 中性 | 5/10 |

**反方综合**:5 维度均值 8.0/10 = **反方强强度**

**真核反方判定**:**论点不成立**(置信度 9/10)
- 去向:本线线状态 B 广度收缩 + L 线内跌停同日成立 = 线待分流(次日仍成立 = 派发确认 · DEC-312)→ 所属市场线派发确认 / 线待分流 ⇒ 不列主攻(DEC-313);派发确认 ⇒ 持仓法庭段 A 必出终态(`evidence_tag='distribution'`)
- 涨停潮顶次日 33 只跌停,跟风股一天回吐一个板

**教训**:反方 ≥9 = 最强反方成立(段写 `distribute` 仍只认本线线状态派发确认 · DEC-312);「再观察 1 天」不是终态(持仓法庭段 A 语言),也不是本方法能替庭做的决定。

**数据来源**:PG `limit_list_daily` × `daily_quotes` × `ths_concept_member`(886078)· 2026-09-05 复算。

### 50 亿伪市值反方真案例(✅ 真核 · 司法判决)

**真背景**:主犯通过控制多账户 · 拉高股价至虚假市值 50 亿 · 套现牟利 · 监管定性操纵证券市场。

**反方挑战 5 维度真核**(假设散户主分析"看好上涨"):

| 维度 | 反方证据 | 评分 |
|---|---|---|
| 量价反方 | 涨停板封单 30 万拆单异常 + 异常放量 | 10/10 |
| 资金反方 | 大单方向异常(对敲嫌疑)+ 单一席位 5+ 大单同时挂上 | 10/10 |
| 题材反方 | 板块孤独涨停 + 板块共振无 | 9/10 |
| 估值反方 | 估值远超合理区间 | 9/10 |
| **治理反方** | **实控人涉嫌操纵 + 监管立案** | **10/10**(治理黑天鹅最强) |

**反方综合**:5 维度均值 9.6/10 = **反方极强强度**

**真核反方判定**:**论点不成立**(置信度 10/10)
- 去向:持仓侧 = 最强离场证据,持仓法庭段 A 出终态;买入侧只有走不掉类硬旗(立案 · 退市 / ST · 审计意见无法表示或否定)由机器拦(`redflag.hard_no_bet`),其余写进第 ⑤ 行反向读数(AGENT_IDENTITY §5「红旗与治理」);新买不裁
- 联动 governance-risk-comprehensive 黑天鹅类 3 财务造假 + company-fundamentals-comprehensive 管理层评估红旗

**真核教训**:
- **治理黑天鹅 = 反方挑战最强信号**(直接判 high,不做档位加减;核查走 governance-risk-comprehensive)
- 50 亿伪市值案 = 操纵市场典型 · 任何"凭技术指标看好"散户必亏

**数据来源**:司法公开判决 · WebSearch 真核。

## A 股反方挑战核心 6 大模式(2026-05-09 真核)

| 模式 | 触发场景 | 反方挑战重点 |
|---|---|---|
| **1 摘帽预期反方** | 主分析"*ST 摘帽预期" | 摘帽公告 / Q1 业绩 / 历史失败率(旧「35%」待证 · 无 ST 历史表 · 复算路径:`stocks.name` 历史 ST 标记 × 年报窗口) |
| **2 题材主升反方** | 主分析"题材主升期看好" | 阶段 4 狂热 / 板块涨停股下滑 / 散户狂热 |
| **3 资金流反方** | 主分析"主力净流入" | 5d 净流出 / 高位接力 / LHB 头部撤 |
| **4 估值合理反方** | 主分析"估值合理" | 估值膨胀 60%+ / PE 消化 >5 年 |
| **5 业绩兑现反方** | 主分析"业绩 beat" | 共识 12 月已上修 / 财报前股价 +30%+ / 利好兑现下跌 |
| **6 治理稳定反方** | 主分析"治理稳定" | 实控人减持 / 质押 ≥50% / 立案监管 |

## 跟本 cluster 与其他 cluster 联动

- **skill-49 偏见检查 / skill-83 反共识雷达 / skill-84 反身性 / skill-stress-test / skill-101**(本 cluster · 一次自查覆盖)
- **governance-risk-comprehensive**(治理黑天鹅 = 反方最强 · 大宗接盘方形态)
- **company-fundamentals-comprehensive**(管理层评估 · 治理反方维度)
- **theme-comprehensive**(生命周期与涨停潮顶 · 主线 vs 跟风)
- **macro-info-comprehensive skill-88**(散户情绪反向)· 本簇 skill-48(情绪镜子 · DEC-287 L-6 迁入)
- **macro-info-comprehensive**(替代数据 · 散户讨论度)
- **limit-move-comprehensive / hot-money-comprehensive**(量价与席位的反方读数)

## 工作流(Phase 1-3)

### Phase 1: 主分析定位 + 反向数据查(D8.2 hard-code)

按上文「D8.2 · 反向数据强制查」四步做(读主分析 → 逐假设查反向 MCP → 核时间戳 → 三源交叉),不重列。

PG 直读:decisions(D8.4)
知识库:companies/risk_factors + industries/cyclical_risks + narrative-cases/death_cases(D8.3)

### Phase 2: 反方核心论点构造

基于 Phase 1 收集的 disconfirming evidence · 构造:
- **反方核心论点**:1 句话总结"为什么不该 buy / sell"(跟主分析的核心假设直接对抗)
- **反方证据**(写到读数说完为止):每条含数据来源 + Citations
- **反方证伪条件**:一句机器可判 · 明确"什么数据出现反方论点失效"
- **反方置信度**:1-10(反方论点的强度)

### Phase 3: 输出反方挑战报告

按「本方法的判断字段」格式化输出 · 作为反方段,交研判场压测 / 裁决庭主会话自查 / 持仓法庭 / 对话方综合。

## 输出格式(YAML 契约 + markdown 反方报告)

```markdown
[Skill 39 · L1 实时 · Stage 2 反方挑战]

---
challenge:
  skill: skill-39-devil-advocate
  stock_code: "<示例代码>"

  main_analysis_core_assumptions:
    - "摘帽预期(D12 催化剂 8/10)"
    - "卫星通信题材主升(D5 板块 4/10 但 D12 8/10)"
    - "主力资金流入(D4 承载力 5/10)"

  challenge_judgment: "论点削弱但仍成立"  # 论点不成立 / 论点削弱但仍成立 / 论点完全成立但短期价格波动
  challenge_confidence: 6  # 反方论点强度 1-10
  cycle_phase_counter: "unknown"  # 反方对段的读数 · 依据:板块同期 −8% 无共振;5 日主力净流出 −3.5 亿(单子大小的资金流是意图读数之一,和价格 · 筹码一起读 · DEC-312;身份读数另读前瞻校准表)

  disconfirming_evidence:
    - "假设 1 反方:摘帽公告未在 Q1 出 [MCP:china-invest-china-market.search_announcement@2026-04-29] · Q2 概率下降 20% · 历史摘帽率(示例数 · 待证)"
    - "假设 2 反方:卫星通信指数同期 -8% [MCP:china-invest-macro.get_china_macro@2026-04-29] · 题材资金弃流 · 仅 <*ST 示例标的> 1 只逆势 → 可能是补涨而非主升"
    - "假设 3 反方:大单流入 -3.5 亿净流出 [MCP:china-invest-china-market.get_lhb_detail@2026-04-29] · 跟主分析说的'流入'矛盾 · 主分析数据可能取错时段"
    - "[KB:companies/<示例代码>/profile.md:risk_factors] *ST 财务洗澡风险 · 历史 4 次年报披露窗口期'变脸'"
    - "[HIST:decisions.id=null] 暂无本股历史 · 但全市场样本 *ST 类买入决策 · 5 次中 3 次 t60 收益 < -10%(60% 被打脸)"

  challenge_falsification: "若 5 月底前出现:① *ST 摘帽公告 + ② Q1 净利润扭亏(>0)+ ③ 主力资金净流入 5 日累计 >2 亿 + ④ 卫星通信指数同期 >+5%(板块共振)→ 反方论点完全失败 · 主分析的'摘帽预期 + 题材主升 + 资金流入'三论点同时成立 · 应该按主分析 hold(甚至加仓)"

  citations:
    - "[MCP:china-invest-china-market.search_announcement@2026-04-29] 摘帽公告未在 Q1 出"
    - "[MCP:china-invest-macro.get_china_macro@2026-04-29] 卫星通信指数同期 -8%"
    - "[MCP:china-invest-china-market.get_lhb_detail@2026-04-29] 5 日资金净流出 -3.5 亿"
    - "[KB:companies/<示例代码>/profile.md:risk_factors] 财务洗澡风险"
    - "[HIST:全市场样本 5/3] *ST 类乐观决策 60% 被打脸"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## ═══ Stage 2 · 魔鬼代言人 ═══

**反方核心论点**:论点削弱但仍成立(置信度 6/10)

**主分析 3 个核心假设挑战**:

1. **假设 1 · 摘帽预期** → 削弱(Q1 未出 · Q2 概率下降 + 历史 35% 摘帽失败率)
2. **假设 2 · 题材主升** → 削弱(板块同期 -8% · 仅 1 只逆势 → 可能补涨而非主升)
3. **假设 3 · 主力资金流入** → 矛盾(MCP 实时数据反向 · 5 日净流出 -3.5 亿 · 跟主分析数据矛盾)

**反方证伪条件**:
[一句机器可判 · 4 个 trigger 同时成立 → 反方失败 · 主分析重新成立]

**结论**:反方挑战部分成功(假设 1+2 削弱 · 假设 3 矛盾)· 主分析需要修正数据 · 裁决庭应重新拉 LHB 与资金数据并复核;段读数 `unknown`(资金与共振两条对不上)。
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 表:decisions
- 知识库:companies/risk_factors + industries/cyclical_risks + narrative-cases/death_cases + consensus-tracking/ + mental-models/

## 真投资规则锚点

- **disconfirming evidence as rigorously as confirming evidence** — 主动找推翻假设的证据 · 不是被动等
- **第二层思维**:市场已经知道这个吗?共识反转 5 模式扫描(极度悲观底部 / 极度乐观顶部 / 政策预期反转 / 业绩拐点 α / 题材熄火)
- **大宗交易反向解读**:大额折价 + 频繁出现 = 机构出货信号 · 不当利好
- **治理黑天鹅必查**:实控人涉案 / 留置 / 高管违规 / 股份冻结 / 高比例质押 / 退市风险 / 重大违法违规 → 任意 1 项命中 = 反方论点强烈成立
- **量化证伪**:证伪条件必含量化关键词(EPS 下调 ≥X% / 评级降 ≥N 级 / PE 消化 >N 年 / 主力净流出 >X 亿)
- **不出 action**:挑战类是反方论点 · 不替决策类决定 buy/sell · 裁决庭 / 持仓法庭综合反方与偏见后再判

