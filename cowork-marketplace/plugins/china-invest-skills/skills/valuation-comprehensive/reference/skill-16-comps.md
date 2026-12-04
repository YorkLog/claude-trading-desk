> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 16 · Comps · 可比公司估值

> 类型:数据类 · 估值三法之一(Comps + DCF + SOP → 估值锚三档)

## 一句话定位

> 同业可比公司估值(PE / PB / EV/EBITDA / PS)中位 + 龙头溢价折价 + 估值带分位(窗口 = PG 2024-01 起约 2.7 年 · 结论必标窗口 · 不写「5 年」)· 输出 IV_comps 范围 · 给方向图「估值锚三档」(low / mid / high · `companies/<code>/dossier.md` L2 维)与持仓离场证据 `valuation_excess`(估值过热 · 附估值数据)提供输入。买入资格不看估值(DEC-218 D7:缺目标价不是落选理由 · RR 只印卡面);估值一律 `pe_ttm` + forward 共识 EPS,`pe_static` 只作方向判读(AGENT_IDENTITY §4)。

> ⭐ **研报潜台词解码(DEC-109 U5.5 · 不信名义评级)**:用卖方目标价/评级做估值对照时 · A 股券商有强制乐观偏差(减持/卖出几乎绝迹)· 看实质 > 名义 —「中性」≈ 实质看空 /「增持」≈ 中性偏谨慎 / 仅「买入」+ 目标价显著高于现价 = 真看多;**EPS 一致预期上修方向 + 斜率 > 评级**(评级不变但 EPS 悄悄下调 = 转空);**覆盖机构增减 = 卖方覆盖阶段读数,不是早期信号**(DEC-263 E2 取代 DEC-109 §1「卖方叙事 = 早期信号」:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367;30 日内被 1 家覆盖 t20 −2.9% vs 同日基线 +0.5% · n=1,958)· 过度共识(≥5 家 或 >2 家且 30 日 +≥3)= 拥挤读数 · 覆盖撤出 / 停更率 ≥50% = 卖方弃守(kill 预核 `sellside_abandon`)· 早期信号看机构脚印(建仓签名),不看卖方 · 措辞层层降级(买入 → 增持 → 中性)= 集体转向。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `peer_codes`(可选):同业 peer 列表 · 缺省由 MCP 自动取行业内
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `current_metrics`:PE_TTM / PB / EV_EBITDA / PS / market_cap
- `industry_peers`:5-8 同业 metrics 清单
- `industry_median`:行业中位 PE / PB / EV/EBITDA / PS
- `premium_discount`:溢价折价 + verdict(premium/fair/discount)
- `five_year_band`:5y 估值带 min/max/median + current_position 分位
- `iv_comps_range`:low / mid / high · fair_value_estimate
- `margin_of_safety_pct`:(IV - current_price) / IV
- `D14_signal`:high (≥30%) / medium (10-30%) / low (<10%)
- `consensus_summary`:卖方共识 EPS + 评级分布 + 30d 跳变 + forward PE
- `confidence`:1-10 整数 · 落库不上卡
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算估值)

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])                       # 实时行情 + 当前 PE/PB
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=8)         # 8 季度财报 ROE / 净利润
- mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=700)                  # 估值带:iFinD 段 2024-01 起 · 2019~2023 为 tushare 补深段(DEC-321 · `source_vendor` 分段 · 5 年分位可算 · 跨源要标窗口与来源;limit 按窗口放大 ·指数级用 query_index_valuation 2023 起 · 行业级 query_sw_industry_valuation 2024 起)
- mcp__china-invest-china-market__get_company_profile(<CODE>)            # 行业归类
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)       # 行业 peer 列表
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])  # iFinD 实时 PE_TTM / PB
- mcp__china-invest-china-market__get_consensus_eps(<CODE>)              # 卖方共识 EPS(45 家共识)
- mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)  # 90 天研报 + 评级分布
```

MCP 调用失败处理:
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许凭训练数据答同业 peer 列表

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业估值锚 + 龙头溢价规则)
- `knowledge-base/companies/<CODE>/dossier.md`(覆盖档案 · 2026-09-04 冻结的历史底稿 · 只读 · 锚可能已过期 · DEC-218 D2;本方法的落点 = 方向图 `key_stocks` 四价 · 2026-09-05 核:77 / 88 目录是 `dossier.md`)
- `knowledge-base/cross-mapping/INDEX.md`(海外 peer 映射 · 无分行业 INDEX · 2026-09-05 核)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):
- 引用 'industry' / '主营业务' 字段写论点前 · 必先 MCP `get_company_profile` + `search_announcement(days=365)` 真核对

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`comps_grade` 5 档(便宜 / 偏便宜 / 合理 / 偏贵 / 警示 · 对同业中位)+ `iv_comps_range` low / mid / high + 龙头溢价 / 折价 % + 估值带分位(标窗口)+ `margin_of_safety_pct` + 卖方共识对照段 + 去向(估值锚三档 / `valuation_excess` 读数)。
- **理由与证伪**:理由每条含同业数据(PE / PB / EV/EBITDA / PS 中位 · 龙头溢价 · 分位)带来源;证伪写「什么数据出现就推翻 comps_grade」(一句机器可判);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① peer 是不是凭训练数据凑的(`get_industry_members` 现查了没)?② 分位用的是哪个窗口(PG 只有 2.7 年,「5 年 90% 分位」写不出来)?③ 龙头溢价 30% 是行业真值(`industries/<x>/profile.md`)还是默认数?

## 同板块横向 60d 涨幅排名 + 跑赢/跑输识别(2026-05-09 全审计 ship · P1 类 同板块横向比较补全)

> 真核基础:大主线龙头 60d 横向 +60%+ 同板块领跑案例 ✅(WebSearch 真核 PCB 板块 2024-12 真涨幅排名)
> ⚠️ **持仓真案例已迁 KB**(2026-05-09 P0-3 标签生态清洗 ship · 防 in-context 偏好微调污染)· 详见 `knowledge-base/user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_*.md`

### 同板块横向 60d 涨幅排名(必走 hard-code)

Comps 估值(纵向跟自己历史比 + 跟同业中位比)+ **横向同板块 60d 涨幅排名**(把同业 peer 5-8 在 60d 内的真实股价表现真核)= 完整估值视角。

**真依据**:同业 peer 估值中位是静态参考 · 但短期(30-60d)跟"同板块横向涨幅排名"对照 → 识别龙头 / 跟风 / 落后:

| 60d 涨幅排名 | 同板块定位 | 估值含义 |
|---|---|---|
| top 1-3 | 🟢 板块龙头 | 估值溢价 +30-50% 合理 · 题材资金集中 |
| top 4-6(中位) | 🟡 跟风股 | 估值跟同业中位 ±10% 合理 |
| 倒数 1-3 | ⚪ 落后股 | 估值折价 -10-20% · 跟不上行业 β |
| 远超板块龙头(>+200% / 60d) | 🔴 拥挤读数 | 估值已透支 · 拥挤读数(进仓位与止损 · 不定段 · DEC-312)(PG 60 日涨幅 ≥200% 后 t60 −14.4% / 28.9%)· devil-bias skill-83 |
| 远落后板块(<-50% / 60d) | 🔴 警示出问题 | 个股 alpha 反向 · 必查治理黑天鹅 / 业绩雷 |

### 同板块横向 +60%+ 真案例通用模板(详见 KB 真案例)

**通用模板**:某主线龙头(标的 X)在主升期 60d 涨幅 +60%+ 同板块横向领跑(skill-49 偏见识别"估值膨胀 60% / 业绩 40%"案例)。

| 同板块 peer 排名 | 60d 涨幅 | 当前 PE | 估值带分位(标窗口) |
|---|---|---|---|
| 1. 板块龙头 | **+60%+** | 35x | 90% 分位 |
| 2. 二线 | +35% | 28x | 70% 分位 |
| 3. 三线 | +28% | 25x | 60% 分位 |
| 4. 跟风 | +18% | 22x | 50% 分位 |
| 5. 落后 | +12% | 20x | 40% 分位 |
| 板块中位 | +28% | 26x | 60% 分位 |

**真核数据来源**:WebSearch 真核板块真涨幅排名 + Wind / 同花顺 行业涨幅榜 +60d 数据。

**估值教训通用**:
- ✅ 板块龙头 +60%+ 真核 · 估值溢价合理(龙头 PE vs 行业中位 = +30-40%)
- ⚠️ 但估值带分位 ≥90%(窗口 2024 起)= 估值膨胀 / 业绩贡献拆解(skill-17 DCF 联动)
- ⚠️ 短期估值已透支 · 联动 devil-bias skill-49 偏见识别;「等业绩催化」= 兑现依据 `earnings_window` 未到 → 方向图 + advisory 观察腿(研判场 / 段 B)

**真案例引用**:XXXXXX 沪电「2024-12 月 +61%」PG 里不存在(2024-Q4 40.16 → 39.65 · −1.3%;2025-01-20 时 60 日累计 −7.2% · 6c 批);60 日累计最高是 2025-07-29 +97.8%(Q3)与 2025-10-27 +56.5%(Q4)。KB `XXXXXX_huidian/2026_05_06_wait_catalyst_v2.md` 只记一次候选决策;模板保留,案例改「推演」并按 PG 引

### 跑赢/跑输板块识别(α vs β 拆解)

```
个股 60d 涨幅 - 板块 60d 涨幅 = 个股 α(超额收益 / 跑赢板块部分)
板块 60d 涨幅 = β(行业整体上涨)
```

**真案例 α + β 拆解通用**:
- 个股 α = 60d 涨幅 - 板块中位 = **+30%+ 真 α**(主线龙头特征)
- β = 板块行业涨幅
- **真核结论通用**:α + β 双高 · 龙头地位稳固 · 但短期可能透支(详见 KB 002463 真案例)

**跨板块对照**:
- 跑赢板块 ≥+20%(α >+20%)= 真龙头 / 估值溢价合理
- 跑赢板块 +10-20% = 跟风强势 / 估值跟同业 ±10%
- 跟板块同步(α ±10%)= 跟风 / 估值跟中位
- 跑输板块 ≥-20%(α <-20%)= 个股 alpha 反向 · 必查问题

### 跟其他方法联动(cluster 口径)

- **本 cluster** skill-17 DCF(估值膨胀拆解)· **theme** skill-29(板块联动 · 个股 α 解读)· **devil-bias** skill-49(估值膨胀偏见)/ skill-83(反共识)· **earnings** skill-14 / 15(共识与兑现)
- **去向**:方向图估值锚三档(`key_stocks` 四价) · 持仓 `valuation_excess` 读数(段 A)· 研判场方向论点的估值一句

## 工作流(Phase 1-2)

### Phase 1: 数据收集
MCP 拉公司当前 metrics + 5y 历史 + 同业 peer 5-8 + 行业中位 + 共识 EPS + 评级。

### Phase 2: 估值计算 + 输出
- 计算溢价折价 vs 行业中位
- 计算估值带分位(标窗口)+ current_position
- 算 IV_comps low/mid/high(行业中位 × 龙头溢价系数)
- 算 margin_of_safety_pct
- 评 D14 signal

## 输出格式

```markdown
[Skill 16 Comps · L1+L4+L5+L7 · 月度更新]

---
comps_valuation:
  stock_code: "688256"
  stock_name: "寒武纪"
  industry: "AI 算力"
  evaluation_date: "2026-04-29"

  current_metrics:
    PE_TTM: 80
    PB: 12
    EV_EBITDA: 65
    PS: 30
    market_cap: "1500 亿"

  industry_peers:  # 5-8 同业
    - code: "688041"
      name: "海光信息"
      PE: 60
      PB: 8
      market_cap: "1200 亿"
    - code: "300474"
      name: "景嘉微"
      PE: 50
      PB: 6
      market_cap: "300 亿"

  industry_median:
    PE: 60
    PB: 8
    EV_EBITDA: 50
    PS: 22

  premium_discount:
    PE_premium_pct: 0.33    # 公司 80 / 中位 60 = +33%
    PB_premium_pct: 0.50
    verdict: premium         # premium / fair / discount
    reason: "龙头溢价 30% + 增速溢价 5% · 总 35%(行业平均 30%)· 略偏贵"

  five_year_band:
    PE_5y_min: 30
    PE_5y_max: 120
    PE_5y_median: 65
    current_position_percentile: 75   # 75% 分位 · 偏高

  iv_comps_range:
    low: 60                  # 行业中位 × 估值溢价折价
    mid: 80                  # 当前
    high: 120                # 5y 高位
    fair_value_estimate: 75  # 行业中位 × 1.25 龙头溢价

  margin_of_safety_pct: -0.07   # (75 - 80) / 75 · 当前略贵
  D14_signal: low               # high (≥30%) / medium (10-30%) / low (<10%)

  consensus_summary:
    coverage_brokers: 23
    eps_2026_consensus: 1.85
    eps_min_max: [1.20, 2.50]
    rating_distribution: { buy: 12, increase: 8, hold: 3, decrease: 0, sell: 0 }
    rating_changes_30d: { upgrade: 2, downgrade: 1 }
    forward_pe: 43.2
    pe_consumption_years: 4.5
    margin_of_safety_pct: -0.05

  falsification: "若 30 天内分析师集体下调 2026 EPS ≥ 8% / 实际 Q1 EPS / 一致预期 < 75% / 评级跳变下调 ≥1 级(买入→中性) / PE 消化年数 > 5 年 → 估值溢价证伪 · 应重新评 IV_comps"

  citations:
    - "[MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29] PE_TTM 80"
    - "[MCP:china-invest-china-market.get_consensus_eps@2026-04-29] 23 家共识 EPS 1.85"
    - "[MCP:china-invest-query-intraday.query_daily_quotes@2026-04-29] 估值带(2024-01 起)30-120"
    - "[KB:industries/] 龙头溢价 30%"
    - "[KB:companies/] 寒武纪行业归类"
    - "[HIST:decisions stock=688256] 历史 5 次决策"

  confidence: 7
  color: 🟡
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## Comps Valuation · 688256 寒武纪 · IV_comps 中枢 75 元

🟡 当前 80 / IV 中枢 75 / margin_of_safety -7% · 略偏贵 · D14 signal=low

[同业 metrics 表 + 5y 估值带 + 龙头溢价分析]

### 卖方共识对照
- 覆盖券商:23 家(头部 12:中信/中金/招商/...)
- 2026 一致 EPS:1.85 元(min 1.20 / max 2.50 · 行业均值 1.50)
- 评级分布:买入 12 家 / 增持 8 / 持有 3 / 减持 0 / 卖出 0
- 30 天评级跳变:2 上调 / 1 下调
- forward PE:43.2(行业 35.0)
- PE 消化年数(target_pe=30):4.5 年(偏贵)
- 安全边际%:-5%
- 我们判断 vs 共识:共识更乐观 · 我们认为龙头溢价已 priced in
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 表:decisions(PE 走 get_realtime_quote_extended / query_daily_quotes)
- 知识库:industries/ + companies/ + cross-mapping/

## 真投资规则锚点

- **同业 peer 5-8 个** · 不允许凭训练数据答 peer 列表(MCP 必查)
- **估值带分位(标窗口)** · 只看当前 PE 不够 · 看历史位置
- **龙头溢价 30% 锚** · 行业差异 20-50% · 知识库 industries/ 给真值
- **共识 EPS 对照必出** · 卖方共识跟我们判断的差异是核心信号
- **D14 signal 三档** · high (≥30%) / medium (10-30%) / low (<10%) margin_of_safety
- **DCF applicability=low(成长股早期 / 周期股 / 亏损公司)时 Comps 权重升高** · 跟 DCF/SOP 加权 → 估值锚三档
- **PG 底座(全市场 · 2026-09-05)**:横截面 pe_ttm 十分位(每月首日 · `daily_quotes` 2024-01 ~ 2026-06 · 每档 n≈4,900)→ t60 中位全部在 −0.3 ~ −2.0%、胜率 45 ~ 49%,最低 PE 档 t120 +1.3% 反而低于中间档 +4.0 ~ +4.5%,亏损股(pe_ttm ≤0 · n=18,233)t60 +0.4% / 50.7% —— **本窗口里估值分位不是择时器**;估值是论点持续性与离场证据(`valuation_excess`)的语言,不是买点。指数级 2026-09-04:沪深 300 pe_ttm 13.7(2023 起 p50 12.4 · 区间 10.3 ~ 14.9)· 创业板 37.7(33.0 · 22.9 ~ 55.2)· 中证 500 32.7(26.1 · 18.1 ~ 42.1)· 上证 15.9(14.0 · 11.7 ~ 17.9)

