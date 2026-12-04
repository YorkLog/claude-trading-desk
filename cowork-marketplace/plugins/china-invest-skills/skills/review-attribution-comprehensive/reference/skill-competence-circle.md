# skill-competence-circle · 原 standalone 入口 · DEC-218 第 6 批(2026-09-05)并入 `review-attribution-comprehensive` reference

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill competence-circle · 能力圈标注(温度计,不是闸)

> 类型:决策类 · 判断材料(DEC-218 第 6h 批整份重写 · 旧「4 等级 → 重仓 / 暂停大额投资 · 增配 / 减配 / 6 个月不做新决策 · 5 stages · 散户 5 误区」形态已退)

## 一句话定位

> 用决策档案的分层胜率,标出用户账本上哪些**方向 / 候选源 / 市场环境 / setup** 是 core(>70%)、edge(50 ~ 70%)、exit(<40%),供 reasoning 与复盘对照:圈外命中 = 卡面如实标注 + 庭写反向最强证据时多答一题,**不做资格门、不降仓、不预先打折**(DEC-181 建议侧无偏 · 仓位 = 风险预算 ÷ 止损宽度,公式无胜率入参 · DEC-193)。分层维度是 `decision_winrate_strata` 现有的 15 维(direction_key / candidate_source / regime / pre5 · pre20 · dist_ignition 桶 / entry_stage / link_role / campaign_role / position_role(止于 2026-11-18 · 退役)/ action_type / task_id / confidence_bucket …),**没有「行业」维**(`decisions` 无行业列)——旧「行业 / 题材 / 风格胜率表」改为方向 / 候选源 / 环境三维。去重:与 skill-82 = 它做材料整合、本方法给圈内外标注;与 devil-bias = 它查判断本身的偏见,本方法查自身账本的边界。

## 输入契约

- `evaluation_window`(可选 · 默认 90 天;账本从 2026-05-12 起,「1y / 3y」还写不出来)
- `decisions_threshold`(可选 · 默认 5):每格最少已成熟决策数(<5 标「样本积累中」)
- `dims`(可选):默认 `direction_key` / `candidate_source` / `regime`,可加 `pre5_bucket` / `entry_stage` / `link_role`

## 输出契约

- `circle_table`:每格 `{dim, value, n, matured_n, t5_win, t20_win, t20_alpha, tier: core|edge|exit|insufficient}`
- 🔴 **tier 按新尺标(2026-10-25用户拍板 · DEC-304 ⑥)**:胜率与超额一律读 `decisions.t{5,20}_return_x` / `t{5,20}_alpha_x`(决策后第一个可成交开盘入场 · 市值匹配基准 · DEC-272);旧尺(决策日收盘 · 沪深300)只作并排参照、不定 tier。理由:同一批 48 笔 innovative_drug 新尺 68.75% / 旧尺 56.25% —— 不统一尺,「升 / 降圈」读不出是能力变了还是尺子变了。`evolution.md` 已写的 2026-09 节按旧尺,不改写;新节在节头注明「新尺」。下表分层锚是 09-05 的旧尺快照,引用时按新尺现查
- `circle_grade`:strong / moderate / weak / no_circle(只描述分布:core 格数与总样本,不映射动作)
- `out_of_circle_hits`:本期候选 / 持仓命中 exit 格的清单(标注用)
- `circle_evolution`:与上期对照(进 / 出 / 维持)→ 追加 `competence_circle/evolution.md`
- `munger_lattice_check`:本期决策引用的认知模型类数(≥4 类为多元 · 只记不罚)
- `reasons` / `falsification` / `citations` / `training_data_pct`

## 分层锚(PG 2026-09-05 · `decisions` 2026-05-12 ~ 09-04 · t20 已回填 1,365 / 1,541 · 引用时现查)

| 维 | core(>70%) | edge(50 ~ 70%) | exit(<40%) | 样本不足 |
|---|---|---|---|---|
| `direction_key` | —(本期无) | innovative_drug_chain 64.5% / +24.4(n=113) | ai_compute_chain 31.5% / −6.2(196)· semiconductor_localization 35.2% / −5.2(62)· consumer_electronics_ai_edge 22.2% / −10.6(46)· humanoid 38.5%(13) | defense_military 20.0%(12) |
| `candidate_source` | — | system 63.3% / +10.5(143)· r1_early 55.1% / +14.4(50) | intraday_catalyst 38.0%(129)· user_self 32.7% / −2.7(157)· leader_channel 29.5% / −7.6(141)· industry_chain 25.0%(33) | narrative_radar 48.6%(138)· footprint 43.8%(32)· sunday_briefing 41.9%(51)属 40 ~ 50% 灰区 |
| `action_type` | — | observe 56.3% / +7.1(167) | conditional_buy 31.1% / −1.5(95) | buy 44.8% / +3.8(70)灰区 |
| `regime` / `pre5_bucket` / `entry_stage` / `link_role` | 走 `query_winrate_strata` 现查(桶名逐字照抄 `src/db/ignition.py`) | | | |

读法:方向维里没有 core 格,edge 只有创新药链;候选源里系统源(system / r1_early)是 edge,追板类(leader_channel / intraday_catalyst)与自主源(user_self)是 exit —— 这是「按段下注」之前的账,跨断点(2026-08-09 / 08-31)不同比,DEC-218 之后要重新积累。

## 4 等级(只描述分布)

| 等级 | 标准 | 含义(不是动作) |
|---|---|---|
| strong_circle | ≥3 格 core + 已成熟决策 ≥30 | 账本已经能告诉你「在哪赢」 |
| moderate_circle | 1 ~ 2 格 core 或 ≥3 格 edge + ≥20 | 有边界但不稳,格间差要看 n |
| weak_circle | 0 格 core · 有 edge · <20 | 只能说「还没证明」,不能说「不擅长」 |
| no_circle | 无 core / edge 或已成熟 <10 | 账本不够,标注一律「样本积累中」 |

圈外命中的处理只有两种:① 卡面 / 终稿如实写「本票所属方向 / 源在账本上是 exit(n · 窗口)」;② 喂 `devil-bias-comprehensive` 加一题「这次为什么会不一样」。不降仓、不否决、不预折(DEC-181 / 193 / 206)。

## Munger lattice 8 类(多元认知检查 · 只记)

经济(供需 / 弹性 / 边际)· 心理(锚定 / FOMO / 处置 / 过度自信)· 历史(周期对照 / 同类题材死亡案例)· 生物(进化 / 优胜劣汰)· 物理(临界点 / 反身性)· 数学(期望值 / 贝叶斯 / 以损定仓)· 博弈论(接力博弈 / 囚徒困境)· 会计(财报 / 现金流 / 估值)。本期决策 reasons 里引用的类数 ≥4 = 多元;<4 记进 evolution.md,不扣分。

## 读口(证据包 / 产物先 · 缺才调 · 时刻见 spec)

- `query_winrate_strata(stratum_dim=…, tn_field='t5'|'t20')`(主源 · `matured_n` / `insufficient` 照抄)· `query_decision_aggregates(group_by='action_type'|'source'|'confidence_bucket'|'domain', days_back=90)` · `query_decisions(days_back=90)`(逐条按 `direction_key` / `candidate_source` / `cycle_phase` 自算并标口径)· `query_reflections(days_back=90)`(哪些格子的失败已有教训)
- 当前主线与环境(圈内格子现在能不能用):`query_active_directions(summary=true)` · `query_regime_context`

## D8.3 · 知识库

- `knowledge-base/user_personal_decisions/competence_circle/evolution.md`(主用 · 每月末追加 `<YYYY-MM>` 节 · 2026-09-05 核:文件存在 · 无顶层 `competence-circle/`)
- `knowledge-base/mental-models/INDEX.md`(Munger lattice)· `knowledge-base/industry-supply-chain/<key>/chain.md`(方向维的名实)
- 不存在(别引):`narrative-cases/<each_circle_theme>/`(平铺文件)· `data_freshness_windows.md`(留全域体检)

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`circle_table`(每格 n / matured_n / win / alpha / tier)+ `circle_grade`(描述)+ `out_of_circle_hits` + `circle_evolution` + `munger_lattice_check`;通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 高胜率格是能力还是 β(innovative_drug 64.5% 的窗里创新药板块本身涨了多少)?② exit 格是判断错还是执行错(`execution_gap` 35 条 · 卖侧执行率 0 ~ 44%)?③ 有没有把「样本积累中」写成了「不擅长」?④ 跨断点的格子有没有混着算?

## 工作流

1. **定窗口与维**:默认 90 天 × 三维;跨 2026-08-09 / 08-31 断点的窗标「不同比」。
2. **拉分层**:`query_winrate_strata` 逐维,`matured_n` <5 标积累中;必要时 `query_decisions` 自算并标口径。
3. **标 tier 与 grade**:按 4 等级表描述分布;圈外命中列清单。
4. **演化**:与 evolution.md 上期节对照,写进 / 出 / 维持。
5. **反方**:由任务 spec 派 devil-bias(「圈内是不是 β」「圈外是不是执行错」)。
6. **落库**:月末追加 `competence_circle/evolution.md` `<YYYY-MM>` 节;周会终稿能力圈一段;不 `record_decision`。

## 输出结构

```
## 能力圈 · <窗口> · 断点标注
- circle_table:dim · value · n / matured_n · t5 / t20 win · t20 alpha · tier
- circle_grade:<strong / moderate / weak / no_circle>(core 格数 · 总样本)
- 圈外命中:<code name · 方向 / 源 · exit 格读数>(标注 · 不否决)
- 演化:进 / 出 / 维持
- Munger:引用类数 / 8
- 反方 · 证伪(一句机器可判 · 带数字)· Citations
```

## 跟其他方法联动(cluster 口径)

- **本 cluster** skill-46(季度复盘能力圈段)· skill-50(归因数据)· skill-82(台账温度计)· skill-47(倒挂交叉 → 信心标定)· **company-fundamentals** skill-13(扩圈 = 起底新方向,不是「暂停 6 个月」)· **devil-bias**(圈外命中加题)
- **去向**:evolution.md · 周会 / 月末 / 季末终稿 · 卡面标注

## 真投资规则锚点(方法 · 不是闸)

- **温度计不是闸**:胜率不进资格、不进仓位公式、不预折建议
- **格子先看 n**:<5 积累中 · 5 ~ 20 只报趋势 · ≥20 才标 tier
- **没有行业维**:按方向 / 候选源 / 环境 / setup 分层
- **跨季演化防僵化**:过去对 ≠ 未来对;DEC-218 起按段下注,旧账要重积累
- **不识别个人状态**;名字 MCP 真核
