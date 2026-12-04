# skill-82-unified-arbiter · 原 standalone 入口 · DEC-218 第 6 批(2026-09-05)并入 `review-attribution-comprehensive` reference

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 82 · 材料整合(多路判断打架时怎么合,不是资格线也不是排序键)

> 类型:决策类 · 判断材料(DEC-218 第 6h 批整份重写 · 旧「RR ≥ 该档窗口线为资格线 · 带内排序 催化临近 > 庭确信 > 基因分 · 校准概率温度计 · skill-58 硬限兜底 · D8.4.5 类 11 场景表 · 5 stages」形态已退)

## 一句话定位

> 多路材料(sub-agent / skill / 研究层压测 / 持仓法庭议案)对同一对象给出不同判断时,把它们**整合成一份可裁的材料**:看齐全维度、冲突显式化、偏置取强、共识一致性记录、买入要素对账。它是材料整合器,**不是加权投票器,也不再是资格线或排序键**:能不能买 = 在桌(方向内或主线上桌)∧ 本轮有点火 ∧ 红旗干净(三个机械事实 · DEC-300 A-4)∧ 段 ≠ `distribute`(段位必答不是闸 · DEC-287 E-1;距点火天数 / 离点火位是必答读数,不是条件 · DEC-298);买哪只、先买谁由白天执行官在程序底线之内按盘面当场定(夜里不出买单 · DEC-338),买谁按本票筹码与资金意图(DEC-303);买多大 = 风险预算 ÷ 止损宽度(AGENT_IDENTITY §5);**RR 只印卡面**与兑现腿(DEC-218 D7),校准链已随 DEC-218 D9 退役(`query_calibration` / `by_confidence` / `calibrated_prob` 不再是任何读口)。宿主:裁决庭(持仓法庭议案 · 候选票核硬事实 · 线级最强票一句论点与复核点(到了重判 · 见规则 `night.review_point`)· 不出买单 · DEC-338;候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗 ∪ 强概念 · 大涨不封板 · DEC-300)、周会 §1 / §2(多路记分材料)、期货三份封存 spec 的 Phase 3;ad-hoc 对话里用户问(略)也走本方法。本方法不产独立买卖卡、不给仓位、不设 conf 阈值;去重:skill-04 做程序自检(顺序 82 → 04),devil-bias 做反方。

## 输入契约

- `materials`(必需):多路材料列表,每条 `{name, kind: 决策类|挑战类|数据类|持仓议案, stance, evidence[], data_asof}`
- `subject`(必需):stock_code + `stock_name`(MCP 真核)/ direction_key / 决策问题
- `mechanical_facts`(候选票必带):方向内 / 点火天数与位置三态 / 红旗面(hard / advisory)/ `cycle_phase` + 依据(证据包 F0 行 · 点火榜行已印)
- `scenario`:线级最强票论点材料(庭)/ 持仓议案材料(段 A)/ 周会记分材料 / 对话综合

## 输出契约

- `integrated_view`:一段(各路同向面 · 分歧面 · 最硬证据链 · 未被回应的反方)
- `conflict_table`:每条冲突 `{维度, 支持方, 反对方, 裁量依据}`(不许平均掉)
- `evidence_ledger`:材料证据台账(`voting_table` 键名保留防下游断裂 · 语义 = 来源 + 证据权重 + 立场 + 证据要点 · **非投票分**)
- `dominant_objection`:偏置取强的那条(若有)+ 它是否已被数据回应
- `bet_slip_check`:买入要素对账(键名保留防下游断裂 · 下表 · 缺项写「谁补 · 从哪拿」)
- `cycle_phase` + `cycle_phase_basis`(照抄材料里的读数 · 答不出 `unknown`)
- `dissent_view` / `reasons` / `falsification` / `citations` / `training_data_pct`

## 材料证据权重(采信深度 · 不折算投票分)

| 材料类型 | 权重 | 例 |
|---|---|---|
| 决策类 | 1.0 | skill-38 · skill-04 · 持仓法庭议案 |
| 挑战类 | 0.7 | devil-bias(skill-39 / 48 / 49 / 83 / 84 · skill-48 自 sentiment-style 迁入 · DEC-287 L-6) |
| 数据类 | 0.5 | theme / limit-move / hot-money / microstructure / company-fundamentals |
| 治理 hard 旗 / 退市 | 机械事实 | `redflag_daily` hard(`pledge` >50 / `st_delist` / `audit_opinion`)= 红旗不干净 → 底线拦买入(程序底线 · 不是材料整合能改的);持仓侧 kill 硬命中 → 段 A 卖出裁决 |
| 历史对照 | 0.8 | `query_winrate_strata` 桶(标桶名 + n)· competence 标注 |

权重决定「这路材料的话要听多深、反方要压多重」,不乘信心、不加总、不设「≥N 路同向 +1」。旧「治理黑天鹅场景 0.85 · 炸板首日 0.65 · 回购 + 减持烟雾弹 0.65」场景加权表删:前者是机械事实不是权重,后两者的依据(「烟雾弹识别成功率 >85%」「GDP 公告后 5 日 −11.74%」)分别被 company-fundamentals 批(组合与无组合 t20 无差)与 6f 批(PG 当日 −2.09% / t5 −0.45%)证伪。

## 冲突 4 类识别

1. **方向冲突**:一路 buy / 一路 sell 或 reject。
2. **强度冲突**:同向但一路「强」一路「弱」(看证据条数与数据实锤,不看 confidence 数字)。
3. **段冲突**:材料里的 `cycle_phase` 读数互相打架(如人气榜 top 10 vs 股东户数下降)—— 段是庭答的,这里只把读数并排。
4. **挑战类强反对**:反方给出 ≥2 条带数据的 disconfirming evidence 且主分析未回应。

## 模式①:线级最强票论点材料(宿主 = daily_council · 庭不出买单,只给线级最强票写一句论点与复核点(`night.review_point`)、核候选票硬事实 · DEC-338 · 候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗 ∪ 强概念 · 大涨不封板(DEC-300))

1. **看齐全维度材料**:证据包 F0 行 / 方向内点火榜行(基因四件 · 上压 · 获利盘 · 距点火 · 位置三态 · D0 读数行)+ 研判场该链结论 + 研究层压测订正 + 昨日预案终态 + 段 A `ADDON_MOTION`;逐维过一遍,不跳维度、不预先打分。
2. **机械事实先摆**:在桌(方向内或主线上桌)/ 本轮有点火 / 红旗 hard 或 advisory;并印读数:距点火天数 · 离点火位 · `cycle_phase`(必答 · 不是落选理由 · DEC-298 / DEC-287 E-1)。任一机械事实不成立 = 机械落选(一行式 · 免五件套全文 · 由 spec 规定);**双门槛(DEC-119)= 研究层方向图的入图门槛**,不是下注侧的筛子。
3. **证据强度对照**:哪个候选的证据链最硬、反方是否被彻底回应;多只并列时机器摆的事实(点火榜位次 · 上压 · 筹码宽度 · 距点火)供庭认「线级最强票」、供白天执行官比较(买谁按本票筹码与资金意图 · DEC-303 · 先买谁由执行官当场定 · DEC-338),本方法不排序、不产「带内#」。
4. **冲突显式化**:「X 维度支持 A · Y 维度反对 A · 裁量取 A 因为 <证据>」写进 `conflict_table`;候选间 / 维度间矛盾不许平均掉(顶级投资人要看辩论 · v7.1 违规 5)。
5. **买入要素对账**(要素权威 = 作战台规格的买入五行 · DEC-338;本表是整合器侧清单,对话 / 研究给的买入议案照它对账):

| 要素 | 内容 |
|---|---|
| 代码 + 名 + 方向 | code · `stock_name`(MCP 真核)· `direction_key` · `campaign_role` |
| `cycle_phase` + 依据 | 四态 + ≥2 条读数(F0 / 点火榜 D0 行);段位规则见 `phase.must_answer_not_gate` |
| thesis 一句话 | 这笔赌的是什么(落 `thesis_statement` · 成交后进 `holding_thesis`) |
| 兑现两问 | `realize_window_td`(≤ `BET_WINDOW_MAX_TD`)+ `realize_basis` 四选一(闸门 15 · 两问都要答) |
| 线读数 · 角色 · 入场类别 | 五行 ① ② ③:本线带截点的读数 · 本票在线里的角色与确认形态 · 入场类别闭集(规则 `desk.entry_classes` · 读法见 `shortterm-playbook-comprehensive`) |
| 三个距离 | 距今日均价 · 距昨收 · 距点火位(方向图四价 · `forward_sweet` / `breakout_confirm` 作参照 · 旧「进场区间」随 DEC-338 退) |
| `target_position_pct` | 以损定仓给上限(四个数取最小 · 规则 `sizing.risk_budget_only`:风险预算 ÷ 灾难止损宽度〔max(2 × ATR20, 结构止损宽度 + 0.5 × ATR20)〕· 单只上限〔`SINGLE_CAP` 与个股成交额容量取小〕· 这本账的预算余量 · 一手取整;持仓只数随资金动态 · SYSTEM_NOW §2);用上限几成由执行官写一句为什么;`solo_size` 与 `size` 两列并排(DEC-206 · 建议侧不打折) |
| 止损 / kill 清单 | `stop_loss_trigger` + `risks` 数组每条 `{condition, metric, threshold, note}` |
| RR + 保本胜率 | 三价真实价格算得 · **只印卡面与兑现腿,不是闸也不是排序键**(D7);缺目标价不是落选理由(点火票默认一个板幅 · 方向票默认方向图内十天可达位 · 庭可改) |
| 执行载体 | executable 只经 `record_trade_plan`(预案腿);`record_decision(armed_triggers)` 只产 advisory 观察腿(闸门 15b · DEC-211) |
| 反方要点 ≤2 · citations | 最强反方压缩两条进 falsification;4 类照旧 |

**对称锚(反向证据门 · DEC-134)**:持仓侧达标却降级 → 必附 `disconfirming_evidence`(代码闸 enforce);买入侧的最强反向读数由执行官在五行第 ⑤ 行答(DEC-338);0 笔买入是合法输出,被必答事件叫醒而不买写一行放过(带一条读数)。

## 模式②:standalone 冲突整合(周会记分材料 · 对话综合 · 期货封存 spec Phase 3)

- **逻辑 1 · 证据强度对照**:各路材料按权重听话、按证据条数与数据实锤定强弱;结论 = 证据链最硬那一路的方向;资格与仓位不在本方法(买入回白天执行官的五行,持仓回段 A)。
- **逻辑 2 · 偏置取强**:任一挑战类 / 治理 hard 旗 / 持仓 kill 硬命中给出**带数据实锤**的强反对 → 偏向保守结论(observe / 议案 / 维持),不允许「其余几路同向」覆盖未被回应的强反对;判定看证据强度,不看 conf ≥ N。
- **逻辑 3 · 共识一致性记录**:多路同向 = reasoning 强证据,在 reasons 里写清一致面与分歧面(哪几路同向 · 哪路反对 · 各自证据);不做信心加分、不设「≥N 路同向」晋级。
- **温度计**:`query_winrate_strata(stratum_dim=direction_key|candidate_source|regime|pre5_bucket, tn_field='t5'|'t20')` 同桶历史(`matured_n` <10 只入附注 · 标桶名 + n)与 competence 标注一并列在台账,**不进资格不进排序**。

## 反 pattern 必触发 reframe(方法保留 · 处理改 DEC-206 / D6 口径)

- **持仓 anchor 偏见**:材料里出现「已满仓 / 无加仓空间 / 总仓位太高」当否定理由 → reframe:建议侧只答「值不值得买、该买多大」(`solo_size` 无偏估计),组合侧另答「今天能不能装下」(`size`),两列并排;满仓 + 达标机会 = 换仓议案给段 A / 段 B,不是 skip;**永远不允许「已满仓 · skip」**。
- **主流共识 anchor 偏见**:「题材未发酵 / 热度低 / 散户未关注」当负面 → reframe:无人问津是**吸筹段读数**(D0),本身不是买点(埋伏仓 1~4 周 alpha 为负 · DEC-214);基本面真支撑的 → 进方向图挂观察腿等点火(研判场 / 段 B 裁),不是「4 维度 ≥3 正面就进闸」;**永远不允许「热度低 · skip」**。
- 附加字段:`bias_reframe_triggered` / `bias_reframe_log` / `independent_score`(与仓位状态脱钩的独立评分 · 0-10 · 只作 reasoning)。

## 读口(证据包行先 · 缺才调 · 时刻见 spec)

证据包 F0 行 / 方向内点火榜行 / 持仓页(D0 读数 · 机械预核)先读;缺的走 `query_winrate_strata` · `query_decisions(stock_code, days_back=365)` · `query_reflections(code)` · `query_playbook_outcomes` · `list_holding_theses` · `list_trigger_ledger`;实时价 `get_realtime_quote_extended`(name 真核)。材料时间戳不一致(>7 天)→ 标警示并要求重跑那一路。

## D8.3 · 知识库引用

- `knowledge-base/mental-models/INDEX.md`(Howard Marks 第二层思维 · Buffett 换仓 · Soros 早期反身性 · Munger lattice)
- `knowledge-base/user_personal_decisions/competence_circle/evolution.md`(圈外命中标注)
- 不存在(2026-09-05 核 · 别引):`mental-models/citadel_multi_strategy` / `ensemble_voting` 单文件(只有 INDEX)· `data_freshness_windows.md` 留全域体检

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。PG 2026-09-05 底座(`decisions` 2026):按方向 innovative_drug 64.5% / +24.4 vs ai_compute 31.5% / −6.2;按候选源 system 63.3% / +10.5 vs leader_channel 29.5% / −7.6 —— 材料来自哪条方向、哪个源,台账里必标。

## 本方法的判断字段与反方问题

- **判断字段**:`integrated_view` + `conflict_table` + `evidence_ledger` + `dominant_objection` + `bet_slip_check` + `cycle_phase`;通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 有没有把「几路同向」偷偷当成了加分?② 强反对是被数据回应了,还是被多数压掉了?③ 机械事实(方向内 / 点火 / 红旗 / 段)有没有被「证据链很硬」绕过去?④ 台账里的历史桶标了桶名与 n 吗?⑤ 满仓 / 热度低有没有混进否定理由?

## 输出结构

```
## 材料整合 · <对象> · <日期> · 场景:线级最强票论点 / 段 A / 周会 / 对话
- 机械事实:方向内 · 点火 <n> 日 / 位置三态 · 红旗 hard/advisory · cycle_phase + 依据
- 各路材料台账:name · kind · 权重 · 立场 · 证据要点 · data_asof
- 一致面 / 分歧面:…
- 冲突表:维度 · 支持 · 反对 · 裁量依据
- 偏置取强:<哪条强反对 · 已回应 / 未回应>
- 买入要素对账:齐 / 缺(谁补 · 从哪拿)
- 温度计:同桶历史(桶名 + n)· competence 标注
- 反方(最强的写在前 · 写到读数说完)· 证伪(一句机器可判 · 带数字)· Citations 4 类
```

## 跟其他方法联动(cluster 口径)

- **devil-bias**(skill-39 反方 · skill-49 偏见 · skill-04 程序自检:顺序 82 → 04)· **本 cluster** competence(圈外命中标注)· skill-50 / 46(材料整合的记分口径)· **theme / limit-move / hot-money / microstructure / company-fundamentals**(数据类材料)· **position-health / sell-strategy**(持仓议案材料)
- **去向**:线级最强票论点与候选票硬事实(由庭落 · 不出买单 · DEC-338)· 段 A 议案 · 周会记分卡 · 对话综合

## 真投资规则锚点(方法 · 不是闸)

- **材料整合器,不是投票器**:权重定采信深度,不乘信心、不加总、不设晋级阈值
- **冲突不平均**:显式写谁支持谁反对、裁量依据;dissent 保留并带触发条件
- **偏置取强**:未被回应的带数据强反对压过多数同向
- **资格与排序不在这里**:三个机械事实 ∧ 段 ≠ `distribute`(spec / 闸门)· 先买谁(白天执行官当场定 · DEC-338)· 以损定仓(§5)· RR 只印卡面
- **不识别个人状态**;名字 MCP 真核;满仓 / 热度低不是否定理由
