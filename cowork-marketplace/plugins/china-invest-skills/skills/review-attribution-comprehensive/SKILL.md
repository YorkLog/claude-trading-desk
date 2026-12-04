---
name: review-attribution-comprehensive
description: |
  复盘与归因方法库(决策类 · 周会宿主 · 8 sub-method):周会「四件事 + 两张读方表」怎么读 —— 五把尺(反事实 / 出场质量 / 机会捕获 / 分层胜率 / 人机分歧)各怎么念、Brinson-Fachler 与因子代理怎么拆 alpha、反思库 12 值怎么记、能力圈按方向 / 候选源分层怎么标(温度计不是闸)、月度审计 9 项与阈值复审、覆盖债清单怎么算,外加材料整合(skill-82 · 冲突显式化 + 偏置取强 + 买入要素对账)。产出记分卡、归因表、提案与标注;不下 buy / sell、不写方向图、数字 echo 工具返回值。Use when 用户或任务问「做周复盘 / 月度董事会 / 季度复盘」「alpha 从哪来 · 归因拆一下」「我擅长哪些方向 · 哪些老亏」「月度审计 · 反偷懒」「覆盖有哪些盲点」「这几个观点冲突综合一下」。关键词:周复盘 · 记分卡 · 五把尺 · 归因 · Brinson · 反思 · 能力圈 · 月度审计 · 覆盖债 · 材料整合。Do NOT use for:单票买卖评估(theme / sell-strategy)、反方与偏见(devil-bias)、持仓 kill 核对(position-health)、市场环境判断(quant-regime)。
disable-model-invocation: false
user-invocable: true
allowed-tools: Read Grep Bash mcp__china-invest-china-market__* mcp__china-invest-ledger-read__* mcp__china-invest-query-intraday__* mcp__china-invest-external-markets__* mcp__china-invest-record-decision__*
---

# review-attribution-comprehensive · 复盘 + 归因综合(周会的读方方法库,不是第二个庭)

## 它在系统里的位置(为什么只出记分卡与提案)

复盘在钱路里只有一个宿主:周锚日的 `weekly_review`(DEC-290 A-5)(DEC-218 D2 · 周会缩成四件事:① 研究记分卡 ② 下注记分卡 ③ 闸的校准读数(DEC-226 · 预注册制度已取消,周会只读不裁)④ 欠账清账,外加盘中动作记分卡与方向预判记分卡两张读方表),它派活时点名本 cluster 做 §1 / §2 记分卡与反思闭环,月末档必读能力圈,季末加 `quarterly-attribution` 与季度对账读数(只念差额 · 费用 / 分红偏差不吸收 · DEC-220 §3)。**读方 = 五把核心尺 + 之后各 DEC 加的读数尺(清单 = 周会 spec §1~§4)**(D9):`playbook_outcomes` 反事实 · `exit_quality_daily` 出场质量 · `opportunity_audit` 机会捕获 · `decision_winrate_strata` 分层胜率 · `hm_divergence` 人机分歧,加 `mainline_member_ledger`;校准链(`query_calibration` / `by_confidence` / `calibrated_prob`)、影子仓、源竞赛、`funnel_weekly_metrics` 已整链退役,skill 里不再有它们的读法。本 cluster 的八个方法各答一问:周 / 月 / 季的**复盘结构**(44 / 45 / 46)、**归因拆法**(50)、**审计 9 项**(47)、**覆盖债**(71)、**材料整合**(82 · 庭 段 B 与周会用)、**能力圈标注**(competence)。它不下 buy / sell(买入由白天执行官按盘面当场定 · 卖出裁决在持仓法庭段 A · DEC-338)、不写 `active_directions`(那是 `industry_chain_research`)、不改闸门与阈值(只出 DEC 提案);预案 = 参考,不追问用户为什么没执行(DEC-209);持仓 / 候选真值走 `list_active_holdings` / 证据包,数字 echo 工具返回值,样本不足标「样本积累中」不硬解读;跨口径断点(2026-08-09 · 2026-08-31 · 以 spec 现查为准)的窗只做定性判读。**PG 底座说的三句话**(`decisions` 2026-05-12 ~ 09-04 · n=1,541 · t20 已回填 1,365):① 分层胜率的差别大到值得每周看 —— 按方向 innovative_drug 64.5% / +24.4 vs ai_compute 31.5% / −6.2,按候选源 system 63.3% / +10.5 vs leader_channel 29.5% / −7.6,这就是能力圈的语言;② **卖侧胜率不许单独念** —— sell 建议后 20 日标的仍涨的占 69.4%(均 +8.8%),reduce_30 执行率 0%,所以出场质量看回吐与 `post_exit`,不看「卖对方向」;③ 五件套完整率自 2026-06 起被 `record_decision` 闸门 hard-code 到 100%,月度审计的第 1 项已经是机械面,LLM 审的是豁免不扩类、训练数据自报与 Citations 真伪。北极星不变:把研究优势转化为可度量的超额收益,复盘是度量,不是再裁一次。

## 方法表(想回答的问题 → 读哪份 → 产出)

| 想回答的问题 | 读哪份 | 产出 |
|---|---|---|
| 一周怎么复盘 · 上周判断打脸对照 · 本周日历 | `reference/skill-44-weekly-strategy.md` | 上周 5 维 + 本周 4 维 + 判断对照表 → 方向预判记分卡输入(不给持仓目标权重) |
| 月度董事会怎么开 · 主线三类复盘 · 板块结构 | `reference/skill-45-monthly-board.md` | Brinson 简化归因 + 成功 / 失败 / 错过 + `monthly-attribution/<YYYY-MM>.md` |
| 季度复盘 7 大块 · 风格漂移 · 财报 wave · 框架审视 | `reference/skill-46-quarterly-circle.md` | 季度归因 + 漂移度 + RFC 提案 + `quarterly-attribution/<YYYY-QX>.md` |
| 月度反偷懒审计 9 项 · KB 月扫 · 阈值复审 | `reference/skill-47-monthly-audit.md` | audit_grade + 提案清单(只提案不改)+ `audit-history/<YYYY-MM>.md` |
| alpha 从哪来 · Brinson 4 维 · 因子代理 · 风险指标 | `reference/skill-50-alpha-attribution.md` | AE / SE / IE + 4 类归因 + Sharpe / IR / MDD + 真 alpha |
| 覆盖有哪些盲点 · 强势板块有没有家 | `reference/skill-71-industry-gap.md` | 覆盖债清单(板块 · 20 日涨幅 · 归属 · 上周在榜)→ `record_scout_eval` |
| 几路材料打架怎么整合 · 买入要素(五行)齐不齐 | `reference/skill-82-unified-arbiter.md` | 冲突显式化 + 偏置取强 + 一致性记录 + 要素对账清单(不出仓位 · 不设资格线) |
| 我擅长哪些方向 · 哪些候选源老亏 | `reference/skill-competence-circle.md` | core / edge / exit 标注(温度计)+ `competence_circle/evolution.md` |

典型组合:周会 §1 / §2 = 44 + 50 + competence(月末)+ 71(覆盖债);月末档 = 45 + 47 + 50;季末档 = 46 + 50 + competence;庭 段 B 多路材料 = 82(反方仍由 spec 派 devil-bias)。单个问题读对应一份;读全文再答,别只凭本文。

## 复盘读数 ↔ 去向(全 cluster 共用 · 数字来自 2026-09-05 PG 复算 · 引用时带表源与窗口)

> 读法:本表决策档案行全是 `pre_0917` 缺陷期样本(DEC-259 数据纪元),只作背景读法、不进能力圈标注;要念现值读 `data_era='post_0917'`。下单依据的同类基率只认 `query_form_base_rate`(DEC-309),本表数字不作买卖依据。

| 读数 | PG 读数 | 含义 | 去向 |
|---|---|---|---|
| 决策档案总量与月度 t20 alpha 胜率(`decisions` 2026-05-12 ~ 09-04) | n=1,541 · t20 回填 1,365 · t60 未回填;按月 05 62.6% / +10.1(n=395)· 06 45.6% / +3.3(397)· 07 42.5% / −1.9(529)· 08 63.2% / +3.8(194)· 09 未成熟 | 月度 alpha 有正有负,跨断点(08-09 / 08-31)不同比 | 下注记分卡首行 · 月度董事会 |
| 按方向分层(`direction_key` · t20 win / alpha) | innovative_drug_chain 64.5% / +24.4(n=113)· ai_compute_chain 31.5% / −6.2(196)· semiconductor_localization 35.2% / −5.2(62)· consumer_electronics_ai_edge 22.2% / −10.6(46)· humanoid 38.5% / 0.0(13)· defense 20.0% / −5.3(12 · 样本不足) | 能力圈的第一维是方向,不是「行业」(`decisions` 无行业列) | competence 标注 · 研究记分卡 |
| 按候选源分层(`candidate_source`) | system 63.3% / +10.5(143)· r1_early 55.1% / +14.4(50)· narrative_radar 48.6% / −0.4(138)· footprint_discovery 43.8% / +1.3(32)· sunday_briefing 41.9% / +4.0(51)· intraday_catalyst 38.0% / +0.7(129)· user_self 32.7% / −2.7(157)· leader_channel 29.5% / −7.6(141)· industry_chain 25.0% / −3.0(33) | 追板类源(leader_channel / intraday_catalyst)与自主源跑输系统源 | competence 第二维 · 倒挂交叉 |
| 买入臂 / 卖出臂(`action_type` 2026) | buy n=70 t20 win 44.8% / alpha +3.8 · conditional_buy n=95 31.1% / −1.5;sell n=63 后 20 日标的仍涨 69.4%(均 +8.8% · 执行率 44%)· reduce_30 n=79 69.3%(执行率 0%)· reduce_50 n=46 55.0%(17.6%) | **卖侧胜率不许单独念**;出场质量看回吐 / `capture_ratio` / `post_exit`(6f sell-strategy 批同结论) | 下注记分卡 ⑥ · 反思 `exit_too_early` 臂 |
| 五件套完整率(`decisions` 2026-06 起 · reasons 带源 / 证伪一句 ≥ `FALSIFICATION_MIN_CHARS` 或结构化 / confidence · 内容门 DEC-287 E-2;2026-10-14 前的行按旧数量格记) | candidate_verdict n=401 · portfolio_action n=149 · 未分类 n=581 全 100%;execution n=15 20%(唯一豁免) | 第 1 / 2 项已由闸门 enforce | 审计 9 项 → 只审豁免不扩类 · 训练数据自报 · Citations 真伪 |
| 反思库(`reflections` 2026-06-07 ~ 09-03 · n=292) | missed_opportunity 211 · execution_gap 35 · technical_overfit 14 · sentiment_trap 12 · entry_stage_weight_error 10 · fundamental_signal_miss 8 · profit_giveback 1 · external_shock 1;liquidity_trap / exit_too_early / capitulation_exit / chase_entry 0 | 出场类四值几乎空:出场质量尺刚立(2026-09) | `record_reflection` 12 值 · 月末 top3 提炼 |
| 分层维度现有(`decision_winrate_strata` 2026-09-04) | action_type · campaign_role(26)· candidate_source(8)· confidence_bucket · direction_key(10)· dist_ignition_bucket · entry_stage · link_role · pre5_bucket · pre20_bucket · realize_basis(1)· regime(3)· task_id(28);`holding_horizon` 止于 08-31(退役)· `position_role` 止于 2026-11-18(退役);**后加**:`ignition_source` / `ignition_kind`(2026-09-23 · 含中继 `relay` 一桶 · DEC-262 C4)· `eff_turnover_bucket` / `buyer_20d`(2026-10-02 · DEC-261 §2.6 · 下一个开庭夜起点亮)· 纪元面 `data_era` ∈ all / pre_0917 / post_0917(DEC-259) | 倒挂交叉只在这些维上做;桶名逐字照抄 `src/db/ignition.py` | 下注记分卡 ⑦ · 能力圈 |
| 五把尺其余三把现值 | `exit_quality_daily` closed ∧ measurable 现查 n=0(尺刚立 · spec 基线以现查为准)· `playbook_outcomes` 旧口径 not_executed n=133 t5 +6.7%(`side` 未分)· 新口径 side 已分 n=5 · `opportunity_audit_daily` 逐票逐日(2026-09-04 有 radar_blind 行)· `hm_divergence` 走 `query_divergence_scorecard(days=90)` 三档并印 | 三把尺都在「样本积累中」,只报趋势 | 下注记分卡 ⑥ / 机会捕获 / 人机分歧 |
| 三段账 × 「战法 × 环境档」(`query_three_section_ledger` · `playbook_outcomes.section` 非空行 · DEC-283 D7 · 2026-10-12 起记) | 样本积累中(上线日起 · 不含旧系统的数 · 现查 `since_launch` 的 n 为准) | 同一桶(战法 × 当日有效档)三段并排:夜里清单照做 / 盘中指令照做 / 实际成交;两段之差各答一个问题(见工作流 ③ ⑤) | 下注记分卡 · 盘中动作记分卡 · 提案段(只提案 · 不改底线与剧本模板) |
| 研究层记分(`query_research_scorecard` · 表 `research_call_ledger` · DEC-293 · 2026-10-18 起记 · 19:06 结算) | 样本积累中(上线日起 · 现查 `groups[].settled` 为准) | 四组分开念,不合成一个「研究准确率」:最强票 vs 同链其余成员(选得准不准)· 主攻线 vs 全 A 中位(线判得准不准)· PREDICT 命中(研判场与 ICR 分开 · up / down 看绝对、beat 看对照)· 庭买入「挂研究链 vs 不挂」两组超额并排(研究层给的票比纯短线票好还是差);n 小只念方向,超额单位百分点 | 方向预判记分卡 · 下注记分卡 · 提案段(研究层用法要改 ⇒ 提案 · 不自动改权重) |
| 指数周收益分布(`benchmark_quotes` · 上周五收 → 本周五收) | 沪深 300 2002 起 n=1,254 周 mean +0.03% · σ 2.82 · p10 −3.04 / p90 +3.28 · 极端 +16.39(2008-04-25)/ −11.98(2015-08-21);创业板 2010 起 σ 3.50 · p10 −3.97 / p90 +4.20 · 极端 +23.19(2024-09-27)/ −17.62(2024-10-11);科创 50 2020 起 σ 4.17;中证 1000 2014 起 σ 3.23;中证 2000 2023-08 起 σ 3.73 | 旧「上证 5d σ 1.8% / 创业板 3.2%」偏小;「>1σ 强势 / <−1σ 弱势」按这里的 σ 读 | 周复盘大盘维 |
| 2024-09 regime 切换(同表) | 09-20 → 09-30:上证 +21.91% · 沪深 300 +25.52% · 创业板 +41.55% · 科创 50 +34.55%(09-24 单日 上证 +4.15% · 09-30 +8.06%);2024-09 月:上证 +17.39% · 沪深 300 +20.97% · 创业板 +37.62%;Q3:+12.44% / +16.07% / +29.21%;Q4:+0.46% / −2.06% / −1.54% | 旧「当周 +12.81% · 沪深 300 +15.7% · 创业板 9 月 +21.81% · Q3 +22.67%」是错记 | regime 案例(44 / 45 / 46) |
| 年度收益与因子代理(同表 · 年初 → 年末) | 2023:沪深 300 −11.7 · 中证 1000 −8.4 · 上证 50 −11.9 · 创业板 −19.7 · 科创 50 −13.1 · 中证 500 −8.8;2024:+16.2 / +1.8 / +17.1 / +15.4 / +17.8 / +5.8;2025:+21.2 / +31.0 / +16.1 / +55.5 / +40.7 / +34.6;2026YTD(09-04):−3.6 / −3.2 / −5.7 / −0.2 / +12.4 / 0.0;SMB 代理(中证 1000 − 沪深 300)2023 +3.3 / 2024 −14.4 / 2025 +9.8 / 2026 +0.4;HML 代理(上证 50 − 创业板)+7.8 / +1.7 / −39.4 / −5.5 | 旧 FF 表「2020-2025 印象」换成可复算代理;2025 是成长年不是价值年 | 因子归因(50)· 风格漂移(46) |

依据 ≥2 条读数;t60 全库未回填,复盘只念 t5 / t20;n<20 的格子标「样本积累中」;卖侧数字必须并列 `post_exit` 与回吐。

## 工作流

1. **定对象与档位**:周会 §1 研究记分卡 / §2 下注记分卡与反思 / §5 覆盖债,月末档(+45 / 47 / competence),季末档(+46 / 对账读数),庭 段 B 多路材料整合(82),还是用户对话问归因 / 能力圈。
2. **先用证据包行与产物,缺才 query_***:一周四任务 decisions 走 `query_decisions(task_id=…, days_back=7)`;持仓与一周变化读证据包持仓页(D0 行 · 距目标 · `exit_quality` 行)与 `list_active_holdings`;方向预判读 `mainline_review-*-final.md` 首行与「明日主攻」;候选票读 F0 行 / 点火榜行(D0 读数已印)。包与产物里没有的再走读口:`query_winrate_strata(stratum_dim=…, tn_field='t5'|'t20')` · `query_decision_aggregates(group_by=action_type|source|confidence_bucket|domain)` · `query_playbook_outcomes(days_back=7)`(逐腿反事实 · 旧口径)· `query_three_section_ledger(days_td=5, side='buy'|'sell')`(三段账 · 与逐腿反事实不混读) · `query_research_scorecard(days_back=60)`(研究层记分 · 四组分开念)· `query_divergence_scorecard(days=90)` · `query_unreflected_failures(domain='stocks', days_back=30)` / `query_reflections` / `record_reflection` · `query_intraday(task_id='opportunity_audit')` · `query_scout_ledger` / `record_scout_eval` · `query_industry_flow` / `query_concept_flow(days_back=20)` · `query_pending_work(categories=[…五类])` · `query_rule_budget()` · 指数 `query_benchmark_quotes`;基线现查(`benchmark_quotes` 周 σ · strata 桶),别抄本文的死数当今天的数。时刻见 spec。
3. **按方法表做**:每张记分卡先写「样本 n · 窗口 · 口径断点」再念数;🔴 **2026-10 起四条读法**(周会 spec 同句 · 这里只讲为什么):① 分层胜率**默认读 `data_era='post_0917'`**(按庭日 09-17 切 · iFinD 单一主源之后 · 表头逐字标纪元;缺陷期 `pre_0917` 另起一行,三段不相加 —— 混念 = 拿系统没接通数据时的决策给现在的闸记分 · DEC-259);② 改过参的闸先印「现值 · 上次修改日」(`query_constant_registry` 的 `current_value` / `last_changed_on` / `change_trigger`),**修前 / 修后两行并排**,不许拿修后的替修前的,`change_trigger` 空的在提案段点名(铁律 50 ⑤);③ 机会捕获的第二人群 `population='research_face'`(研究票 ∪ 候选面 · 10 日 ≥+10% · DEC-264 G2)**研究票与候选面独有分开念**(研究票 = 吞吐信号;候选面独有的分母是 10 日 F0 并集,合并念量的是 F0 有多宽);中继 `relay` 一桶单独念;④ 庭 vs 机械段位 `query_decision_aggregates` 的 `phase_vs_machine`(`n / conflict_n / to_unknown_n`):冲突全朝一个方向(机械 `early_markup` 而庭改 `unknown`)= 系统性缩手的读数,写进提案段,不在周会改闸;⑤ **三段账怎么读**(DEC-283 D7 · 念法住周会 spec · 这里只讲每个差答什么 · 🪦 DEC-338 起夜里不出买单,含「夜里清单照做」的两个差停产,只读历史;执行官买入的好坏改看机会账 —— 买了 · 判断不买 · 底线拦了 · 没看见四格对四条朴素基线):同一桶里「盘中指令照做 − 夜里清单照做」= 执行官盘中裁量的**增量**(正 = 盘中先买谁 / 放弃谁加了分);「实际成交 − 盘中指令照做」=用户回应(照做 / 否决 / 没回 · 指令账 `desk_directives`)与成交滑点的**代价**;「实际成交 − 夜里清单照做」= 全链执行差。`unfillable_n` 高 = 剧本买点区间 / 指令价当日根本没到(买点设得够不着),不是「执行差」;`unpriced_n` = 照做价取不到,单念条数不当 0;只在**同一环境档**里比战法,跨档比 = 把环境差当战法差;`trend_only`(n<20)只念方向与 n;它是日线近似(只看当日到没到价、不看到价时刻、不模拟卖出计划)⇒ 与 `exit_quality` 的出场四个数并列读,不替它;卖出侧单列(+5% 是卖早了),与买入侧不平均。卖侧四个数并列(win / capture / giveback / post_exit);机会捕获念去重只数并对着随机基线;人机分歧三档并印禁合并;能力圈按 direction_key / candidate_source / regime 分层,不发明「行业胜率」。
4. **翻成去向**:记分卡 → 周会终稿六节;失败条目 → `record_reflection`(12 值 · lesson 长度门槛以 `record_reflection` 说明为准);同型 ≥2 次且能写成机器可判条款 → 「规则修订提案」(只提案 · DEC / 阈值由用户拍板);覆盖债 → `record_scout_eval(verdict='watch')` + 连续 2 周在榜标强制处置(处置由当晚研判场新簇位做(线索源 ⑥ · DEC-279 ③));能力圈 → 标注进 evolution.md 与卡面,不降仓不预折。
5. **去向落库**(说了就要落库):周会 `record_intraday_analysis(task_id='weekly_review', …)`;月末 `monthly-attribution/<YYYY-MM>.md` + `competence_circle/evolution.md` 加 `<YYYY-MM>` 节;季末 `quarterly-attribution/<YYYY-QX>.md`;审计 `audit-history/<YYYY-MM>.md`;到期 `pending_work` 判断型三选一终态、施工型只列「待 Claude Code 施工」。不 `record_decision` 买卖类。
6. **反方**:由任务 spec 派 `devil-bias-comprehensive`(§2 倒挂交叉与反思的最强反方);各 reference 末尾「本方法的判断字段与反方问题」只列该方法特有的反方问题。

## 输出结构

```
## 复盘 · <周 / 月 / 季 · 窗口> · 断点标注:<跨口径 · 不同比 / 同口径>
- 研究记分卡:方向预判 vs T+1 / T+5 排名(对随机 3 板块中位)· 最强票是否真最强 · 覆盖债清单
- 下注记分卡:⑥ 出场质量(system / owner 两行 · 四个数)· ⑦ pre5 / pre20 / dist_ignition 桶(`data_era=post_0917` · relay 一桶单列 · 改过参的闸修前 / 修后两行)· 按段 T+5 / T+20 · 庭 vs 机械段位(`phase_vs_machine` n / 冲突 / 改 unknown)· 机会捕获(去重 · 对随机基线 · 第二人群研究票 / 候选面独有分开)· 人机分歧三档 · executed_not_recommended_n
- 三段账(战法 × 当日有效档 · 买 / 卖分列):每桶夜里照做 / 指令照做 / 实际成交 三段并排(filled · unfillable · unpriced · t1 / t5 中位与 >0 占比 · n)→ 执行官增量 /用户回应代价 / 全链执行差 各一句(n<20 只念趋势)
- 归因:Brinson AE / SE / IE(+ 因子代理)· top3 来源 / 拖累 · 风险指标
- 能力圈:direction_key / candidate_source / regime 三维 core / edge / exit 标注(n 与窗口)
- 反思:record_reflection 逐条(id · failure_pattern · lesson)· 月末 top3 提炼 → 提案
- 提案:规则修订 / 阈值复审 / 覆盖债处置(只提案)
- 反方:最强一条(倒挂交叉里最扎眼的格子)· 🔴 引的 conf 分布先声明总体:`query_winrate_strata`(已过滤人工侧 · 分母 = 观察 · DEC-232)还是行级重建(未过滤 · 按行),不许同段混念(ISSUE-0823M:那 27 行里 85% 是人工操作)
- 证伪:什么数据出现就推翻本期结论(一句可判 · 带数字 · 内容门 DEC-287 E-2)
```

名字一律 MCP 真核;数字 echo 工具返回值;每个判断至少引一条 KB(`monthly-attribution` / `quarterly-attribution` / `competence_circle/evolution.md` / `mental-models/INDEX.md`)与一条 PG / MCP 读数(Citations 口径见 AGENT_IDENTITY §4)。

## 常见错法(为什么这样规定 · 数字来自 2026-09-05 PG 复算,脚本形态见 `_eval_workspace/README.md`)

- **把复盘开成第二个庭**(周战略给每持仓目标权重 / 「下月减仓 X%」/ 「6 个月不做新决策」):买入裁决在段 B、卖出在段 A、方向图在研判场 / ICR;复盘只出记分卡、反思与提案。
- **单独念卖侧胜率**:sell 建议后 20 日标的仍涨 69.4%(均 +8.8%),reduce_30 执行率 0%;出场质量四个数并列,反思走 `exit_too_early` / `profit_giveback` / `capitulation_exit`。
- **拿 RR 窗口线 / 带内排序 / 校准概率当资格或排序**(旧 skill-82):DEC-218 D7 起 RR 只印卡面,校准链已退役;能不能买 = 三个机械事实 ∧ 段 ≠ `distribute`,买哪只、先买谁由白天执行官按盘面当场定(DEC-338),买谁按本票筹码与资金意图(DEC-303),买多大 = 以损定仓给上限、用几成执行官写理由。
- **把「回购 + 减持烟雾弹识别成功率 >85%」「GDP 公告后 5 日 −11.74%」当证据权重依据**:前者 PG 组合与无组合无差(company-fundamentals 批),后者 PG 当日 −2.09% / t5 −0.45%(6f 批);证据权重表只按来源类型,不按这些案例加码。
- **发明「行业胜率」**:`decisions` 无行业列,strata 15 维里能力圈用 direction_key(10 个方向)/ candidate_source(8)/ regime(3);「连续 3 月 <40% 必砍」是温度计读数不是动作。
- **把五件套完整率当 LLM 审计项**:闸门已 enforce 到 100%(2026-06 起);审计看 execution 豁免不扩类、训练数据自报、Citations 真伪抽样。
- **把旧 regime 数字当真核**:2024-09-23 周 上证 +21.91% 不是 +12.81%,创业板 9 月 +37.62% 不是 +21.81%,Q3 创业板 +29.21% 不是 +22.67%;「北向 +224 亿 / 月 +500 亿」随北向退役,改南向 / 两融。
- **把 5 因子「2020-2025 印象表」当数据**:用 `benchmark_quotes` 代理复算(SMB 2024 −14.4 / 2025 +9.8;HML 2025 −39.4),Fama-French 真因子 A 股无现成源,标「代理」。
- **把「沪电 +61% 完美 alpha 案例」当 Brinson 真例**:PG 里沪电 2024-Q4 −1.3%(第 ⑩ 型);公式保留,数字改示例。
- **把周线 σ 写成上证 1.8%**:沪深 300 周 σ 2.82、创业板 3.50、科创 50 4.17(`benchmark_quotes`);极端周要带日期。
- **把 KB 路径 `companies/<code>/profile.md` · `narrative-cases/<theme>/` · `methodologies/brinson_fachler` · `competence-circle/` 顶层 · `monthly-attribution/<YYYY-MM>.md` 已有档 当存在**:公司档案是 `dossier.md` 只读,narrative-cases 平铺,methodologies 不存在,能力圈档在 `user_personal_decisions/competence_circle/evolution.md`,三个 attribution 目录现在只有 README(首份由月末 / 季末档写)。
- **在 skill 里写周一 / 月末 / 季末的时刻与「必须周一」的日期闸**:时刻与 fire 条件在 spec(周会周锚日照跑 · DEC-290 A-5),skill 只写方法。
- **用 `query_calibration` / `by_confidence` / `holding_horizon` 维**:前两者已删(D9),后者止于 2026-08-31。

## 评测

`evals/evals.json` 5 个场景(周会下注记分卡 / 能力圈按方向分层 / 月度 Brinson 归因 / 覆盖债清单 / 庭内材料整合);触发评测集在 `backups/skills_global/_eval_workspace/review-attribution-comprehensive/trigger_eval.json`(不随包)。
