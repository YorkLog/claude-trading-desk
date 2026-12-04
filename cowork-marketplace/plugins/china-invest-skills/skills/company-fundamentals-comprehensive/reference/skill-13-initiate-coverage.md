# skill-13-initiate-coverage · 原 standalone 入口 · DEC-218 第 6 批(2026-09-05)并入 `company-fundamentals-comprehensive` reference

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 13 · 启动覆盖(0 → 1 研究底稿,不是候选裁定庭)

> 类型:决策类 · 研究层入口(DEC-218 第 6g 批整份重写 · 旧「14 维加权总分 → include / observe / reject + P0 ~ P3 + 强制 reject / 降一档 + 5 stages + D11 ~ D13 中国特色 + 候选池容量」形态已退)

## 一句话定位

> 新公司从 0 到 1 的研究底稿:14 维逐维答「数据 → 读数 → 论点含义」,合成 ① **论点**(它靠什么涨 · 谁来推 · 什么时候推:兑现依据四选一之一,或如实写「研究层资产 · 等点火」)② `cycle_phase` + 依据 ≥2 条读数 ③ `coverage_verdict`(watch_add / observe / reject)④ **观察腿条件建议** ⑤ 若在 active 方向内,key_stocks 要件(`link_role` · `campaign_role` · 环节动量档 · 纯度 · 四价草案)。去向 = 候选池(`record_decision(action='watch_add')`)+ 方向图(`append_direction_delta`);**不进庭、不出买入结论、不给仓位**——候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗(DEC-218 D6) ∪ 强概念 · 大涨不封板(DEC-300),没点火的票留在方向图等点火。四个单维 reference(19 / 20 / 54 / 56)是本方法 C5 / C1 / C2 / C9 的深做版,估值锚三档归 `valuation-comprehensive`,暗雷 6 项归 `governance-risk-comprehensive`。

> ⭐ **研报潜台词解码(DEC-109 U5.5 · 方法保留)**:A 股券商有强制乐观偏差(减持 / 卖出评级几乎绝迹)· ①「中性」≈ 实质看空 /「增持」≈ 中性偏谨慎 / 只有「买入」+ 目标价显著高于现价 = 真看多;② 一致 EPS 方向 + 斜率 > 评级(评级不变但 EPS 悄悄下调 = 潜台词转空);③ 目标价隐含空间 = 目标价 / 现价 − 1;④ 覆盖机构增减只作拥挤读数——PG 2026-06 ~ 08 · 30 日内被 1 家覆盖 t20 −2.9% vs 同日基线 +0.5%(skill-56),「新增覆盖 = 早期信号」在 20 日窗不成立。

## 输入契约

- `stock_code`(必需)· `stock_name`(MCP 真核,不凭 code 反推)
- `coverage_trigger`(可选):为什么起底(研判场缺口 /用户朋友圈 / 点火榜方向外票 / 周末扫底)
- `coverage_depth`(可选):quick = 四维速览(19 / 20 / 54 / 56 各一段)/ standard = 14 维(默认)
- `direction_key`(可选):若已知属于哪条 active 方向,带上;不知道就先答「在不在方向内」(链图 §2 ∪ key_stocks ∪ 概念成员)

## 输出契约

- `coverage_verdict`:watch_add / observe / reject(**研究层裁定 · `decision_class='candidate_verdict'`** · 目标权重与买点由裁决庭出)
- `thesis`:一段(靠什么涨 · 谁来推 · 什么时候推)+ `realize_basis` 候选(`earnings_window` / `chain_leadlag` / `capital_accumulation` / `theme_ignition` 之一,或「研究层资产」)
- `cycle_phase` + `cycle_phase_basis`(≥2 条读数 · 答不出 `unknown`)
- `dimensions`:C1 ~ C14 各 0-10 + 一句「数据 → 读数 → 含义」
- `leg_condition_suggest`:`{type: above|below, value, confirm, invalidate, valid_window}`(供研判场 / 段 B · 挂不挂由它们裁)
- `key_stock_draft`(在 active 方向内时):`{link_role, campaign_role, momentum_tier, purity_pct, four_prices_draft, anchor_as_of}`
- `in_direction`:in / out + 依据(链图 §2 / key_stocks / 概念成员)
- `narrative_cases_matched`:`tenbagger-genesis` 最相似 3 案例(相似条数是证据强度,不换算倍数)
- `key_catalysts` / `key_risks` / `reasons` / `falsification` / `citations` / `training_data_pct`(可选 · 小数)

## 读口(证据包行先 · 缺才调 · 时刻见 spec)

```
证据包(若票已在 F0 / 方向内点火榜 / 持仓页):D0 读数行 · 基因四件 · 位置三态 · 目标价(源)先读,不重查
公司画像 + 实时:get_company_profile(name 真核 + 主营)· get_realtime_quote_extended(pe_ttm · mcap_yi)
财务:query_financial_statements(n_quarters=20 · roe / gross_margin / debt_to_asset / ocf / capex / fcf / goodwill / deducted_net_profit · capex / fcf 万元 · 年初至今累计)· get_financial_statement(balance / cashflow / income · 4 季 · 应收应付细项 · capex 为空的期现取)
分部 / 纯度:query_main_business_segment(bz_code='P')
公告 / 共识 / 研报:search_announcement(days=730)· get_consensus_eps · query_consensus_revision · get_research_reports(days=365)· get_cls_telegraph(keywords=[code], hours=168)
行业 / 链:get_industry_members · industry-supply-chain/<key>/chain.md §0.5 / §2 · query_research_reports(report_type='industry')· get_china_macro
治理:get_actual_controller / query_actual_controller · get_share_pledge_status(当期快照 · 禁 SUM share_pledge_history)· query_holder_trade(股东级 · 类 3 主源)· query_insider_trades · query_repurchase(proc 口径)· get_block_trade_history(days=180)· redflag 面(证据包「机械预核」或 query_* 同表)
资金与拥挤:get_lhb_detail(days=180)· get_main_capital_flow · query_hot_rank · query_margin · query_shareholders_history · query_stk_surv / query_institution_survey · query_fund_crowding(方向读 shares_delta_pct 禁读 fund_count)· query_chip_distribution
跨市场(若 AH / 海外可比):get_ah_premium · search_us_peers
历史对照:query_decisions(stock_code, days_back=365)· query_reflections(code)(🔴 本系统分层胜率 / 历史先验不作判断依据 · DEC-272)
```

单 MCP 调不通 → 标「⚠️ <name> 不可用 · 维度 <Cx> 缺位 · data_gap(点名缺的源 · DEC-287 E-4)」;>3 个读口失败 → `coverage_verdict='observe'`(等数据),不硬凑。

## D8.3 · 知识库(必读 · 写入走落库不写文件)

**必读**:`industry-supply-chain/<key>/chain.md`(§0.5 环节动量档 · §2 成员 · 权威链图 · 2026-09-05 核)· `industries/<industry>/profile.md`(13 目录 · v1 训练数据 · lifecycle / 龙头 / 政策)· `tenbagger-genesis/INDEX.md`(60 案例 9 维索引 · 找最相似 3 个 · 读其 `system-lessons.md`)· `narrative-cases/<年份_题材>.md`(平铺 · 同类题材历史走势)· `cross-mapping/INDEX.md`(海外可比 · 无分行业 INDEX)· `consensus-tracking/README.md`(共识反转 5 模式 · 个股目录只有 7 个)· `mental-models/INDEX.md`(偏见对照)· `companies/<code>/dossier.md`(若存在 · 历史底稿 · 机械渲染 · 只读)。
**不存在的路径(2026-09-05 核 · 别引)**:`companies/<code>/profile.md` / `profile.yaml` / `research-history.md` · `industries/<x>/industry_moat_template.md` / `lifecycle.md` · `cross-mapping/<industry>/` · `narrative-cases/<theme>/` · `consensus-tracking/<code>/history.md`(除 7 个已有)· `data_freshness_windows.md`(留全域体检)。
**写入**:档案家族已随 DEC-218 D2 退役(`coverage_dossier` 冻结 · `record_dossier` 已删),**起底结论不写 KB 文件**,落库两处:`record_decision(action='watch_add' | 'observe' | 'reject', decision_class='candidate_verdict', candidate_source=…, entry_stage=…, early_signals=…, cycle_phase=…, stock_name=<真核>)` + 在 active 方向内时 `append_direction_delta(delta_type='note', text='[adhoc] …')`;沉淀走用户对话记录 `user_personal_decisions/<code>_<name>/`(人工)。KB 静态字段引用前先 `get_company_profile` + `search_announcement(730d)` 核最近 2 年真业务。

## 14 维评分细则(每维 0-10 · 锚按 PG 分位 · 一句「数据 → 读数 → 含义」)

| 维 | 问什么 | 数据 | 锚(2025 年报 A 股去重 n=5,226 · PG 2026-09-05) | 深做 |
|---|---|---|---|---|
| C1 公司画像 | 主营清不清楚 · 5 年战略一致否 | `get_company_profile` · 730d 公告 · 分部 | 主营单一 + 5 年一致 = 9-10 / 1-2 项主营 = 5 / 多元无主线 = 1(「主营 ≥80%」是常见形态:2025Q4 剔合计行 + 同额去重后 top1 占比 p25/p50/p75 = 0.487 / 0.631 / 0.816 · ≥80% 占 27.2% · n=6,435,按分位打锚;算法见 SKILL.md 常见错法末条) | skill-20 |
| C2 行业 lifecycle + 环节动量档 | 萌芽 / 成长 / 成熟 / 衰退 · 增量 / 升级 / 平移 / 衰减 | 链图 §0.5 · `industries/<x>/profile.md` · 行业研报 | 萌芽(增速 >30% · 渗透 <20%)= 10 / 成长 = 7 / 成熟蓝海 = 5 / 红海 = 3 / 衰退 = 1;增量环节 +1 档(须引结构变化证据,不只叙事) | skill-54 |
| C3 财务质量 | ROE / 净利率 / OCF÷NP / 负债率 | `query_financial_statements` 20 季 | ROE ≥15%(前 8.6%)+ OCF/NP ≥1 + 负债 <30%(前 32%)= 10 / ROE 4 ~ 9%(p50 ~ p75)= 5 / ROE <0(p25 = −1.1%)或 OCF 为负 = 1;C3 ≤3 → 反方重点 + `ocf_triangle` 旗核 | earnings |
| C4 资本结构 | 现金 / 总资产 · 长期负债 / 净资产 · 5 年定增频次 · FCF÷NP | 三表 · 增发公告 | 现金 / 总资产 >30% + 5 年不融资 + FCF/NP >1 = 10 / 稳定 = 5 / 频繁定增摊薄 = 1 | valuation skill-93 |
| C5 管理层 | 控股 · 违规 · 战略一致 · 增减持 | skill-19 五类 | 五类按 skill-19 分位锚;`holder_reduction` / `pledge` 出旗 → 写进 red_flags | skill-19 |
| C6 估值锚三档 | low / mid / high · 现价距 mid · 安全边际 | valuation-comprehensive 产出指针 | 不在本文算;估值不进买入资格(D7),只进论点持续性与目标价(源) | valuation |
| C7 共识温度计与 PE 分位 | 卖方覆盖阶段 `sellside_stage` · 一致 EPS 方向 / 斜率(温度计 · DEC-263 E2:首家 EPS 上修 >2% 后 t20 −1.27% vs 基准 −0.53% · n=1,367)· 研究目标三源空间 · pe_ttm 分位(标窗口 · PG 2024 起) | `query_game_state` · `get_consensus_eps` · `query_consensus_revision` · `query_daily_quotes` | 卖方未被发现 / 刚被发现 + 研究目标空间 >20% = 10 / 共识中 = 5 / 过度共识 或 EPS 下修 + 评级降级 = 1(连续上修本身不加分 —— 卖方在追认已发生的价格);pe_ttm 分位不是择时器(valuation 批:横截面十分位 t60 差 <2 pp) | earnings / valuation |
| C8 护城河 | Buffett 5 类 · 持续年数 | valuation skill-55 | 3+ 类强 = 10 / 1-2 类弱 = 5 / 无 = 1;无护城河 = 论点只能是短窗兑现依据(`theme_ignition` / `chain_leadlag`),不是「不适合长期持有」 | valuation |
| C9 竞争格局 | CR3 / CR5 · 龙头分化 · 壁垒 · 国产替代 | skill-56 | 按 skill-56;表数字全是训练数据,现算 | skill-56 |
| C10 十倍股 5 因子 | 行业 β · 公司 α · 业绩弹性 · 资金共识 · 持续时长 | `tenbagger-genesis/INDEX.md` 对照 | 各 0-10 只用于排序与案例对照,**不换算倍数**(旧 `(sum/50)×30x` 对中国卫星算 22.2x · 真实 1.79x · small-cap 批) | small-cap-tenbagger |
| C11 真核 vs 妖股 5 因子 | 业务真核度 · 业绩兑现率 · 启动期资金主导 · 大股东行为 · 持续性 | 财报 · LHB · 公告 · 5 年走势 | 5 因子全 ≥7 = 真核;任 1 <4 = 妖股嫌疑 → observe + 反方重点(证据强度,不是「强制 reject」) | small-cap-tenbagger |
| C12 催化剂 | 已知 / 待出 · 时点 | 公告 · 研报 · 快讯 · `disclosure_date` | 多个催化 + 时点 <3 月 = 10 / 1-2 个时点模糊 = 5 / 无 = 1;时点 ≤10 td 的写成兑现依据候选 | earnings / theme |
| C13 资金画像 | 180 天 LHB · 主力净流 · 人气 · 融资 · 户数 | `get_lhb_detail` · D0 读数行 | 只作 `cycle_phase` 读数与证据强度(游资 = 出口确认,不因「游资在买」加分);户数五桶 t60 差 <1 pp | hot-money / D0 |
| C14 治理 6 项 | 实控人涉案 / 留置 · 高管违规 · 冻结 · 高质押 · 退市 · 重大违法 | governance-risk skill-42 + `redflag_daily` | 命中 hard 旗(`pledge` >50 / `st_delist` / `audit_opinion`)= 机械事实 → `reject` 或 `observe`(等旗清);advisory 命中 = 红旗写进 falsification | governance-risk |

**参考权重(排序候选用 · 不换算 verdict)**:C2 / C3 / C8 各 0.11 · C6 0.09 · C1 / C5 / C10 各 0.08 · C4 / C9 / C11 / C14 各 0.07 · C7 0.06 · C12 / C13 各 0.05(C14 反向取 10 − C14);总分只用来排「先深做谁」,不映射 include / observe / reject。

## 合成:论点 → 段 → verdict → 观察腿

1. **写论点**:一段话答「靠什么涨 · 谁来推 · 什么时候推」;时点 ≤ 兑现窗口的写成 `realize_basis` 候选(四选一),>窗口或答不出的如实写「研究层资产 · 等点火」——不把 T 报小。
2. **答段**:`cycle_phase` 四态 + ≥2 条读数(D0 行:人气 / 融资 / 连板 / 龙虎榜出口 / 超大单 / 户数 / 研报密度 / 调研 · 判 `distribute` 按本线线状态(H 高度断层 · B 广度收缩过半 · L 亏钱效应 · M 昨停溢价显著转负:当日 ≥2 类 = 线待分流 · 段写 `unknown` · 连续两日 = 派发确认 · 龙头断板只是 H 的一个事实 · DEC-312) · 票级拥挤读数进仓位与止损、不单独定段 · DEC-253 P1);`distribute` 的票只能 observe(段 B 一致性闸同判);`unknown` 不硬凑。
3. **verdict 规则(方法 · 不是闸)**:

| verdict | 条件 | 去向 |
|---|---|---|
| **watch_add** | 论点写得出 ∧ 无 hard 红旗 ∧ 数据缺位 ≤2 维 ∧ C11 无 <4 项 | `record_decision(action='watch_add')` 入池;在 active 方向内 → 加 delta 给当晚研判场(它决定进不进 key_stocks);观察腿条件建议一并写 |
| **observe** | 论点写得出但缺位 ≥3 维 / advisory 旗待清 / C11 任 1 项 <4 / 段 `distribute`(本线派发确认 · 规则见 `phase.line_state`)| `record_decision(action='observe')` 带补件清单(谁补 · 从哪个工具拿)与复核触发 |
| **reject** | hard 红旗 / 论点写不出 / skill-54 `contradicted` / 退市风险 | `record_decision(action='reject')` 一行式 + 原因;不占候选池 |

4. **观察腿条件建议**(watch_add / observe 有入场语义时必写):`{type: above|below, value: <结构位或点火位>, confirm: <放量 / 首板 / 订单落地>, invalidate: <跌破位 / 证伪数据>, valid_window: <td>}`;挂不挂、armed 与否由研判场 / 段 B 裁,本方法不 `manage_trigger`。
5. **反方**:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;本方法在 falsification 里先写自己看到的 3 条最强反向数据(premortem 三死因见 skill-04)。

## 输出结构

```
## 起底 · <code name[MCP 真核]> · <日期> · 触发:<coverage_trigger> · 方向:in <direction_key> / out
- 论点:靠什么涨 · 谁来推 · 什么时候推(realize_basis 候选 / 研究层资产)
- cycle_phase:X · 依据 ≥2 条读数
- 14 维:C1 ~ C14 各分 + 一句(数据 → 读数 → 含义)· 缺位维标「缺 · 谁补」
- 相似案例:tenbagger-genesis 3 个(相似条数)· narrative-cases 1 个
- verdict:watch_add / observe / reject + 条件对照
- 观察腿条件建议:{type, value, confirm, invalidate, valid_window}
- key_stocks 要件(在方向内时):link_role · campaign_role · momentum_tier · 纯度 · 四价草案 · anchor_as_of
- 反方:最强反向数据(写到读数说完为止)· 证伪(一句机器可判 · 带数字)· Citations 4 类
- 落库:record_decision(…) 幂等键 · append_direction_delta(若在方向内)
```

## 本方法的判断字段与反方问题

- **判断字段**:`coverage_verdict` + `thesis` + `realize_basis` 候选 + `cycle_phase` / `cycle_phase_basis` + 14 维分与一句 + `leg_condition_suggest` + `key_stock_draft` + `in_direction`;通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 论点是「产业链位置 + 兑现依据」还是「题材热 + 名气」?② 「方向内」是查了链图 §2 / 概念成员还是想当然?③ 14 维里有几维是训练数据填的(起底红线 <5%)?④ verdict 是不是被总分牵着走(总分只排序)?⑤ 案例相似条数有没有被偷换成倍数预测?

## 跟其他方法联动(cluster 口径)

- **本 cluster** skill-19 / 20 / 54 / 56(C5 / C1 / C2 + 环节动量 / C9 深做)· **valuation**(C6 估值锚三档 · C8 护城河 · skill-93 FCF)· **governance-risk**(C14 六项 · 大宗接盘)· **earnings**(C3 / C7 / C12 财报窗)· **small-cap-tenbagger**(C10 / C11 五因子与 60 案例)· **theme**(C2 题材生命周期 · 板块 β)· **hot-money**(C13 席位出口)· **devil-bias**(反方 · skill-04 premortem)
- **旧 D11 ~ D13「中国特色加维」(涨停 5 维 / 撤单率 / 尾盘 / 挂单窗口)不在起底里**:那是 limit-move / microstructure 两个 cluster 的盘中方法,起底是研究层
- **去向**:候选池(`record_decision` watch_add / observe / reject)· 方向图 delta · 研判场(它裁 key_stocks 与建议进庭)· 不 `mark_fast_track`

## 真投资规则锚点(方法 · 不是闸)

- **起底是最深的研究类型**:14 维全答(quick 档写明省了哪些维),数据类陈述零训练数据(推理句自由 · DEC-219),每维一句「数据 → 读数 → 含义」
- **研究层不限周期,下注层看兑现窗**:论点 >窗口是研究层资产,进方向图等点火;不因「没到 T」把 T 报小,也不因「没点火」不写论点(载体不静默 · 不按置信度截断 · 判断不硬凑 · DEC-218 ⑨)
- **候选面不经起底直达庭**:watch_add ≠ 建议进庭;进庭只经市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗(D6) ∪ 强概念 · 大涨不封板(DEC-300)
- **五因子只排序**:C10 / C11 分数用于对照 60 案例,不输出倍数;C14 hard 旗是机械事实
- **不识别个人状态**(v7.1 违规 1);名字 MCP 真核;KB 只读不写文件,落库走 `record_decision`
