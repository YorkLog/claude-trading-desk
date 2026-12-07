> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 86 · 尾盘博弈(尾盘 10 分钟读法 · 卖出条款读数)

> 类型:数据类 · 宿主:盘中下午场执行官的持仓段判与尾盘确认(读数表 `seal_ratio` / `blowup_cnt` / `big_net_5m` · 夜里已答 `distribute` 的盘中不能降回 · DEC-283)· 尾盘扳机前的读数 · 段 A 议案 · 用户对话(略)

## 一句话定位

> 尾盘 10 分钟(含 14 点 57 分起的不可撤集合竞价)的四阶段读法:尾盘大单方向 + 收盘封单 + 散户跟风 → 主力意图描述 + **尾盘突封签名** → `cycle_phase` 依据(拥挤读数)· 不出 action:盘中动作归执行官按持仓剧本卖出条款 / 战法 ④ 尾盘确认条款(DEC-283),T+1 接力评分归 `limit-move-comprehensive` skill-100;尾盘扳机按腿的条件语言核对,时刻见 spec。旧「endgame = 第四轮执行窗 + 高潮相兑现窗」一句已随 DEC-218 D5 与 DEC-212 §1.5 退役。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `date`(可选):评估日期(默认今日)

## 输出契约(判断字段 · 不出 action)

- `endgame_large_order`:尾盘大单买卖比 + 净流入(同源 · 时点)· `closing_auction_seal`:收盘封单 / 流通市值 · `retail_follow`:中小单跟风占比
- `institution_intent`:强势收盘 / 温和封盘 / 突封诱多嫌疑 / 尾盘出货(**描述**)· `signature_hits`:尾盘突封签名命中 n/5
- `phase_evidence`:进 `cycle_phase` 的两条读数(拥挤读数 / 无)
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);置信度只落库不上卡

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = pm 就绪包读数表最新行**(`seal_ratio` / `blowup_cnt` / `big_net_5m` / `big_net_day` / `buy_sell_ratio` · 表 `intraday_readings_5min` · 读口 `query_intraday_readings`;以就绪包分页为准);缺再走读口。
  ⚠️ **2026-09-08 大单三列换源(PLAN B4-1)**:旧主源 mootdx 结构上给不出当日盘中逐笔(实测 217/217 次 rows=0、零告警,持续一个多月)⇒ 现走 iFinD 问财**聚合快照**。`big_net_day` = 主力净额(特大+大 · 与 PG `main_net_inflow` 同口径)· `big_net_5m` = 相邻五分钟快照**差分**(不是逐笔窗口)· `buy_sell_ratio` = 主力买入额/卖出额 —— 🔴 **它是 DDE 主力口径,与前两列不是同一套**,两者符号可以相反(XXXXXX 2026-09-08 收:主力资金流向 +2.44 亿 vs dde大单净额 −2.26 亿),**不许拿一个去校验另一个**;任一侧为 0 时该列为 null = 源侧拆不出买卖两侧,**不是「极端派发」**(全市场约 7% 的行会命中这个退化编码)。
- 实时:`get_main_capital_flow(code)` · `get_large_order_tick(code)` · `get_order_book_5levels(code)` · `get_realtime_quote_extended([code])`(封单 · 流通市值 `mcap_yi`)。
- PG:`query_limit_list_daily`(首封 `first_time` · 开板 `open_times` · 封单 `fd_amount` · 流通 `float_mv`)· `query_intraday_path`(1 分钟 K 线 · ad-hoc)· `fetch_endgame_5min` 是全市场快照(涨跌家数 · top-20 成交),不是单票尾盘大单。
- 🆕 **单票尾盘大单的事后读数**(DEC-283 第二档 · 2026-10-12):`query_individual_capital_flow(code, large_order_5m_days=N)` 的 `large_order_5m` —— 14:30 / 14:35 … 15:00 各槽 DEC-026 大单的买 / 卖 / 中性额(15:00 槽 = 收盘集合竞价撮合)+ `day.tail_share`(14:30 起大单额 ÷ 全天);16:30 才写 ⇒ 是**当晚与次日**的读数,盘中尾盘看就绪包与 S0(`query_intraday_readings` 每行 `s0` 的主动大单 Δ)。四阶段 E1 / E2 的「大单方向」可以从这里落实到槽;读法与三套口径不互证见 skill-27「三套『大单』」节。
- 🔴 **14:30 尾盘窗必答(DEC-303 B4 · DEC-338 换对象)**:尾盘窗只做三件事 —— 持仓的去留与次日预期表、恐慌日的宽基、当天已提名而没给买点的票(规则 `desk.tail_must_answer`);本件的尾盘大单 / 突封签名是答这三件事时的读数来源之一(`desk_act(op='pass', event_ref='tail', …)`)。
- 🆕 **战术事件 `tail_confirm`**(`query_intraday(task_id='tactic_events', stock_code=…)` · 0-LLM · 盯盘面 ∪ 持仓 · 14:30 后):`confirm` = 尾盘站稳的机械条件满足,`sneak` = 14:45 后 3 分钟急拉(尾盘确认读法的反面「尾盘偷袭」形状 · `shortterm-playbook-comprehensive` 第 ④ 类)—— 事件是**机械条件已满足的提示,不是指令**,执行官读完再判;本节的四阶段与突封签名是它的读法(sneak 命中时先核 E3 封单结构与中小单跟风,再说是不是诱多)。

## 知识库引用(现役路径)

- `knowledge-base/manipulation-patterns/limit-up-real-vs-fake/case-he-xx-2024.md`(公告口径 · 尾盘细节待证)· `t1-relay-cases/case-relay-002-600500-earlyseal.md` / `case-relay-104-600382-rotten-fail.md`(早封 vs 烂板两种形状);`companies/<code>/profile.md` · `narrative-cases/<theme>/` 已退役或不存在;`data_freshness_windows.md` 留全域体检。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- 判断字段:`endgame_large_order` · `closing_auction_seal` · `retail_follow` · `institution_intent`(描述)· `signature_hits` · `phase_evidence`;每条理由带 `[MCP:get_large_order_tick@…]` / `[PG:limit_list_daily@…]` / `[KB]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 尾盘大单是不是收盘前的被动成交(指数 / ETF 调仓)而不是主力;② 突封签名命中的几条是否同源(一笔大单同时造成封单与买卖比);③ 「散户跟风 >50%」的口径是 tick 分类,拆单后可信吗;④ 尾盘形状读数(T+1 涨停率 13.2% · gap +0.35%)是全样本,方向内的票是否不同。

## 尾盘 10 分钟四阶段读法(2026-05-09 首版 · 2026-09-05 按 PG / 联网核订正)

### 四阶段(交易所规则:14 点 57 分起集合竞价不可撤 · 沪市 2018-08-20 起)

| 阶段 | 时段 | 读什么 |
|---|---|---|
| **E1 试探** | 尾盘 10 分钟前 3 分钟 | 大单挂单试探 · 散户观望 |
| **E2 主战** | 中间 4 分钟 | 大单方向明确 · 量比 |
| **E3 终段** | 不可撤集合竞价前的 2 分半 | 突封高发段 · 封单结构 |
| **E4 集合竞价** | 不可撤段(3 分钟) | 封单稳定度 · 散户跟风封单 |

### 四类形状(描述 · 不带置信度与接力胜率)

- **强势收盘**:大单持续买入 + 卖压消化 + 封单稳定 + 散户跟风温和。
- **温和封盘**:大单温和 + 尾盘封涨停 + 封单增加。
- **突封诱多嫌疑**(尾盘突封签名 · 下表):单 1 ~ N 笔大额突封 + 散户跟风激增 + 集合竞价封单部分撤回 → 次日竞价虚挂后出货(跨日签名 · skill-80 / 85)。
- **尾盘出货**:大单持续卖出 + 放量 + 跳水 → 卖出条款读数(段升 `distribute` 只认本线线状态 · DEC-312),动作按持仓剧本卖出条款(放量跌破关键位走 · 上移止损)或段 A 议案,不是「必撤」。
旧文各类配的置信度与 T+1 接力胜率(70%+ / 50-60% / <15%)无出处,已删;**PG 形状读数**(limit-move 批 · `limit_list_daily` 2024-01 起):尾盘首封(14 点后)n=3,922 T+1 涨停率 13.2% · gap 中位 +0.35% · 过夜胜率 52.3% · 竞价追入 46.0% —— 「尾盘拉升没好事」是形状读数;炸板 T+1 反包率 7.2%。

### 尾盘突封签名 5 维(读数 · 阈值待证)

| 维 | 签名 | 读数来源 |
|---|---|---|
| 1 突封时点 | 尾盘 10 分钟内才首封(非早盘 / 盘中) | `limit_list_daily.first_time` |
| 2 封单结构 | 单 1 ~ N 笔大额突然挂上,缺多笔积累 | `get_large_order_tick` / 封单 `fd_amount` |
| 3 散户跟风 | 中小单占比骤升 | tick 分类(拆单失真 · 降权) |
| 4 集合竞价封单撤回 | 不可撤段前封单回落 | `get_order_book_5levels` 快照 |
| 5 席位 | LHB 单一营业部独力买入 | `query_lhb_list`(hot-money) |

≥3 维命中 = 突封诱多嫌疑 → 拥挤读数(进仓位与止损 · 不单独定段 · DEC-253 P1);T+1 是否接力归 limit-move skill-100 的反向问题,不在本文答。

## 何某儒「封涨停」操纵案(公告口径 · 以 KB 2026-09-05 补段为准)

证监会 2025-05-17 公告:控制多账户 · 集中资金优势 · 以「封涨停」方式操纵;没收 1.47 亿 + 罚款 1.47 亿 = 罚没 2.94 亿;按 2005 年《证券法》第 77 / 203 条处理 ⇒ 行为在 2020 年前。旧文「14 点 55 分后突封」「集合竞价封单撤回」「次日竞价撤单」「盈利 1.47 亿 · 罚没 2.84」是推演与错记,**待证**;本方法只保留「尾盘突封 → 次日竞价虚挂 → 开盘出货」的形态签名。

## 闻泰科技 600745 2024-11-07(PG `daily_quotes` · 2026-09-05 复核)

旧文「2024-11-07 尾盘拉 +9.7% 逼近未涨停」不成立:11-07 收 43.82(−0.81% · 高 44.48),11-08 +3.70%,**11-11 收 49.98 = 高 = 涨停(+9.99%)**,11-12 −1.66%;案例日期与形状都错(第 ⑩ 型),真形状是 11-11 一字式封板后次日回落 —— 数字精确度的教训保留:「涨停板」与「逼近未涨停」是两种形状,引用必查收盘价与涨停价。

## 跟集合竞价(skill-85)联动:T+1 跨日信号

**跨日签名**:今日尾盘突封 + 次日开盘集合竞价高撤单(近似口径 · 位置异常)= 派发签名 → 拥挤读数(进仓位与止损 · 不单独定段 · DEC-253 P1);T+1 接力的反向问题交 limit-move skill-100,不在本文答「接不接」。

```
今日尾盘突封(skill-86 签名 ≥3 维)
       ↓ 跨日
次日开盘集合竞价高撤单 + 买侧撤单为主(skill-80 / 85)
       ↓
拥挤读数(进仓位与止损 · 不单独定段) → 作战台执行官(持仓剧本条款)/ 段 A 议案;接力反向问题 → limit-move skill-100
```

## 联动

- 同 cluster:skill-27(尾盘大单方向)· skill-80 / 85(次日竞价语言 · 跨日签名)· skill-28(收盘封单 / 流通市值);涨停结构与 T+1 五维评分 → `limit-move-comprehensive`(skill-21 / 100);持仓 kill 与筹码脚印 → `position-health-comprehensive`;席位 → `hot-money-comprehensive`;治理黑天鹅 → `governance-risk-comprehensive`。

## 输出结构

```
## 尾盘读数 · <code name> · <日期 · 时点>
- 四阶段:E1 <大单 · 散户> → E2 <方向 · 量比> → E3 <封单结构> → E4 <封单稳定 / 撤回>
- 大单买卖比 <x> · 净流入 <额>(同源)· 封单 / 流通市值 <%> · 中小单跟风 <%>
- 形状:<强势收盘 / 温和封盘 / 突封诱多嫌疑 / 尾盘出货>(描述)· 突封签名 <n/5>
- PG 形状读数:尾盘首封 T+1 涨停率 13.2% · gap +0.35% · 竞价追入 46.0%(全样本)
- 卖出条款读数:<读数 1 + 读数 2> → <收紧 / 维持>(段写 `distribute` 只认本线线状态 · DEC-312);去向:下午场执行官(持仓剧本条款)/ 段 A 议案;不出接力与买卖
- 反方一条 · 证伪(一句机器可判 · 带数字)
```

## 联动读口

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`;PG:`limit_list_daily` · `intraday_readings_5min`(就绪包分页)· `intraday_bars_daily`(`query_intraday_path`)· `decisions`(D8.4)。

## 锚点

- **尾盘 10 分钟是主力收盘前意图最暴露的窗**,读四阶段不读一刻。
- **三类信号共振**:大单 + 封单 + 散户;散户占比高是拥挤读数(不定段 · tick 口径降权)。
- **突封签名 ≥3 维 = 拥挤读数**,动作只有持仓剧本条款(执行官指令)与议案。
- **PG 形状读数**(尾盘首封 T+1 涨停率 13.2% · gap +0.35%)不当阈值抄。
- **不出 action**:接力评分归 limit-move,时刻见 spec。

