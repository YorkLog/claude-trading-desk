> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 67 · 接力时点

> 类型:数据类

## 一句话定位

> 基于接力链阶段 + 板块共振 + 主力资金分时分布 · 输出"时点读数 / 高低切信号 / 接力链阶段"与 `cycle_phase` · 给裁决庭「谁更强」与盘中作战台两场事实包提供时点端数据 · 不出 action。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `evaluation_date`(可选):评估日期(默认今日)
- `current_chain_id`(可选):当前接力链 ID(由 Skill 11/24 上游传入)

## 输出契约

- `recommended_timing`:7 类时点之一(auction_925 / early_morning_5m / early_morning_30m / midday / late_session_aggressive / final_30m_grab / final_15s)
- `high_low_switch_signal`:detected(yes/no) + type(high_to_low / low_to_high / horizontal / no_switch)+ new_leader_candidate
- `chain_stage`:接力链阶段(initiating / accelerating / consolidating / diverging / dying)
- `precise_prices`:涨停价 + 跌停价 + 量比 + 振幅(`get_realtime_quote_extended` · iFinD 实时 `limit_up` / `limit_down` / `volume_ratio` / `amplitude_pct`)
- `risk_signals`:接力风险提示
- `cycle_phase` + `cycle_phase_basis`:主力周期段四态 + ≥2 条读数(接力链阶段 ↔ 段的翻译见下表)
- `citations`:4 类标签清单
- **不出 action**(只算时点 · 供裁决庭与盘中作战台两场)

## 打板时点优化 hard-code

| 时点 | 推荐打板场景 | 风险场景 |
|---|---|---|
| **集合竞价** | 一字板 / 重大利好 | 涨幅 > +7% 高位低吸不可挂 |
| **开盘首 5 分钟秒板** | 强主线龙头 / 题材发酵 | 弱势市场 / 板块缺乏共振 |
| **早盘急速(开盘 5 分钟 ~ 1 小时)** | 中等强度题材 / 跟风板 | 主力资金走弱 |
| **盘中** | 题材发酵 / 突发利好 | 量能持续放大却涨幅有限 |
| **收盘前 1 小时抢入** | 接力链确认 + 板块强 | 板块快速分化 |
| **尾盘窗前段加速** | 主力净流入持续 | 散户接盘 / 主力出货 |
| **收盘前 10 分钟** | LHB 确定大游资入场 | 一日游博弈 |

## 高低切信号 hard-code

| 信号 | 描述 | 读数 → 段 |
|---|---|---|
| **高位 → 低位切换** | 高位龙头 5+ 板分化 + 低位补涨股开始连板 | 高位龙头 = 卖出读数(持仓按剧本卖出条款 · 段写 `distribute` 只认本线线状态 · DEC-312);低位补涨股是「方向内最强票换人」的候选(D6),能不能买由裁决庭核 |
| **低位 → 高位切换** | 低位股完成主升 → 进入分化 + 题材发酵新龙头 | 旧龙头 = 卖出读数(换龙只是 H 类里的一个事实 · 单独不定派发 · DEC-312);新龙头答自己的段 |
| **同位横切** | 龙头 A 接力 B / B 龙头 / 板块切换 | 方向内最强票换人;方向外的新龙头只进新簇线索 |
| **不切** | 龙头连板 < 5 + 板块强共振 + 资金持续流入(承接意图读数 · 单独不当确认 · DEC-312) | `early_markup` 延续;持仓维持 |

## 接力链阶段 hard-code 阈值

| 阶段 | 龙头连板 | 板块涨停股 | 主力资金(意图读数之一 · 单独不定买卖) | `cycle_phase` |
|---|---|---|---|---|
| **initiating**(萌芽) | 1-2 板 | 3-5 只 | 试探流入 | `early_markup` 候选(方向内首板 = 点火)|
| **accelerating**(加速) | 3-4 板 | 5-10 只 | 强势净流入 | `early_markup`;龙头本身已 3-4 板(跌停率 9-12%),方向内最强票看首板 / 2 板 |
| **consolidating**(共识) | 5-6 板 | 10-20 只 | 持续放量 | 龙头板位是赔率读数(进首笔 · 止损 · 兑现腿)· 不单独定段;派发看本线线状态(DEC-312) |
| **diverging**(分化) | 7+ 板 | 退潮 / 跟风分化 | 出货信号 | 本线线状态 ≥2 类才是线待分流 · 连续两日 = 派发确认(`phase.line_state` · DEC-312)· 高低切信号 |
| **dying**(衰退) | 一字 / 烂板 | <5 只 | 净流出 | B 广度收缩 / L 亏钱效应等 ≥2 类 = 线待分流 · 连续两日 = 派发确认(段与动作见 `phase.line_state` · DEC-312) |

> 接力时序方法论保留;本表输出为读数与段,进场与仓位由裁决庭出。表中「主力资金」= 按单子大小的资金流(意图读数之一 · 和价格 · 筹码一起读 · 单独不定买卖 · DEC-312);接力里「谁在接」是身份读数(20 日买方身份 / 龙虎榜强手席位 / 画像),另读前瞻校准表 `forward_calibration_daily`(5 日尺度 · 证据包「同类历史 T+5 超额」徽章 · 先验不是闸 · DEC-289 P6)。

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_stock_intraday(<CODE>, granularity="1min")  # 分时资金 + 量价
- mcp__china-invest-china-market__get_main_capital_flow(<CODE>)                    # 主力资金分时分布
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])            # 涨停精确价 + 量比 + 振幅(iFinD 实时)
- mcp__china-invest-china-market__get_board_trade(date=today)                      # 全市场涨停池(板块涨停比)
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)                 # 板块涨停股
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=14)                  # 接力链 T-1 LHB
- mcp__china-invest-china-market__get_auction_cancel_rate(<CODE>)                   # 竞价撤单率(真主力意图)
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])                                  # 实时盘口备份
```

涨停价精确到 0.01 元:供观察腿条件建议的 above(涨停价 +1%)/ below(涨停价 −0.5%)价位,挂不挂由裁决庭定,执行 = 用户按预案腿

MCP 调用失败处理(软失败):
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · 时点判断仅依靠剩余可用 MCP"
- 不允许"凭感觉判时点"

## D8.3 · 知识库引用

- `knowledge-base/t1-relay-cases/INDEX.md`(8 案例 + checklist · 接力时点样本;`narrative-cases/<theme>/relay_timing_history.md` 不存在)
- PG `query_limit_list_daily(stock_code)`(`first_time` 首封时刻)× `query_daily_quotes`(本股历史接力时点表现;KB 公司档只有 dossier.md / dossier.yaml)
- `knowledge-base/data_freshness_windows.md`(L9 数据淘汰窗口期)

**永久不引**:EMBA / 商业教学框架 / 个人投资沉淀。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:推荐时点(7 类之一:auction_925 / early_morning_5m / early_morning_30m / midday / late_session_aggressive / final_30m_grab / final_15s · 不允许「再看看」)+ 高低切信号(detected yes/no + type)+ 接力链阶段(5 阶段之一)+ `cycle_phase` 四态 + 观察腿条件建议的价位(不挂单)
2. **具体证据**:每条含数据 / 时点 / PG 对照(如「分时资金 尾盘窗内净流入 1.2 亿持续(事实)[MCP:get_main_capital_flow@time]」/「板块涨停股 12 只共振 + 龙头连板 6 天进入分化 [PG:limit_cpt_daily]」/「集合竞价撤单率 25% <30% [MCP:get_auction_cancel_rate]」/「同时点全样本:秒板 T+1 涨停率 42.7% · 竞价买胜率 30.1% [PG:limit_list_daily×daily_quotes]」/「T-7 LHB 头部游资 ≥3 席入场 = 出口读数 [PG:lhb_inst]」)
3. **证伪条件**:一句机器可判 · 量化(如「30 分钟内:板上换手率突升 >20% + 板块涨停股从 12 → <5 + 主力 5 分钟净流出 >5,000 万 + LHB 机构席位反向 + 竞价撤单率突升 >60% → 推荐时点重审 · late_session_aggressive 改为观察 · 持仓侧写卖出读数」)
4. **本方法特有的反方问题**:① 我推荐的时点对谁成立 —— 过夜者还是竞价追入者?两者胜率差一倍;② 接力链阶段 5-6 板的「共识」是不是已经是派发?③ 高低切时新龙头在不在 active 方向内?④ 撮合前 30 ~ 5 秒 的观察窗看到的是主力意图,还是主力想让我看到的意图(唐汉博式)?

## 时点 × T+1(PG)+ 撮合前 30 ~ 5 秒 集合竞价观察窗

> 底座:PG `limit_list_daily × daily_quotes`(2024-01 ~ 2026-08 · 涨停 n=45,109)+ 监管案例(唐汉博 2017 罚没逾 12 亿 · 何某儒 2025 罚没 2.94 亿 · 用作签名不用作数字)。旧文「闻泰科技 2024-11-07 尾盘 +9.7%」案例 PG 不成立,已订正(见下)。

### 时点 × T+1(2026-09-05 PG 复算 · 旧「T+1 接力胜率 60-80% / … / 15-30%」一列混了三个口径,已订正为三列;强度排序保留)

| 时点类型 | 时间窗口(首封) | n | T+1 连板率 | 次日 gap 中位 | 过夜胜率 | **竞价买胜率** | T+1 跌停率 | 主力意图(方法归纳) |
|---|---|---|---|---|---|---|---|---|
| **一字板** | 竞价封 · 全日不开 | 1,940 | 60.9% | +9.97% | 79.5% | **24.2%** | 2.7% | 筹码锁死 · 买不到 |
| **秒板** | 开盘首 30 秒 | 3,844 | 42.7% | +5.30% | 65.0% | **30.1%** | 5.8% | 高度共识 · gap 吃掉收益 |
| **早盘** | 开盘 30 秒 ~ 5 分钟 | 5,372 | 26.7% | +2.44% | 58.6% | 38.4% | 3.9% | 资金抢筹 |
| **早盘急速** | 开盘 5 分钟 ~ 1 小时 | 14,797 | 19.2% | +1.45% | 57.3% | 44.1% | 2.0% | 题材发酵 |
| **盘中** | 开盘 1 小时后 ~ 收盘前 1 小时 | 13,472 | 15.6% | +1.16% | 56.9% | 44.3% | 1.4% | 新闻或资金接力 |
| **尾盘** | 收盘前 1 小时 ~ 10 分钟 | 3,922 | 13.2% | +0.35% | 52.3% | 46.0% | 2.6% | 跟风 / 弱势 |
| **收盘前** | 收盘前 10 分钟 | 813 | 14.9% | 0.00% | 53.5% | 43.5% | 3.6% | 博弈 / 诱多嫌疑 |

反包板(K 线吞没昨日阴线)EOD 表无标签,**待证**(复算路径:`daily_quotes` 昨阴今涨停 × T+1);中国卫星「多日一字板」不成立(PG 全程无一字 · 最高 4 连板);北方长龙 2025 年(2025-01-01 ~ 2025-12-31)8 个涨停日全是首板(首封 09:36 ~ 13:46)。

**签名**:**收盘前 5 分钟突然封板 = 何某儒式签名警示**(microstructure-comprehensive 尾盘微观联动);PG:收盘前封板 T+1 跌停率 3.6%,是非 T 字形状里最高。

### 撮合前的规则事实(不是挂单指令 · 时刻住 spec)

不可撤段末尾是交易所流量峰值,临撮合的委托可能挤不进撮合;撮合前最后几十秒的撤单率 / 委托深度 / 大单方向三维是观察腿 `confirm` 的核对读数(skill-100 五维评分 → 机会等级),挂不挂、何时挂由预案腿与扳机按条件语言核对(用户按预案执行 · 本方法不挂单)。四阶段时序读法与(略)见 microstructure-comprehensive skill-85。

### 唐汉博案接力时点(证监会 2017-03 公告 · 两案罚没合计逾 12 亿)

**背景**:利用 3 个香港账户 + 1 个内地账户跨境操纵沪股通标的「小商品城」(2016-02 ~ 06 · 交易近 30 亿 · 获利 4,188 万),及「唐家班」操纵 5 只 A 股(2014-12 ~ 2015-04 · 获利约 2.5 亿);此前三次被罚累计约 5,500 万。旧文「竞价起 31 分钟内拉涨停」**待证**(处罚决定书原文未见此细节;来源:中证网 / 新浪财经 2017-03-13);方法上保留其签名:集合竞价虚挂 + 早盘急拉 + 散户跟入后反向卖出。

**接力时点真核教训**:
- 集合竞价开盘:涨停板(✅ 强势表象)
- 开盘秒板:封板未开(看似强势)
- **开盘后 16 分钟内急速**:**主力借早盘急速完成最后吸筹**(散户跟风入场)
- 之后反向:**主力卖出散户接盘**

**真核**:**开盘后 16 分钟急速窗口期 + 集合竞价撤单率 >40% = 唐汉博式诱多签名** · T+1 接力反向考虑(skill-100 反向档)。

**T+1 接力时点反向签名**(方法约定 · 阈值待证):
1. **集合竞价撤单率 >40%** → 早盘急速时段(开盘首 30 分钟)反向高度概率
2. **开盘 16 分钟后大单方向反转**(买侧 → 卖侧)→ 主力出货完成信号
3. **跨境账户 + 高频撤单** → governance-risk-comprehensive 黑天鹅警示

**数据来源**:中国证监会公开行政处罚决定书(2017-03)· 2026-09-05 联网复核(中证网 / 新浪财经 / 北大金融法研究中心案评)。

### 闻泰科技 2024-11 案例(2026-09-05 PG 复算 · 旧文日期与数字都错,已订正)

**PG `daily_quotes` 600745**:2024-11-07 开 44.05 / 高 44.48 / 收 43.82,较前收 44.18 **−0.8%**,最高只到 +0.7% —— 旧文「尾盘 +9.7% 逼近未涨停」不成立;同月 **11-11 收 49.98 = +9.99% 涨停**,10-28 亦涨停 +10.01%。旧文那段「数字纠正」本身就是错的。

**方法上保留的问题**:「逼近涨停未封(+9 ~ +9.9%)= 弱势信号 · T+1 接力胜率 <30%」**待证**;复算路径:`daily_quotes` 里 pct 9.0 ~ 9.9% 且当日不在 `limit_list_daily` 的行 × T+1 / t5,与同日涨停封死的票对照。在算出前只作反方问题,不作结论。

**教训**:引案例先查 PG(`query_daily_quotes(code, start, end)`),日期、涨幅、有没有封板三样都要对上;「涨停板」(封死)与「逼近未封」是不同形状,不能凭印象写。

## 高低切信号 5 维度深度识别(2026-05-09 真核细化)

| 维度 | 高低切真信号 | 高低切假信号 |
|---|---|---|
| **1 龙头连板数** | ≥5 板 + 进入分化期 | <3 板 + 主升初期 |
| **2 板块涨停股** | 退潮(≤8 只)| 持续(≥15 只) |
| **3 跟风股表现** | 低位股开始连板 +1 板以上 | 跟风股仍在跟涨 |
| **4 主力资金** | 龙头净流出 + 跟风净流入 | 龙头净流入 + 跟风净流出 |
| **5 散户讨论** | 龙头讨论度下降 + 跟风讨论度上升 | 龙头讨论度高位 |

**5 维全 ✅** = 真高低切(强信号)· 5 维 3-4 ✅ = 中性 · 5 维 ≤2 ✅ = 假高低切。

## 冻结末段终极试探接力策略

```
竞价冻结末段终极试探 2 分钟
       ↓
观察 4 维度:
1️⃣ 撤单率(应 <1% · >5% 严重异常)
2️⃣ 委托深度变化(买 1-5 档增厚 / 萎缩)
3️⃣ 大单方向(买侧 / 卖侧持续度)
4️⃣ 散户跟风(中小单占比)
       ↓
4 维全 ✅ → 观察腿 confirm 成立(价位建议 +1% ~ +2% · 挂不挂由裁决庭裁 · 执行 = 用户按预案腿)
4 维 3 ✅ → 等开盘验证
4 维 ≤2 ✅ → confirm 不成立 · 持仓侧写卖出读数(不定段 · 派发只认本线线状态 · DEC-312)
```

## 跟本 cluster 与其他 cluster 联动

- **skill-21 涨停板分析**:时点 × T+1 表同源
- **microstructure-comprehensive**:集合竞价撤单率(冻结末段终极试探)· 集合竞价微观(撮合前 30 ~ 5 秒 观察窗)· 尾盘微观(何某儒式签名)
- **skill-100 T+1 接力**:五维评分(时点是维度 1)
- **skill-25 涨停板梯队**:高低切信号联动
- **hot-money-comprehensive**(skill-11 LHB 接力链):接力链阶段 ↔ 游资出口读数

## 工作流(Phase 1-2)

### Phase 1: 实时数据 + 接力链阶段判定

MCP 拉分时资金 + 全市场涨停池 + LHB T-1 + 涨停精确价 → 计算 4 维度指标(时点 / 高低切 / 阶段 / 资金分布)。

### Phase 2: 阈值对照 + 输出

按打板时点 / 高低切 / 接力链阶段 3 张 hard-code 表对照 → 输出时点推荐 + 高低切信号 + 阶段判定 + 风险提示。

## 输出格式

```markdown
[Skill 67 · L1 实时 · 接力时点]

---
relay_timing:
  stock_code: "<示例代码>"
  stock_name: "<*ST 示例标的>"
  evaluation_date: "2026-04-29"
  time_now: "2026-04-29T14:52:30"

  current_chain:
    chain_id: "chain_2026_satellite_comm_<示例代码>"
    leader: "<*ST 示例标的>"
    consec_limit_up: 6
    chain_stage: consolidating       # initiating / accelerating / consolidating / diverging / dying

  recommended_timing: late_session_aggressive   # 7 时点之一
  reasoning: "接力链已 5 天 + 龙头 6 连板 + 板块进入分化 → 收盘前 10 分钟窗口读数(LHB 出来前最后窗口)· 龙头 6 连板是赔率读数、本票炸板是票级拥挤读数(进仓位与止损 · 不单独定段);本线线状态 <2 类 ⇒ 段写 unknown(读数矛盾),线待分流 / 派发确认按 `phase.line_state` 答(DEC-312)"
  cycle_phase: unknown
  cycle_phase_basis: ["龙头 6 连板(全样本 6 板 T+1 跌停率 15.9%)+ 板上换手 12% 接近炸板 [PG:limit_list_daily / MCP:get_stock_intraday]", "板块涨停股 18 → 12 退潮 + 高低切信号已起 [PG:limit_cpt_daily]"]

  high_low_switch_signal:
    detected: yes
    type: high_to_low                # 高 → 低 切换
    new_leader_candidate: "002000 跟风股"
    new_leader_consec: 2
    switch_strength: 7               # 1-10 整数

  precise_prices:
    limit_up_price: 18.55             # 精确到 0.01 元(`get_realtime_quote_extended` 的 `limit_up` · iFinD 实时)
    limit_down_price: 15.18
    quantity_ratio: 3.8               # 量比
    amplitude_pct: 12.5               # 振幅%

  risk_signals:
    - "龙头 6 连板 + 板上换手率 12% · 接近炸板边缘 · 高低切信号已起"
    - "板块涨停股从 18 → 12 退潮 · 共识开始分化"
    - "主力资金 尾盘窗内净流入边际放缓 · 警惕尾盘出货"


  citations:
    - "[MCP:china-invest-china-market.get_stock_intraday@2026-04-29T14:52]"
    - "[MCP:china-invest-china-market.get_main_capital_flow@2026-04-29T14:52]"
    - "[MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29T14:52]"
    - "[MCP:china-invest-china-market.get_lhb_detail@2026-04-28]"
    - "[KB:narrative-cases/]"
    - "[HIST:decisions chain_id=chain_2026_satellite_comm_<示例代码>]"

---

## 接力时点:收盘前 10 分钟 · 高低切信号(高→低 / 候选 002000)· 接力链阶段 consolidating · cycle_phase unknown

**涨跌停精确价分析**:
- 涨停价精确到 0.01 元(`get_realtime_quote_extended` 的 `limit_up` · iFinD 实时):18.55
- 跌停价精确到 0.01 元(字段 48):15.18
- 量比 3.8 / 振幅 12.5%
- 观察腿条件建议(供裁决庭):above 18.74(涨停价 +1%)/ below 18.46(涨停价 −0.5%)· 挂不挂由庭裁
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 读口:`query_limit_list_daily` / `query_limit_cpt_daily` / `query_daily_quotes` / `query_hot_money_detail` / `query_lhb_inst_detail` / `query_decisions`
- 知识库:companies/ + narrative-cases/ + data_freshness_windows.md

## 真投资规则锚点

- **时点决定接力难度** · 一字板 / 早盘秒板 / 收盘前 10 分钟 各有不同接力策略
- **高低切信号是 5+ 板分化的真核**:龙头连板 ≥5 + 板块涨停股退潮 → 切换低位补涨股
- **接力链阶段 5 类** = 段的读数(initiating / accelerating = `early_markup` · consolidating 起龙头板位是赔率读数 · diverging / dying 的封板收缩 / 跌停是线状态读数,进仓位与止损;段 `distribute` 只认本线线状态派发确认 · DEC-312)
- **涨跌停精确价** = T+1 接力策略真精确化(精确到 0.01 元 · 不再"约 258")
- **量比 + 振幅** 实时反映多空博弈强度
- **LHB 撤单率** = 真主力意图的最终验证(撤单率 >50% 一般是假涨停)
- **不出 action**:只算时点 · 由裁决庭综合;**接力胜率先定义谁在买**(过夜 / 竞价买差一倍)
