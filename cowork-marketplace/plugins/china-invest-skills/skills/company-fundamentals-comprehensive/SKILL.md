---
name: company-fundamentals-comprehensive
description: |
  公司基本面方法库(数据类):答一家公司「质地是什么」的四个单维问题 —— 管理层(控股结构 / 战略一致 / 增减持与回购 / 违规 / 资本配置)、商业模式(主营结构 / 单位经济性 / 上下游议价 / 增长引擎)、产业链交叉(公司 ↔ 行业双向印证 + 环节动量档)、竞争格局(CR3 / CR5 / 龙头分化 / 壁垒 / 国产替代);并入的启动覆盖(skill-13)把 14 维合成一份研究底稿,去向是方向图与候选池。产出是研究层论点与持仓离场证据 thesis_falsified 的核对面,不出 action、不出仓位。Use when 用户或任务问「管理层靠不靠谱 · 实控人 / 减持 / 回购怎么看」「靠什么赚钱 · 商业模式怎么样」「行业里排第几 · 是不是龙头 · 国产替代受不受益」「研究一下这家公司 · 起底 · 要不要入候选池」。关键词:管理层 · 实控人 · 增减持 · 回购 · 商业模式 · 单位经济性 · 产业链 · 竞争格局 · CR3 · 国产替代 · 启动覆盖。Do NOT use for:估值(valuation-comprehensive)、财报窗口(earnings-comprehensive)、暗雷黑天鹅(governance-risk-comprehensive)、小盘十倍股筛选(small-cap-tenbagger)、买卖评估。
disable-model-invocation: false
user-invocable: true
allowed-tools: Read Grep Bash mcp__china-invest-china-market__* mcp__china-invest-query-intraday__* mcp__china-invest-ledger-read__* mcp__china-invest-external-markets__*
---

# company-fundamentals-comprehensive · 公司基本面综合(论点质地的数据面,不是买点)

## 它在系统里的位置(为什么只出读数)

钱路是「主攻 = 市场缝合主线、研究方向作纵深(DEC-289 P2)→ 候选面(市场主线龙头与卡位 ∪ 研究侧各项 · DEC-233)→ 庭核硬事实、给线级最强票写一句论点与复核点 → 白天执行官按本票筹码与资金意图、当天形态当场判(DEC-303 · DEC-338)」,公司质地只出现在三处:① **研究层论点**——夜链研判场重研位(ICR 配方 · DEC-287 C′-1)的卡点真伪压测、key_stocks 名实对账与「弹性必算」(纯度走 `query_main_business_segment`),每晚 `mainline_review` 每链的「龙头与成员 · 环节动量档」和「方向内最强 1~2 只是谁」;② **持仓侧**离场证据 `thesis_falsified`(五选一 · 必附数据 · 段 A 裁)与 kill 底稿里 governance / fundamental / dilution 类条目的核对面;③ **D0 拥挤读数**里的股东户数变化、调研热度突变、卖方研报密度突变——机器已摆在证据包持仓页 / F0 行 / 点火榜行,本 cluster 负责读深,不重摆。买入资格看三个机械事实与段位(<!-- rule:facts.three_mechanical -->三个机械事实 = 在桌(方向内或主线上桌)∧ 本轮有点火 ∧ 红旗干净;距点火天数与离点火位是必答读数,不是达标条件 (DEC-298),段位必答不是闸(自己答了 `distribute` 的票不新买(自洽核 · 对象的派发确认另是默认拦、先改判再买 · `gates.default_block_overridable`) · DEC-287 E-1)。机械落选只剩 红旗 hard / 派发段 / 窗内未点火 / 兑现窗 >10 且无推翻依据;庭的必答对象(在场持仓 · 线级最强票的一句论点与复核点 · `court.hard_fact_and_thesis`)不走一行式机械落选。 反向证据门不再按这三条开口(那一支 DEC-338 最后一轮清扫已删 · 现只看自判 `early_markup` 却缩手 · `court.disconfirming_evidence`)。<!-- /rule:facts.three_mechanical -->),**质地分不在里面**;仓位 = 以损定仓(AGENT_IDENTITY §5)。机械面先看代码:`redflag_daily` 已算 `pledge`(总股本质押 >50% 标 hard · 30~50% 标 advisory · 源 `pledge_stat_weekly` · 买入时质押是必答读数,见规则 `redflag.hard_no_bet`)、`holder_reduction`(90 日 · 公司类股东累计 ≥1% 重旗 · 高管 ≥0.3% · 实控人本人 ≥0.5% 重旗 · 其他自然人 ≥1% · 源 `holder_trade`)、`no_actual_controller`(advisory 双向)、`segment` / `ocf_triangle` / `audit_opinion` / `st_delist`——skill 只解释档位背后的读法,不重做闸。档案家族已随 DEC-218 D2 退役(`coverage_dossier` 冻结 90 天 · §4.6):`companies/<code>/dossier.md`(77 / 88 · 机械渲染)是历史底稿,只读不回写;研究层现役落点 = `active_directions.key_stocks`(`link_role` · `campaign_role` · 四价)+ `candidate_pool`(`record_decision(action='watch_add')`)+ 方向图 delta。**PG 底座说的两句话**:治理读数对 t20 的信息量都在 ±2 ~ 4 pp 之内(2026-04 ~ 08 · 同期全市场基线 −3.1% / 41.6%)——股东级增持 +3 ~ 4 pp、减持 −2 pp、回购预案 +2.4 pp,而「回购 + 减持组合」(−0.4%)与无组合(−0.7%)无差,所以旧「回购 + 减持 = 烟雾弹降一档」删,「减持是出货读数之一(不定段)、单独核」留;质地分位(ROE / 毛利率桶)在 2026-05 ~ 07 的 −20% 下跌窗里只多扛 4 ~ 5 pp,质地是论点持续性与离场证据的语言,不是择时器。北极星不变:吃透产业链、沿链找早期,业绩兑现让动态合理估值自然长到十倍是尾部结果;质地决定论点能撑多久,不决定今天买不买。

## 方法表(想回答的问题 → 读哪份 → 产出)

| 想回答的问题 | 读哪份 | 产出 |
|---|---|---|
| 管理层靠不靠谱 · 实控人 / 质押 / 减持 / 回购 / 违规 / 资本配置 | `reference/skill-19-management-eval.md` | 5 类各 0-10 + `management_score` + `red_flags`(与 `redflag_daily` 档位对齐)+ 减持组合读法 |
| 靠什么赚钱 · 单位经济性 · 议价 · 增长引擎 · A 股 4 类特色模式 | `reference/skill-20-business-model.md` | 4 维各 0-10 + `business_model_score` + key_metrics 表(全市场分位对照) |
| 公司利好行业跟不跟 · 行业利好公司受不受益 · 环节动量档 · lead-lag | `reference/skill-54-industry-crosscheck.md` | `crosscheck_action` 四态 + 证据强度 + 链位与 lead-lag + `cycle_phase` 读数 |
| 行业排第几 · CR3 / CR5 · 龙头分化 · 壁垒 · 国产替代度 | `reference/skill-56-competition-landscape.md` | 集中度 + 格局类型 + `domestic_substitution` + 研报潜台词解码 |
| 研究一下这家公司 · 起底 · 要不要入候选池(0 → 1) | `reference/skill-13-initiate-coverage.md` | 14 维研究底稿 + `coverage_verdict`(watch_add / observe / reject)+ `cycle_phase` + 观察腿条件建议 → 方向图 / 候选池 |

典型组合:ad-hoc 起底 = 13(内含 19 / 20 / 54 / 56 摘要)+ valuation + governance-risk;研判场每链 = 54 + 56;持仓 `thesis_falsified` 核对 = 19 + 20;方向内选载体 = 54(环节动量)+ 56(龙头分化)。单个问题读对应一份;读全文再答,别只凭本文。

## 质地读数 ↔ `cycle_phase` / 去向(全 cluster 共用 · 数字来自 2026-09-05 PG 复算 · 都对着同窗基线读)

> 读法:本表是 PG 复算的背景读法(表源 · 窗口 · n 逐行标);下单依据的同类基率只认 `query_form_base_rate`(DEC-309),本表数字不作买卖依据。

| 读数 | PG 读数 | 含义 | 去向 |
|---|---|---|---|
| 股东级减持(`holder_trade` · 2026-04-07 ~ 08-05 · 同期全市场 t20 基线 −3.1% / 41.6%) | 公司类 DE n=1,302 t20 −5.2% / 40.6%(中位减 0.51% 股本)· 高管 G DE n=784 −5.5% / 39.2%(中位 0.07%)· 个人 P DE n=433 −2.0% / 44.1% | 比基线差 2 pp:出货读数之一(不定段);档位由 `redflag_daily.holder_reduction` 定 | `cycle_phase` 依据 · 段 A kill 核对 · 段 B 红旗 |
| 股东级增持(同表) | C IN n=272 +0.7% / 51.5% · G IN n=416 −0.2% / 48.3% · P IN n=102 −0.8% / 48.0% | 比基线好 2 ~ 4 pp,绝对值不正:增持是论点注脚,不是买点 | 论点持续性 · 不进买入资格 |
| 高管级(`insider_trades_history` 2024-01 ~ 2026-06 · 职务字段全空) | 减持 n=15,171 t20 0.0% / 49.6% · t60 −1.0% / 47.7%;增持 n=3,820 t20 +0.9% / 53.5% · t60 +1.9% / 53.8%(同期全市场月首日 t60 约 −0.7% / 48%) | 2.5 年窗:增持 +2.5 pp,减持 ≈ 基线 | 同上;职务分桶待字段回填 |
| 回购(`repurchase_announcements` 2026-04 起 · 预案 1,012 / 实施 1,551 / 完成 893) | 预案 t20 −0.7% / 47.6%(n=699);预案 ±90 日内有公司类 / 个人减持的「组合」n=146 −0.4% / 49.3%;金额中位 预案 0.32 亿 · 实施 0.45 亿 · 完成 0.30 亿 | 预案比基线好 2.4 pp;「回购 + 减持组合」与无组合无差 → 组合不是降档依据;资本配置只认 实施 / 完成 口径 | 类 5 资本配置 · 类 3 减持单独核 |
| 质押(`pledge_stat_weekly` 2026-08 · 有质押记录 2,233 只) | 总股本质押 >50% 11 只(0.5%)· 30 ~ 50% 3.5% · 中位 6.9% | `redflag_daily.pledge`:>50 hard · 30 ~ 50 advisory | 段 B 红旗 · 段 A kill(governance 类) |
| 第一大股东持股(`actual_controller_snapshot` 最新 · n=5,552) | p25 / p50 / p75 = 14.1 / 18.3 / 25.2% · ≥30% 9.1% · <15% 27.3%;实控人类型 个人 60.6% · 地方国资委 14.3% · 国资委 6.9% · 境外 3.9%;无实控人 348 只(`no_actual_controller` advisory) | 「实控人 ≥30% = 9-10 分」是前 9%;按四分位分档;`top1_holder_pct` 是第一大股东不是实控人合计 | 类 1 控股结构锚 |
| 2025 年报质地分位(`financial_statements` 2025Q4 · A 股去重 n=5,226) | ROE p25 / 50 / 75 = −1.1 / 4.1 / 8.9%(≥15% 8.6% · ≥20% 3.8% · <5% 54.6%)· 毛利率 14.4 / 24.1 / 36.4%(≥40% 20.0%)· 资产负债率 25.2 / 41.7 / 58.3%(<30% 32.2%) | 「ROE ≥20% + 毛利 ≥40% = 9-10 分」是前 4% 档;评分锚按分位重标,行业中位对照必出 | 类 2 单位经济性 · skill-13 C3 / C4 |
| 质地桶 → 后续(同源 · 公告日起 · t60 落在 2026-05 ~ 07 全市场 −20% 窗) | ROE ≥20% t20 0.0% / 50.0% · t60 −17.4% / 19.6%;ROE <0 t20 −2.2% / 43.5% · t60 −21.7% / 12.4%;毛利率 ≥60% t20 −4.4% / 34.8%;负债率 >70% t20 −2.8% / 36.8% · t60 −19.3% / 11.5% | 高质地在下跌里多扛 4 ~ 5 pp,不是择时器 | 论点持续性 · kill 阈值 |
| 股东户数趋势(`shareholders_history` 2025-03 起 · 基档 = 间隔 ≥30 天里离 60 天最近的一档,与证据包 D0 行 `户数±x%(基档日→快照日·Nd)` 同口径 · 快照 +30 日起算) | 五桶 t60 全在 −4.9 ~ −6.1% / 34 ~ 37%(<−10% n=4,190 −5.4% / 37.4%;>+10% n=4,915 −6.1% / 35.3%)· 旧口径(相邻两档单步差)−5.1 ~ −5.9%,样本期快照多为季频故两口径几乎重合 | 桶间差约 1 pp:户数是 D0 段读数(`capital_accumulation` 证据之一),不是预测器 | `cycle_phase` 依据 · kill 底稿 chip 类 |
| 机构调研(`stk_surv_records` 2024-01 ~ 2026-05 · 月度) | 月内 ≥4 个调研日 ∧ 前 60 日涨幅 <10%:n=28 t60 +1.4% / 57.1%(quiet 基线 +0.6% / 51.3%);≥4 日 ∧ 已涨:n=51 −5.8% / 39.2%(基线 −3.3% / 42.6%) | 「调研密集 + 未涨 = 建仓前踩点」方向对但 n=28 待证;「调研密集 + 已涨」是拥挤读数 | D0 调研热度突变 |
| 券商月度金股(`broker_recommend_monthly` 2026-05 ~ 08) | ≥5 家 n=19 t20 −6.5% / 42.1% · 1 家 n=569 −5.2% / 39.5%(同四个月首日基线 −4.3% / 38.6%) | 「≥5 家 = 拥挤反指」n 太小待证;金股本身无正信息 | 拥挤读数(信息面) |
| 公募合计占流通(`fund_portfolio_quarterly` 2026Q1 · 自 04-30 起 t60 · 基线 −20.5% / 9.2%) | ≥30% n=19 −3.7% / 42.1% · 10 ~ 30% n=289 −18.7% / 18.3% · <1% n=1,677 −19.7% / 8.5% | 一个下跌窗里「≥30% = 踩踏」反着;方向读 `shares_delta_pct` 禁读 `fund_count`(段 A 规则) | 拥挤读数 · 段 A 输入 |
| 卖方研报 30 日机构数(`research_reports` 2026-05-16 起 · 六至八月每周二) | 1 家 n=1,958 t20 −2.9% / 42.3% · 2 ~ 3 家 n=324 −4.3% / 41.7%(同日基线 +0.5% / 51.3%) | 被覆盖 → 20 日跑输 3 ~ 5 pp:研报密度是拥挤读数;「新增覆盖 = 早期信号」在 t20 不成立 | D0 研报密度突变 · skill-56 只读 EPS 方向 |
| 卖方覆盖阶段 `sellside_stage`(博弈表 19:57 · 90 日覆盖家数 × 30 日增量 × 首发券商层级) | 未被发现 / 刚被发现(≤2 家)/ 共识中 / 过度共识(≥5 家 或 >2 家且 30 日 +≥3)· 停更率 ≥0.5 = 卖方弃守 | 叙事公开到什么程度的温度计,不是早期信号(DEC-263 E2:首家 EPS 上修 >2% 后 t20 −1.27% vs 基准 −0.53% · n=1,367) | 研究底稿 C7 · 过度共识 = 拥挤读数(只印 · 不减档 · DEC-287 E-3)· 弃守进 kill 预核 |
| 机构关注度 `inst_attention_stage`(调研 · 90 日机构家数 × 30 日增量 × 机构类型) | 无调研 / 零星 / 升温(≥18 家)/ 扎堆(≥39 家)· 基金保险占比 `fund_share`(初值 = 2026-10-02 截面 n=2,340 p80 18 / p90 39) | 机构脚印的一条:调研升是建仓签名六条之一 | 研究层排序读数(ICR 第 3 步)· 四问 Q3「谁与我同向」 |
| 2024-Q4 案例复算(`daily_quotes`) | 沪电 XXXXXX 09-30 → 12-31 −1.3% · 11-29 → 2025-01-27 +11.4%;同期 生益 +41.6% · 深南 +32.0% · 鹏鼎 +20.6% · 兴森 −9.5%;寒武纪 Q4 +127.6%(11-29 → 01-27 +2.0%)· 曙光 Q4 +51.6% · 海光 +45.0% · 浪潮 +25.0% · 紫光 +15.3% | 旧「沪电 +61% 龙头 alpha · 5 只全涨 >15%」「AI 算力 12 ~ 1 月 +30% · 寒武纪 +50%」PG 不存在 | skill-54 案例改推演 |

依据 ≥2 条读数;2026-04 ~ 08 是下跌窗,t20 / t60 绝对值全负,只读相对基线的差。

## 工作流

1. **定对象与用途**:哪只票 / 哪条方向;是 ICR 的 key_stocks 名实对账与弹性必算、`mainline_review` 每链「龙头与成员 · 环节动量档」、持仓 `thesis_falsified` 核对(段 A)、ad-hoc 起底(skill-13),还是用户问某一维。
2. **先用证据包行,缺才 query_***:候选票读证据包 F0 行 / 方向内点火榜行(D0 读数行:股东户数 · 调研 · 研报密度 · 融资 · 人气 · 位置三态),持仓读持仓页(D0 行 · 「机械预核」kill verdict),方向读方向信号页与链图 `industry-supply-chain/<key>/chain.md`(§0.5 环节动量档 · §2 成员);历史底稿 `companies/<code>/dossier.md` 只读。包里没有的再走 PG 读口:`query_holder_trade`(股东级 · 类 3 主源)· `query_repurchase`(`proc` 口径)· `query_share_pledge` / `query_actual_controller` · `query_insider_trades` · `query_shareholders_history` · `query_stk_surv` / `query_institution_survey` · `query_broker_recommend` · `query_fund_crowding` · `query_financial_statements`(20 季 · roe / gross_margin / debt_to_asset / ocf)· `query_main_business_segment`(纯度 · 分部)· `query_research_reports(report_type='industry')` · `query_managers_roster`;无 PG 副本的走原 MCP:`get_company_profile`(name 真核 + 主营)· `get_actual_controller` · `get_share_pledge_status`(当期快照 · 禁 SUM `share_pledge_history`)· `search_announcement` · `get_industry_members` · `get_consensus_eps` · `get_china_macro`。时刻见 spec。
3. **按方法表做**:单维问题读对应一份,评分锚对着上表分位打(不按旧「≥30% / ≥20%」的印象档);起底走 skill-13 的 14 维(内含四维摘要 + valuation / governance-risk 两个 cluster 的产出指针);每维写「数据 → 读数 → 论点含义」,答不出写 `unknown`。
4. **翻成去向**:研究层 → key_stocks 条目要件(`link_role` · `campaign_role` · 环节动量档 · 纯度)+ 论点强度 + 「谁来推、什么时候推」一句(答不出是研究层资产,不硬凑 T);候选 → 观察腿条件建议(`{type, value, confirm, invalidate, valid_window}` · 挂不挂由研判场 / 段 B);持仓 → `thesis_falsified` 读数(命中 / 未命中 + 数据)供段 A;不裁买卖、不给仓位。
5. **去向落库**(说了就要落库):研判场 → `append_direction_delta(delta_type='note', text='[fundamentals] …')`;ad-hoc 起底 → `record_decision(action='watch_add', decision_class='candidate_verdict', candidate_source=…)` 入池,票在 active 方向内再加一条 delta 给当晚研判场,**不 `mark_fast_track` 进庭**(候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗 ∪ 强概念 · 大涨不封板(DEC-300) · D6);持仓议案 → `record_decision(action='observe', parent_decision_id=…)` 交段 A;ICR / `mainline_review` 的 key_stocks 写库归任务 spec。
6. **反方**:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;各 reference 末尾「本方法的判断字段与反方问题」只列该方法特有的反方问题。

## 输出结构

```
## 基本面 · <code name[MCP 真核]> · <日期> · 用途(研判场 / 段 A / 起底 / 对话)
- 管理层:5 类各分 + management_score + red_flags(与 redflag_daily 档位对齐)· 减持 / 回购读法
- 商业模式:4 维各分 + key_metrics(全市场分位 · 行业中位)
- 产业交叉:crosscheck_action · 链位 + lead-lag · 环节动量档 · 方向内最强候选
- 竞争格局:CR3 / CR5(算法与来源)· 格局类型 · 国产替代度(来源日期)
- cycle_phase 读数:≥2 条(减持 / 户数 / 调研 / 研报密度 / 人气)· 段的候选
- 去向:key_stocks 要件 / 观察腿条件建议 / thesis_falsified 读数 / watch_add
- 反方:最强一条 disconfirming evidence
- 证伪:什么数据出现就推翻(一句可判 · 带数字 · 内容门 DEC-287 E-2)
```

名字一律 MCP 真核;每个判断至少引一条 KB(`industry-supply-chain/<key>/chain.md` · `industries/<x>/profile.md` · `companies/<code>/dossier.md` 只读)与一条 PG / MCP 读数(Citations 口径见 AGENT_IDENTITY §4)。

## 常见错法(为什么这样规定 · 数字来自 2026-09-05 PG 复算 / 联网核,脚本形态见 `_eval_workspace/README.md`)

- **把「回购 + 减持组合 = 烟雾弹降一档」当规则**:组合 −0.4% 与无组合 −0.7% 无差;减持单独核(公司类 −5.2% vs 基线 −3.1%),回购只认 实施 / 完成 口径。
- **自定减持档位(「>5% 红旗 · <1% 中性」)**:档位在 `redflag_daily.holder_reduction`(公司类 90 日 ≥1% 重旗 · 高管 ≥0.3% · 实控人本人 ≥0.5% 重旗);股东级减持中位只 0.51% 股本,「>5%」几乎不出现。
- **把「实控人 ≥30% = 9-10 / <15% = 1-5」当分布**:≥30% 只 9%,<15% 占 27%;按四分位 14 / 18 / 25% 分档。
- **把「ROE ≥20% + 毛利 ≥40% + OCF / NP ≥0.8 = 9-10」当常见**:ROE ≥20% 只 3.8%;行业中位对照必出(`query_sw_industry_valuation` / `industries/<x>/profile.md`);OCF / NP ≥0.8 是及格线(2025 年报 75.4% 达标 · valuation 批)。
- **把质地分 / 股东户数当择时器或买点**:ROE 桶 t60 差 4 ~ 5 pp 且全负;户数五桶差 <1 pp;两者是论点持续性与 `capital_accumulation` 的证据之一,与筹码宽度 / 缩量箱体并读。
- **把「公募 ≥30% = 踩踏」「金股 ≥5 家 = 反指」「调研密集 = 建仓」当已证**:三条 n<30 或反向,标待证;研报密度 → 20 日跑输 3 ~ 5 pp 是本轮唯一稳的拥挤读数。
- **把「沪电 2024-12 +61% 龙头 alpha」「AI 算力 12 ~ 1 月 +30%」「i 茅台 +267%」当真核**:沪电 Q4 −1.3% 且落后生益 / 深南;寒武纪 +127.6% 在 Q4(09-30 → 12-31)不在 12 ~ 1 月;i 茅台 2024 收入 200.24 亿 同比 −10.51%(2024 年报 · 联网核)。
- **把「美的 100 亿回购 = 看好」「格力回购 + 高瓴减持 = 中性偏空」「员工持股平台 ≠ 大股东」当结论**:美的 2025-03-28 预案 50 ~ 100 亿 · 12-08 达 100 亿上限 · 12-19 注销 9,500 万股(联网核)是实施口径的资本配置事实;某股 5 家首发前员工持股平台由实控人蔡华波控制(2025-10-31 公告 · 1.31%),`holder_trade` 记公司类,按 ≥1% 出重旗;格力联网只核到珠海明骏 2026-02 拟减持 2% ≈ 43 亿(valuation 批)。
- **把 5 stages / skill-54 矩阵「强买入 / 强卖出 / 不建议追买」/ skill-56「龙头长期持有 · 短期题材」/ skill-13「强制 reject · 降一档 · 总分 ≥120 强买」当动作**:翻成证据强度 / 段读数 / 论点强度;买卖在庭。
- **把 CR3 / CR5 表 · 国产化率表 · 宁德 36% / 比亚迪 16% 当真核**:训练数据 2024 印象;引用前 `get_industry_members` + `query_main_business_segment` 算或 WebSearch 标日期。
- **把 5 因子换算倍数((sum / 50) × 30x)当预测**:small-cap-tenbagger 已证(中国卫星算 22.2x · 真实 1.79x);5 因子只排序与案例对照。
- **把 KB 路径 `companies/<code>/profile.md` / `profile.yaml` / `business_model.md` / `research-history.md` · `industries/<x>/lifecycle.md` / `industry_moat_template.md` · `policy-cases/` · `cross-mapping/<industry>/INDEX.md` · `narrative-cases/<theme>/` · `consensus-tracking/<code>/history.md` 当存在**:公司档案是 `dossier.md`(77 / 88 · 只读),industries 13 目录只有 `profile.md`(v1 训练数据),cross-mapping 只有根 INDEX,narrative-cases 平铺,consensus-tracking 只有 7 个 code 目录。
- **把 `main_business_segment` 的行当成「都是分部」/ 用 `pe_static` / 凭训练数据写名或持股比**:🔴 **2026-09-08 口径订正(`pending_work #412` · 方向被打反)** —— 该表 88.3% 的 (code, 报告期) 组里混着一行字面值 **`产品`,那是分类合计行不是分部**(实测 XXXXXX:`产品` 922.78 亿 = 茅台酒 777.24 + 其他系列酒 129.34 + 其他业务 16.19),另有 21.5% 的组把同一分部落成**同额别名两行**。把它们算进分母 ⇒ top1 = 合计/(合计+其余) **恒 ≈ 0.5** —— 上一版写的「首算 p75 = 0.50 · 疑重复口径」正是这个算法伪影,不是市场读数。剔合计 + 同额去重后真值(2025Q4 · n=6,435):top1 占比 **p25/p50/p75 = 0.487 / 0.631 / 0.816 · ≥80% 单一 27.2% · ≥50% 72.6% · 分部数中位 3**。⇒ **「主营 ≥80% 单一」是常见形态(约四分之一),不是罕见锚**(旧读数 1.6%,差 17 倍)。⚠️ 该表**没有** `segment_type` 列,口径列是 `bz_code` 且全库唯一值 = `'P'`(**零地区行** —— 「按产品 / 按地区两套并存」已证伪);口径见 AGENT_IDENTITY §4。

## 评测

`evals/evals.json` 5 个场景(减持 + 回购同期 / 商业模式分位对照 / 产业交叉与环节动量 / 竞争格局与国产替代 / 起底 → 观察腿);触发评测集在 `backups/skills_global/_eval_workspace/company-fundamentals-comprehensive/trigger_eval.json`(不随包)。
