> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 18 · Sum-of-parts · 分部估值

> 类型:数据类 · 估值三法之三 · 多业务公司专用

## 一句话定位

> 多业务公司分部估值 · 每个业务 segment 独立用 Comps 或 DCF 估值 · 然后总和 + 控股折扣 + 净债务调整 · 输出 IV_sop · 给方向图估值锚三档提供输入。**单一业务公司本 Skill 不适用**(applicability=NA · 不出报告)。

## 输入契约

- `stock_code`(必需):6 位股票代码 · 必须 ≥2 个业务 · 每个 ≥10% 营收
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `applicability`:NA / medium / high(2 业务 = medium · ≥3 业务 = high · 单一业务 = NA 不出报告)
- `segments_count`:有效 segment 数(≥10% 营收)
- `segments_breakdown`:每 segment EV + 估值方法 + revenue_pct + 关键 metrics
- `segments_total_ev`:总和
- `holding_discount`:控股折扣(5-25% · 历史均值 10%)
- `ev_after_discount`:折扣后总 EV
- `net_debt_adjustment`:debt / cash / net_debt
- `equity_value`:股权价值
- `iv_per_share`:每股 IV
- `iv_sop_range`:low / mid / high
- `margin_of_safety_pct`
- `D14_signal`:high / medium / low
- `confidence`:1-10 · 落库不上卡(DEC-171)· (applicability=medium 自动 -1 档)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算估值)

## 适用度判定(必先跑)

```python
# ⭐ DEC-117:优先 query_main_business_segment 拿分部收入(bz_sales)+ 分段毛利率(更结构化 · fallback get_income_statement)
revenue_breakdown = query_main_business_segment(<CODE>) → 各 bz_item 分部收入 + 分段毛利率
segments_significant = [s for s in revenue_breakdown if s.revenue_pct >= 0.10]

if len(segments_significant) < 2:
    return "applicability=NA · 单一业务 · SOP 不适用 · 用 Skill 16 Comps + Skill 17 DCF"
elif len(segments_significant) == 2:
    return "applicability=medium · 2 业务 · SOP 权重建议 0.15"
else:
    return "applicability=high · 多业务 · SOP 权重建议 0.20"
```

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-query-intraday__query_main_business_segment(<CODE>)  # ⭐ DEC-117 PG-first 优先 · 分部收入 + 分段毛利率(SOP 业务拆分核心数据源 · 比 income_statement 主营拆分更结构化 · 按报告期多期)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='income', periods=20)         # 5y 营收 + 主营拆分(趋势补充 / fallback)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='balance', periods=4)             # 净债务调整
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=8)         # 各 segment 净利润
- mcp__china-invest-china-market__get_company_profile(<CODE>)            # 主营业务 + 行业归类
- mcp__china-invest-china-market__search_announcement(<CODE>, days=730)  # 2 年公告(分部披露)
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])                        # 当前价
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)       # 每 segment 同业
```

MCP 调用失败处理:
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许凭训练数据答 segment 营收占比

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/industries/<industry_per_segment>/profile.md`(每 segment 行业 PE 锚)
- `knowledge-base/companies/<CODE>/dossier.md`(2026-09-04 冻结的历史底稿 · 只读 · 锚可能已过期 · DEC-218 D2 · 2026-09-05 核:77 / 88 目录是 `dossier.md`)
- `knowledge-base/narrative-cases/`(平铺文件 · 无 `holding_companies/` 子目录 · 控股折扣区间 5-25% 来自训练数据 · 待证,复算路径:A 股多业务集团市值 vs 分部 Comps 总和的历史折价)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):
- 引用 'segment_revenue_pct' 字段写论点前 · 必先 MCP 真核对最近 1 年真业务

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 多业务公司分部估值 + 控股折扣真核(2026-05-09)

### A · 分部估值流程 hard-code

| 步骤 | 内容 |
|---|---|
| **1. 业务拆分** | 按主营业务拆 N 个 segment(财报附注 + 业务描述)|
| **2. 各 segment 独立估值** | 用 Comps(同业 PE / PS / EV/EBITDA)或 DCF |
| **3. 总和** | Σ 各 segment 估值 |
| **4. 控股折扣** | 多业务集团折扣 -10 至 -30% |
| **5. 净债务调整** | 总市值 = 业务总和 - 净债务 |

### B · 控股折扣 hard-code(真核)

| 业务类型 | 控股折扣 | 真案例 |
|---|---|---|
| **业务相关性高(同行业)** | -10 至 -15% | 美的(家电)/ 比亚迪(车 + 电池)|
| **业务相关性中(产业链)** | -15 至 -20% | 美的(家电 + 机器人)|
| **业务相关性低(跨行业)** | -20 至 -30% | 综合性集团 |
| **业务相关性极低(VIE / 跨境)** | -30 至 -40% | 中概股 + A 股双重上市 |

### C · 示例架构 · 美的(000333)分部估值(分部占比与估值锚是训练数据估算 · 引用前走 `query_main_business_segment` 现查 · 非真核)

#### 业务拆分(2024 数据)

| Segment | 营收占比 | PE 估值锚 | 估值 |
|---|---|---|---|
| 暖通空调 | ~45% | 12-15x | 1500-1800 亿 |
| 消费电器 | ~25% | 15-20x | 800-1100 亿 |
| 机器人(库卡) | ~12% | 30-40x(成长溢价)| 400-550 亿 |
| 智能制造 | ~10% | 20x | 250-300 亿 |
| 物流 / 其他 | ~8% | 15x | 150-200 亿 |
| **总和** | -- | -- | **3100-3950 亿** |
| 减:净债务 | -- | -- | -200 亿 |
| 减:控股折扣 -15%(业务相关性中) | -- | -- | -440-560 亿 |
| **真分部估值** | -- | -- | **2460-3190 亿** |

→ **真信号**:跟当前市值对照 · 偏离 +20%+ = 偏低估 / -20%- = 偏高估

### D · A 股分部估值典型公司

| 公司 | 主营 segment | 真核 |
|---|---|---|
| **000333 美的** | 空调 + 消费电器 + 机器人(库卡) | 中等业务相关性 · 折扣 -15% |
| **600519 茅台** | 飞天 + 系列酒 + i 茅台 | 高相关性 · 折扣 -10% |
| **300750 宁德时代** | 动力电池 + 储能 + 电池回收 | 高相关性 · 折扣 -10% |
| **002594 比亚迪** | 整车 + 电池 + 电子(代工) | 中等相关性 · 折扣 -15% |
| **600036 招行** | 零售 + 公司 + 投行 | 高相关性 · 折扣 -10% |
| **601318 平安** | 寿险 + 财险 + 银行 + 投资 | 中等相关性 · 折扣 -15% |
| **603259 药明康德** | CRO + CDMO + 临床 | 中等相关性 · 折扣 -15% |

### E · 防分部估值陷阱 4 大铁律

❌ **禁止**:
- 不拆 segment 凭整体 PE 估值(高估 / 低估都可能)
- 凭训练数据估值(必查行业最新 Comps)
- 忽略控股折扣(多业务必折扣)
- 忽略净债务(高负债公司净债务影响大)

✅ **必做**:
- 财报附注真核 segment 营收 + 利润
- 各 segment 用同行业 Comps(skill-16 联动)或 DCF(skill-17 联动)
- 控股折扣 -10 至 -30% 区间(看业务相关性)
- 净债务 = 总有息负债 - 现金等价物

## 本方法的判断字段与反方问题

- **判断字段**:`applicability`(NA / medium / high · 先跑)+ `segments_breakdown`(每 segment 估值方法 + EV)+ 控股折扣 + 净债务 + `iv_sop_range` + `margin_of_safety_pct` + 去向(估值锚三档 · SOP 权重 0.15 / 0.20)。
- **理由与证伪**:理由每条含一个 segment 的数据与方法;证伪写「什么数据出现就推翻 sotp_grade」(一句机器可判);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① segment 占比是 `query_main_business_segment` 现查还是训练数据(美的示例就是估算)?② 控股折扣取 10% 还是 25%,差的是 IV 的 15%,依据在哪?③ 净债务有没有算表外(担保 / 永续债)?

## 工作流(Phase 1-4)

### Phase 1: 适用度判定
读 stock_code → MCP 拉主营拆分 → 判定 segments_count + applicability。

### Phase 2: 每 segment 独立估值
- 周期型 segment(养殖 / 饲料 / 钢铁)→ Comps PE
- 成长型 segment(科技 / 平台)→ DCF
- 稳定型 segment(消费 / 银行)→ Comps PE 或 DCF 双跑

### Phase 3: 总和 + 折扣 + 净债务
- segments_total_ev = Σ segment_ev
- ev_after_discount = total × (1 - 控股折扣)
- equity_value = ev_after_discount - net_debt
- iv_per_share = equity_value / shares

### Phase 4: 输出 + 敏感性
- 控股折扣 ±5%(5-25% 范围)→ low / mid / high
- 关键 segment PE ±20% → 敏感性

## 输出格式

```markdown
[Skill 18 SOP · L5+L6+L7 · 半年度更新 · 多业务专用]

---
sop_valuation:
  stock_code: "300498"             # 例:温氏股份(养殖 + 饲料 + 屠宰)
  stock_name: "温氏股份"
  evaluation_date: "2026-04-29"

  applicability: high              # NA / medium / high
  segments_count: 3

  segments_breakdown:
    - segment: "养殖(生猪+肉鸡)"
      revenue_pct: 0.65
      revenue: "650 亿"
      segment_ev_method: "Comps · 行业 PE 12"
      segment_pe: 12
      segment_net_profit: "30 亿"
      segment_ev: 360               # 30 × 12

    - segment: "饲料"
      revenue_pct: 0.20
      revenue: "200 亿"
      segment_ev_method: "Comps · 行业 PE 18"
      segment_pe: 18
      segment_net_profit: "10 亿"
      segment_ev: 180

    - segment: "屠宰深加工"
      revenue_pct: 0.15
      revenue: "150 亿"
      segment_ev_method: "DCF · WACC 10% · g 3%"
      segment_dcf_ev: 80

  segments_total_ev: 620

  holding_discount: 0.10            # 10% · 历史均值
  ev_after_discount: 558

  net_debt_adjustment:
    debt: 100
    cash: 50
    net_debt: 50

  equity_value: 508                 # 558 - 50

  shares_outstanding: 6.5
  iv_per_share: 78                  # 508 / 6.5

  current_price: 70

  iv_sop_range:
    low: 65                         # 悲观(养殖 PE 10 + 折扣 15%)
    mid: 78                         # 基准
    high: 90                        # 乐观(养殖 PE 15 + 折扣 5%)

  margin_of_safety_pct: 0.10        # (78 - 70) / 78
  D14_signal: medium                # high (≥30%) / medium (10-30%) / low (<10%)

  falsification: "若养殖业务 segment 占比从 65% 跌到 < 50%(业务结构突变)/ 行业 PE 中位跳水 ≥ 30% / 30 天内分析师集体下调 2026 EPS ≥ 8% → SOP 估值证伪 · 应改 Comps 主导"

  citations:
    - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29] 主营拆分 5y"
    - "[MCP:china-invest-china-market.search_announcement@2026-04-29] 分部披露"
    - "[KB:industries/] 养殖行业 PE 锚 12"
    - "[KB:industries/] 饲料行业 PE 锚 18"
    - "[KB:narrative-cases/] 控股折扣历史 5-25%"
    - "[HIST:decisions stock=300498] 历史 5 次决策"

  confidence: 7
  color: 🟡
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## SOP Valuation · 300498 温氏股份 · IV_sop 中枢 78 元

🟡 当前 70 / IV 中枢 78 / margin_of_safety 10% · medium signal · applicability=high

[3 segments 详细估值 + 控股折扣 + 净债务调整]
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 表:decisions(peer 折扣走 KB/研报)
- 知识库:industries/(每 segment 对应)+ companies/<code>/dossier.md

## 真投资规则锚点

- **applicability NA 不出报告** · 单一业务公司用 Comps + DCF 即可
- **每 segment 独立估值方法** · 周期型 Comps / 成长型 DCF / 稳定型双跑取均
- **控股折扣 5-25%** · 历史均值 10% · 业务多元化程度 + 控股结构决定
- **净债务调整必须** · EV → equity 不能直接相加
- **三法加权权重** · applicability=high 权重 0.20 / medium 0.15 / NA 0(旧「R28 检查单」已退役,权重是方法不是闸)
- **业务 segment 阈值 ≥10% 营收** · 不允许 5% 也算 segment 凑数

