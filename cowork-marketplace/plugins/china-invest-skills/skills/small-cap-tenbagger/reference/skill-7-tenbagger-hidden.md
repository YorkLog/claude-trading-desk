> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 7 · 10 倍股潜伏期识别

> 类型:挑战类(综合判定 · 不出 action)

## 一句话定位

> 从 skill-6 输出(小盘股池 N=20-100)+ 叙事雷达输出(`theme-comprehensive` skill-8 reference · 叙事萌芽候选)综合判定 4 维度潜伏期特征(叙事 / 资金 / 估值 / 财务拐点)· 输出潜伏期候选清单(M=5-20)+ 每只的资金博弈阶段 ↔ `cycle_phase` + 是否推荐启动覆盖深研 · 不出 action。

## 输入契约

- `pool_from_skill_6`(可选 · 本 cluster 物理筛输出)
- `narrative_from_skill_8`(可选 · 叙事雷达输出)
- `stock_list`(可选 · 显式指定)

## 输出契约

- `tenbagger_candidates`:潜伏期候选 M 个 + 4 维度评分(0-10)
- `top_5_recommended`:推荐启动覆盖深研的 top 5
- `tenbagger_cases_matched`:KB 真匹配 3 案例(case_id + 5 因子相似度 + 历史涨幅)
- `tenbagger_5factor_score`:5 因子(证据强度排序 · 不换算倍数)
- `real_vs_zoo_judgment`:真核 vs 妖股 5 因子识别
- `capital_battle_phase`:资金博弈四阶段 + 对应 `cycle_phase`(accumulate / early_markup / distribute / unknown)+ ≥2 条读数
- 五件套字段(判断 / 置信度 / 反方理由 / 证伪 / Citations)按通用纪律(顶部说明)
- **不出 action**(供启动覆盖 / 机会评估综合 · 买卖裁决在裁决庭)

## 潜伏期 4 维度定义

### 维度 1 · 叙事萌芽期(weight 0.30)

**特征**:行业新叙事刚出现 · 散户讨论度未起 · 海外/港股映射有先动迹象
**指标**(从 Skill 8 / WebSearch / KB:narrative-cases):
- 行业新闻量 7d 同比 200%+(新叙事冒出)
- 弱手热度未起:人气榜 / 热搜词未进前列(`query_hot_rank` / `query_hot_keywords` · 东财不是雪球)
- 卖方覆盖阶段 = 未被发现 / 刚被发现(`query_game_state` 的 `sellside_stage` · 温度计 · DEC-263 E2:卖方叙事追认价格,不是早期信号本身)
- 海外映射股 30d 涨幅 ≥ 10%

**评分**:萌芽期 9-10 / 扩散初期 6-8 / 已主升 1-3

### 维度 2 · 资金未到(weight 0.25)

**特征**:主力净流入未起 · 机构吸筹脚印未现 · LHB 没本股
**指标**(MCP 实时):
- 建仓签名 `accumulate_sig` 六条(博弈表 · 机构席位净买 ∧ 户数降 ∧ 横盘或缩量回踩 ∧ 筹码峰收敛下移 ∧ 调研升 ∧ 大宗机构接盘 · 可算 <3 条 = unknown · 深页「签名 建仓✔n/m」) —— 本维的机械读数(DEC-263 E2 取代 `early_footprint` 打分 · 早期信号 = 机构脚印)
- 主力净流入 30d 平均 < 历史 30 percentile(只作事实 · 资金流是价格的同期镜像 · DEC-212 E-1)
- 户数高位未集中 + 主力净流入未起(`query_individual_capital_flow` + `query_shareholders_history` 户数;北向数据已于 2024-08 停发,不用)
- LHB 出现 < 1 次(近 30d · `query_lhb_list`)
- 散户持仓比例高(没有直接字段 · 用「机构持股比例低 + 股东户数高位」近似 · `query_shareholders_history` / `query_chip_distribution`)

**评分**:全部未到 9-10 / 部分未到 5-7 / 已大幅流入 1-3

### 维度 3 · 估值低(weight 0.20)

**特征**:PE / PB 估值低于行业 30 percentile · PEG < 1
**指标**:
- PE TTM < 行业 30 percentile
- PB < 行业 50 percentile
- PEG(PE / 5y 增长率)< 1
- 跟历史自身 5y PE 中枢比 · 当前 < 70%

**评分**:估值低 9-10 / 中性 5-7 / 高估 1-3

### 维度 4 · 财务拐点(weight 0.25)

**特征**:5y 财务出现拐点信号 · 营收/净利加速 · 现金流改善
**指标**(MCP 拉 5y 财务):
- 近 4 季营收同比加速(Q4 > Q3 > Q2 > Q1)
- 近 4 季净利润转正 / 加速
- 经营现金流 / 净利润比近 4 季改善
- 资产负债率近 4 季下降 ≥ 5%

**评分**:明显拐点 9-10 / 改善 5-7 / 无 1-3

## 综合潜伏期评分

`tenbagger_score = 0.30 × 叙事 + 0.25 × 资金 + 0.20 × 估值 + 0.25 × 财务拐点`

**4 档判定与去向**(研究层动作 · 供给侧不自掐:6-7.9 档也入池;下注资格与时点由裁决庭按候选面 / 点火窗 / 红旗 / `early_markup` 裁,不在本方法):
- ≥ 8 → 🟢 强潜伏期 · 推荐启动覆盖深研(`company-fundamentals-comprehensive` 的 skill-13 reference);结论 `record_decision(action='watch_add')` 入池,在 active 方向内的写 `append_direction_delta(delta_type='note', text='[adhoc] …')` 给当晚研判场
- 6-7.9 → 🟡 中潜伏期 · `watch_add` 入池挂观察腿等点火(候选面只经市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗 ∪ 强概念 · 大涨不封板(DEC-300),不 fast_track)
- 4-5.9 → ⚪ 弱潜伏期 · 不入池(如实记 skip 理由)
- < 4 → ⚫ 非潜伏期(已主升 / 没动力)

## D8.2 · MCP 必查

```
mcp__china-invest-china-market__get_main_capital_flow(<code>)        # 主力净流入(单股·分级)
mcp__china-invest-china-market__get_lhb_detail(stock_list, days=30)     # LHB 历史
mcp__china-invest-query-intraday__query_financial_statements(stock_list, n_quarters=20)     # 5y 财务
mcp__china-invest-query-intraday__query_earnings_forecast(<code>, days_back=120)  # ⭐ DEC-118 FA-6 业绩预告(维度4 财务拐点最早信号 · 净利变动%/类型 · tushare PG-first · 早期机会触发)
mcp__china-invest-china-market__get_realtime_quote_extended(stock_list)                     # 当前价 / 估值
WebSearch "<industry> 新叙事 7d"                                          # 散户讨论度
```

## 🚨 KB Wave 1 真用闭环 · LLM 启动后必跑 Step 0

```
Read knowledge-base/tenbagger-genesis/INDEX.md  # 60 真十倍股案例 9 维度 + 9 规律
Glob knowledge-base/tenbagger-genesis/case-*    # 列出 60 案例真存在
```

**输出强制 hard-code**:本 Skill 输出末尾必含 4 字段:
- `tenbagger_cases_matched`:3 个最相似 case-XXX
- `tenbagger_5factor_score`:行业β + 公司α + 业绩弹性 + 资金共识 + 持续时长(0-10 each · 只作证据强度排序与案例匹配,**不换算倍数** —— 见下「5 因子」段)
- `real_vs_zoo_judgment`:真核 / 妖股嫌疑 / 警示
- `capital_battle_phase`:阶段 1-4 + 对应 `cycle_phase` + ≥2 条读数

## D8.3 · 知识库引用

| 范围 | 引用 |
|---|---|
| 公司 | `knowledge-base/companies/<code>/dossier.md`(只读) |
| 行业 | `knowledge-base/industries/<industry>/profile.md` |
| 叙事 | `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺) |
| 海外映射 | `knowledge-base/cross-mapping/INDEX.md` |
| 十倍股案例库 | `knowledge-base/tenbagger-genesis/INDEX.md` + 单案例 |

**KB 静态字段引用前必先 MCP 真验证**

**永久不引**:EMBA / 个人投资沉淀
**严禁凭训练数据写"类似宁德时代/茅台"** · 必须真引 case-XXX

### 十倍股案例库强制调用流程

1. 必调 INDEX:维度 3(启动信号)+ 维度 9 规律 1(启动前 3 个月真特征)
2. 真核对照:候选股 5 类启动信号(A1 业绩拐点 / A2 政策催化 / A3 题材爆发 / A4 资金驱动 / A5 大股东无减持)命中数
3. 找 3 个最相似真案例:从维度 1(行业)+ 维度 3(信号类型)真匹配
4. 真读 case-XXX/system-lessons.md 启动前 3 个月真特征
5. 输出对照报告:"对照 case-XXX/case-YYY · 当前候选股满足 N 条相似 → 启动概率报**区间**(如 N=3 → 中等区间)(不用本系统分层胜率校准 · DEC-272;⚠️ 2026-08-19 订正:旧「N × 20%」线性拍脑袋公式废——5 条相似≠100%,相似条数是证据强度不是概率)"

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题(五件套口径见顶部)

1. **明确判断**:M 个潜伏期候选 + 4 档分布 + 推荐深研 top 5 + 每只 `cycle_phase`
3. **反方理由**(挑战版):
   - "为什么 score 高的可能是假潜伏?"(数据滞后 / 财务拐点是季节性)
   - "为什么 4 维度可能漏什么?"(没考虑管理层减持 / 政策风险)
   - "为什么权重可能错?"(初版 · 真实历史可能资金维度更重)
4. **证伪条件**:
   - score ≥ 8 标的 30d 内大幅下跌 ≥ 20%
   - 4 维度评分跟 t60 实际涨幅相关性 < 0.3

## 资金博弈 4 阶段切换识别(= 主力周期段 `cycle_phase` 的票级读法)

> 依据:中国卫星 600118 2025-08 → 2026-03 完整周期(下节)+ 60 案例复盘。**阶段 ↔ `cycle_phase` 映射**:阶段 1 = `accumulate`(默认进方向图挂观察腿;现在就买须写清为什么现在是买点 · ≥2 条读数 · DEC-287 E-1)· 阶段 2 = `early_markup`(本轮有点火的由裁决庭裁 · 距点火 / 离点火位是必答读数)· 阶段 3 = `early_markup` · 拥挤读数(人气榜位次 / 融资 5 日变动 / 连板高度与炸板率 / 龙虎榜游资出口 / 超大单派发)进仓位与止损、不单独定段;是否已进 `distribute` 看本线线状态(两类同时成立 = 线待分流 · 次日仍成立 = 派发确认 · DEC-312) · 阶段 4(散户接最后一棒)= 拥挤读数极端、不单独定段:本线派发确认时段与动作见 `phase.line_state`,否则 `unknown`。每次判段写 ≥2 条读数,答不出写 `unknown`。

中国 A 股潜伏期 → 主升期 → 见顶期的资金博弈 **4 阶段切换** 是十倍股识别核心:

### 阶段 1 · 机构吸筹期(潜伏期早期)

| 信号 | 阈值 | 真案例 |
|---|---|---|
| 主力净流入 30d 平均(只作同期事实 · 同第 48 行口径:资金流是价格的同期镜像,不作阶段判据) | 0.3-0.5%(温和)| 中国卫星 2025-08 至 2025-11 主升前期 |
| 机构吸筹脚印 | 建仓签名六条 `accumulate_sig`(博弈表 · DEC-263 E2)· 户数集中↑ 是其中一条;主力净流入只作事实(北向占流通退役·DEC-113) | -- |
| LHB 出现 | 0 次(机构进场无痕)| -- |
| 散户持仓比例 | ≥70% | 散户主导 = 机构未发现 |
| K 线特征 | 横盘整理 + 振幅 <3% | 横盘 N 天窄幅 |
| 时长 | 3-6 个月 | 中国卫星 8-11 月 |

**评分与段**:此阶段 score 9-10 · 真潜伏期 = `accumulate` 候选 · **推荐启动覆盖深研**(研究层去向 = 方向图 / 启动覆盖,本 skill 不产买入;现在就买由白天执行官写清为什么现在是买点 · DEC-287 E-1 · DEC-338)

### 阶段 2 · 机构+游资共振期(主升前期)

| 信号 | 阈值 | 真案例 |
|---|---|---|
| 主力净流入 30d 平均(只作同期事实) | >1%(明显)| 中国卫星 2025-11-12 启动信号 |
| 主力·机构资金流 | 净流入加速(北向退役·改个股资金流分级) | -- |
| LHB 出现 | 1-3 次(游资试探)| -- |
| 散户讨论度 | 雪球 / 东方财富稍升 | -- |
| K 线特征 | 突破前期高 + 量比 >1.5 | -- |
| 时长 | 1-3 个月 | -- |

**评分与段**:此阶段 score 7-8 · = `early_markup`:本轮有点火的进候选面(买不买由白天执行官按盘面定 · DEC-338 · 距点火 / 离点火位是必答读数)(仓位由以损定仓公式算,不按档位)

### 阶段 3 · 三方共识期(主升期)

| 信号 | 阈值 | 真案例 |
|---|---|---|
| 主力净流入 30d 平均(只作同期事实) | >2%(强势)| 中国卫星 2025-12 至 2026-01-20 主升期 |
| 主力·机构资金流 | 高位持续流入(北向退役·改个股资金流分级) | -- |
| LHB 出现 | 5-10 次(游资抱团)| 中国卫星 LHB 多次 ✅ |
| 散户讨论度 | 雪球热搜前 50 / 央视提及 | -- |
| K 线特征 | 连板 + 量能持续放大 | 中国卫星 2025-12-24 ~ 12-29 最高 4 连板(PG `limit_list_daily`)✅ |
| 大V 喊单 | 部分大V 开始推荐 | -- |
| 时长 | 1-2 个月 | -- |

**评分与段**:此阶段 score 5-6 · 不再是发现入口的对象;持仓的拥挤读数进仓位与止损(不定段);是否已进 `distribute` 看本线线状态(派发确认 ⇒ 裁决庭段 A 出终态 · DEC-312)

### 阶段 4 · 散户接最后一棒(见顶期 · 出货期)

| 信号 | 阈值 | 真案例 |
|---|---|---|
| 主力净流入 | **转负**(机构卖出)| 中国卫星 2026-01-20 后高位震荡 ✅ |
| 主力·机构资金流 | 净流出(北向退役·改个股资金流分级) | -- |
| LHB | 卖一卖二位主力席位 | -- |
| 散户讨论度 | **抖音造神 / 雪球热搜前 10** | -- |
| K 线特征 | 连板后炸板 / 一字板掉头 | 中国卫星 峰值收盘 121.52(2026-01-13)→ 75.40(04-07)= −38%(PG)✅ |
| 大V 喊单 | 全网喊单 + "下一个茅台"言论 | -- |
| 估值 | PE >100 倍 / 大幅高于历史中枢 | -- |

**评分与段**:此阶段 score 1-3 · ⚫ 拥挤读数极端(不单独定段);本线线状态派发确认时段与动作见 `phase.line_state`(持仓侧:兑现腿上移 / 减仓议案 · 离场证据 `distribution`),不允许「再涨 10% 就卖」心态

## 中国卫星(600118)+179% 真案例完整周期(✅ WebSearch 真核)

**真背景**:中国卫星(600118)在商业航天题材主升期 · 2025-11-12 至 2026-01-20 累计涨幅约 **+180%**(2025-12-01 起涨 · PG)· 多日一字板 + 最高 4 连板组合。

| 阶段 | 时间 | 累计涨幅 | 资金博弈阶段 |
|---|---|---|---|
| 1 机构吸筹 | 2025-08 至 2025-11-11 | +5%(横盘 + 主力净流入温和) | 阶段 1 真潜伏 |
| 2 主升前期 | 2025-11-12 至 2025-12 | +60%(突破前高 + 量比 >2)| 阶段 2 机构+游资 |
| 3 主升狂热 | 2025-12 至 2026-01-20 | +179%(最高 4 连板 + 一字板)| 阶段 3 三方共识 |
| 4 见顶回吐 | 2026-01-20 至 2026-03 | −38%(峰值收盘 → 04-07 · PG)| 阶段 4 散户接盘 |

**关键读数**:
- 峰值后回撤 −38%(PG);全市场达第 5 板样本的 60 td 内回撤中位 −38% · 四分位 −45% ~ −32%(见「5+ 连板」段),本票最高 4 板,不是该样本的成员
- 多日一字板 → 一字板掉头(典型见顶信号)

**数据来源**:WebSearch 21 经济网 + 证券之星 2026-01 综述。

## 商业航天题材完整周期

**背景**:2025-12 商业航天题材启动 → 2026-01 全板块主升 → 2026-01-13 33 只 / 01-15 30 只集体跌停(同花顺商业航天 886078 · PG;「14 股」是 2024-11 候选池口径)。

| 阶段 | 时点 | 板块表现 | 操作建议 |
|---|---|---|---|
| 萌芽期 | 2025-09 至 2025-11 | 个股温和上涨(<+10%)| `accumulate` · 启动覆盖深研(中国卫星 等) |
| 扩散期 | 2025-12 | 板块全面上涨(+30-50%)| `early_markup` · 下注面 |
| 主升期 | 2026-01 上中旬 | 板块涨 +50-100%(中国卫星 +179%)| `early_markup` · 拥挤读数进仓位与止损 |
| 分化期 | 2026-01 下旬 | 龙头高位 + 跟风熄火 | 线分歧 ⇒ 票级默认 `unknown`;派发看本线线状态(DEC-312) |
| **退潮期 / 死亡期** | **2026-01 末** | **14 股集体跌停** | 本线线状态派发确认(集体跌停 · B + L 连续两日 · 段与动作见 `phase.line_state`)· 持仓必出终态(裁决庭段 A) |

**数据**:商业航天 14 股集体跌停日(具体日期待核精确 · 用 `query_limit_list_daily(limit_status='D')` 可复核)是题材见顶 / 退潮的标志。

## 真成长 vs 妖股 5 因子识别

潜伏期 score 高 ≠ 真十倍股 · 必过 5 因子:

| 因子 | 真成长(score 9-10)| 妖股(score 1-3)| 数据源 |
|---|---|---|---|
| **业务真实性** | 真有产品 / 客户 / 订单(85%+ 真) | 概念炒作 / 蹭题材 / 业务空洞 | 公司公告 / 营收 / 客户清单 |
| **业绩兑现度** | 4 季业绩持续真兑现 70%+ | 业绩落空 / 兑现不及预期 | mcp__china-invest-query-intraday__query_financial_statements |
| **机构主导启动** | 启动期机构资金真主导 | 启动期游资主导 + 机构观望 | LHB + 个股资金流分级 |
| **内部不减持** | 实控人 / 高管启动期不减持 | 启动期高管减持 + 大股东减持 | mcp__china-invest-china-market__get_insider_trades |
| **持续时长** | 主升期 ≥3 个月 + 量能持续放大 | 主升期 ≤1 个月 + 闪崩 | K 线 + 量比时序 |

**5 因子来源**:60 真十倍股案例 9 维度提炼(定性)。

## 5 因子打分(证据强度排序 · 不预测倍数)

**公式失效,已撤**:旧文 `expected_multiplier = (sum/50) × 30x` 对中国卫星算出 22.2x,真实 1.79x(下例)—— 分数与涨幅之间没有可复核的映射,5 因子只用来在候选之间排序和与 case-XXX 对照,输出里不写 `expected_multiplier`。

**5 因子定义**:

| 因子 | 0-10 评分依据 | 范例 |
|---|---|---|
| **行业 β** | 行业景气度 + 政策支持 + 全球同步度 | 商业航天 2025 = 9 |
| **公司 α** | 公司护城河 + 龙头地位 + 业务专注度 | 中国卫星 = 7 |
| **业绩弹性** | 4 季业绩加速度 + 净利率改善 | 中国卫星 = 8 |
| **资金共识** | 机构 + 游资 + 公募基金 共振度(北向数据 2024-08-19 退役) | 中国卫星 = 7 |
| **持续时长** | 主升期能持续 N 月 + 量能持续 | 中国卫星 = 7 |

**反例**:中国卫星(7+8+7+7+8 = 37)按旧公式 = 22.2x,真实 +179%(1.79x)—— 这就是撤公式的原因。

## 5+ 连板 = 高位拥挤读数(进仓位与止损 · 不单独定段 · DEC-312)

**信号**:持仓或候选 5+ 连板时,连板高度 + 炸板率 + 人气榜位次 + 融资变动 + 龙虎榜游资出口一起读,是拥挤读数(进仓位与止损 · 不单独定段);是否已进 `distribute` 看本线线状态(派发确认 ⇒ 段 A 出终态 · DEC-312);持仓走兑现腿 / 减仓议案(裁决庭段 A 出终态),不是一刀切清仓,也不据此新买;不允许「再涨 1 板就卖」的错失焦虑。

**PG 实测(2026-09-05 · `limit_list_daily` × `daily_quotes` · 2024-01-03 ~ 2026-06-05 · n=428 只达第 5 板的事件)**:达第 5 板日起 10 td 内最高收盘 → 其后 60 td 最低收盘,回撤**中位 −38.3% · 均值 −39.1% · 四分位 −45.0% ~ −32.2%**;第 5 板收盘 → t+20 收盘中位 −15.4%(均值 −3.6%,少数继续拉升的票拉高了均值)。旧文「平均跌幅 −45%」是差的那一端四分位,不是平均,已订正;复算脚本走 `query_limit_list_daily(min_limit_times=5)` + `query_daily_quotes`。

**案例**:中国卫星 5+ 连板后从高点回吐 −50%。

## 跟其他 Skill 联动

- `theme-comprehensive`:题材生命周期 6 段(skill-9)与叙事雷达(skill-8)是本方法的叙事维输入;机会评估(skill-38 reference)接本方法的输出
- `company-fundamentals-comprehensive`:score ≥8 的票走启动覆盖(skill-13 reference)
- 本 cluster skill-6:输入池
- `hot-money-comprehensive`:阶段 3 共振期的龙虎榜席位识别
- `macro-info-comprehensive`(skill-78 / 88):阶段 4 散户讨论度激增的反向信号(替代数据)

## 工作流

### Phase 1: 拉 skill-6 池 + 叙事雷达候选
### Phase 2: 4 维度评分 + 判段(`cycle_phase` + ≥2 条读数)+ KB 案例匹配
### Phase 3: 综合判定 + 反方挑战 + 落库(`watch_add` / `append_direction_delta`)

## 输出格式

```markdown
[Skill 7 10 倍股潜伏期识别 · L1+L4+L7]

## 10 倍股潜伏期候选(2026-04-29)

**输入池**:Skill 6 输出 87 个小盘股 · Skill 8 输出 12 个新叙事候选
**综合扫描**:99 个 → 4 维度评分后 → **15 个潜伏期候选**(score ≥ 6)

### 强潜伏期 top 5(score ≥ 8 · 推荐启动覆盖深研)

> **占位说明**:本 example 表用通用占位 · LLM 真用时根据 input pool 真核填入真候选代码 · 不要照抄占位

| # | 代码 | 名称 | 总分 | 叙事 | 资金 | 估值 | 财务拐点 | cycle_phase(2 条依据) | 去向 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `<候选1_代码>` | `<候选1_名称>` | 8.5 | 9 | 8 | 9 | 8 | accumulate(户数 ↓ · 主力未起) | 深研 + watch_add |
| 2 | `<候选2_代码>` | `<候选2_名称>` | 8.2 | 9 | 7 | 8 | 9 | accumulate(…) | 深研 + watch_add |
| ... | ... | ... | ... | ... | ... | ... | ... | ... | ... |

### 十倍股案例库匹配(KB Wave 1 真用)

```yaml
tenbagger_cases_matched:
  - case_id: "case-002-中际旭创-AI算力"
    similarity_count: 4
    historical_multiplier: "18.7x"
    key_lesson: "AI 算力主升期游资+机构共振 + 业绩兑现"
  - case_id: "case-001-寒武纪"
    similarity_count: 3
    historical_multiplier: "8.75x"
  - case_id: "case-013-诺泰"
    similarity_count: 3
    historical_multiplier: "12.3x"

tenbagger_5factor_score:
  industry_beta: 8
  company_alpha: 7
  earnings_elasticity: 8
  capital_consensus: 7
  duration_score: 7
  # 不写 expected_multiplier(公式已撤)

real_vs_zoo_judgment:
  business_real_pct: 85
  earnings_realized_pct: 70
  institution_led_at_start: true
  insider_no_sell: true
  judgment: "真成长"

capital_battle_phase:
  phase: "阶段 1 · 机构吸筹"
  cycle_phase: "accumulate"
  evidence: "主力净流入 30d 平均 < 历史 30 percentile + 股东户数连续 2 季下降"
  action_signal: "进方向图 / watch_add 挂观察腿(研究层去向 · 本 skill 不产买入)"
```

### 反方挑战(D8.5)

- **可能假潜伏**:ST/*ST 标识可能含财务造假风险 · 真做 IC 时必查
- **可能漏维度**:本 Skill 未考虑"管理层减持"信号 · top 5 中 N 个标的近 30d 高管减持 ≥ 1%
- **可能错权重**:初版叙事 0.30 + 财务拐点 0.25 · 但段永平案例显示财务拐点更重

### 跟候选池(candidate_pool)对照

- ✅ 已在 candidate_pool:N 个(真表 = PG `candidate_pool` · 动态数据走 `list_candidate_pool` MCP)
- 🆕 新候选:`<新候选1_名称>` + `<新候选2_名称>` + … score ≥8(已 `watch_add` 落库 · 返回 decision_id)

---
[citations]
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*` · PG 读口 `query_financial_statements` / `query_earnings_forecast` / `query_individual_capital_flow` / `query_shareholders_history` / `query_lhb_list` / `query_limit_list_daily` / `list_candidate_pool` / `query_decisions`
- 调用关系:输入 = skill-6 池 + 叙事雷达候选 · 输出给启动覆盖(`company-fundamentals-comprehensive`)/ 机会评估(`theme-comprehensive`)/ 周会周末扫底
- 知识库:companies/ / industries/ / narrative-cases/ / cross-mapping/ / tenbagger-genesis/

## 真投资规则锚点

- **不出 action**:研究层不出买卖决策 · 裁决在裁决庭(任务 spec)
- **5 因子只排序不预测倍数**:KB INDEX 为依据 · 不允许「凭感觉打分」· 不写 `expected_multiplier`
- **真成长 vs 妖股 5 因子**:防「AI 概念都是真成长」
- **资金博弈四阶段 = `cycle_phase` 的票级读法**:每次判段 ≥2 条读数 · 答不出 `unknown`
- **score 分档 = 供给侧不自掐**:≥8 推深研 · 6-7.9 入池挂观察腿 · 下注资格与时点归裁决庭(候选面 / 点火窗 / 红旗 / `early_markup`)
- **永远 KB 真匹配 · 不允许「类似宁德时代」**:必须真引 case-XXX

