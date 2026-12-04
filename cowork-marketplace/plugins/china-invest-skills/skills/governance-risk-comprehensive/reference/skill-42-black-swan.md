> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 42 · 黑天鹅预警

> 类型:挑战类(实时监测 5 类极端事件 · 不出 action)

## 一句话定位

> 5 类极端事件信号(地缘 / 政策 / 财务造假 / 流动性 / 单股事故)· 输出 black_swan_alert 等级 + 涉及持仓 + 缓冲建议 · 24/7 不静默。

## 输入契约

- `holdings`(必需):当前持仓清单
- `evaluation_time`(可选):评估时点(默认现在)

## 输出契约

- `alert_grade`:🟢 无 / 🟡 黄 / 🔴 红 / ⚫ 黑
- `signals_scan`:5 类信号扫描结果
- `affected_holdings`:涉及持仓清单
- `buffer_recommendations`:缓冲建议(联动 `position-health-comprehensive` 的资金曲线 / 持仓健康 / 压力测试 reference)
- 五件套字段(判断 / 置信度 / 反方理由 / 证伪 / Citations)按通用纪律(顶部说明);证伪写「24h 内信号消化 / 数据源修正」的具体条件
- **不出 action**(kill 证据 / `risk_flags` 供裁决庭综合)

## 5 类极端事件信号

| # | 类型 | 监测信号 | 阈值 |
|---|---|---|---|
| 1 | **地缘政治** | 中美 / 俄乌 / 中东突发 + 板块极端反应 | 板块单日 ≥ ±5% + 突发新闻 |
| 2 | **政策反转** | 监管突发 + 行业政策反转 | 公告 / 新闻 + 板块 ≥ ±3% |
| 3 | **财务造假** | 持仓股突发审计 / 立案 / 退市风险 | 公告关键字 + 停牌 |
| 4 | **流动性** | 板块或市场 6 个月新低成交 + 异常 | 成交额跌至 25 percentile |
| 5 | **单股事故** | 持仓 / 候选股突发(高管变动 / 实控人减持 / 重组失败) | 公告 + 跌停 / ≥ -5% |

## 4 档警示等级

- **🟢 无信号**:5 类全无触发
- **🟡 黄警示**:1 类弱信号(影响 ≤ 1 持仓)
- **🔴 红警示**:1 类强信号 / 2-3 类弱信号(影响 2-3 持仓)
- **⚫ 黑警示**:多类强共振 / 系统级冲击(全持仓 ≥ 50%)

24/7 全弹卡:即使 🟢 无信号也推送(给用户知道系统在监测)

## D8.2 · MCP 必查(7 调用)

```
mcp__china-invest-china-market__get_realtime_quote_extended(active_holdings)                  # 实时价
mcp__china-invest-china-market__search_announcement(active_holdings, days=1)  # 24h 公告
mcp__china-invest-china-market__get_cls_telegraph(hours=24)          # 24h 全市场新闻
mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)           # 板块成分
WebSearch(<事件> 官方公告)                                                 # 全球事件(联网 · 标源 · 外媒走上面 get_cls_telegraph)
mcp__china-invest-china-market__get_lhb_detail(active_holdings, days=7)   # LHB 资金流
mcp__china-invest-query-intraday__query_financial_statements(active_holdings, n_quarters=1)   # 财报最新
```

## D8.3 · 知识库引用

- `knowledge-base/narrative-cases/`(历史黑天鹅案例库 · 2015 股灾 / 2018 中美贸易 / 2020 疫情 / 等)
- `knowledge-base/companies/`(active 持仓 · 看是否有历史风险事件)

**KB 静态字段引用前必先 MCP 真验证**

**永久不引**:EMBA / 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## D8.5 · 反偷懒五件套(挑战类版本 · 缺一不可)

1. **明确反方判断**:black_swan_grade 4 档之一(none / low / medium / high · 不允许"也许")+ 触发的极端事件类(地缘 / 政策 / 财务造假 / 流动性 / 单股事故)明确(任 1 high → 立即触发预警)
2. **反方置信度**:1-10 整数(黑天鹅信号强度 · 任 1 信号触发 high → 9-10 / 任 2 medium → 7-8 / 任 1 medium → 5-6 / 全 low → 1-4)
3. **反方证据**(写到读数说完为止):每条触发的极端事件类具体数据(如"实控人涉案 + 留置 [MCP:china-invest-shareholder.get_actual_controller@time]" / "高比例质押 75% + 接近平仓线 [MCP:get_share_pledge_status@time]" / "财务造假监管立案 [MCP:search_announcement@time]" / "板块流动性枯竭 30d 日成交跌 60% [PG:daily_quotes@time]")+ 数据来源 + 历史同类极端事件案例(如康美 300 亿造假 / 暴风一日清盘)
4. **反方证伪条件**:一句机器可判 · 量化关键词必含 · 明确"什么数据出现就推翻黑天鹅警示 · 让事件归零"(如"30 天内实控人涉案得到澄清(司法证据)+ 质押爆仓线下移 ≥10% + 财务造假被监管否认或证伪 + 流动性恢复至常态(日成交回升 ≥50%)→ black_swan_grade 修正为 none / low · 预警完全失效")
5. **Citations Mandatory**:每条反方证据标 4 类标签:
   - `[MCP:source@time]`(实时数据 L1/L2 · 公告 / 实控人 / 质押 / 大宗交易 / 流动性)
   - `[WS:url@date]`(WebSearch L2/L3 · 监管立案 / 司法新闻)
   - `[KB:companies/<CODE>:risk_factors / past_failures]`(知识库历史风险事件)
   - `[HIST:decisions skill=skill-42]`(历史决策档案)
   - 数据类陈述无来源引用 **0 条**(推理句不计 · DEC-219)

输出 5 件不全 → 自动重跑(最多 3 次)· 3 次仍不达标 → 拦截输出.

## 治理黑天鹅 4 类识别

> 依据:6 个已公开处罚 / 判决案例(下文 A–F:鲜言 2017 罚没 34.71 亿 · 徐翔 / 文峰股份 · 余某 67 账户 2025 罚没 1.7 亿 · 唐汉博跨境 · 50 亿伪市值案 · 昊志机电 2024 立案)。

中国 A 股 **治理黑天鹅 ≠ 市场风险**:它是单股 / 实控人 / 大股东 / 财务造假 4 类突发性事件,结果是跌停 + 长期停牌 + 严重稀释。本 skill 的产出直接列为 kill 证据 / `risk_flags` 进裁决庭,不与多头材料加权对冲。

### 类 1 · 实控人 / 高管涉案 + 留置 + 失联

| 信号 | 严重度 | 历史案例 | T+0 跌幅(印象 · 待证 · 复算路径:`search_announcement` 公告日 × `query_daily_quotes` T+0 / T+5) |
|---|---|---|---|
| 实控人 / 董事长 留置 / 立案 / 失联 | ⚫ 黑警示 | 多家公司 2024-2026 真案例 | -10% 跌停 + 长期停牌 |
| 实控人配偶 / 子女涉案 | 🔴 红警示 | 牵连治理 | -5% 至 -10% |
| 高管(财务总监 / CFO)涉案 | 🔴 红警示 | 财务造假先兆 | -5% 至 -8% |
| 多名独董集体辞职 | 🟡 黄警示 | 治理崩塌前兆 | -3% 至 -5% |

**MCP 真查路径**:
```
mcp__china-invest-china-market__get_actual_controller(<CODE>)
mcp__china-invest-china-market__search_announcement(<CODE>, keywords=["立案", "留置", "失联", "辞职"], days=30)
```

### 类 2 · 高比例质押 + 强平线临近(治理 + 流动性双杀)

| 质押率 | 距强平线 | 严重度 |
|---|---|---|
| 实控人持股质押率 >70% + 距强平线 <10% | ⚫ 黑警示 | 强平连环跌停风险 |
| >50% + 距强平线 <20% | 🔴 红警示 | 大额减持预期 |
| >30% + 距强平线 <30% | 🟡 黄警示 | 治理软约束 |

**MCP 真查路径**:`mcp__china-invest-china-market__get_share_pledge_status(<CODE>)`

**机制**:质押率 >70% + 大盘急跌 = 强平触发 → 大股东被动平仓 → 砸盘连环跌停 + 流动性枯竭(类 4 联动)。**待证**:旧文「2018 年大盘股灾期间高质押个股平均跌幅 −65%」没有可复核来源,别引这个数;现查该票的质押率、平仓线距离(`get_share_pledge_status` / `query_share_pledge`)与近期跌幅就够判档。

### 类 3 · 财务造假 / 监管立案 / ST / 退市风险

#### 4 维识别(立案前预警)

| 维度 | 信号 | 案例 | 数据来源 |
|---|---|---|---|
| **审计 Q&A** | 审计师非标意见 / 保留意见 / 拒绝表态 | 多家 ST 案例 | 年报附注 / 公告 |
| **业绩异常** | 收入连续 3Q 增 + 应收账款增速 >2x 收入 + 经营性现金流持续负 | 财务造假先兆模式 | mcp__china-invest-query-intraday__query_financial_statements |
| **监管问询** | 交易所连续 2 次以上问询函 + 不能合理回复 | 退市预警 | search_announcement |
| **关联交易激增** | 关联交易占营收 >30% + 大幅增长 | 资金占用先兆 | 财报附注 |

#### 案例(已公开处罚 / 判决 · 数字以处罚决定书为准)

**案例 A · 50 亿伪市值案(司法真案)**
- 主犯通过控制多账户 · 拉高股价至虚假市值 50 亿 · 套现牟利
- 操纵手法:**集中资金优势 + 大单连续成交 + 制造涨停假象**
- 监管定性:操纵证券市场 · 罚没 + 刑事追究
- 数据来源:司法公开判决 · WebSearch 真核

**案例 B · 鲜言 4 大手法操纵(2017 罚没 34.71 亿)**
- 4 大手法系统化操纵:① 高比例送转 + ② 配合大单进出 + ③ 控制多账户对敲 + ④ 散布利好
- 罚没金额 **34.71 亿** · 中国证监会有史以来最大罚单之一
- skill-27 大单分析 + skill-85 微观结构联动识别
- 数据来源:中国证监会 [2017]18 号行政处罚决定书

**案例 C · 徐翔 / 文峰股份操纵案**
- 利用资金优势 + 内幕信息 + 多账户协同 · 操纵多只股票股价
- 罚没 110 亿 + 5.5 年有期徒刑
- 监管定性:**操纵证券市场 + 内幕交易 + 单位行贿**
- 数据来源:司法判决书公开 · WebSearch 真核

**案例 D · 余某 67 账户案(2025 罚没 1.7 亿)**
- 余某控制 **67 个账户** · 集中资金优势 · 操纵多只小盘股 · 盈利 8500 万
- 2025《证券法》第 192 条罚没 1.7 亿(2 倍违法所得)
- 数据来源:中国证监会 2025 行政处罚决定 · WebSearch 真核
- skill-27 大单分析 联动:**29 万拆单 + 67 账户协同** = 资金统计绕过铁证

**案例 E · 唐汉博跨境操纵案(集合竞价 31 分钟拉涨停)**
- 跨境利用境外账户 · 集合竞价时段操纵股价 · 31 分钟拉至涨停
- 罚没 12 亿 · 涉及 3 只股票
- 数据来源:监管公开 · WebSearch 真核
- skill-80 + skill-85 集合竞价微观联动识别

**案例 F · 昊志机电(2024 立案)**
- 实控人涉嫌信息披露违法 + 操纵市场 · 监管立案
- 多月停牌 + 复牌后跌停连环
- 数据来源:公司公告 · WebSearch 真核
- 中小盘股治理风险典型

#### 监管立案后的处置(证据 → 裁决庭 · 不在本文写执行动作)

公司公告「收到立案通知书」= 治理 RED:本 skill 把它列为 kill 证据(`thesis_falsified` / 红旗 hard 类)推给裁决庭段 A 出终态,并在卡面红区提示;「等等看 / 利空出尽」不是选项(理由见下节)。执行时点与载体(竞价腿 / 盘中腿)由任务 spec 与预案腿决定,本文不写「挂跌停板卖」。**待证**:旧文「治理黑天鹅平均跌幅 −45%(2024 历史数据)」无可复核样本;复算路径 = `search_announcement` 立案公告日 × `query_daily_quotes` 后 20 td。

### 类 4 · 突发停牌 + 重组失败 + 单股事故

| 事件 | 严重度 | 复牌后走势(印象 · 待证 · 复算路径:`search_announcement` 复牌公告日 × `query_daily_quotes` T+0 / T+20) |
|---|---|---|
| 重大资产重组失败 | 🔴 红警示 | -20% 至 -40%(连环跌停)|
| 突发安全事故 / 工厂爆炸 / 召回 | 🔴 红警示 | -10% 至 -20% |
| 大股东集中减持公告(>5% 流通股)| 🟡 黄警示 | -5% 至 -15% |
| 业绩暴雷(预告下修 >50%)| 🔴 红警示 | -10% 至 -30% |
| 商誉减值预警(单期 >30% 净资产)| 🔴 红警示 | -10% 至 -20% |

## 治理黑天鹅 vs 一般市场风险(为什么单列)

| 维度 | 一般市场风险 | **治理黑天鹅** |
|---|---|---|
| 证据性质 | 概率性 · 可分散 · 可对冲 | 事实性 · 单票 · 不可分散 |
| 进裁决庭的形态 | 材料之一 | **直接列 kill 证据 / `risk_flags`**,不与多头材料加权对冲 |
| 持仓侧 | 按 thesis 与主力周期段判 | 触发 RED = `thesis_falsified` 类离场证据,持仓法庭必出终态;留底仓 / 抄底不是选项 |
| 推送 | 常规分级 | 0 静默 · 即时(红线 9)|

**为什么不留底仓**:治理事件的下行不是价格波动而是标的资格问题(停牌 / 退市 / 长期稀释),「等等看 / 抄底」等于把一次事实性损失变成不可控敞口;反死扛的对话在 `position-health-comprehensive`(反死扛 reference)。减仓档位 / 是否分批 / 保护位由裁决庭按 AGENT_IDENTITY §5 定,本文不写。

## 工作流

### Phase 1: 5 类信号扫描(MCP 7 调用)
### Phase 2: 等级判断 + 涉及持仓识别
### Phase 3: 缓冲建议 + 输出

## 输出格式

```markdown
[Skill 42 黑天鹅预警 · L1+L2 · 24/7 监测]

---
black_swan_alert:
  evaluation_time: "2026-04-29 14:30"
  alert_grade: 🟡

  signals_scan:
    geopolitical:
      detected: false
    policy_reversal:
      detected: true
      signal: "[MCP:china-invest-china-market.get_cls_telegraph@2026-04-29T14:25] 北交所突发监管 · 板块 -3.5%"
      severity: medium
      impacted_holdings: []
    financial_fraud: { detected: false }
    liquidity: { detected: false }
    single_stock_accident: { detected: false }

  affected_holdings: []

  buffer_recommendations:
    - "持续关注尾盘窗板块连锁反应"
    - "若收盘时红警示升级 · 调 Skill 41 资金曲线 + Skill 40 持仓健康"

  confidence: 7
  color: 🟡
  citations_summary:
    mcp_count: 7
    kb_count: 2
    hist_count: 3
    training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions
- 知识库:narrative-cases/ + companies/

## 真投资规则锚点

- **24/7 全弹卡**:即使 🟢 也推 · 不静默
- **5 类信号真完整**:不允许漏单股事故扫描
- **不替决策**:挑战类输出给持仓法庭 / `position-health-comprehensive` 综合
- **不允许凭训练数据答地缘事件**:必走 MCP fresh

