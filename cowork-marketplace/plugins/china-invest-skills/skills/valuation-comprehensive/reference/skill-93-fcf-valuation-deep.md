> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 93 · FCF 深度估值

> 类型:数据类

## 一句话定位

> Buffett / Munger 风格 FCF 深度估值 · 5y FCF 趋势 + FCF Yield + Owner Earnings + working capital 陷阱识别 · 不出 action(数据类)。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `years`(可选):回看年限(默认 5 年)

## 输出契约

- `fcf_5y_trend`:5y FCF 趋势(增长 / 稳定 / 下降)
- `fcf_5y_avg`:5y 平均
- `fcf_yield`:FCF / 市值
- `owner_earnings`:Buffett Owner Earnings(NI + DA - CapEx - ΔWC)
- `cash_conversion_rate`:FCF / 净利润
- `working_capital_trap`:WC 陷阱信号(若有)
- `valuation_grade`:undervalued / fair / overvalued
- `confidence`:1-10 · 落库不上卡(DEC-171)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类)

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=20)  # ⭐ PG-first · FCF 直接法三列 ocf / capex / fcf(读法见 A 段「FCF 怎么取」)+ net_profit / total_assets / 归母净资产
- mcp__china-invest-china-market__get_financial_statement(<CODE>, period="latest", statement_type="all")
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='cashflow', periods=20)  # 细项 fallback(折旧摊销 DA · 应收 / 存货 / 应付变动等 PG 没有的项;capex 为空的期也走这里现取并标 [MCP])
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])  # 当前市值
- mcp__china-invest-china-market__get_consensus_eps(<CODE>)  # 一致预期
- mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)  # 研报
```

## D8.3 · 知识库强制引用

- `knowledge-base/companies/<CODE>/dossier.md`(2026-09-05 核:77 / 88 目录是 `dossier.md`)
- `knowledge-base/narrative-cases/`(FCF 复利历史案例 · 平铺文件)

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · Buffett Owner Earnings + WC 陷阱真核(2026-05-09)

### A · FCF 公式 hard-code(真核)

#### 标准公式

**FCF = 净利润(NI) - 资本支出(CapEx) + 折旧摊销(DA) - 营运资本变化(WC_change)**(间接法)

> ⭐ **直接法交叉验证**:**FCF = 经营现金流(ocf) − 资本支出(CapEx)** · 直接法少手算误差 · **两法都算 · 偏离 >15% = NI 含非现金水分预警**(应收/存货虚增 · 见 B 段 WC 陷阱)
>
> **FCF 怎么取(读法 + 指针 · 台账 #1127 · 迁移 0337)**:直接读 `query_financial_statements` 的三列,不手算、不另抓细项 ——
> - `ocf` = 经营活动现金流净额(n_cashflow_act · 已含 DA + WC_change · DEC-117 §20)· `capex` = 购建固定资产、无形资产和其他长期资产支付的现金(c_pay_acq_const_fiolta)· `fcf` = `ocf − capex`(读口现算);三列都是**万元**、都是**报告期年初至今累计**(Q2 = 上半年 · Q4 = 全年 · 不是单季)。
> - 年度 FCF / 5y 趋势 / FCF Yield 读各年 **Q4 行**;单季 = 同一年相邻两期相减(Q1 本身即单季 · 不跨年减);季报累计值别直接 ×4 当年化。
> - `capex` 或 `fcf` 为 null(该期没回填 / 源缺)= **缺数不是零**:不把 null 当 0 代进公式;要那一期就走上面 `get_financial_statement(cashflow)` 现取并标 `[MCP]`。
> - 引用标 `[PG:financial_statements@<report_period>]`;口径单一真相 = MCP description 与 `config/data_dictionary.yaml` `financial_statements.columns`。

#### Buffett Owner Earnings(老巴特版)

**Owner Earnings = NI + DA - 维持性 CapEx**

→ **真核**:Buffett 强调"维持性 CapEx"(不是全部 CapEx · 因为扩张性 CapEx 是为未来增长)
→ A 股财报通常不区分维持性 vs 扩张性 · 估算 = 折旧摊销 = 维持性 CapEx 近似值

### B · WC 陷阱 hard-code(真核)

| 项 | 含义 | 陷阱信号 |
|---|---|---|
| **应收账款 yoy** | 应收变化 | 应收 > 营收增长 · 客户欠款不还 · WC 恶化 |
| **存货 yoy** | 存货变化 | 存货 > 营收增长 · 滞销 · WC 恶化 |
| **应付账款 yoy** | 应付变化 | 应付 < 营收增长 · 上游强势 · WC 恶化 |
| **WC_change 总值** | (应收 + 存货 - 应付) 变化 | WC > 营收 +30% = 严重陷阱 |

#### 真核陷阱

- **应收激增**:应收 +50% / 营收 +20% = 销售在但客户不付款
- **存货激增**:存货 +60% / 营收 +20% = 货卖不动 · 减值在路上
- **应付下降**:应付 -10% / 营收 +20% = 上游不让赊账 · 流动性紧

→ **真信号**:WC 陷阱出现 · 即使 NI 高 · FCF 大幅低于 NI · 真现金流差

### C · 5y FCF 趋势真核

| 趋势 | 真信号 | 读数去向 |
|---|---|---|
| **5y FCF 持续上行** | 优秀 · 真现金流公司 | 研究层论点持续性高(方向图论点强度) |
| **5y FCF 平稳** | 良好 · 稳定现金流 | 论点持续性中 |
| **5y FCF 波动大** | 中等 · 周期性公司 | 兑现依据只在周期窗口内(DCF applicability=low) |
| **5y FCF 下行** | 偏弱 · 现金流恶化 | 持仓论点复审(`holding_thesis` kill 清单 `fundamental_kill` 候选)· 不是减仓句 |
| **5y FCF 持续负** | 警示 · 烧钱模式 | FCF 估值不适用(用 Comps / 叙事);持仓离场看 kill 与段,不是「全清」句 |

### D · FCF Yield 真核(估值锚)

#### FCF Yield 公式

**FCF Yield = FCF / 市值** × 100%

#### A 股 FCF Yield 阈值 hard-code

| FCF Yield | 估值 |
|---|---|
| **> 8%** | 极度低估(罕见) |
| **5-8%** | 低估 |
| **3-5%** | 合理偏低 |
| **2-3%** | 合理 |
| **1-2%** | 偏高 |
| **< 1%** | 高估 |
| **< 0%(负 FCF)** | 烧钱模式 · 不适用 FCF 估值 |

→ **真信号**:FCF Yield > 5% = 真低估 · 跟 PE 估值的差异在于 FCF 真核现金流(不算应收虚增的)

### E · 示例 · A 股 FCF 公司(2024 数据为训练数据 · 待核:引用前按 A 段「FCF 怎么取」读 `query_financial_statements` 的 `fcf` 现核)

| 公司 | FCF Yield | 5y 趋势 | Owner Earnings | 真信号 |
|---|---|---|---|---|
| **600519 茅台** | 4-5% | 上行 | NI +13% / FCF 同步 | 优秀 |
| **000333 美的** | 6-8% | 上行 | NI +5% / FCF +10% | 优秀 |
| **000651 格力** | 8-10%(高股息) | 平稳 | NI 平稳 / FCF 高 | 优秀 |
| **600036 招行** | -- (银行不适用) | -- | -- | 银行用 ROE 估值 |
| **300750 宁德** | 3-5%(扩张期 CapEx 高) | 波动 | NI +50% / FCF 偏低 | 中等(扩张期) |

→ **真信号**:扩张期公司(宁德 / 比亚迪) FCF 偏低是正常 · 不应严格 FCF Yield 评估
→ 成熟期公司(茅台 / 美的 / 格力) FCF Yield > 5% = 真现金流好

### F · 防 FCF 陷阱 4 大铁律

❌ **禁止**:
- 凭 NI 高判断现金流好(忽视 WC 陷阱)
- 凭 EBITDA 估值(EBITDA 不扣 CapEx · 高估)
- 凭单年 FCF 判断(必须看 5y 趋势)
- 把扩张性 CapEx 当烧钱(扩张期 ≠ 烧钱)

✅ **必做**:
- FCF + Owner Earnings + 5y 趋势 三层估值
- WC 陷阱必查(应收 / 存货 / 应付 yoy)
- 跟 NI 偏离 > 30% = 警惕(NI 虚增)
- 行业差异:成熟期看 FCF / 扩张期看 NI

### G · 格力 50-100 亿回购真案例(✅ 真核 数字纠正)

#### 真情境

- **格力(000651)**:多年大额回购
- **真核数字**:「50-100 亿区间」待证(6f 批联网只核到:格力第一大股东珠海明骏 2026-02-25 公告拟减持 2% ≈ 43 亿 · 原因偿还贷款;美的 2025-03 公告 50~100 亿注销式回购 · 12 月完成近 100 亿)
- **真信号**:回购 + 高股息 + 高 FCF Yield = 真现金流公司(研究层论点持续性);大股东减持要看规模 % / 原因 / 与利好同窗(sell-strategy skill-59)

→ **真投资规则**:回购公司必查 FCF Yield + 股息率(双指标)· 不允许凭感觉

## 本方法的判断字段与反方问题

- **判断字段**:`fcf_grade` 5 档 + FCF 两法(间接 NI 法 / 直接 ocf − CapEx 法 · 偏离 >15% 标)+ 5y 趋势 + `fcf_yield` + `owner_earnings` + `cash_conversion_rate` + WC 陷阱信号 + `valuation_grade` + 去向(估值锚 / 论点持续性 / `fundamental_kill` 候选)。
- **理由与证伪**:理由每条含 FCF 组件数据与来源;证伪写「什么数据出现就推翻 fcf_grade」(一句机器可判);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 维持性 CapEx 用折旧摊销近似,扩张期公司会高估 Owner Earnings —— 这家在扩张期吗?② OCF 高是不是靠压应付 / 预收(WC 陷阱反向)?③ FCF Yield 5% 在利率 1.7 ~ 2.5% 的 A 股是不是已经是「合理」而不是「低估」(阈值表是印象区间)?

## 输出格式

```markdown
[Skill 93 · L5+L7 · FCF 深度]

---
fcf_valuation_deep:
  stock_code: "600519"
  date: "YYYY-MM-DD"

  fcf_5y_trend: "稳定增长"
  fcf_5y_avg: 50_000_000_000
  fcf_yield: 0.04
  owner_earnings: 55_000_000_000
  cash_conversion_rate: 0.95
  working_capital_trap: false

  valuation_grade: "fair"

  reasoning: "茅台 5y FCF 500 亿 + 趋势稳定增长 · FCF Yield 4% · 转化 95% 极优 · 无 WC 陷阱 · Owner Earnings 550 亿 · 估值合理"
  confidence: 9
  color: 🟢

  citations:
    - "[MCP:china-invest-china-market.get_financial_statement@<date> 600519 20 季度]"
    - "[KB:companies/]"
    - "[HIST:decisions 同类 10 条]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

### 卖方共识对照

- 覆盖券商:N 家 · 一致 EPS:X.XX 元 · 评级分布:买入 X / 增持 Y / 持有 Z
- forward PE = 当前价 / 共识 EPS = X.X(vs 行业 Y.Y)
- PE 消化年数 X 年(已便宜 / 便宜 / 合理 / 偏贵 / 过贵)
- 安全边际%:(target_pe × consensus_eps - current_price) / current_price × 100 = +X%

## FCF 深度:茅台 FCF Yield 4% / 转化 95% / Owner Earnings 550 亿 · 置信度 9/10
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- 历史对照:query_decisions MCP(decisions 真表)
- 知识库:companies/ + narrative-cases/

## 真投资规则锚点

- **Owner Earnings = Buffett 真估值锚** · 不只看会计利润
- **FCF / 净利润 ≥ 0.8** = 优秀转化效率(PG 底座:2025 年报净利 >0 的 3,118 家里 OCF / 净利 ≥0.8 占 75.4% · ≥1.0 占 69.2% · 中位 1.55 · <0.5 占 17.5%(`financial_statements` · 2026-09-05)—— ≥0.8 是及格线不是优秀,优秀看 5 年稳定性与 WC 三项)
- **WC 陷阱识别** · 应收激增 / 存货激增 = 现金流虚假
- **5y FCF 趋势** > 单季度
- **MCP 真拉现金流** · 不允许凭训练数据
- **不出 action**:数据类只输出 FCF 信号

