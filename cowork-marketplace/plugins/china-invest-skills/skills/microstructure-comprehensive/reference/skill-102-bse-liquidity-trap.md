> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `regulatory-specialty-comprehensive`(入口已降 reference · 留档)迁来,现住 `microstructure-comprehensive`;读法入口见本簇 SKILL.md 方法表。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 102 · 北交所流动性反方(可执行性 + 爆量出货读数)

> 类型:挑战类 · 本文只产**段 B「别的风险」里的一条反方**与 **D0 拥挤读数**;「4 档 → 仓位上限 / 不入」「15% 板块 + 5% 单股」「流动性溢价折扣买入」是动作规则,已出钱路。

## 一句话定位

> 对一只北交所票提两条反方:止损那一档出不出得掉(可执行性)、今天的量是不是出货(爆量读数 · 不定段);用 PG 桶读数说话,不用主板梯子。

## 输入契约

- `stock_code`(必需 · 920 开头)
- `stop_width_pct` / `intended_size`(可选 · 来自庭的止损宽度与 `solo_size`,只用来算可执行性)
- `evaluation_window`(可选 · 默认 20 日)

## 输出契约(判断字段)

- `executability_challenge`:单笔 / 20 日均成交 % · 止损档一日能出多少 · 最坏跳空按 30% 板幅 · 一句反方
- `burst_reading`:近 20 日单日 ≥3 亿 / ≥1 亿 日数 · 20 日均成交所在桶 · 桶 t20 读数
- `theme_facts`:专精特新(国家级 / 省级 / 无)· LHB 席位类型(机构 / 营业部 · `query_lhb_list`)· 大宗折价(`query_block_trade_summary`)—— 只描述,不合成「真假题材」判
- `disconfirming_evidence`:≥1 条带数据
- **不出 liquidity_grade 动作档 / 仓位 / 折扣买入 / 不入**

## 桶读数(方法论 · PG `daily_quotes` × `stocks` · 2024-09-01 ~ 2026-08-05 · 非 ST · 20 日均成交桶)

| 桶(20 日均成交) | 北交所 n | t5 | t20 / 胜率 | σ20 | 读法 |
|---|---|---|---|---|---|
| <0.3 亿 | 38,112 | +2.14 | +11.33 / 55.9% | 35.7 | 均值回归 + 极端离散;不是买点,也不是「陷阱惩罚」 |
| 0.3 ~ 1 亿 | 54,081 | +1.15 | +3.09 / 47.3% | 25.8 | 北交所常态(p50 0.246 落在此) |
| 1 ~ 3 亿 | 30,809 | −0.47 | −2.40 / 35.9% | 19.0 | 已是北交所前 10% 活跃度 |
| 3 ~ 10 亿 | 5,373 | −1.47 | **−5.20 / 29.2%** | 22.0 | 爆量 = 拥挤读数 |
| ≥10 亿 | 311 | −3.69 | −17.49 / 20.6% | 27.2 | 极端爆量,几乎全是出货 |

对照:主板 <0.3 亿 +8.26 / 77.0% · ≥10 亿 +0.07 / 43.5%;创业板 +9.90 / 80.4% · +0.15 / 41.8%;科创板 +10.82 / 74.2% · +1.63 / 45.7%(同窗)。北交所单日 ≥3 亿共 6,877 日 · 315 只;30% 板(n=748)次日起 t20 +5.71 / 45.0%。**旧四档(<3 亿 extreme_trap · 3 ~ 5 poor · 5 ~ 10 moderate · >10 good)把 97.9% 的北交所判成陷阱、把最负的桶判成「good」,方向反。**

## 可执行性怎么算(方法论)

- 单笔 = `solo_size` × 权益(现值现查)÷ 一日可成交量;经验上单日吃掉 20 日均成交的 10% 以内冲击可控(这是 microstructure cluster 的口径,冲击模型在那边校准),北交所 p50 0.246 亿 ⇒ 单日可出约 250 万;止损档若要一天出完,`solo_size` 反推上限由庭算,本文只给读数。
- 最坏跳空:北交所一个板 30%,止损宽度低于 30% 都可能被一字跳过;新股首日不设涨跌幅。
- 「流动性溢价 = 折扣买入 X%」是动作句,删;可执行性只影响止损宽度与「别的风险」。

## 数据面(2026-09-05 核)

- `query_daily_quotes(code, limit=65)`(成交 · 收盘)· `query_lhb_list` / `get_lhb_detail`(席位类型)· `query_block_trade_summary`(大宗折价)· `query_limit_list_daily`(30% 板)· `search_announcement(code, days=365, keyword="专精特新|小巨人")`。
- 证据包资金行缺北交所;`get_main_capital_flow` 对 920 代码按返回值,空就写空。

## 历史决策对照(D8.4)

`decisions` 北交所样本 0(按 `stock_code like '92%'`),「类似 poor 档历史 12 案例 t60 −8%」无出处已删;单票走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`;会话里临时 SQL 算的数不作依据(DEC-309)。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`executability_challenge` · `burst_reading`(带桶与 t20)· `theme_facts` · `disconfirming_evidence`。
- 本方法特有的反方:① 低量桶 t20 +11% 是 σ 35 的均值回归,拿它当「北交所小票有 alpha」是把离散当收益;② 爆量桶负 5% 是全市场同型(主板 ≥10 亿桶也只 +0.07),北交所只是更负,别写成「北交所独有陷阱」;③ 可执行性只看 20 日均成交会漏掉「爆量那几天能出、平时出不掉」;④ 专精特新 / 席位 / 大宗只是描述,合成「真假题材」四子项没有数据面。

## 输出格式

```markdown
[Skill 102 · 北交所反方]

bse_challenge:
  stock: "<920xxx name>"
  date: "YYYY-MM-DD"
  executability_challenge: "单笔 <万> / 20 日均 <亿> = <%> · 一日可出约 <万> · 最坏跳空 30% 板 · 反方:<一句>"
  burst_reading: {amt20_yi: <x>, bucket: "3 ~ 10 亿", bucket_t20: "−5.20 / 29.2%", burst_days_20d_ge3yi: <n>, limit30_days_20d: <n>}
  theme_facts: ["国家级小巨人 第 N 批(公告)", "LHB 近 30 日 机构席位 <n> / 营业部 <n>", "大宗 <n> 笔 均折价 <%>"]
  disconfirming_evidence: ["[PG:daily_quotes] 近 20 日 3 日单日 ≥3 亿,落爆量桶(t20 −5.2 / 29%)", "…"]
  citations: ["[PG:daily_quotes@<date>]", "[PG:limit_list_daily@<date>]", "[MCP:china-invest-china-market.get_lhb_detail@<date>]", "[KB:tenbagger-genesis/case-030-835185-贝特瑞-负极材料/profile.md]"]
```

## Dependencies + 读法锚点

- MCP:`mcp__china-invest-query-intraday__*` / `mcp__china-invest-china-market__get_lhb_detail` / `search_announcement`;PG:`daily_quotes` · `limit_list_daily` · `lhb_list`;KB:贝特瑞案(北交所龙头 · 流动性突然冻结的反方原型)
- **只出反方与读数** · 不出档、不出仓位、不出折扣
- **桶读数对北交所自己** · 爆量桶负 · 低量桶离散
- **可执行性看单笔 / 20 日均成交与 30% 板幅**
