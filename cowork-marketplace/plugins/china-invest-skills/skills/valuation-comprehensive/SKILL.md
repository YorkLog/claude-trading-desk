---
name: valuation-comprehensive
description: |
  估值方法库(数据类):给单股算合理估值三档(low / mid / high)与安全边际 —— 可比公司(同业倍数中位 + 龙头溢价 + 分位)、DCF(WACC + g + 终值 + 敏感性)、分部估值(segment + 控股折扣)、Buffett 5 类护城河(持续性)、FCF 深度(Owner Earnings + FCF Yield + WC 陷阱),再加估值膨胀 vs 业绩贡献拆解。产出估值锚三档(落方向图 key_stocks 四价与研判场一句)与离场证据 valuation_excess;买入资格不看估值,不出 action、不出仓位。Use when 用户或任务问「估值贵不贵 · 合理价多少 · PE 什么分位」「用 DCF 算一下」「多业务分部估值」「FCF 和净利差很多是不是陷阱」「涨这么多是估值膨胀还是业绩驱动」。关键词:估值 · 合理价 · 估值锚 · PE 分位 · DCF · WACC · Comps · 分部估值 · 护城河 · FCF · 估值膨胀。Do NOT use for:财报与共识兑现(earnings-comprehensive)、管理层 / 商业模式(company-fundamentals-comprehensive)、AH 溢价与海外同业(cross-market-comprehensive)、买卖评估(skill-38 / sell-strategy)。
disable-model-invocation: false
user-invocable: true
allowed-tools: Read Grep Bash mcp__china-invest-china-market__* mcp__china-invest-external-markets__* mcp__china-invest-query-intraday__* mcp__china-invest-ledger-read__*
---

# valuation-comprehensive · 估值综合(估值锚的算法库,不是买点)

## 它在系统里的位置(为什么不出 action)

估值在钱路里只出现在两处:① **研究层**的「动态合理估值」—— 方向图 `key_stocks` 四价(研判场 / ICR 写口)的「估值锚三档 low / mid / high」(本 cluster 是它的算法;覆盖档案 `companies/<code>/dossier.md` 是 2026-09-04 冻结的历史底稿 · 只读 · 锚可能已过期 · DEC-218 D2),研判场写方向论点时的估值一句,以及 D7 的目标价默认(点火票默认一个板幅、方向票默认方向图内十天可达位,庭可改);② **持仓侧**的离场证据 `valuation_excess`(估值过热 · 必附估值数据 · 段 A 裁)。🔴 **研究目标层三源并排**(DEC-263 E1 · 2026-10-03 · 方向页每晚机器算 `target_price_sources`,研究选一个写进 `target_price` 并标 `target_price_source`):① `system_eps_pe` = 票级系统 EPS(`system_eps_forward.eps.base`)× 自身 pe_ttm 历史中位(≥120 日)② `sell_side_median` = 券商 90 日目标价中位(`consensus_report_rc.max_price / min_price` 中点 · 标「叙事上限」)③ `geometric` = 点火位 ×(1 + 2 板幅)或 60 日前高;**目标低于现价照写并标 `below_price: true`**(已透支是读数不是缺位 · 全序闸对它放行目标侧);系统 EPS 算不出必写 `system_eps_not_computable_reason` ∈ cyclical / loss / restructuring / data_gap(每方向 ≥80% key_stock 有 typed 或原因,方向页逐方向印 🔴 / ✅)。腿价(甜点 / 确认)与目标是两层:腿价机器兜底必有,目标归研究。买入资格 = 在桌(方向内或主线上桌)∧ 本轮有点火 ∧ 红旗干净(三个机械事实 · DEC-300 A-4)∧ 段 ≠ `distribute`(段位必答不是闸 · DEC-287 E-1;距点火天数 / 离点火位是必答读数,不是条件 · DEC-298),**估值不在里面**(DEC-218 D7:缺目标价不是落选理由,RR 只印卡面);仓位 = 以损定仓(AGENT_IDENTITY §5)。口径:估值一律 `pe_ttm` + forward 共识 EPS,`pe_static` = 最新报告期净利年化,只作方向判读绝不单独当锚(AGENT_IDENTITY §4);市值走 `mcap_yi`。五个方法各答一问:同业比(16)/ 现金流折现(17)/ 多业务拆分(18)/ 护城河持续性(55 · 改的是 g 与终值可信度)/ 现金流质量(93);三法加权(Comps / DCF / SOP · SOP 权重 0.15 ~ 0.20 · applicability 低的降权)出三档,护城河与 FCF 是三档的持续性与质量注脚。**PG 底座说的一句话**:2024 ~ 2026 窗口里 pe_ttm 横截面十分位与自身分位对 t60 几乎没有预测力(下表),所以估值分位不是择时器 —— 它是论点持续性与离场证据的语言。北极星不变:业绩兑现时动态合理估值自然长到十倍是尾部结果,估值锚是研究层的尺子,不是下注层的闸。

## 方法表(想回答的问题 → 读哪份 → 产出)

| 想回答的问题 | 读哪份 | 产出 |
|---|---|---|
| 同业比贵不贵 · 龙头溢价 · 估值带分位 · 60 日横向排名 | `reference/skill-16-comps.md` | `iv_comps_range` + comps_grade + 分位(标窗口)+ 卖方共识对照 |
| 现金流折现值多少 · 对 WACC / g 多敏感 | `reference/skill-17-dcf.md` | `iv_dcf_range` + applicability + 假设块 + 敏感性矩阵 + 估值膨胀拆解 |
| 多业务公司拆开值多少 | `reference/skill-18-sum-of-parts.md` | applicability(先跑)+ 每 segment EV + 控股折扣 + `iv_sop_range` |
| 护城河深不深 · 能撑几年 | `reference/skill-55-moat-eval.md` | 5 类各分 + `moat_score` + `durability_years` + 5 年趋势 |
| 现金流是不是真的 · FCF Yield 多少 | `reference/skill-93-fcf-valuation-deep.md` | 两法 FCF + Owner Earnings + `cash_conversion_rate` + WC 陷阱 + `fcf_yield` |

典型组合:白马 = 16 + 17 + 55;成长 = 17 + 16(高分位由 devil-bias 出反方);多业务 = 18 + 各 segment 16;持仓估值监控 = 93 + 16。单个问题读对应一份;读全文再答,别只凭本文。

## 估值读数 ↔ 去向(全 cluster 共用 · 数字来自 2026-09-05 PG 复算)

> 读法:本表是 PG 复算的背景读法(表源 · 窗口 · n 逐行标);下单依据的同类基率只认 `query_form_base_rate`(DEC-309),本表数字不作买卖依据。

| 读数 | PG 读数 | 含义 | 去向 |
|---|---|---|---|
| 横截面 pe_ttm 十分位(每月首日 · `daily_quotes` 2024-01 ~ 2026-06 · 每档 n≈4,900) | t60 中位 −0.3 ~ −2.0% · 胜率 45 ~ 49%(十档几乎一样);t120 最低 PE 档 +1.3% < 中间档 +4.0 ~ 4.5%;亏损股 t60 +0.4% / 50.7%(n=18,233) | 估值分位在本窗口不是择时器 | 估值只进论点持续性与 `valuation_excess`,不进买点 |
| 自身 250 日 pe_ttm 分位桶(每月首日 · 2025-01 起) | <20% 分位 t60 −1.1% / 46.9%(n=9,194)· 20 ~ 50% +0.1% / 50.1% · 50 ~ 80% −0.4% / 48.8% · ≥80% −0.4% / 48.8%(n=16,566) | 「历史低位」同样不是买点 | 同上;dossier `pe_ttm_pctile` 字段的口径 |
| 指数 pe_ttm 现值(2026-09-04 · `index_valuation_daily` 2023 起) | 沪深 300 13.7(p50 12.4 · 10.3 ~ 14.9)· 创业板 37.7(33.0 · 22.9 ~ 55.2)· 中证 500 32.7(26.1 · 18.1 ~ 42.1)· 上证 15.9(14.0 · 11.7 ~ 17.9) | 全市场估值背景(风格见 quant-regime skill-69) | 研判场背景一句 |
| 申万行业 pe 分位(`sw_industry_daily` 2024 起 · 437 个行业) | `query_sw_industry_valuation` 可算行业 pe / pb 与 2024 起分位(极端值如养殖 pe 281 是周期底部利润坍缩,先看 pb) | 行业估值锚 | Comps 的行业中位来源之一 |
| 60 日涨幅 ≥100% / ≥200%(全市场) | t60 −8.4% / 36.8% · −14.4% / 28.9%(6e 批) | 估值膨胀驱动的涨幅倾向回归 | 拆解 ≥60% 估值贡献 → `valuation_excess` 候选 · 研判场论点复审 |
| 沪电 XXXXXX pe_ttm 路径 | 2025-03-31 24.4x → 07-29 37.4x → 10-27 47.7x → 2026-09-04 42.4x(收 111.5);2025-03-31 → 12-31 +123% 对数拆分估值 64% / 业绩 36%(6e 批) | 旧「2024-12 22x → 31.8x / +61%」PG 不存在 | 案例改推演 |
| OCF / 净利(2025 年报 · 净利 >0 · n=3,118 · `financial_statements`) | ≥0.8 占 75.4% · ≥1.0 占 69.2% · 中位 1.55 · <0.5 占 17.5% | 「≥0.8 优秀」是及格线 | FCF 质量看 5 年稳定性与 WC 三项 |
| 商誉 / 净资产(同源 · n=2,860) | >30% 4.8% · >50% 2.1%(6f earnings 批) | 分部 / DCF 的净债务与减值风险注脚 | `redflag_daily` goodwill 档位(earnings skill-92) |

依据 ≥2 条读数;PG 只有 2024-01 起约 2.7 年,「5 年估值带分位」写不出来,引用时标窗口;指数级用 `query_index_valuation`(2023 起)。

## 工作流

1. **定对象与用途**:哪只票;是给方向图估值锚三档(研究层 · `key_stocks` 四价)、研判场方向论点的估值一句、持仓 `valuation_excess` 读数(段 A),还是用户对话问贵不贵。
2. **先用证据包行,缺才 query_***:候选票读证据包 F0 行 / 方向内点火榜行(目标价(源)· RR · 保本胜率 · D0 读数已印),持仓读证据包持仓页(D0 读数行 · 距目标 · `exit_quality_daily`),覆盖档案 `companies/<code>/dossier.md`(2026-09-04 冻结的历史底稿 · 只读 · 锚可能已过期 · DEC-218 D2)的估值锚三档与 L2 维只作旧值对照;包里没有的再走 PG 读口:`query_daily_quotes`(pe_ttm / pb / mcap_yi · 2024 起)· `query_index_valuation`(指数 2023 起)· `query_sw_industry_valuation`(行业 2024 起)· `query_financial_statements`(ocf / goodwill / eps · 20 季)· `query_main_business_segment`(分部)· `query_consensus_revision`(逐份研报 EPS / 目标价);实时价 / 共识均值 / 研报 / 公司画像 / 同业成员走 `get_realtime_quote_extended`(name 真核 · `pe_ttm` · `mcap_yi`)· `get_consensus_eps` · `get_research_reports` · `get_company_profile` · `get_industry_members`;Rf 走 `get_fred_series` / `get_china_macro`。时刻见 spec。
3. **按方法表做**:先判 applicability(DCF 现金流稳定度 · SOP segment 数)→ 选 2 ~ 3 法 → 每法出 low / mid / high 与置信度 → 三法加权出估值锚三档 → 护城河 / FCF 作持续性注脚 → 估值膨胀拆解(若近 60 日涨幅大)。估值带分位标窗口(PG 2.7 年,不写「5 年分位」)。
4. **翻成去向**:研究层 → 估值锚三档 + `method` 假设 + 「谁来推」的估值一句;持仓 → `valuation_excess` 读数(现价 vs mid / high · pe_ttm 分位 · 60 日涨幅拆解)供段 A;候选 → 目标价(源)供 F0(庭可改),不出买入结论。
5. **去向落库**(说了就要落库):估值锚更新 → 研判场 / ICR 写进方向图 `key_stocks` 四价(档案家族随 DEC-218 D2 退役 · 不回写 dossier);研判场 → `append_direction_delta(delta_type='note', text='[valuation] …')`;对话 → `record_decision(action='observe')` 议案带 `parent_decision_id`;持仓议案 → 段 A。
6. **反方**:庭主会话自写反向最强证据(DEC-316 · 高分位成长股的反方重点看估值之外的本票读数);研究层压测与对话可调 `devil-bias-comprehensive`;各 reference 末尾「本方法的判断字段与反方问题」只列该方法特有的反方问题。

## 输出结构

```
## 估值 · <code name[MCP 真核]> · <日期> · 现价 X(pe_ttm Y · mcap Z 亿)
- 三法:Comps low/mid/high(peer N 家 · 龙头溢价 %)· DCF low/mid/high(WACC · g · 终值占比 · applicability)· SOP(若适用)
- 估值锚三档:low / mid / high(加权与权重)· 现价距 mid %  · 安全边际 %
- 分位:自身 pe_ttm 分位(窗口 2024 起)· 行业 pe 分位 · 指数背景
- 持续性:moat_score · durability · FCF 两法 · cash_conversion · WC 陷阱
- 拆解(若 60 日涨幅 ≥50%):估值贡献 % / 业绩贡献 %
- 研究目标三源:system_eps_pe <价 · 或 not_computable 原因> / sell_side_median <价 · 叙事上限> / geometric <价> · 选源 <…> · below_price 是 / 否
- 去向:方向图 key_stocks 四价 / 研判场一句 / valuation_excess 读数(段 A)/ F0 目标价(源)
- 反方:最强一条 disconfirming evidence
- 证伪:什么数据出现就推翻(一句可判 · 带数字 · 内容门 DEC-287 E-2)
```

名字一律 MCP 真核;引用按五件套内容门(见文件顶部注 · Citations 口径见 AGENT_IDENTITY §4);可引的 KB:`industries/<industry>/profile.md` 行业锚 · `companies/<code>/dossier.md`(冻结历史底稿 · 标日期),再配一条 PG / MCP 读数。

## 常见错法(为什么这样规定 · 数字来自 2026-09-05 PG 复算,脚本形态见 `_eval_workspace/README.md`)

- **把「目标价低于现价」写成缺位或留空**:那是「已透支」的读数,照写并标 `below_price: true`(DEC-263 E1 · 改前 29 只缺目标里多数是这一类)。
- **把 `consensus_report_rc.tp` 当券商目标价**:它是 tushare report_rc 的**利润总额(万元)**(000733 一行 tp=151,500 vs np=128,700);券商目标价在 `max_price / min_price`(近 90 日 38,362 份里 9,144 份有)。
- **把估值分位当买点或择时器**:横截面 pe_ttm 十分位 t60 中位 −0.3 ~ −2.0%、胜率 45 ~ 49%,十档一样;估值只进论点持续性与离场证据。
- **把「PE > 30 减仓」「5y FCF 下行 → 减仓 / 持续负 → 全清」「深化 = 长期持有 P0」当动作**:估值过热是 `valuation_excess` 读数,议案与终态在段 A;论点强弱归研究层,仓位归以损定仓。
- **把「估值反方之一 / 之二 / 之三」「R28 权重配套」当机制**:是三法加权出估值锚三档,旧 R 系列检查单已退役。
- **把「5 年估值带 90% 分位」写进结论**:PG 只有 2024-01 起约 2.7 年,分位必须标窗口;指数级 2023 起。
- **把「沪电 2024-09 ~ 12 +61% · 22 → 35 元 · 22x → 31.8x」当真案例**:PG 2024-Q4 −1.3% 且 2024 无 pe_ttm 值;能复算的是 2025-03-31 → 12-31 +123% 的对数拆分(估值 64% / 业绩 36%);KB 只记一次候选决策(第 ⑩ 型)。
- **把「估值膨胀 60%+ 持续 ≤90 天 = 回调 ≥20%」当 KB 提炼**:无逐案数据,待证;可引的是 60 日涨幅 ≥100% / ≥200% 后 t60 −8.4% / −14.4%。
- **把「FCF / 净利 ≥0.8 = 优秀」当高标准**:2025 年报 75.4% 的盈利公司 ≥0.8,是及格线;优秀看 5 年稳定性与 WC 三项。
- **把美的 / 温氏 / 茅台示例的数字当真核**:分部占比、FCF Yield、i 茅台增速都是训练数据估算,引用前走 `query_main_business_segment` / `query_financial_statements`(FCF 读 `fcf` 列 · 读法 skill-93 A 段)/ `get_financial_statement` / WebSearch;「格力 50-100 亿回购」待证(联网只核到珠海明骏 2026-02 拟减持 2% ≈ 43 亿)。
- **把控股折扣 5 ~ 25% 当真值**:训练数据区间,待证(路径:A 股多业务集团市值 vs 分部 Comps 总和的历史折价)。
- **用 `pe_static` 当估值锚 / 用 `vals[44]` 流通市值当总市值**:`pe_ttm` + forward 共识;`mcap_yi`(AGENT_IDENTITY §4)。
- **把 KB 路径 `companies/<code>/profile.md` · `industries/<x>/comps_history.md` / `industry_moat_template.md` · `cross-mapping/<industry>/INDEX.md` · `narrative-cases/holding_companies/` · `methodologies/` 当存在**:公司档案是 `dossier.md`(77 / 88),cross-mapping 只有根 INDEX,其余不存在。
- **同业 peer / WACC / g 凭训练数据答**:peer 走 `get_industry_members`,Rf 走 FRED / 中债现值,g 走 `industries/<x>/profile.md` 行业锚。

## 评测

`evals/evals.json` 5 个场景(估值锚三档重算 / valuation_excess 读数 / 估值膨胀拆解 / 分部估值 / 护城河 + FCF);触发评测集在 `backups/skills_global/_eval_workspace/valuation-comprehensive/trigger_eval.json`(不随包)。
