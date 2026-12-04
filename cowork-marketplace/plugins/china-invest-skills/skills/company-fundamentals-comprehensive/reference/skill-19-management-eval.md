> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 19 · Management Eval · 管理层评估

> 类型:数据类 · 5 类定性评估

## 一句话定位

> 5 类管理层定性评估(控股 + 战略 + 增减持与回购 + 违规 + 资本配置)· 输出 management_score 0-10 + 红旗信号 + rating(优 / 中 / 差 / 红旗)· 给研究层论点(key_stocks 要件 · 起底 14 维 C5)与持仓离场证据 `thesis_falsified`(kill 底稿 governance 类)提供输入。红旗档位对齐 `redflag_daily`(`pledge`:总股本质押 >50% hard · 30~50% advisory;`holder_reduction`:90 日 公司类股东累计 ≥1% 重旗 · 高管 ≥0.3% · 实控人本人 ≥0.5% 重旗 · 其他自然人 ≥1%),本方法读深不重做闸;买入资格不看质地分(DEC-218 D7),仓位以损定仓。评分锚按全市场分位打(PG 2026-09-05 · 下表),不按印象档。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `scores`:5 类各 0-10 评分
- `management_score`:加权综合 0-10(默认权重 0.20 × 5)
- `rating`:优 8-10 / 中 6-7.9 / 差 4-5.9 / 红旗 <4
- `color`:🟢/🟡/⚪/🔴
- `detailed_evaluation`:5 维度详细评分 + evidence
- `red_flags`:红旗信号清单(若有)
- `confidence`:1-10
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `cycle_phase_inputs`:减持 / 回购 / 户数 / 调研 读数 ≥2 条(供段判断)
- **不出 action**(数据类只算评估)

## 5 类管理层评估矩阵

| 维度 | 评估方法 | 0-10 评分锚点 |
|---|---|---|
| **1 控股结构** | 实控人 + 股权集中度 + 一致行动人 + 是否有质押 | 第一大股东 ≥25%(p75)+ 质押 <30% = 9-10 / 18~25% = 6-8 / 14~18% = 4-6 / <14%(p25)或质押 >50%(hard 红旗)= 1-3 · PG 分位 14.1 / 18.3 / 25.2%(`actual_controller_snapshot` n=5,552 · ≥30% 只 9.1%) |
| **2 战略一致性** | 5 年年报战略 vs 实际行动 vs 主营变化 + 股权激励 | 战略 5 年一致 = 9-10 / 部分调整 = 6-8 / 频繁切赛道 = 1-5 |
| **3 增减持** | 12 个月内 股东级(`query_holder_trade` C / G / P 类)+ 高管级 增减持 + 回购 `proc` 口径 | 股东级增持(C / P 类 IN)= 8-10 / 无增减 = 6-7 / 减持未达旗(公司类 <1% · 高管 <0.3%)= 4-6 / `holder_reduction` 出旗(公司类 ≥1% · 实控人本人 ≥0.5% 重旗)= 1-3 · 股东级减持中位 0.51% 股本,「>5%」几乎不出现 |
| **4 历史违规** | 5 年行政处罚 / 诉讼 / 信披违规 公告 + 监管处罚记录 | 0 处罚 = 9-10 / 1 次轻微 = 6-8 / 重大违规 = 1-5 |
| **5 资本配置** | 5 年分红 / 回购(实施 / 完成 口径)/ 再融资 / 收购 三表 + 公告 | 持续分红 + 回购实施 + 主业并购 + ROE ≥15%(前 8.6%)= 9-10 / 中等 = 6-8 / 频繁再融资稀释 = 1-5 |

**加权 management_score 默认权重**:0.20 / 0.20 / 0.20 / 0.20 / 0.20

## 读口(证据包持仓页 / F0 行的 D0 读数先用 · 缺才调 · 时刻见 spec)

```
- mcp__china-invest-china-market__get_company_profile(<CODE>)            # 公司概况(实控人 + 主营)
- mcp__china-invest-china-market__get_actual_controller(<CODE>)           # 实控人 + 控股结构
- mcp__china-invest-china-market__get_share_pledge_status(<CODE>)         # 股份冻结 / 高比例质押
- mcp__china-invest-query-intraday__query_holder_trade(<CODE>, in_de='IN|DE')  # ⭐ DEC-117 PG-first · 股东级增减持(change_ratio 变动比 + avg_price 均价 · 比高管级更广 · 类3 主源)
- mcp__china-invest-china-market__get_insider_trades(<CODE>, days=365)    # 12 月高管级内部交易(高管维补充 / fallback)
- mcp__china-invest-query-intraday__query_repurchase(<CODE>)             # ⭐ DEC-117 PG-first · 回购金额/进度生命周期(类5 资本配置 + 类3 回购烟雾弹验证)
- mcp__china-invest-china-market__search_announcement(<CODE>, days=730)  # 2 年公告(战略 / 处罚)
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=20)        # 5y 三表(资本配置)
- mcp__china-invest-china-market__get_financial_statement(<CODE>, statement_type='cashflow', periods=20)                # 分红 + 回购历史(细项 fallback)
- mcp__china-invest-query-intraday__query_shareholders_history(<CODE>)      # 股东户数 / 前十集中度(D0 读数 · 户数环比五桶 t60 差 <1 pp,只作段读数)
- mcp__china-invest-query-intraday__query_managers_roster(<CODE>)           # 高管名册(战略一致性 · 任期)
- mcp__china-invest-query-intraday__query_share_pledge(<CODE>) / query_actual_controller(<CODE>)  # 质押明细 / 实控人快照(PG 副本)
```

MCP 调用失败处理:
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许凭训练数据答实控人控股比例

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/companies/<CODE>/dossier.md`(历史底稿 · 机械渲染 · 只读 · 2026-09-05 核:77 / 88 目录是 `dossier.md`,档案家族已随 DEC-218 D2 退役)
- 同业管理层对照走 `get_industry_members` + 同表读口现算(不存在 `companies/<top_3>/profile.md`)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`management_grade` 5 档(优秀 / 良好 / 一般 / 偏弱 / 警示)+ 5 类各 0-10(锚按 PG 分位)+ `management_score` + `red_flags`(与 `redflag_daily` 档位一致 · 写旗名 + 读数)+ `cycle_phase_inputs` ≥2 条 + 去向(key_stocks 要件 / `thesis_falsified` 读数)。
- **理由与证伪**:理由每条一类数据带来源(`[PG:holder_trade@…]` / `[MCP:get_actual_controller@…]` / `[WS:cninfo …]`);证伪写「什么数据出现就推翻 management_grade」(一句机器可判);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 减持是不是拿「>5%」这种几乎不出现的档在自我安慰(股东级减持中位 0.51%,旗线是 1% / 0.5%)?② 回购看的是预案还是实施 / 完成(`proc` 口径)?③ 「实控人 ≥30%」是不是把前 9% 的分布当成了常态?

## 减持组合识别 + 5 案例(2026-05-09 首写 · 2026-09-05 按 PG / 联网订正)

> 核过的状态:美的 100 亿回购 ✅(联网 2026-09-05)· 某股 1.31% ✅(联网 · 但主体是实控人控制的员工持股平台)· 格力 / 珠海明骏 43 亿 ✅(联网 · valuation 批)· 鲜言 [2017]18 号 与「50 亿伪市值」= 训练数据 · 待核。**PG 底座**(`repurchase_announcements` × `holder_trade` 2026-04 ~ 08 · 同期全市场 t20 基线 −3.1% / 41.6%):回购预案 t20 −0.7% / 47.6%(n=699),预案 ±90 日内有公司类 / 个人减持的「组合」−0.4% / 49.3%(n=146)—— **组合与无组合无差,「回购 + 减持 = 烟雾弹降一档」不成立**;减持单独有读数(公司类 −5.2% / 高管 −5.5%),按 `holder_reduction` 档位记。

### 减持烟雾弹 5 类识别(主力提示信号)

A 股 **减持烟雾弹**:大股东借公司"高送转 / 定增 / 回购 / 利好公告 / 业绩预增"等公告 · 在公告前后大幅减持 · 散户被诱导接盘。

| 类型 | 烟雾弹模式 | 真核识别 |
|---|---|---|
| **类 1 · 高送转 + 减持** | 公司公告 10 转 5 / 10 转 10 + 大股东大幅减持 | 高送转后股价短期上涨 + 大股东借机减持 |
| **类 2 · 定增 + 减持** | 定增引入战投 + 同期大股东减持 | 战投接盘 + 大股东出货 |
| **类 3 · 回购 + 减持** | 公司公告大额回购 + 同期大股东减持 | **回购公告 ≠ 真看好** + 借机出货 |
| **类 4 · 利好公告 + 减持** | 公司公告重大利好 + 同期大股东减持 | 散户跟风 + 大股东出货 |
| **类 5 · 业绩预增 + 减持** | 公司公告业绩预增 + 同期大股东减持 | 业绩兑现 + 大股东借机减持 |

**方法**:任何公司公告利好同期 · 必查 12 个月内股东级 / 高管级增减持(`query_holder_trade` 主源)· 不凭公告判看好;但同期减持只按 `holder_reduction` 档位与 PG 读数记,不因「组合」额外降档。

### 美的 100 亿回购(✅ 联网核 2026-09-05)

- 2025-03-28 董事会预案 50 ~ 100 亿(价格上限 100 元)· 05-30 股东大会通过 · 2025-12-08 累计回购 1.35 亿股(1.76%)达 100 亿上限 · 12-19 注销 9,500 万股(1.23%);同时 2024 年分红超 260 亿 + 三年股东回报规划。
- 读法:这是**实施 / 完成口径**的资本配置事实(类 5 加分),不是「看好信号」也不是烟雾弹;同期减持走 `query_holder_trade` 单独核,大宗接盘方走 governance-risk(skill-94)。
- 旧「130 亿」是误报;旧「回购金额 ≠ 真看好」保留,但依据改为 PG:预案 t20 与基线差 +2.4 pp,组合与无组合无差。

### 格力回购 + 珠海明骏减持(联网部分核)

- 联网只核到珠海明骏(高瓴)2026-02 拟减持 2% ≈ 1.12 亿股 ≈ 43 亿(valuation 批 · 6g);「2026-04-29 公告 50-100 亿回购」联网未核到 · 待核(路径:`search_announcement('000651', keyword='回购')` / `query_repurchase('000651')` 看 `proc`)。
- 读法:第一大股东减持 2% 在 `holder_reduction` 里是公司类 ≥1% 重旗(90 日窗),这一条单独就是一条出货读数(不定段 · DEC-312);回购若只到预案不加分。**不因「回购 + 减持组合」再降一档**(PG:组合与无组合 t20 无差)。旧「中性偏空 · 降一档」删。

### 某股员工持股平台减持(✅ 联网核 2026-09-05 · 结论订正)

- 2025-10-31 公告(2025-076 号):5 家首发前员工持股平台(宁波龙熹一 ~ 三号 / 龙舰 / 龙熹五号)2025-09-11 ~ 10-31 合计减持 548 万股 / 1.31%,减持后合计持 15.23%;**5 家平台均由控股股东 · 实控人 · 董事长蔡华波控制**,蔡承诺至 2026-08-06 不参与平台减持、不减直接持股。
- 订正:旧「员工持股平台 ≠ 大股东 · 治理含义不同」在这里不成立——平台是实控人控制的持股主体,`holder_trade` 记公司类(C),1.31% 已过 `holder_reduction` 公司类 ≥1% 重旗线;联网另见 2026 年「大股东套现 55 亿 · 机构 560 接盘」报道(标题级 · 待核 `query_holder_trade('301308')`)。
- 保留的教训:任何减持数据先核原始公告(主体 / 数字 / 比例 / 时间),再按档位记。

### 50 亿伪市值真案例(✅ WebSearch 真核 · 司法判决)

**真背景**:主犯通过控制多账户 · 拉高股价至虚假市值 50 亿 · 套现牟利。

**真核 5 维度**:
- 操纵手法:**集中资金优势 + 大单连续成交 + 制造涨停假象**(skill-27 大单分析联动)
- 监管定性:操纵证券市场 · 罚没 + 刑事追究
- 治理黑天鹅:实控人 / 控股股东涉案 → governance-risk-comprehensive(skill-42 类 1)· `redflag_daily` 无此旗,靠公告关键词(立案 / 留置)
- 管理层评估:操纵证券市场 / 涉案 = 类 4 历史违规 1-3 分 → management_score 红旗(<4)

**状态**:案名未记 · 训练数据 · 待核(路径:裁判文书网「操纵证券市场」+ 该票 `search_announcement`);读法保留。

### 鲜言 4 手法操纵真案例(✅ WebSearch 真核 · 2017 罚没 34.71 亿)

**真背景**:鲜言通过 4 大手法系统化操纵:
1. 高比例送转(类 1 高送转 + 减持联动)
2. 配合大单进出(skill-27 大单分析)
3. 控制多账户对敲(skill-85 集合竞价微观)
4. 散布利好(skill-78 替代数据 + 信息操纵)

**罚没金额 34.71 亿**(训练数据 · 本轮未联网核 · 复核路径 csrc.gov.cn 行政处罚决定书 [2017]18 号)。

**真核教训**:
- "高送转 + 大单 + 对敲 + 散布利好"4 手法 = 系统化治理黑天鹅签名
- 任何同期出现 ≥2 项手法的标的 = 严重警示
- 联动:governance-risk(skill-42)· microstructure(skill-27 大单 / skill-85 集合竞价)· macro-info(skill-78 替代数据 · 大 V 喊单)

### 减持读法(与 `redflag_daily.holder_reduction` 同档)

```
公司公告(高送转 / 定增 / 回购 / 利好 / 业绩预增)
       ↓
查 90 日 / 12 个月内股东级(query_holder_trade)+ 高管级(query_insider_trades)增减持
       ↓
1️⃣ 无减持 · 有股东级增持 → 类 3 加分(PG:增持比基线好 2 ~ 4 pp,绝对值不正 · 不是买点)
2️⃣ 减持未达旗(公司类 <1% · 高管 <0.3% · 实控人本人 <0.5%)→ 中性 · 记读数
3️⃣ 出旗(公司类 ≥1% 重旗 · 高管 ≥0.3% · 其他自然人 ≥1%)→ 类 3 降档 · 出货读数之一(不定段)
4️⃣ 实控人本人 ≥0.5%(90 日)→ 重旗 · 类 3 = 1-3 · 持仓侧进 thesis_falsified 核对
同期回购不改上面任何一档(PG:组合与无组合无差)
```

## 5 类管理层评估深度细化(2026-05-09 真核)

### 类 1 · 控股结构(权重 0.20)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 9-10 | 第一大股东 ≥25%(p75)+ 一致行动人合计更高 + **质押率 <10%** | 控股稳定(前 1/4) |
| 7-8 | 18 ~ 25%(p50 ~ p75)+ 质押率 <30% | 控股较稳 |
| 4-6 | 14 ~ 18% / 质押率 30 ~ 50%(`pledge` advisory) | 控股较弱 |
| 1-3 | <14%(p25)/ **质押率 >50%(`pledge` 旗表标 hard · 全市场 11 只 · 买入时是必答读数 · `redflag.hard_no_bet`)+ 接近强平线** / 无实控人(`no_actual_controller` advisory 双向 · 348 只) | ⚫ 红旗(governance-risk 类 2 高质押)|

> PG 2026-09-05:`actual_controller_snapshot` n=5,552 第一大股东持股 p25 / p50 / p75 = 14.1 / 18.3 / 25.2%,≥30% 只 9.1%;`pledge_stat_weekly` 2026-08 有质押记录 2,233 只,中位 6.9%,30 ~ 50% 3.5%。`top1_holder_pct` 是第一大股东,实控人合计要加一致行动人(`get_actual_controller`)。

### 类 2 · 战略一致性(权重 0.20)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 9-10 | 5 年战略一致 + 主营业务 80%+ 不变 + 股权激励到位 | 战略稳定 |
| 7-8 | 部分调整(<30% 主业)| 战略调整 |
| 4-6 | 频繁切赛道(50%+ 主业变化) | 战略漂移 |
| 1-3 | 蹭题材 + 主营变化 ≥80% | 战略空转 |

### 类 3 · 增减持(权重 0.20)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 8-10 | 股东级增持(C / P 类 IN)+ 高管 0 减持 | 论点注脚(PG:C IN t20 +0.7% / 51.5% vs 基线 −3.1% / 41.6%) |
| 6-7 | 无增减 / 高管减持 <0.3% | 中性 |
| 4-6 | 减持未达旗(公司类 <1% · 实控人本人 <0.5%) | 记读数 |
| 1-3 | **`holder_reduction` 出旗**(公司类 ≥1% 重旗 · 实控人本人 ≥0.5% 重旗)| 出货读数(不定段 · PG:C DE t20 −5.2% / 40.6% · G DE −5.5% / 39.2%)|

> ⭐ **DEC-117 数据源**:增减持真数据走 `query_holder_trade(<CODE>, in_de='IN|DE')`(股东级 · change_ratio 变动比 + avg_price 均价 · 比高管级覆盖更广 · IN 增持/DE 减持分流)· 回购真数据走 `query_repurchase(<CODE>)`· **类 3 回购同期核**:同期 `query_repurchase` 有回购 + `query_holder_trade` 大股东减持 = 组合,只记不降档(PG 2026-04 ~ 08:组合 t20 −0.4% vs 无组合 −0.7% 无差);减持按档位单独记

### 类 4 · 历史违规(权重 0.20)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 9-10 | 5 年 0 处罚 / 0 立案 / 0 诉讼 | 干净 |
| 7-8 | 1 次轻微处罚(警告 / 罚款 <100 万)| 轻微 |
| 4-6 | 重大违规 1-2 次 / 行政处罚 | 警示 |
| 1-3 | **重大违法立案 / 财务造假 / 操纵市场** | ⚫ 红旗强信号(skill-42 类 3)|

### 类 5 · 资本配置(权重 0.20)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 9-10 | 持续分红(派息率 ≥30%)+ 回购实施 / 完成 + 主业并购 + ROE ≥15%(2025 年报前 8.6%) | 配置高效 |
| 7-8 | 部分分红 + 偶尔回购 + ROE 9 ~ 15%(p75 = 8.9%) | 中等 |
| 4-6 | 频繁再融资稀释 + ROE 4 ~ 9%(p50 = 4.1%) | 配置偏弱 |
| 1-3 | 减持 + 再融资 + ROE <4% 或为负(p25 = −1.1%) | 资本破坏 |

> PG 无 ROIC 列,用 `financial_statements.roe_pct`(2025Q4 · A 股去重 n=5,226);ROIC 要算走 `get_financial_statement` 三表。

> ⭐ **DEC-117 数据源**:回购真实金额/进度走 `query_repurchase(<CODE>)`(预案→实施→停止生命周期 · 真实执行额非公告口号)· 真回购落地(实施 / 完成 · 金额中位 0.45 / 0.30 亿)+ 高 ROE = 资本配置加分 · 仅预案(中位 0.32 亿)不加分 · 回购后停止 = 口惠而实不至(见美的案例)

## 跟其他方法联动(cluster 口径)

- **governance-risk**(skill-42 黑天鹅 · skill-94 大宗接盘方)· **microstructure**(skill-27 大单 / skill-85 集合竞价 · 操纵手法签名)· **governance-risk**(skill-32 退市 · DEC-287 L-6 迁入)· **macro-info**(skill-78 替代数据 · 喊单)· **derivatives-hedging**(skill-91 转债 · 大股东转股意图)
- **去向**:研究层 key_stocks 要件 / 起底 C5 · 持仓 `thesis_falsified` 读数(段 A)· 出货读数(减持 / 户数 · 不定段)

## 工作流(Phase 1-2)

### Phase 1: 数据收集
先用证据包持仓页 / F0 行的 D0 读数行(户数 · 调研 · 研报密度 · 融资 · 人气),缺的再拉实控人 + 12 月公告 + 5y 三表 + 违规记录 + 股东级 / 高管级增减持 + 回购 `proc`。

### Phase 2: 5 维度评分 + 输出
按矩阵打分 → 加权 management_score → rating → 红旗信号 → 输出。

## 输出格式

```markdown
[Skill 19 Management Eval · 季度更新 + 重大公告触发 · 时刻见 spec]

---
management_eval_report:
  stock_code: "688256"
  stock_name: "寒武纪"
  evaluation_date: "2026-04-29"

  scores:                           # 0-10
    控股结构: 9
    战略一致性: 8
    增减持: 7
    历史违规: 10
    资本配置: 7

  management_score: 8.2             # 加权 · 默认 0.20 × 5
  rating: 优                        # 优 8-10 / 中 6-7.9 / 差 4-5.9 / 红旗 <4
  color: 🟢

  detailed_evaluation:
    控股结构:
      score: 9
      evidence:
        - "[MCP:china-invest-shareholder.get_actual_controller@2026-04-29] 实控人陈天石持股 35% · 无质押"
        - "前 5 大股东合计 52% · 集中度高"
    战略一致性:
      score: 8
      evidence:
        - "[KB:companies/688256/profile.md:strategy_history] 5 年战略聚焦 GPU · 无切赛道"
        - "[MCP:china-invest-china-market.search_announcement@2026-04-29] 股权激励 2024Q3 + 2025Q4 · 战略对应"
    增减持:
      score: 7
      evidence:
        - "[MCP:china-invest-shareholder.get_insider_trades@2026-04-29] 高管小幅减持 0.5%(2025Q4)"
        - "[PG:holder_trade 2026-04~08] 高管级减持 t20 −5.5% / 39.2% vs 同期基线 −3.1% / 41.6% · 本票 0.5% 未达旗"
    历史违规:
      score: 10
      evidence:
        - "[MCP:china-invest-china-market.search_announcement@2026-04-29] 0 行政处罚 · 0 重大诉讼"
    资本配置:
      score: 7
      evidence:
        - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29] 持续分红(2024 派息率 25%)+ 1 次回购(2025)"
        - "[MCP:china-invest-china-market.search_announcement@2026-04-29] 2 次再融资(稀释 8%)· 主业扩产用"

  red_flags: []                     # 若有红旗 · 这里列

  falsification: "若实控人 6 个月内减持 >5%(2 年内首次)/ 出现重大行政处罚 / 战略突变(主营 GPU 占比 < 50%)/ 股份冻结 / 质押比例 ≥ 30% → 管理层评分证伪 · 应重新评估"

  citations:
    - "[MCP:china-invest-shareholder.get_actual_controller@2026-04-29]"
    - "[MCP:china-invest-shareholder.get_share_pledge_status@2026-04-29]"
    - "[MCP:china-invest-shareholder.get_insider_trades@2026-04-29]"
    - "[MCP:china-invest-china-market.search_announcement@2026-04-29]"
    - "[KB:companies/] 历史档案"
    - "[HIST:decisions stock=688256]"

  confidence: 8
  color: 🟢
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## Management Eval · 688256 寒武纪 · 8.2/10 🟢

[5 类评估详细 + 红旗信号]
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 表:decisions / holdings(若有)
- 知识库:companies/

## 真投资规则锚点

- **5 类加权权重默认均匀** · 0.20 × 5 · 月度审计跟 t60 实际相关性调
- **红旗优先于 score** · 即使 score 8 · 1 个红旗也要显式提
- **股份质押**:旗表 >50% 标 hard · 30 ~ 50% 标 advisory(`redflag_daily.pledge` · 源 `pledge_stat_weekly` 当期快照 · 禁 SUM `share_pledge_history`);买入时质押一律是必答读数(规则 `redflag.hard_no_bet`)
- **减持**:实控人本人 90 日 ≥0.5% / 公司类 ≥1% = 重旗(`holder_reduction`);「>5%」不是档位
- **重大违规 / 立案** = 类 4 红旗(governance-risk 类 3)
- **永久避 EMBA 框架** · 不用 SWOT / BCG / 五力 类商学院理论

