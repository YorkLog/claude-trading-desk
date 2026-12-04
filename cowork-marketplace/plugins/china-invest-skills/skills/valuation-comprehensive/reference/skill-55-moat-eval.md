> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 55 · 护城河深度评估

> 类型:数据类

## 一句话定位

> Buffett 5 类经典护城河深度评估(品牌 / 网络效应 / 转换成本 / 成本优势 / 监管壁垒)+ 强度(1-10)+ 持续性(年限) · 生成综合 moat_score · 不出 action(数据类 · 供研究层论点与估值锚的「持续性」假设;护城河深浅改的是 DCF 的 g 与终值可信度,不是买卖动作)。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `eval_date`(可选):评估日期(默认今日)

## 输出契约

- `five_moat_scores`:5 类护城河各 0-10 评分
- `dominant_moat_type`:主导 1-2 类
- `moat_score`:综合 0-10(top2 平均)
- `durability_years`:持续性年限预估
- `financial_persistence`:财务持续性指标(ROE / 毛利率 / FCF)
- `risk_signals`:护城河弱化信号
- `confidence`:1-10 · 落库不上卡(DEC-171)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只生成 moat_score)

## Buffett 5 类经典护城河 hard-code

| 类型 | 描述 | A 股典型 | 美股典型 | 评分锚点(0-10) |
|---|---|---|---|---|
| **D13.1 品牌**(brand) | 用户付溢价 · 心智占位 | 茅台 / 海天 / 片仔癀 / 同仁堂 | Coca-Cola / Nike / LVMH | 1=无品牌力 / 5=区域品牌 / 10=全球公认 + 定价权 |
| **D13.2 网络效应**(network) | 用户越多 · 价值越大 · 平台型 | 腾讯(微信)/ 美团 / 抖音 | Visa / Mastercard / META / Google | 1=无网络 / 5=单边网络 / 10=双边强网络 + 赢家通吃 |
| **D13.3 转换成本**(switching) | 切换代价高 | SAP / 用友 / 金蝶 / 工业软件 / 微信生态 | SAP / Salesforce / Oracle / Adobe | 1=易切换 / 5=中等切换成本 / 10=切换 = 灾难 |
| **D13.4 成本优势**(cost) | 规模 / 资源 / 选址 优势 | 福耀玻璃(规模)/ 海螺水泥(资源)/ 顺丰 | Costco / Walmart / GEICO | 1=高成本 / 5=平均成本 / 10=极致低成本 + 持续 |
| **D13.5 监管壁垒**(regulatory) | 牌照 / 准入 / 资质 | 中烟 / 中石油 / 中国移动 / 银行 / 中药保护 / 公用事业 | 烟草 / 公用事业 / 银行 / 国防 | 1=无壁垒 / 5=普通牌照 / 10=极少数玩家 + 政策保护 |

## 综合 moat_score 公式

```
moat_score = (top2 类的均值)  # 多数公司在 1-2 类强 · 不是全 5 类强
durability_years = 该 1-2 类历史可持续年限(品牌 20+ / 网络 10+ / 转换 5-10 / 成本 5+ / 监管 5-10)
```

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_financial_statement(<CODE>, period="latest", statement_type="all")
  # 8 季度财报 · ROE 持续性 / 毛利率稳定度 / 净利率(品牌定价权代理) / FCF / 利润质量
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=20)
  # 5y 季度数据 · 长期持续性指标(FCF 直接读 fcf 列 · 万元 · 年初至今累计 · 读法见 skill-93 A 段「FCF 怎么取」)
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)
  # 行业成分股(用于市场份额对比)
- mcp__china-invest-china-market__search_announcement(<CODE>, days=365, keyword="并购|分红|定增|减持")
  # 公告(护城河事件:并购扩护城河 / 大股东减持削弱信号)
- mcp__china-invest-china-market__get_company_profile(<CODE>)
  # 主营业务 · 护城河类型识别
- mcp__china-invest-query-intraday__query_main_business_segment(<CODE>)
  # ⭐ DEC-117 分部收入/分段毛利率(皇冠明珠定价权量化 · 最高毛利分部=护城河价值高地 · 比整体毛利率精确 · DEC-116 卡点环)
```

## D8.3 · 知识库强制引用

- `knowledge-base/companies/<CODE>/dossier.md`(覆盖档案 L1 / L5 维 · 2026-09-05 核:77 / 88 目录是 `dossier.md`;无 moat_score 字段,写进维度正文)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业结构 · 2026-09-05 核:无 `industry_moat_template.md`)
- `knowledge-base/narrative-cases/<YYYY>_<题材>.md`(护城河演化历史案例 · 平铺文件)
- `knowledge-base/cross-mapping/INDEX.md`(全球同业对照 · 无分行业 INDEX)

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):引用主营业务 / 财务字段写论点前 · 必先 MCP 真核对最近 1 年真业务。KB 仅辅助 · MCP 实时为权威。

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架(SWOT / 五力 / BCG / 7S 等理论)
- ❌ 个人投资沉淀 / 个人哲学

知识库缺失处理:档案空 → "⚠️ 知识库无 <X> 档案 · 仅依靠公开数据 · data_gap(点名缺的源 · DEC-287 E-4)"。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · Buffett 5 维护城河 + 茅台真案例(2026-05-09)

### A · Buffett 5 类护城河 hard-code(真核 + 评分标准)

| 类型 | 0-10 评分标准 | 真案例 |
|---|---|---|
| **1. 品牌(Brand)** | 9-10 = 品牌溢价 ≥ 3x 同业 / 7-8 = 1.5-3x / 5-6 = 1-1.5x / 0-4 = 无溢价 | 茅台:溢价 4x · **9/10** |
| **2. 网络效应(Network)** | 9-10 = 用户 > 5 亿 + 日活率 > 50% / 7-8 = 1-5 亿 / 0-6 = 弱 | 微信:13 亿用户 + 日活 80% · **9-10/10** |
| **3. 转换成本(Switching Cost)** | 9-10 = 5y 不流失 + 数据 / 关系绑定 / 7-8 = 3-5y / 0-6 = 弱 | 招行 CRM 客户黏性:7-8/10 |
| **4. 成本优势(Cost Advantage)** | 9-10 = 单位成本 < 同业 -30% / 7-8 = -10 至 -30% | 海螺水泥:规模化单位成本 -25% · **8/10** |
| **5. 监管壁垒(Regulatory)** | 9-10 = 牌照稀缺(银行 / 券商 / 烟草)/ 7-8 = 高门槛 / 0-6 = 自由进入 | 工行:银行牌照 · **9/10** |

### B · 茅台 5 维护城河真案例(✅ 真核 D13 真分析)

#### 真核数据(WebSearch 2024-Q3 实证)

- **品牌(Brand)9/10**:
  - 茅台 53° 飞天定价 1499 元 / 普通白酒(剑南春 / 五粮液)400-1000 元 · 溢价 1.5-3.7x
  - i 茅台数字化销售平台 +267.16% 增长(2024 半年报 · 训练数据 · 引用前 WebSearch 核)= 品牌强化
  - 国宴专用 + 出口外交礼品
- **网络效应(Network)5/10**:
  - 白酒不属网络效应密集型行业 · 较低
- **转换成本(Switching Cost)8/10**:
  - 高端宴请 / 商务接待场景 · 茅台是默认选项 · 替换成本高(社交风险)
  - 茅台收藏 / 投资属性 · 老酒升值
- **成本优势(Cost Advantage)6/10**:
  - 赤水河流域不可复制(地理 + 微生物)· 真稀缺
  - 但单位成本 vs 五粮液 / 国窖 1573 不显著
- **监管壁垒(Regulatory)7/10**:
  - 白酒生产许可证 + 茅台镇地理标志保护
  - 近年政府反腐对消费场景有冲击 · 监管偏中性

→ **总评**:9 + 5 + 8 + 6 + 7 = **35/50 · 良好护城河+**(等同 Buffett 评分 7.0/10)
→ **真信号**:茅台护城河深但不全维度顶级 · 研究层论点持续性强;估值过热是持仓离场证据 `valuation_excess` 的读数(附 pe_ttm 与分位),不是「PE > 30 减仓」的动作句(2026-09-05 按 D12 改)

### C · 5 年趋势识别真核(深化 / 持平 / 弱化)

| 公司 | 5y 趋势 | 真信号 |
|---|---|---|
| 茅台 | 持平(2020-2025) | i 茅台数字化深化品牌 · 但反腐冲击场景 = 总体持平 |
| 工行 | 弱化(净息差收窄) | 银行牌照仍稀缺 · 但 LPR 下行 + 利率市场化 → 净息差收窄 = ROE 下降 |
| 平安 | 弱化(代理人减少) | 保险代理人 1000 万 → 200 万 · 渠道护城河弱化 |
| 招行 | 持平(零售护城河强) | 私行 AUM 持续增长 · 零售客户黏性强 = 持平偏深化 |
| 海螺水泥 | 弱化(基建投资下行) | 水泥需求随基建周期 · 2024-2025 弱化 |
| 比亚迪 | 深化(规模 + 技术) | 销量 vs 同业拉开 · 规模化 + 三电技术深化 = 护城河深化 |

→ **真信号**:5 年趋势"深化"= 研究层论点强度上调(方向图)/ "弱化"= 论点复审(`holding_thesis` kill 清单 `thesis_break` 候选);不是仓位句

### D · A 股特色护城河补充(超越 Buffett 5 类)

#### 中国市场特色 3 类护城河

| 类型 | 案例 | 真信号 |
|---|---|---|
| **政策护城河** | 中字头 / 中特估 / 国资委题材龙头 | 国资委名单内 · 政策保护 |
| **国产替代护城河** | 中芯 / 北方华创 / 海光 | 卡脖子领域 · 国家战略保护 |
| **专精特新护城河** | 北交所 + 国家级"专精特新"小巨人 | 政府倾斜资源 + 估值溢价 |

→ **真信号**:A 股投资必查 Buffett 5 + 中国 3 = 8 维度护城河

## 本方法的判断字段与反方问题

- **判断字段**:`moat_grade` 5 档 + 5 类各 0-10 + `dominant_moat_type` + `moat_score`(top2 平均)+ `durability_years` + 5 年趋势(深化 / 持平 / 弱化)+ `financial_persistence`(ROE 5y 均值与 σ · 毛利率稳定度 · FCF / NI)+ 去向(研究层论点 · DCF g 与终值可信度)。
- **理由与证伪**:理由每条覆盖 1 类护城河 + 财务持续性数据;证伪写「什么数据出现就推翻 moat_grade」(一句机器可判,如 ROE 3 年下滑 >5pp + 新进入者 ≥2);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 「品牌溢价 4x」是价格倍数还是毛利率差,同业口径一致吗?② 政策 / 国产替代护城河能撤掉 —— 政策一转向就没了,持续年限怎么写?③ 护城河深的公司是不是已经在估值里(pe_ttm 分位),深护城河 ≠ 便宜。

## 工作流(Phase 1-3)

### Phase 1: 财务持续性数据
8 季度 + 5y 财报 → 计算:
- ROE 5y 平均 + 标准差(持续性指标)
- 毛利率稳定度(品牌定价权代理)
- 净利率 vs 行业均值(成本优势代理)
- FCF / 净利润 5y 平均(护城河变现代理)

### Phase 2: 5 类护城河逐项评分
按 5 类锚点 + 行业 moat 模板 → 0-10 评分 · 主导 1-2 类

### Phase 3: 综合 moat_score + 持续性 + 输出
moat_score = top2 平均 · durability_years 估计 · 写入决策档案

## 输出格式

```markdown
[Skill 55 · L5+L7 · 5 类护城河]

---
moat_eval:
  date: "YYYY-MM-DD"
  stock_code: "600519"
  company_name: "贵州茅台"
  industry: "白酒"

  five_moat_scores:
    D13_1_brand: 10            # 品牌:绝对全球公认 + 极致定价权
    D13_2_network: 2           # 网络效应:无(白酒非平台型)
    D13_3_switching: 4         # 转换成本:中等(消费习惯)
    D13_4_cost: 5              # 成本优势:中等(品牌而非成本)
    D13_5_regulatory: 7        # 监管壁垒:中药保护品种类似 + 国资背景

  dominant_moat_type: ["brand", "regulatory"]
  moat_score: 8.5               # top2 平均 = (10 + 7) / 2

  financial_persistence:
    roe_5y_avg: 0.31              # ROE 5y 平均 31%(优秀)
    roe_5y_std: 0.045             # 标准差 4.5%(极稳定)
    gross_margin_5y_avg: 0.91     # 毛利率 91%(品牌力极强)
    fcf_to_ni_5y_avg: 0.95        # FCF / 净利润 = 0.95(护城河真变现)

  durability_years: 20

  reasoning: "茅台 = 品牌(10/10 全球绝对公认 + 极致定价权)+ 监管壁垒(7/10 中药保护类 + 国资) → moat_score = 8.5 / Buffett wonderful business"
  confidence: 9
  color: 🟢

  risk_signals:
    - "若 ROE 持续 3 年下滑 >5% · 品牌护城河弱化信号"
    - "若毛利率 5y 压缩 >5% · 定价权弱化"
    - "若大股东减持 >5% · 监管壁垒变量"

  citations:
    - "[MCP:china-invest-china-market.get_financial_statement@<date> 600519 8 季度]"
    - "[MCP:china-invest-china-market.search_announcement@<date> 600519 365d]"
    - "[KB:companies/]"
    - "[KB:industries/]"
    - "[KB:narrative-cases/]"
    - "[HIST:decisions 600519 moat 10]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## 护城河:茅台 moat_score 8.5 · 主品牌+监管 · 置信度 9/10
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 表:decisions
- 知识库:companies/ + industries/ + narrative-cases/ + cross-mapping/

## 真投资规则锚点

- **Buffett 5 类经典框架** · 不允许新造护城河类型
- **多数公司在 1-2 类强** · moat_score = top2 平均(不是全 5 类均)
- **持续性是护城河真核心**(ROE 5y σ 越小越强 · 毛利率稳定度)
- **MCP 真算财务持续性** · 不允许凭训练数据编 ROE
- **不出 action**:数据类只生成 moat_score · 由调用方决策类综合

