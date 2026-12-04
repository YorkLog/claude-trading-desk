> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 20 · Business Model · 商业模式拆解(避 EMBA)

> 类型:数据类 · 4 维度纯数据型 · 永久避 EMBA

## 一句话定位

> 4 维度纯数据型商业模式拆解(主营业务结构 + 单位经济性 + 上下游议价 + 增长引擎)· **不用 EMBA 框架**(SWOT / 五力 / BCG)· 输出 business_model_score(0-10)+ 关键 metrics 表(全市场分位 + 行业中位对照)· 给研究层论点(起底 C1 / C3 · key_stocks 纯度与弹性)与持仓 `thesis_falsified` 核对提供输入;不出 action。评分锚按 PG 2025 年报分位(`financial_statements` 2025Q4 · A 股去重 n=5,226):ROE p25 / 50 / 75 = −1.1 / 4.1 / 8.9%(≥15% 8.6% · ≥20% 3.8%)· 毛利率 14.4 / 24.1 / 36.4%(≥40% 20.0%)· 资产负债率 25.2 / 41.7 / 58.3% · 营收 yoy ≥20% 占 19.9% · OCF / 净利 ≥0.8 占 75.4%(valuation 批)。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `scores`:4 类各 0-10 评分
- `business_model_score`:加权综合 0-10(默认权重 0.25 × 4)
- `rating`:优 8-10 / 中 6-7.9 / 差 4-5.9 / 红旗 <4
- `color`:🟢/🟡/⚪/🔴
- `detailed_breakdown`:4 维度详细评分 + key_metrics + evidence
- `confidence`:1-10
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算评估)
- **永久不出现 EMBA 字眼**

## 4 维度纯数据型分析矩阵(避 EMBA)

| 维度 | 评估方法 | 0-10 评分锚点 | 数据来源 |
|---|---|---|---|
| **1 主营业务结构** | 营收占比 + 主营业务集中度 + 业务转型频率 | 主营 ≥80% 单一(全市场 p75 ≈ 0.816 · 占 27.2%,常见形态不是罕见锚)+ 5 年稳定 = 9-10 / 主营 50-80%(p25 ~ p75)= 6-8 / 频繁切 = 1-5;top1 占比用 `query_main_business_segment` 剔字面 `产品` 合计行 + 同额别名去重后算(SKILL.md 常见错法末条) | 三表年报 + 公告 |
| **2 单位经济性** | 毛利率 + 净利率 + ROE(+ ROIC 需三表算)+ 现金流 / 净利润比 | 毛利 ≥40%(前 20%)+ ROE ≥20%(前 4%)+ OCF / 净利 ≥0.8(及格线 · 75%)= 9-10 / ROE 9 ~ 20% + 毛利 24 ~ 40% = 6-8 / ROE <4%(p50)= 1-5 · 行业中位对照必出 | 三表 5 年趋势 · `query_financial_statements` |
| **3 上下游议价** | 应收账款周转 + 应付账款周转 + 客户 / 供应商集中度 | 应付 > 应收(占款)+ 集中度 <30% = 9-10 / 中等 = 6-8 / 弱议价 = 1-5 | 三表 + 公告 |
| **4 增长引擎** | 营收 5y CAGR + 利润 5y CAGR + 新业务占比 + 资本开支强度 | 营收 CAGR ≥20%(2025 年报 yoy ≥20% 占 19.9%)+ 资本开支 / 营收 ≥10%(PG 无 CapEx 列 · 三表算)= 9-10 / 中等 = 6-8 / 衰退 = 1-5 | 三表 5 年 · `query_main_business_segment` |

**加权 business_model_score 默认权重**:0.25 × 4

⚠️ **明确不用的 EMBA 框架**(永久避):
- ❌ SWOT(优势 / 劣势 / 机会 / 威胁)
- ❌ 波特五力(供应商 / 买方 / 替代品 / 潜在进入者 / 竞争对手)
- ❌ BCG 矩阵(明星 / 现金牛 / 问题 / 瘦狗)
- ❌ 安索夫矩阵 / 波特一般竞争战略 / Mckinsey 7S / 价值链 / PESTEL

## 读口(证据包行先 · 缺才调 · 时刻见 spec)

```
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='income', periods=20)         # 5y 营收 + 主营拆分
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=20)        # ROE / ROIC / 毛利率 / 净利率 5y · 资本开支 capex(万元 · 年初至今累计 · 台账 #1127)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='balance', periods=20)            # 应收 / 应付 / 资产负债
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='cashflow', periods=20)                # 现金流细项(capex 为空的期现取 · 标 [MCP])
- mcp__china-invest-china-market__get_company_profile(<CODE>)            # 主营业务 + 客户集中度
- mcp__china-invest-china-market__search_announcement(<CODE>, days=730)  # 2 年公告(业务转型 / 新业务)
- mcp__china-invest-query-intraday__query_main_business_segment(<CODE>)  # 分部收入 / 分段毛利率(主营结构 · 纯度 · `bz_code='P'` 产品口径)
- mcp__china-invest-query-intraday__query_sw_industry_valuation(<INDUSTRY>)  # 行业 pe / pb(行业中位对照的估值侧)
```

MCP 调用失败处理:
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许凭训练数据答关键 metrics

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/companies/<CODE>/dossier.md`(历史底稿 · 只读 · 2026-09-05 核:无 `business_model.md`)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(13 目录 · v1 训练数据 · 行业 metrics 中位待补,先用 `get_industry_members` + 同表读口现算)
- `knowledge-base/industry-supply-chain/<key>/chain.md`(§0.5 环节动量档 · §2 成员 · 权威链图)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`business_grade` 5 档 + 4 维各 0-10(锚按 PG 分位)+ `business_model_score` + key_metrics 表(每项带全市场分位与行业中位)+ A 股特色模式归类(4 类之一或无)+ 去向(起底 C1 / C3 · key_stocks 纯度 · `thesis_falsified` 读数)。
- **理由与证伪**:理由每条一个维度的数据带来源;证伪写「什么数据出现就推翻 business_grade」(一句机器可判);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 「毛利 ≥40% + ROE ≥20%」是不是把前 4% 当成了及格线?② 行业中位对照有没有真算(没有就是 8 分还是 4 分都不准)?③ 「数字化转型 / 国企改革 / 国产替代」的加档有没有真业绩(i 茅台 2024 −10.5%)?

## 中国 A 股商业模式特色(2026-05-09 首写 · 2026-09-05 按年报订正)

> 核过的状态:旧「i 茅台 +267.16%」错——2024 年报:i 茅台 销售收入 200.24 亿 **同比 −10.51%**(累计注册 7,386 万 · 月活 1,170 万),直销渠道整体 748.43 亿(占 43.88% · +11.32%),公司营收 1,741.44 亿(+15.66%)。4 类特色模式是方法,案例数字按年报引。

### 中国 A 股 4 类特色商业模式(避 EMBA · 纯数据型)

中国 A 股部分公司商业模式跟海外 / 美股有显著差异 · 用 EMBA SWOT / 五力 框架反而失真 · 必走纯数据型 4 类特色识别:

| # | 中国 A 股特色 | 数据特征 | 真案例 |
|---|---|---|---|
| 1 | **直营 DTC 数字化转型**(传统 → APP / 小程序 / 线上) | 单一主营 + 直销占比上行 + 高毛利 | 贵州茅台(600519)直销占 43.88%(2024 · +11.32%;i 茅台单渠道 −10.51%)/ 双汇 双汇优食汇 / 老凤祥金店数字化(后两例待核) |
| 2 | **国企改革 / 股权激励驱动**(管理改善 + 国资合并) | 业绩拐点 + 高分红 + 中字头改革主题 | 中国神华(601088)/ 中国石油(601857)/ 国资委题材 |
| 3 | **专精特新 / 国产替代**(国家政策驱动 + 龙头扶持) | R&D 强 + 政策订单 + 营收高速增长 | 寒武纪(688256)AI 算力 / 沪电股份(002463)PCB 国产替代 |
| 4 | **高分红 + 弱周期** + 高股息率(高股息率防御策略) | 持续高分红 + 弱周期业务 + 估值低 | 双汇发展(000895)/ 长江电力(600900)/ 中国神华(601088) |

### 茅台直销 / i 茅台(✅ 2024 年报 · 联网核 2026-09-05)

**背景**:贵州茅台(600519)2022 年推出 i 茅台 APP(直营 DTC · 绕过经销商加价)。

| 口径 | 2024 全年 | 同比 |
|---|---|---|
| 公司营收 | 1,741.44 亿 | +15.66% |
| 直销渠道(含 i 茅台)| 748.43 亿(占 43.88%)| +11.32% |
| i 茅台单渠道 | 200.24 亿 | **−10.51%** |

旧「+267.16%」PG / 年报都不存在(可能是上线年基数效应的误记);增长引擎评分看渠道整体与占比,不看单 APP。

**商业模式拆解**:
- 维度 1 主营业务结构:9 分 · 茅台酒 + i 茅台 直营 DTC = 高毛利稳定主业
- 维度 2 单位经济性:10 分 · 毛利率 91% / 净利率 50%+ / ROE 30%+(直营加价归茅台 / 不归经销商)
- 维度 3 上下游议价:10 分 · 100% 预收款 / 经销商需要排队
- 维度 4 增长引擎:7 分 · 直销占比 43.88% 上行(+11.32%)是结构改善,i 茅台单渠道 2024 −10.51% 说明新曲线已过爬坡期;不按旧「+267% → 9 分」

**真核教训**:
- 数字化转型的加档看直销 / 线上占比与其增速两条一起(占比升 + 增速快才 +1 档;占比升 + 增速转负 = 爬坡期结束,不加档)
- 转型不是所有公司都成功 · 必看年报分渠道数据(`search_announcement` 年报 + `query_main_business_segment`)
- 只在公告标「数字化转型」而分渠道无变化 = 假转型

### 国企改革 / 股权激励驱动模式(类 2)

**真规律**:中国 A 股部分国企(中字头 + 国资委题材股)的核心增长引擎是改革 / 股权激励 / 国资合并 · 不是单纯业务扩张:

| 国企改革信号 | skill-20 评分加权 | 真案例 |
|---|---|---|
| 股权激励落地 + 高管增持 | 维度 4 增长引擎 +1 档 | 大型央企股权激励 |
| 国资委合并 / 集团整合 | 维度 1 主营业务结构 +1 档 + 维度 4 +1 档 | 央企整合(石油 / 电信 / 军工)|
| 高分红 + ROE 改善 | 维度 2 单位经济性 +1 档 | 中国神华 / 长江电力 |
| 中特估题材落地 | 维度 4 增长引擎 +0.5 档 | 中字头 2023-2024 主题 |

### 专精特新 / 国产替代模式(类 3)

**真规律**:专精特新 / 国产替代行业(半导体 / 创新药 / AI 算力 / 高端制造)的商业模式是政策订单驱动 + R&D 强 + 营收高速增长:

| 国产替代信号 | skill-20 评分加权 | 真案例 |
|---|---|---|
| R&D 占营收 > 15% | 维度 4 增长引擎 +1 档 | 寒武纪 早年 R&D ≈ 营收量级(训练数据 · 引用前 `query_financial_statements`)|
| 国家专精特新 / 制造业单项冠军 | 维度 4 +0.5 档 | 北交所专精特新 |
| 政策订单(国资委 / 工信部 / 国防)| 维度 1 主营业务结构 +1 档 | 沪电 PCB 替代 |

### 高分红 + 弱周期模式(类 4)

**真规律**:高股息率 + 弱周期(消费 / 公用事业 / 资源)防御性商业模式 · 跟成长股完全不同评分逻辑:

| 高分红信号 | skill-20 评分加权 | 真案例 |
|---|---|---|
| 5y 平均股息率 > 5% | 维度 2 单位经济性 +1 档 | 长江电力 / 中国神华 |
| 派息率 > 60% + 业务稳定 | 维度 1 主营业务结构 +1 档 | 双汇发展 |
| 业绩弱周期(同比波动 < 10%)| 维度 4 增长引擎 +0.5 档(防御加权 · 不是增长加权)| 长江电力 |

### 跟其他方法联动(cluster 口径)

- **本 cluster** skill-19(国企改革 / 股权激励与增减持同看)· skill-54(环节动量档:占比将跃升的环节上修弹性)· **macro-info**(skill-77 政策窗口)· **theme**(skill-98 中字头)· **microstructure**(skill-30 北交所专精特新 · DEC-287 L-6 迁入)· **valuation**(skill-55 护城河 · skill-93 FCF 质量)
- **去向**:起底 C1 / C3 · key_stocks 纯度(`query_main_business_segment`)· 持仓 `thesis_falsified` 读数

## 工作流(Phase 1-2)

### Phase 1: 数据收集
先用证据包行(持仓页 / F0 行)与链图 §2 成员表,缺的再拉 5y 三表(`query_financial_statements` 20 季)+ 分部(`query_main_business_segment`)+ 客户集中度(年报 · `get_company_profile`)+ 公告。

### Phase 2: 4 维度评分 + 输出
按矩阵打分 → 加权 business_model_score → rating → 输出。
**输出完全不允许 EMBA 字眼**(SWOT / 五力 / 波特 / BCG / 安索夫)。

## 输出格式

```markdown
[Skill 20 Business Model · 半年度更新 · 避 EMBA · 时刻见 spec]

---
business_model_breakdown:
  stock_code: "688256"
  stock_name: "寒武纪"
  evaluation_date: "2026-04-29"

  scores:                           # 0-10
    主营业务结构: 9
    单位经济性: 8
    上下游议价: 6
    增长引擎: 9

  business_model_score: 8.0         # 加权 0.25 × 4
  rating: 优                        # 优 / 中 / 差 / 红旗
  color: 🟢

  detailed_breakdown:
    主营业务结构:
      score: 9
      evidence:
        - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29] GPU 通用计算 80% · 5 年稳定单一主营"
        - "[KB:companies/] 无业务切换历史"
    单位经济性:
      score: 8
      key_metrics:
        毛利率: "55%(行业中位 40%)"
        净利率: "22%(行业中位 15%)"
        ROE: "18%(行业中位 12%)"
        ROIC: "15%"
        现金流_净利润比: "0.8"
      evidence:
        - "[MCP:china-invest-query-intraday.query_financial_statements@2026-04-29] 5 年 ROE 持续上升 8% → 18%"
        - "[KB:industries/] 行业 metrics 中位对照"
    上下游议价:
      score: 6
      key_metrics:
        应收账款周转天数: "85 天(行业中位 70 天)"
        应付账款周转天数: "120 天(行业中位 90 天)"
        前 5 客户集中度: "65%"
        前 5 供应商集中度: "45%"
      evidence:
        - "[MCP:china-invest-china-market.get_company_profile@2026-04-29] 客户集中度高 · 议价偏弱"
        - "上游议价中等 · 应付占款 > 应收"
    增长引擎:
      score: 9
      key_metrics:
        营收_5y_CAGR: "+45%"
        净利润_5y_CAGR: "+62%"
        资本开支_营收比: "18%"
        新业务占比: "12%(2025 新增汽车智驾)"
      evidence:
        - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29] 5 年高速增长 · CAGR 45%"
        - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29] 资本开支强度高 · 主业扩产"

  falsification: "若主营 GPU 占比 < 60%(业务结构突变)/ ROE 单季环比下降 ≥ 5%(单位经济性恶化)/ 前 5 客户集中度 > 75%(议价弱化)/ 营收 yoy 连续 2 季跌幅 ≥ 10%(增长引擎熄火)→ 商业模式评分证伪"

  citations:
    - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29]"
    - "[MCP:china-invest-query-intraday.query_financial_statements@2026-04-29]"
    - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29]"
    - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29]"
    - "[KB:industries/]"
    - "[HIST:decisions stock=688256]"

  confidence: 8
  color: 🟢
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## Business Model · 688256 寒武纪 · 8.0/10 🟢

[4 维度详细 + 关键 metrics 表 + 行业对照]

⚠️ 输出完全不出现 EMBA 字眼(SWOT / 波特 / 五力 等)
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 表:decisions / holdings(若有)
- 知识库:companies/ + industries/

## 真投资规则锚点

- **永久避 EMBA 框架** · 输出不允许 SWOT / 波特五力 / BCG 矩阵 / 安索夫 / Mckinsey 字眼
- **4 维度均匀加权** · 0.25 × 4 默认 · 月度审计 score 跟 t60 实际相关性调
- **行业 metrics 中位对照必出** · 没行业对照 · 8 分还是 4 分判断不准
- **净现金流 / 净利润比 ≥ 0.8** = 及格线(2025 年报盈利公司 75.4% 达标 · valuation 批);优秀看 5 年稳定性与 WC 三项
- **资本开支 / 营收 ≥ 10%** = 高投入扩产信号(资本开支读 `query_financial_statements.capex` ÷ 同行 `revenue` · 两列都是万元 · 年初至今累计 ⇒ 同一期直接相除;capex 为空的期走 `get_financial_statement(cashflow)` · 全市场分位待算)
- **前 5 客户集中度 < 30% / >65%**:训练数据区间 · 待证(来源 年报「前五大客户」· `get_company_profile`);先按行业内相对位置读

