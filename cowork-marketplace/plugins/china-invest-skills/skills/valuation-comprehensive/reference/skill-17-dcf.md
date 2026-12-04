> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 17 · DCF · 现金流折现估值

> 类型:数据类 · 估值三法之二

## 一句话定位

> 自由现金流折现估值(FCFF 5 年预测 + 永续增长 g + WACC 折现率)· 输出 IV_dcf 范围 + 敏感性分析(±WACC ±g ±FCFF)· 给方向图估值锚三档提供输入(研究层「动态合理估值」的主算法)。**周期股 / 亏损公司 applicability=low** · 自动降置信度;买入资格不看估值(D7),持仓离场看 `valuation_excess`。

> ⭐ **研报潜台词解码(DEC-109 U5.5 · 不信名义评级)**:用卖方一致预期做 FCFF/g 锚时 · A 股券商有强制乐观偏差(减持/卖出几乎绝迹)· 看实质 > 名义 — **EPS 一致预期上修/下修方向 + 斜率 > 评级**(评级不变但 EPS/盈利预测悄悄下调 = 潜台词转空 · DCF 输入需同步下修);「中性」≈ 实质看空 / 仅「买入」+ 目标价显著高于现价 = 真看多;**覆盖机构增减 = 卖方覆盖阶段读数,不是早期信号**(DEC-263 E2 取代 DEC-109 §1「卖方叙事 = 早期信号」:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367;30 日内被 1 家覆盖 t20 −2.9% vs 同日基线 +0.5% · n=1,958)· 过度共识(≥5 家 或 >2 家且 30 日 +≥3)= 拥挤读数 · 覆盖撤出 / 停更率 ≥50% = 卖方弃守(kill 预核 `sellside_abandon`)· 早期信号看机构脚印(建仓签名),不看卖方。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `wacc_override`(可选):自定义 WACC(默认按 CAPM 计算)
- `g_override`(可选):自定义永续增长 g(默认按行业锚)
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `applicability`:high / medium / low(现金流稳定度决定)
- `applicability_reason`:适用度说明
- `assumptions`:Rf / market_risk_premium / beta / Re / Rd / tax_rate / debt_equity_ratio / WACC / g
- `fcff_forecast`:5y FCFF + 增速假设
- `terminal_value`:终值 = FCFF_5 × (1+g) / (WACC - g)
- `pv_summary`:sum_fcff_pv / terminal_pv / enterprise_value / equity_value / iv_per_share
- `iv_dcf_range`:low / mid / high
- `sensitivity_matrix`:WACC ±2% / g ±1% 矩阵
- `margin_of_safety_pct`
- `D14_signal`:high / medium / low
- `consensus_summary`:卖方共识 EPS + 评级分布 + 30d 跳变 + forward PE
- `confidence`:1-10 · 落库不上卡(DEC-171)· (成长股 -1 档 / 周期股 -2 档)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算估值)

## DCF 公式

```
IV_dcf = Σ(FCFF_t / (1+WACC)^t) for t in 1..5
       + 终值 / (1+WACC)^5

终值 = FCFF_5 × (1+g) / (WACC - g)

WACC = E/(D+E) × Re + D/(D+E) × Rd × (1-T)

Re = Rf + β × (Rm - Rf)  (CAPM)
```

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=20)  # ⭐ DEC-117 PG-first 优先 · ocf 经营现金流(n_cashflow_act)+ capex 资本开支 + fcf(= ocf − capex)+ total_assets + 归母净资产 · FCFF 基础(FCFF ≈ ocf + 利息×(1−T) − capex)· 三列万元 · 年初至今累计(年度读 Q4 行 · 读法见 skill-93 A 段「FCF 怎么取」)
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=20)        # 5y 三表(20 季度)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='balance', periods=20)            # 资本结构
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='cashflow', periods=20)                # FCFF 计算(细项 fallback)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='income', periods=20)         # 营收 / 净利润 5y
- mcp__china-invest-china-market__get_company_profile(<CODE>)            # 行业 / 信用评级
- mcp__china-invest-external-markets__get_china_macro()                             # 大盘指数(β 算用)
- mcp__china-invest-external-markets__get_fred_series("DGS10", 90)                  # 10y 国债 Rf 锚
- mcp__china-invest-china-market__get_consensus_eps(<CODE>)              # 卖方共识 EPS
- mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)  # 研报评级
```

MCP 调用失败处理:
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许凭训练数据答 WACC / g

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业 g 锚 + WACC 锚)
- `knowledge-base/companies/<CODE>/dossier.md`(2026-09-04 冻结的历史底稿 · 只读 · 锚可能已过期 · DEC-218 D2;本次 DCF 假设写进研判场那一句 · 2026-09-05 核:77 / 88 目录是 `dossier.md`)
- `knowledge-base/data_freshness_windows.md`(L9 黄金窗口期)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**:
- 引用 'industry g' 字段写论点前 · 必先 MCP 真核对最近 1 年真业务

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`dcf_grade` 5 档 + `applicability` 三档 + 假设块(Rf / ERP / β / WACC / g · 每个带来源)+ 5y FCFF + 终值占比 + `iv_dcf_range` + 敏感性矩阵 + `margin_of_safety_pct` + 去向(估值锚三档 · 终值占比 ≥60% 显式标)。
- **理由与证伪**:理由每条含一个关键参数与来源;证伪写「什么数据出现就推翻 dcf_grade」(一句机器可判,如 WACC ±2pp 后 IV 变 ≥30%);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 终值占比多少 —— ≥60% 时 IV 基本是 g 与 WACC 的函数,不是业务的函数;② FCFF 用的是 `ocf − CapEx` 直接法还是 NI 间接法,两法偏离 >15% 了没;③ g 是行业真锚(`industries/<x>/profile.md`)还是默认 3%?

## WACC 中国 A 股调整 + 估值膨胀拆解(2026-05-09 全审计 ship · P1 中国市场特色补全)

> 真核基础:某主升龙头 60d +60%+ 真核估值膨胀 60% / 业绩 40% 拆解 ✅(WebSearch 真核 PCB 板块龙头 + 历史回测拆解)
> ⚠️ **持仓真案例已迁 KB**(2026-05-09 P0-3 标签生态清洗 ship · 防 in-context 偏好微调污染)· 详见 `knowledge-base/user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_*.md`

### WACC 中国 A 股特化调整

中国 A 股 DCF 跟美股不同 · WACC 计算需特化(不允许直接套用美股标准 WACC):

| 参数 | 美股标准 | 中国 A 股调整 | 真依据 |
|---|---|---|---|
| Rf 无风险利率 | 10y 美债收益率(常 3-4.5%) | 10y 中债国债收益率(2024-2026 年 1.7%-2.5% 区间) | 中债收益率历史长期低于美债 |
| 市场风险溢价 ERP | 5-7%(经典美股锚) | 6-8%(中国 A 股波动性高 + 流动性溢价 + 政策不确定) | KB Wave 1 60 真案例提炼 |
| Beta 行业 | 美股标准 | 中国 A 股版(科技 1.5+ / 消费 0.8 / 周期 1.2) | 行业 60d / 250d 历史 β 拟合 |
| 永续增长 g | GDP 名义增速 2-3% | 中国 GDP 名义增速 4-5% / 但行业差异大 | KB `industries/<X>/profile.md` 给真锚 |
| 信用利差 Rd | 美股 AAA 信用 + 利差 | 中国信用 AAA(中债) + 行业利差 0.5-1% | wind 真核中债信用 |

**真核 WACC 范围(中国 A 股 2024-2026 年)**:
- 科技成长股(寒武纪类):WACC 11-13%(高 β + 高 ERP)
- 消费龙头(茅台类):WACC 7-9%(低 β + 稳现金流)
- 周期股(钢铁 / 煤炭):WACC 9-11%(中性)
- 公用事业(电力):WACC 6-8%(低 β)

### 估值膨胀贡献拆解(估值 % vs 业绩 %)

**核心公式**:
```
个股 N 个月涨幅 = 业绩贡献 % + 估值贡献 %
业绩贡献 % = (期末 EPS - 期初 EPS) / 期初 EPS × 期初 PE
估值贡献 % = (期末 PE - 期初 PE) / 期初 PE × 期末 EPS
```

**拆解判定**:
- 业绩贡献 ≥ 60% / 估值贡献 ≤ 40% = **真业绩驱动** · 估值合理 / 可持续
- 业绩贡献 50% / 估值贡献 50% = **业绩 + 估值双驱动** · 警示注意
- 业绩贡献 ≤ 40% / 估值贡献 ≥ 60% = **估值膨胀驱动** · 不可持续 · skill-49 偏见识别"估值-业绩裂口"
- 业绩贡献 < 0%(业绩下滑)+ 估值贡献 > 60%+ = **真估值泡沫** · skill-83 反共识雷达触发

### +60%+ 主升龙头估值膨胀拆解通用模板(详见 KB 真案例)

**通用模板**:某主升龙头(标的 X)在主升期 60d 涨幅 +60%+ · skill-49 偏见识别拆解结果:估值贡献 60% / 业绩贡献 40%(估值膨胀驱动 · 不可持续)。

| 时点 | 股价 | EPS(TTM)| PE(TTM)|
|---|---|---|---|
| 期初(60d 前)| X 元 | E0 元 | P0 |
| 期末(当前)| X×(1+60%)元 | E0×(1+10%) | P0×(1+45%) |

**通用拆解计算公式**:
- 业绩贡献 % = (E1 - E0) / E0 × P0(期初 PE)
- 估值贡献 % = (P1 - P0) / P0 × E1(期末 EPS · 乘期末 EPS 标准化)
- 业绩 + 估值 ≈ 真涨幅(细微偏差因 EPS / PE 互嵌)

**估值膨胀驱动通用判定**:
- 估值贡献 ≈60% > 业绩贡献 ≈40% → **估值膨胀驱动**
- 不可持续 · 「等业绩催化 / 等回调」= 兑现依据未到 → 方向图 + advisory 观察腿(研判场 / 段 B);持仓侧 = `valuation_excess` 读数(段 A)
- skill-49 偏见识别"估值-业绩裂口"成立

**真案例引用**:XXXXXX 沪电「2024-09 至 12 +61% · 22 → 35 元 · 22x → 31.8x」PG 里不存在(2024-09-30 40.16 → 12-31 39.65 · −1.3%;pe_ttm 路径 2024 年 PG 无 pe_ttm 值;2025-03-31 24.4x → 07-29 37.4x → 10-27 47.7x → 2026-09-04 42.4x(收 111.5));能复算的是 **2025-03-31 32.80 → 12-31 73.07(+123%)的对数拆分:估值贡献 64% / 业绩贡献 36%**(6e 批 · devil-bias skill-49);KB `XXXXXX_huidian/2026_05_06_wait_catalyst_v2.md` 只记一次候选决策。拆解公式保留,案例按 PG 引

### 跨期估值膨胀风险预警

**印象规律(标「KB Wave 1 60 真十倍股提炼」但无逐案数据 · 待证 · 复算路径:`tenbagger-genesis` 60 案例逐个用 `query_daily_quotes` 的 pe_ttm 算扩张持续天数 vs 后续回撤)**:
- 估值膨胀 60%+ 持续 ≤ 90 天 = 短期暴涨 · 大概率回调 ≥-20%(待证;可引的 PG:60 日涨幅 ≥100% 后 t60 −8.4% / 36.8% · ≥200% −14.4% / 28.9%)
- 估值膨胀 60%+ 持续 ≥ 180 天 = 行业 alpha 已 priced in · 概率分歧(待证)
- 估值膨胀 + 业绩兑现 = 真核驱动 · 估值溢价合理(方法论 · 保留)

### 跟其他方法联动(cluster 口径)

- **本 cluster** skill-16 Comps(横向排名 + 估值膨胀对照)· **devil-bias** skill-49(估值-业绩裂口)/ skill-83(估值泡沫反共识)· **earnings** skill-15(业绩兑现 / 估值膨胀拆解)
- **去向**:方向图估值锚三档(DCF 假设写进研判场一句)· 持仓 `valuation_excess` 读数 · 研判场方向论点的估值一句

## 工作流(Phase 1-3)

### Phase 1: 数据收集 + 假设设定
MCP 拉 5y 三表 + Rf + β + 行业 g 锚 → 计算 WACC + g。

### Phase 2: 5y FCFF 预测 + 终值
基于历史 5y 增速 + 行业景气 + 公司 alpha → 5y FCFF + 永续增长 g → 终值。

### Phase 3: 敏感性矩阵 + 输出
WACC ±2% × g ±1% × FCFF ±10% → 敏感性 → IV_dcf low/mid/high。

## 输出格式

```markdown
[Skill 17 DCF · L1+L5+L6+L7 · 季度更新]

---
dcf_valuation:
  stock_code: "688256"
  stock_name: "寒武纪"
  evaluation_date: "2026-04-29"

  applicability: medium  # high / medium / low
  applicability_reason: "成长期 + 现金流不稳定 · DCF 置信度自动降一档"

  assumptions:
    Rf: 0.025                          # 10y 国债
    market_risk_premium: 0.07          # 历史 7%
    beta: 1.5
    Re: 0.13                           # CAPM = 2.5% + 1.5 × 7%
    Rd: 0.045                          # 信用评级 AA
    tax_rate: 0.15                     # 高新企业
    debt_equity_ratio: 0.20
    WACC: 0.115                        # E/(D+E) × Re + D/(D+E) × Rd × (1-T)
    perpetual_growth_g: 0.03           # 行业平均 3%

  fcff_forecast:                       # 5y · 含增速假设
    Y1: { fcff: 50, growth: 0.30 }
    Y2: { fcff: 65, growth: 0.30 }
    Y3: { fcff: 80, growth: 0.23 }
    Y4: { fcff: 92, growth: 0.15 }
    Y5: { fcff: 100, growth: 0.09 }
    note: "5y CAGR 18% · 高于行业 12% · 龙头溢价"

  terminal_value: 1212                 # = 100 × 1.03 / (0.115 - 0.03)

  pv_summary:
    sum_fcff_pv: 286
    terminal_pv: 698
    enterprise_value: 984
    less_debt: 80
    equity_value: 904
    shares: 9.5                        # 亿股
    iv_per_share: 95

  iv_dcf_range:
    low: 75                            # 悲观(WACC +2% / g -1% / FCFF -10%)
    mid: 95                            # 基准
    high: 130                          # 乐观(WACC -2% / g +1% / FCFF +10%)

  sensitivity_matrix:
    "WACC=9.5% / g=2%": 80
    "WACC=11.5% / g=3%": 95            # 基准
    "WACC=13.5% / g=4%": 110

  margin_of_safety_pct: 0.21           # (95 - 75) / 95
  D14_signal: medium                   # high (≥30%) / medium (10-30%) / low (<10%)

  consensus_summary:
    coverage_brokers: 23
    eps_2026_consensus: 1.85
    rating_distribution: { buy: 12, increase: 8, hold: 3 }
    rating_changes_30d: { upgrade: 2, downgrade: 1 }
    forward_pe: 43.2

  falsification: "若 WACC ±2% 后 IV 变化 ≥ 30% / g ±1% 后 IV 变化 ≥ 25%(终值过敏感)/ 30 天内分析师集体下调 2026 EPS ≥ 8% / 实际 Q1 EPS / 一致预期 < 75% → DCF 估值证伪 · 应改用 Comps 主导加权"

  citations:
    - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29] FCFF 5y 历史"
    - "[MCP:china-invest-macro.get_fred_series@2026-04-29] 10y 国债 2.5%"
    - "[MCP:china-invest-china-market.get_consensus_eps@2026-04-29] 23 家共识"
    - "[KB:industries/] 行业 g 3%"
    - "[KB:companies/] 历史 DCF 基线"
    - "[HIST:decisions stock=688256] 历史 5 次决策"

  confidence: 7
  color: 🟡
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## DCF Valuation · 688256 寒武纪 · IV_dcf 中枢 95 元

🟡 当前 75 / IV 中枢 95 / margin_of_safety 21% · medium signal · applicability=medium

[WACC + g + FCFF 详细 + 敏感性矩阵]

### 卖方共识对照
- 覆盖券商:23 家
- 2026 一致 EPS:1.85
- 评级分布:买入 12 / 增持 8 / 持有 3
- 30 天评级跳变:2 上调 / 1 下调
- forward PE:43.2(行业 35.0)
- PE 消化年数:4.5 年(偏贵但 DCF IV 给 95 → 仍有 21% 安全边际)
- 我们判断 vs 共识:DCF 比 Comps 更乐观 · 因终值假设 g=3% 行业平均
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions
- 知识库:industries/ + companies/

## 真投资规则锚点

- **DCF applicability 三档** · 现金流稳定 (≥3y 正现金流) = high / 成长期 = medium / 周期股 + 亏损公司 = low(置信度 -2 档)
- **WACC = CAPM 公式必算** · 不允许凭训练数据答 WACC
- **g 行业锚** · 默认 3%(GDP 增速)· 行业差异 1-5% · 知识库 industries/ 给真值
- **终值占比 ≥ 60%** 时显式标"终值敏感性高 · WACC/g 假设小变动放大 IV 偏离"
- **DCF + Comps + SOP 三法加权 → 估值锚三档** · 单业务公司 SOP 权重 0 · 多业务公司 SOP 权重 0.15-0.20
- **敏感性矩阵必出** · WACC ±2% / g ±1% / FCFF ±10% 不允许偷懒

