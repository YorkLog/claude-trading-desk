> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 27 · Big Order · 大单分析

> ⚠️ **DEC-092 4b caveat(2026-05-30)· 主力资金流 tick 分类失真**:算法交易 / 拆单稀释了"主力大单"的 tick 分类(`arXiv:2307.02099`)· 大单被拆成中小单 → tick 归类的"主力净流入"**系统性低估 + 噪声大**。你的处理:tick 推断的主力资金流**降权**(不作主推唯一依据 · 仅辅助)· 优先用 **按单笔金额分档的主力净额**(`get_large_order_tick` 的 `direction_main` · 读数表 `big_net_*`)/ 大宗交易(`query_block_trade_*`)/ LHB 席位等**非 tick 推断**的真实资金证据 · tick 净流入与其他证据矛盾时信后者。

> 类型:数据类 · 宿主:持仓页 / 点火榜行的 D0 读数「超大单 5 日净额与派发天数」· 盘中读数表(作战台两场读 · `big_net_5m` / `big_net_day` / `buy_sell_ratio`)· 用户对话(略)

## 一句话定位

> 解析当日大单分级净流入 + 大单 vs 中小单结构 + 时段分布 + **超大单派发天数**,给 `cycle_phase` 判断提供**资金端意图读数**(出货 / 承接 · DEC-312)· 大单是意图读数之一,和价格 · 筹码一起读,单独不定买卖、不给入围券(AGENT_IDENTITY §4);单日累计值是价格的同期镜像,读连续性;`capital_accumulation` 的证据是筹码脚印,不含净流入。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约(判断字段 · 不出 action)

- `level_net_inflow`:超大单 / 大单 / 中单 / 小单 净流入(带 vendor 与日期 · 同源序列)
- `main_capital_net_inflow` / `retail_net_inflow`(= 中小单净流入 · 金额档不是散户身份 · DEC-261 D-6)· `main_pct_rank`:主力净占比在当日横截面的位置
- `main_net_sign`:主力(超大 + 大单)净额的方向与大小(**只这一个轴** · 描述结构,不映射买卖)—— 🔴 2026-10-20 撤 `hedge_type` 四类:中小单净额 ≡ −主力净额(恒等式 · 见下表头注),「主力对接散户」(两边同为净流入)不可能出现,「主力派发 = 散户接盘」与「主力净流出」是同一个数
- `distribution_days_5`:超大单近 5 日净流出天数(D0 读数 · 本票出货意图读数之一 · 和价格 · 筹码一起读 · 不定段 · DEC-312)
- `time_distribution`:早盘 / 午后 / 尾盘段主力净流入
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);置信度只落库不上卡

## 大单分级 hard-code

| 单子级别 | 金额范围 | 代表 | 净流入信号 |
|---|---|---|---|
| **超大单** | >100 万 | 主力 / 大资金 | 持续超大单买入 = 强主力建仓 |
| **大单** | 50-100 万 | 中等机构 / 大游资 | 配合超大单 = 抱团 |
| **中单** | 10-50 万 | 小机构 / 小游资 / 大户 | 配合主力 = 趋势确认 |
| **小单** | <10 万 | 金额档 · **不是散户身份**(机构拆单 / 量化同样落这档 · DEC-261 D-6) | 只描述结构;「谁在接盘」看博弈表弱手接盘度,不看小单 |

## 大单 vs 中小单:同一个数的两面(🔴 2026-10-20 现查改写 · 原四类结构表撤)

> 🔴 **恒等式**:按单子大小分档的日频净额,每一笔成交都同时算进买方那档与卖方那档 ⇒ **超大 + 大 + 中 + 小 净额 ≡ 0**。现查 iFinD 个股资金流 2026-10-19 全部 5,213 只 `main + medium + small = 0`(0 例外)· tushare `l2_flow` XXXXXX / XXXXXX 10-16 ~ 19 四行同样严格镜像 `[PG:ifind_individual_capital_flow_daily · moneyflow_l2_daily]`。
> ⇒ 「主力净流入 / 中小单净流出」「主力派发 / 散户接盘」都是**一句话说两遍,只算一条证据**;「主力对接散户(两边同为净流入)」**不可能出现**。要分盘中这股力量是量化还是散户,读 `query_game_state` 的 `quant_participation`(盘中量化交易活跃度 · 分钟形态)与主体画像 + 前瞻校准(`query_quick_review` money 段),不读中小单净额。

| 主力(超大 + 大单)净额 | 读法 |
|---|---|
| 净流入(当日)| 当日强势的镜像;旧「>5000 万 = 强势」组合 PG 同窗 n=13,833:t1 −0.55 / 45% · t5 −1.60 / 43% · t20 **−7.12 / 27%** —— 单日大额流入不是买点 |
| 净流出(当日)| 单日只描述;**连续**才是读数(下条派发天数)|
| ≈0 | 无方向 |

- 「中小单占比」(中小单**成交额**占当日成交的比例 · 毛额不是净额)是另一回事,不受恒等式约束 —— skill-85 / 86 的「散户跟风强度」读的是它
- **横截面十分位(同表 · 最近 250 交易日)**:t1:D0 ~ D6 +0.00 / 49% · D9(最流入)−0.14 / 47%;t5 全档 −0.1 ~ −0.3 / 47 ~ 49%;t20:D0 +0.09 / 38% · D5 +0.86 / 40% · D9 −0.27 / 37%(n≈31,000 / 档 · 2026-05-12 ~ 09-04 · 5,556 只) —— 主力净占比高档的次日 / 5 日 / 20 日并不更好,资金流对前瞻没有单调关系。
- **派发天数才是读数**:超大单连续 5 日净流出 n=15,875:t5 −0.91 / 44% · t20 −0.76 / 38%;5 日全净流入 n=21,532:t5 +0.73 / 55% · t20 +4.86 / 50%(基线 t20 +0.45 / 39%)—— 持续性比单日有信息:派发天数 5/5 略差于基线,全流入好于基线。大单是意图读数之一(DEC-312 · 2026-10-28 用户拍板):持续净流出 = 出货意图、持续净流入 = 承接意图,回踩时看是不是同一路钱在接,和价格 · 筹码一起读,单独不定买卖;`capital_accumulation` 兑现依据仍是筹码脚印(DEC-212 §1.3)。D0「超大单 5 日净额与派发天数」按此念。
- **tick 分类失真**(DEC-092 4b):拆单把大单稀释成中小单,tick 推断的「主力」系统性低估;L2 真实大单 / 大宗 / LHB 席位等非 tick 证据优先,矛盾时信后者;跨 vendor 不可比(同日 em 与 tushare 可以反号)。

## 三套「大单」与日内序列(DEC-283 第二档 · 2026-10-12 · 写口规则住 spec,这里只讲怎么读)

系统里同叫「大单」的有三套,**口径不同、不互相校验、不相加**(同一只票同一时刻可以一正一负,那是口径差不是矛盾):

| 读数 | 在哪 | 口径 | 怎么读 |
|---|---|---|---|
| **主力净额 + 5 分钟增量** `s0.main_net_yi` / `main_net_delta_yi` | `query_intraday_readings` 每行 `s0`(每 5 分钟 · S0 面 = 三类票 ∪ 盯盘面 ∪ 当日涨停 / 炸板池 · 作战清单那一路随 DEC-338 退 · 面以作业说明为准) | 问财 `dde大单净额` = 特大 + 大(按单笔金额分档)· 当日累计 · 与读数表 `big_net_day` 同口径;Δ = 本轮 − 上一轮(行级 `prev_ts`) | 看**连续几轮 Δ 的符号**而不是累计值:累计值是今天涨跌的镜像(同日 ρ 0.354),Δ 连续几轮与价格反向才是有信息的形状 |
| **主动大单买 / 卖 + 增量** `s0.active_large_buy_yi` / `active_large_sell_yi` / `active_large_net_delta_yi` | 同上 | iFinD `ths_rq activeBuyLargeAmt / activeSellLargeAmt`(iFinD 固定分档 · 实时累计 · 与 `get_large_order_tick` 同口)· **不是** DEC-026 的 50 万线 | 主动性方向(谁在吃对手盘);与主力净额反号时两句都印,不挑一个顺耳的 |
| **主动买卖差(内外盘)全天 5 分钟序列** `large_order_5m`(字段名沿用「大单」· 占成交额中位 75% · 与主力净额符号一致 56% ⇒ 不是大单 · 主力方向读 `ifind_individual_capital_flow_daily` / `moneyflow_l2_daily` / `capital_flow_dc_daily`) | `query_individual_capital_flow(stock_code, large_order_5m_days=N)`(16:30 写 + 次日开盘前补 · 2026-11-09 起 = 盯盘面(持仓 ∪ armed 腿 ∪ 作战计划 ∪ `watch_surface` 的面)· 2026-10-12 起才有 · 每日 `source` 标 iFinD / 腾讯应急;就绪包「昨主动买卖差」的**全天**那一半改读 tushare 内外盘 `tdx_stock_daily`,这里只剩尾盘那一半的档) | 一档 = L1 3 秒快照窗口 · 额 ≥50 万元 ∨ 量 ≥N 股;**整档金额归主动量大的一侧**,另列主动买 / 卖**股数精确拆分**;`day.tail_share` = 14:30 起过线档额 ÷ 全天过线档额 | 答「主动买卖**什么时候**集中」—— `time_distribution` 字段从这里取(早盘竞价 09:25 槽 / 拉升段 / 尾盘 14:30 起),不再凭分钟线猜;按 side 归的净额与股数拆分反号 = 档内双向成交多(分歧),不读成方向 |

- **和什么一起读**:价格路径(同一行 `s0.pct_change` / `rel_industry` 相对行业 · 读数表 `vwap_rel`)—— 「价涨而主动大单净 Δ 连续几轮为负」= 拉高中卖出的形状、「价跌而 Δ 为正」= 承接的形状,各是 `cycle_phase` **一条**读数,另一条去筹码(上方 +5% 筹码)或博弈表(`buyer_20d` 谁在买)找;尾盘集中(`tail_share` 高)与 skill-86 四阶段、封单结构一起读;次日身份交给龙虎榜(hot-money)。
- **不能拿它干什么**:不单独当买入确认、不给入围券(大单是意图读数之一,和价格 · 筹码一起读 · DEC-312 · 序列也是资金流);DEC-026 的 Hook 63 复合阈值(净买 ≥5000 万 · 尾盘集中度 ≥50%)从没实装验证过,**只作提问不作档位**;S0 主动大单 ≠ 主动买卖差(DEC-026 档线),两者不互证;`large_order_5m_missing='zero_large_orders'` 是真零(取到了、没有一档过线),`not_in_universe` / `fetch_failed` / `no_eod_run` 是没取 —— 不许把后三种念成「没有大单」;2026-10-12 之前与宇宙外的票没有序列(iFinD 只给最近一个交易日的主动买卖分类),缺就写缺。

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = 持仓页 / 点火榜行的 D0 读数**(超大单 5 日净额与派发天数)与盘中读数表(`big_net_5m` / `big_net_day` / `buy_sell_ratio`);不在包里再走读口。
  ⚠️ **2026-09-08 大单三列换源(PLAN B4-1)**:旧主源 mootdx 结构上给不出当日盘中逐笔(实测 217/217 次 rows=0、零告警,持续一个多月)⇒ 现走 iFinD 问财**聚合快照**。`big_net_day` = 主力净额(特大+大 · 与 PG `main_net_inflow` 同口径)· `big_net_5m` = 相邻五分钟快照**差分**(不是逐笔窗口)· `buy_sell_ratio` = 主力买入额/卖出额 —— 🔴 **它是 DDE 主力口径,与前两列不是同一套**,两者符号可以相反(XXXXXX 2026-09-08 收:主力资金流向 +2.44 亿 vs dde大单净额 −2.26 亿),**不许拿一个去校验另一个**;任一侧为 0 时该列为 null = 源侧拆不出买卖两侧,**不是「极端派发」**(全市场约 7% 的行会命中这个退化编码)。
- PG:`query_individual_capital_flow(stock_code, days_back=…)`(iFinD 主源 · 四级净流入 · 逐行读 `data_source`,含 `mirror` / `fallback` = 昨日 EOD 镜像 · 加 `large_order_5m_days=N` 带 DEC-026 大单全天 5 分钟序列 · 读法见上节)· 盘中 `query_intraday_readings(codes)` 每行 `s0`(主力净额 / 主动大单的 5 分钟增量 · 读法见上节)· `query_market_capital_flow`(全市场)· `query_block_trade_history`(大宗)· `query_lhb_list`(席位 · hot-money)。
- 实时:`get_main_capital_flow(code)`(当日分级)· `get_large_order_tick(code)`(`direction` = 全盘主动买卖差 · 内外盘 · 非逐笔 · `direction_main` = 主力)· `get_large_orders(code)`(主动买卖差档 · 工具名沿用)· `get_stock_intraday(code, granularity="5min")`。

## 知识库引用(现役路径)

- `knowledge-base/manipulation-patterns/intraday-pump-dump/case-yu-67-accounts.md`(对敲 / 拆单签名 · 只引形态)
- `knowledge-base/manipulation-patterns/limit-up-real-vs-fake/`(尾盘突封与竞价虚挂两案 · 秒级数字待证)
- 公司档只读 `companies/<code>/dossier.md`(机械渲染);`profile.yaml` / `microstructure/big_order_history` 已退役或不存在。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- 判断字段:`level_net_inflow`(同源 · vendor · 日期)· `main_pct_rank` · `hedge_type`(描述)· `distribution_days_5` · `time_distribution`;每条理由带 `[PG:ifind_individual_capital_flow_daily@…]` / `[MCP:get_main_capital_flow@…]` / `[KB]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 「主力净流入」是不是当日涨幅的镜像(同日 ρ 0.354)而被当成了原因;② 净流入换一个 vendor 会不会反号;③ 派发天数是不是被一两天的大额单撑起来的;④ 拆单后中单里藏了多少主力;⑤ 拿来互证的两个「大单」是不是同一套口径(主力净额 / S0 主动大单 / DEC-026 序列三套不互证)。

## 工作流

1. 读 D0 行 / 读数表;缺再走读口(同源序列)。
2. 四级净流入事实 + 主力净占比横截面位置 + 派发天数 → 结构表读法。
3. 翻成本票资金意图读数(持续流出 = 出货读数 · 流入不加分 · 不定段;段写 `distribute` 只认本线线状态 · DEC-312)交作战台执行官 / 段 A / 对话;不出买卖。

## 输出结构

```
## 大单读数 · <code name> · <日期 · vendor>
- 四级净流入:超大 <±> · 大 <±> · 中 <±> · 小 <±>(同源)· 主力净占比横截面 <分位>
- 结构:<强主力流入 / 主力对接散户 / 主力派发 / 对冲>(描述)· 时段分布 早盘 / 午后 / 尾盘 <±>(DEC-026 5 分钟序列 · 尾盘占比 tail_share · 缺写缺位原因)
- 盘中增量(S0):主力净额 Δ 近几轮 <+ / − 序列> · 主动大单净 Δ <+ / − 序列> · 与价格同向 / 反向(两套口径各印一句)
- 派发天数:超大单近 5 日净流出 <n/5> → 本票资金意图读数 <出货 / 无>(和价格 · 筹码一起读 · 不定段)
- 反方一条 · 证伪(什么读数出现就推翻 · 一句机器可判 · 带数字)
```

## 联动

- 同 cluster:skill-28(流动性 · 冲击成本)· skill-80 / 85(撤单大单方向)· skill-86(尾盘大单);席位 → `hot-money-comprehensive`;筹码脚印 / kill → `position-health-comprehensive`;涨停结构 → `limit-move-comprehensive`。
- PG:`ifind_individual_capital_flow_daily`(个股资金流 · DEC-230 iFinD 单写)· `market_capital_flow_daily` · `block_trade_history` · `decisions`(D8.4)。

## 锚点

- **按单子大小的资金流是意图读数之一**(DEC-312):回踩 / 承接时看是不是同一路钱在接,和价格 · 筹码一起读;单独不定买卖、不给入围券、不豁免闸;资金**身份**读数(画像 / 20 日买方身份 / 龙虎榜强手席位)另读前瞻校准表 `forward_calibration_daily`(5 日尺度 · 证据包「同类历史 T+5 超额」徽章 · 先验不是闸 · DEC-289 P6)。
- **派发天数是读数,净流入不是买点**:D0 「超大单 5 日净额与派发天数」按出货意图读数念(不定段 · DEC-312)。
- **同源序列 · 逐行读 `data_source`**:跨 vendor 不可比;镜像 / fallback 醒目标。
- **tick 分类失真**:L2 真实大单 / 大宗 / 席位优先。
- **不出 action**:数据类只出资金端事实。

