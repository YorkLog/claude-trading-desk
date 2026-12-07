> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 72 · 热点实时评估

> 类型:决策类

> **它在系统里的位置(DEC-218)**:盘中 LLM 判断只有作战台两场执行官(`endgame_plan_am` / `endgame_plan` · 时刻见 spec · 程序底线之内按盘面下指令 · 买入五行必答 · DEC-338)与盘中作战台的 ad-hoc 对话;突发热点先做 5 维真假识别 = **事实包素材**。机会的去向只有三条:① 热点落在 active 方向内 → 写进「方向内点火反向验证」,执行官当场按盘面判(读法见 `shortterm-playbook-comprehensive` · 边界见 `endgame_plan` spec 权限页),票同时进当晚的方向内点火榜(D6),本文不产单;② 热点在方向外 → 进新簇线索(`ignition_cluster_leads` / 研判场新簇立项位);当晚上不上桌只看两处机器名单 —— 市场主线页的龙头与卡位票(DEC-233)与方向外机械点火簇上桌成员(DEC-227),名单外的不进候选面;③ 持仓票出现见顶 / 出货读数 → 卖出读数(不定段 · 派发只认本线线状态 · DEC-312),执行官按持仓剧本卖出条款给指令(卖出 / 减半 / 上移止损)或撤自己未成交的买入指令(DEC-283)。游资席位作 D4 资金真实性的识别证据与出口确认;买侧席位怎么读见 `hot_money.seat_buy_intent_only`(游资跟随 alpha 衰减 24h)。
> **5 维度真假识别方法论完整保留**。

> 🔴 **盘中机器面(DEC-338 · 叫醒面换成「盘面变了」)**:线事件 —— 线起(板块分钟强度连续排前 + 成员同涨,或同一原因词 2 家封板)· 线成形 / 扩散(封板家数两拍到线规模门槛 · 或 15 分钟内新增封板 ≥2)· 分歧 / 退;离开 15 分钟后再成立可再叫 —— 判「这条线真不真」先读它,再照本件五维判真假(任何线都一样,不分夜里点没点过名)。

## 一句话定位

> 盘中突发热点 3 类(政策 / 突发新闻 / 题材爆发)30min 内实时评估 · 5 维度真假识别 + 4 档持续性预测 + 跟当前主线对照 + 给盘中作战台两场(执行官)/ 对话面的事实包与去向判定(方向内 → 点火榜候选 · 方向外 → 新簇线索 · 持仓 → 卖出读数 · 非直接跟仓 · 联动本 cluster skill-12 / skill-38)。

## 输入契约

- `hotspot_type`(必需):3 类(policy_burst / news_burst / theme_eruption)
- `hotspot_text`(必需):热点描述(政策 / 新闻 / 板块异动描述)
- `triggered_at`(必需):触发时间戳(精确到分钟)
- `relevant_codes`(可选):涉及股票代码清单
- `relevant_themes`(可选):涉及题材名清单

## 输出契约

- `hotspot_grade`:hot_real / hot_fake / hot_partial / cold(4 档)
- `confidence`:1-10 整数(口径见 AGENT_IDENTITY · 只落库不上卡)
- `truthfulness_5d_score`:5 维度真假识别(每维度 1-10)
  - D1 来源可信度
  - D2 量价配合度
  - D3 龙头连板真实性
  - D4 资金真实性(主力 vs 散户)
  - D5 板块共振度
- `persistence_grade`:4 档持续性(脉冲 30min / 短期 1-3d / 中期 1-2w / 长期 1m+)
- `golden_window_status`:黄金窗口期对照(政策 30min / 题材 1h)
- `main_line_alignment`:跟当前主线对照(同向加强 / 反向警示 / 独立新主线)
- `direction_check`:热点涉及票 / 题材落在哪几条 active 方向(`query_active_directions` + 证据包「方向内点火榜」)· 方向内 / 方向外 / 持仓票
- `route`:方向内 → 执行官盘中按盘面判(DEC-338)+ 当晚方向内点火榜 / 方向外 → 新簇线索(不进候选面)/ 观察(不武装)/ 反向警示(持仓卖出读数 → 执行官按持仓剧本卖出条款)· 本文不产 executable、不给仓位、不定轨道
- `cycle_phase`:涉及票的段(`accumulate` / `early_markup` / `distribute` / `unknown`)+ ≥2 条读数(首板日是点火不是派发;派发判据只认本线线状态派发确认 · DEC-312;连板高位 / 本票炸板 / 人气榜前列是票级读数,只进仓位与止损、不单独定段 · DEC-233)
- `representative_stocks`:代表股 3-5 只(龙头 + 二线 + 跟风)
- `risk_signals`:风险信号(假题材 / 政策预期落空 / 主力出货)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML

## 3 类热点定义

### 类 1 · 政策突发(policy_burst)
- **典型**:国务院 / 部委 突发新规 + 央行降准降息 + 财政部减税
- **黄金窗口**:30min 内必须评估(超过 30min = priced in)
- **路由**:`macro-info-comprehensive`(skill-77 中国宏观)主分析 + 本 cluster skill-12 题材轮动评估

### 类 2 · 突发新闻(news_burst)
- **典型**:重大事件(地缘冲突 / 国际事件 / 公司公告 / 行业事件 / 媒体爆料)
- **黄金窗口**:1h 内 · 多源核实
- **路由**:`macro-info-comprehensive`(skill-64 信息分类)+ 对应下游

### 类 3 · 题材爆发(theme_eruption)
- **典型**:盘中突然涨停股 ≥10 只 + 新主线萌芽 / 突发资金共振
- **黄金窗口**:首板当日 · T+1 接力黄金时点
- **路由**:本 cluster skill-9 题材生命周期 + skill-12 轮动 + `limit-move-comprehensive`(skill-25 涨停梯队)

## 5 维度真假识别 hard-code

### D1 · 来源可信度(source reliability)
- **评分锚点**:1=单一谣言源 / 5=2-3 源对照 / 10=官方多源全证实
- **数据**:WebSearch 多源 + MCP `get_news_data` + 政策官方网站

### D2 · 量价配合度(volume-price coordination)
- **评分锚点**:1=量价背离(放量阴) / 5=正常 / 10=放量真涨(成交量 ≥2x 均值 + 涨停封单强)
- **数据**:`get_realtime_data` + `get_stock_intraday(1min)`

### D3 · 龙头连板真实性(leader board reality)
- **评分锚点**:1=无龙头(散乱涨停)/ 5=龙头 1-2 板 / 10=龙头连板 + 二线跟随梯队成型
- **数据**:`get_top_tier_list(date=today)` + `get_board_trade(today)`

### D4 · 资金真实性(capital reality)
- **评分锚点**:1=散户主导 / 5=均衡 / 10=头部游资席位上 LHB(席位读数以库里现算的为准);主力净流入 / 流出按单子大小分档,只作同期事实(当日涨跌的镜像 · EOD 与当日涨跌 ρ=0.354、与次日 0.009 · 见 `microstructure-comprehensive`),不单独抬分
- **数据**:`get_main_capital_flow` + `get_lhb_detail(today)` + 头部游资识别

### D5 · 板块共振度(industry resonance)
- **评分锚点**:1=孤独热点(<3 只异动)/ 5=中等(5-10 只)/ 10=强共振(板块涨停 ≥10 只 + 板块指数 +5%)
- **数据**:`get_industry_members` + `get_sector_rotation`;🆕 盘中先读 S0 板块强度榜(`query_intraday(task_id='s0_readings_5min', limit=1)` · 每 5 分钟 · 成分等权中位涨幅 / 上涨占比 / 封板家数 / 5 分钟涨速分位 · 成分 <10 只不排名 · 不是同花顺板块指数)—— 封板家数与涨速分位同时上来 = 共振,中位涨幅高而封板少 = 普涨广度;读法与边界见 cluster SKILL.md「盘中板块强度」段

## 4 档持续性预测

| 持续性 | 时长 | 特征 | 去向 |
|---|---|---|---|
| **脉冲**(impulse) | 30min-数小时 | 单纯情绪 / 谣言驱动 / 量价不配 | 不武装 · 事实包记录 + 警示反转 |
| **短期**(short_term) | 1-3 天 | 有真新闻 + 资金跟进 + 龙头浮现 | 方向内 → 执行官盘中按盘面判(DEC-338)· 当晚进方向内点火榜;方向外 → 新簇线索 |
| **中期**(mid_term) | 1-2 周 | 政策真实 / 业绩兑现 / 板块共振 | 方向内 → 当晚裁决庭候选面;方向外 → 研判场新簇立项位 |
| **长期**(long_term) | 1 个月+ | 主线级催化 / 行业景气拐点 / 龙头连板 5+ 板 | 研究层资产:`record_decision(action='watch_add')` 入池 + 方向内 `append_direction_delta` / 方向外新簇线索;不 fast_track 进庭(候选面只经研判场建议 ∪ 点火榜)|

## hotspot_grade 综合判定

```
total_score = (D1 + D2 + D3 + D4 + D5) / 5

hot_real:    total_score ≥7 + D1 ≥7(来源真)+ D4 ≥6(资金真)= 真热点
hot_partial: total_score 5-7 / 部分维度强但部分弱
hot_fake:    total_score <5 / D1 ≤3(谣言)/ D4 ≤3(散户主导)
cold:        total_score <3 / 持续性 = 脉冲 = 死热点
```

**强制规则**:
- D1 ≤2(明显谣言)→ 强制 hot_fake
- D4 ≤2(主力明显出货)→ 强制 hot_fake / cold
- D2 量价背离 + D5 板块孤独 → 强制 cold

## D8.2 · MCP 实时数据强制查(4 步必走 · 数据时间戳 ≤ 5 min)

```
Step 1: CHECK TIMESTAMP(精确到分钟 · 必须近 5 min)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  # 实时盘口 + 资金(关键)
  - mcp__china-invest-china-market__get_realtime_quote_extended(<each_relevant_code>)
  - mcp__china-invest-china-market__get_stock_intraday(<each>, granularity="1min")
  - mcp__china-invest-china-market__get_main_capital_flow(<each>)
  - mcp__china-invest-china-market__get_realtime_quote_extended(<each>)

  # 涨停池 + 龙头梯队(题材爆发类)
  - mcp__china-invest-china-market__get_board_trade(date=today)
  - mcp__china-invest-china-market__get_top_tier_list(date=today)
  - mcp__china-invest-china-market__get_industry_members(<industry>)

  # LHB(若已公布)
  - mcp__china-invest-china-market__get_lhb_detail(<each>, days=1)

  # 突发新闻 + 政策对照
  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<theme_or_code>], hours=24)
  - mcp__china-invest-china-market__search_announcement(<each_code>, days=7)

  # 散户情绪(防 FOMO 反向)
  - mcp__china-invest-query-intraday__query_hot_keywords()
  - mcp__china-invest-query-intraday__query_hot_rank(<theme>)

  # 大盘环境
  - mcp__china-invest-external-markets__get_china_macro()

Step 3: VERIFY THE TIMESTAMP(数据时间戳 ≤ 5 min 内)
Step 4: CHECK CROSS-REFERENCE(资金 / LHB / 新闻 / 散户情绪 四源交叉)
```

## D8.3 · 知识库强制引用(快速参照)

- `knowledge-base/data_freshness_windows.md`(L9 黄金窗口期)
- `knowledge-base/narrative-cases/<related_theme>/`(同类历史热点案例)
- `knowledge-base/policy-cases/<related_policy>/`(若政策类)
- `knowledge-base/companies/<each_code>/profile.md`(若已档)

**永久不引**:EMBA / your-philosophy / 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:hotspot_grade 4 档之一(假热点 / 弱热点 / 真热点 / 强热点 · 不允许"也许")+ 去向判定(方向内 → 点火榜候选 / 方向外 → 新簇线索 / 观察 / 反向警示)+ 涉及票 `cycle_phase`+ 5 维度真假识别(政策真实度 / 资金真承接 / 板块共振 / 龙头连板 / 持续性预判)
2. **具体理由**:每条含 5 维度数据 + 时间戳(如"政策真实度:工信部正式文件 [WS:miit.gov.cn@datetime]" / "资金真承接:板块涨停股 12 只 + 主力净流入 +5 亿 [MCP:get_board_trade@datetime]" / "龙头连板:首板成型 + 二线跟进 3 只 [MCP:get_top_tier_list]")+ 历史类似热点 t1/t5 表现
3. **证伪条件**:一句机器可判 · 量化关键词必含 · 明确"什么数据出现就推翻真热点判断"(如"次日盘后:① 板块涨停股 < 5 只(共振失败)+ ② 主力资金净流出 > 3 亿 + ③ 龙头连板被打开(首板炸板)+ ④ 政策细节落空(工信部仅口头不出文件)→ hotspot_grade 修正为 弱热点 / 假热点 · 候选撤回 · 降观察")
4. **本方法特有的反方问题**:D1 的「多源」是不是同一条通稿的转载;D2 放量是不是尾盘对倒;D3 龙头连板是不是一字板堆出来的(封单质量走 `limit-move-comprehensive`);D4 主力净流入是不是同源序列内比的、有没有被当成确认;热点落在方向内还是只是「名字像」(链图节点 / 概念成员真核);黄金窗口是不是已经过了(priced in)

## 内幕异动三重奏识别 + 业绩前异动 4 重奏

> 案例基础:光迅科技业绩前异动(PG `financial_statements`:2024 年报净利 6.61 亿 · 2025 年报同比 +43.1%;旧文「2024 +43% 是错报、真值 +6.82%」实为年份错位,2024 同比 PG 无 2023 基数 · 待证)+ 江波龙员工持股平台减持 548 万股(1.31%)

### 内幕异动三重奏 hard-code

A 股**内幕异动三重奏**:重大事件(业绩 / 公告 / 利好 / 重组)前 N 天 · 出现 3 类异动信号同步:

| 信号 | 阈值 | 真核含义 |
|---|---|---|
| **1 换手率激增** | 30 日均换手 +600% | 有人提前知道 + 异常买入 |
| **2 大单异常买入** | 大单净流入 ≥N 笔 / 单笔 ≥1 亿 | 主力 / 内幕资金进场 |
| **3 融资余额激增** | 融资余额 +30%(7 日内) | 杠杆资金 + 投机性买入 |

**读法**:**3 信号同时命中 = 内幕异动嫌疑**(公开数据判不了「内幕」,只判异动;核实归 governance / fundamentals · 旧「= 确认」已订正)(联动 `governance-risk-comprehensive` skill-42 + `company-fundamentals-comprehensive` skill-19)。

### 业绩前异动 4 重奏 hard-code

业绩预告披露前 7-30 天 · 4 类信号同步 = 内幕嫌疑:

| 信号 | 阈值 | 真核含义 |
|---|---|---|
| **1 换手率激增** | 7 日内换手率 +600% 30 日均值 | 有人提前知道 |
| **2 大单异常买入** | 大单净流入 ≥N 笔 / 单笔 ≥1 亿 | 内幕资金进场 |
| **3 调研机构数激增** | 30 日内调研机构数 +50%(机构提前知道)| 信息不对称 |
| **4 融资余额激增** | 融资余额 +30%(7 日内) | 杠杆资金提前布局 |

**4 信号 ≥3 命中 = 内幕异动 high 风险信号**(`governance-risk-comprehensive` 联动)。

### 光迅科技 业绩前异动案例(PG 复核)

**背景**:光迅科技(002281)2025-01 披露 2024 年业绩:PG `financial_statements` 2024 年报净利 6.61 亿(2023 基数 PG 无 · 同比待证,旧文写 +6.82%);**2025 年报净利同比 +43.1%**(PG 2025Q4)—— 旧文「+43% 是错报」实为把 2025 年报数字错配到 2024,两年数字都保留,年份归位。

**4 重奏数据**(2025-01 公告前 · 待用 `query_daily_quotes` / `query_margin` / `query_institution_survey` 复算):

| 信号 | 数据 | 评分 |
|---|---|---|
| 换手率激增 | 业绩公告前 7 日 +180%(温和增) | 5/10 |
| 大单异常 | 大单净流入 +3000 万(温和) | 4/10 |
| 调研机构数 | 30 日内 +20%(温和) | 4/10 |
| 融资余额 | +12%(7 日内 · 温和) | 4/10 |

**结论**:**4 重奏总分 4.25/10 = 中性偏弱**(无明显内幕异动嫌疑);业绩温和 + 异动温和 = 中性。

**教训**:业绩数字必走 PG `query_financial_statements` / MCP 原始报表,不引二手报告;年份错位比数字错位更常见。

**数据来源**:PG `financial_statements`(2026-09-05 复核)· 异动四项待复算。

### 江波龙员工持股减持案例

**背景**:江波龙(301308)2025 年员工持股平台减持 548 万股(1.31%)—— 主体是员工持股平台,不是大股东;金额远小于「15 亿」这类误传。

**异动 4 重奏**:减持公告前 30 天换手率温和(+10-20%)· 大单流入温和 · 调研机构数无明显增加 · 融资余额温和 → **无明显内幕异动嫌疑**;员工持股平台减持的治理含义走 `company-fundamentals-comprehensive` 的管理层评估 reference。

**教训**:员工持股平台减持 ≠ 大股东减持,治理影响有限;主体与数字都要 `search_announcement` 原文核。

**数据来源**:公告原文(`search_announcement`)· 2026-09-05 复核。

## A 股 3 类突发热点真核细化(2026-05-09)

### 类 1 · 政策突发(policy_burst · 黄金窗口 30min)

**典型场景**:
- 国务院 / 部委 突发新规
- 央行降准 / 降息 / SLF 操作
- 财政部减税 / 财政发力
- 监管突发新规(IPO / 退市 / 减持)

**5 维度真假识别**:
- D1 来源:gov.cn / 央行官网 / 央视 多源全证实
- D2 量价:相关板块放量 +5%+
- D3 龙头:首板成型 + 二线跟进
- D4 资金:LHB 头部游资席位(席位读数以库里现算的为准);主力净流入 ≥3 亿只作同期事实
- D5 共振:板块涨停 ≥10 只 + 板块指数 +5%

### 类 2 · 突发新闻(news_burst · 黄金窗口 1h)

**典型场景**:
- 重大公司公告(收购 / 重组 / 业绩预增)
- 行业突发事件(安全事故 / 政策反转)
- 国际事件(地缘冲突 / 制裁)
- 媒体爆料(财经媒体 / 大V 爆料)

**5 维度真假识别**:
- D1 来源:多源核对(避免单一谣言)
- D2 量价:量比 +1.5 + 涨幅 +3%+
- D3 龙头:相关股领涨
- D4 资金:头部游资识别(席位读数以库里现算的为准);主力净流入 ≥1 亿只作同期事实
- D5 共振:板块涨停 ≥5 只

### 类 3 · 题材爆发(theme_eruption · 黄金窗口 1h)

**典型场景**:
- 盘中突发涨停股 ≥10 只
- 新主线萌芽 + 板块共振
- 突发资金共振 + 龙头浮现
- 黑马股突然连板

**5 维度真假识别**:
- D1 来源:有真新闻支撑(政策 / 业绩 / 行业)
- D2 量价:板块放量 +5% + 龙头连板
- D3 龙头:首板 + 二线 + 三线梯队成型
- D4 资金:主力 5d 净流入 ≥5 亿
- D5 共振:板块涨停 ≥10 只 + 板块指数 +5%

## 持续性 4 档预测真核细化

| 档次 | 时长 | 真核条件 | 真案例 |
|---|---|---|---|
| **脉冲**(impulse) | 30min-数小时 | 谣言驱动 / 量价不配 / 板块孤独 | 单纯炒作 |
| **短期**(short_term) | 1-3 天 | 真新闻 + 资金跟进 + 龙头浮现 | 多数突发热点 |
| **中期**(mid_term) | 1-2 周 | 政策真实 + 业绩兑现 + 板块共振 | 9-24 政策驱动 |
| **长期**(long_term) | 1+ 月 | 主线级催化 + 行业景气拐点 + 龙头连板 5+ | 商业航天题材 |

## 跟其他方法联动

- **`macro-info-comprehensive`**(skill-77 中国宏观 · 政策埋伏 4 阶段 · skill-64 信息分类 5 类)
- **`company-fundamentals-comprehensive`**(skill-19 管理层评估 · 减持烟雾弹识别)
- **`earnings-comprehensive`**(skill-14 财报 Preview · 业绩预告 + 内幕异动联动)
- **`governance-risk-comprehensive`**(skill-42 黑天鹅 · 治理黑天鹅 + 财务造假识别)
- **本 cluster**:skill-12 题材轮动(黄金窗口期跟进)· skill-9 题材生命周期(萌芽期判定)· skill-8 叙事雷达(内幕异动三重奏同源)· skill-38 机会评估(单票)
- **`limit-move-comprehensive`**(skill-25 涨停梯队 · 封单质量)

## 工作流(Phase 1-4 · 盘中槽的截止时刻见 spec)

### Phase 1: 数据收集
按 D8.2 4 步必走

### Phase 2: 5 维度真假识别

按 D1-D5 评分

### Phase 3: 4 档持续性 + 跟主线对照

总分 + 持续性 + 主线 alignment

### Phase 4: 反方 + 综合输出

反方庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`(盘中槽 Citation 降为 `[MCP]` 必有 + 其余任一);对话场景至少自问本文「本方法的判断字段与反方问题」第 4 条。本文不复述机制。

## 输出格式(YAML 契约)

```markdown
[Skill 72 · L1 实时(2026-04-29T10:35:00) · 黄金窗口期距 22 min · 热点实时评估]

---
decision:
  skill: skill-72-hotspot-realtime
  hotspot_type: "policy_burst"
  hotspot_text: "国务院 2026-04-29 10:13 发布《关于扩大设备更新政策范围》..."
  triggered_at: "2026-04-29T10:13:00"
  relevant_themes: ["设备更新", "工程机械", "电网设备"]

  hotspot_grade: "hot_real"
  confidence: 8

  truthfulness_5d_score:
    D1_source_reliability: 10   # 国务院官网 + 央视 + 财联社 3 源全证实
    D2_volume_price: 8         # 工程机械板块放量 +5% · 量价配合
    D3_leader_real: 7          # 三一重工连板 1 → 2 · 二线跟随
    D4_capital_real: 8         # 主力净流入 +12 亿 · 头部游资席位识别
    D5_industry_resonance: 9   # 板块涨停 8 只 + 板块指数 +5.5%
    total_score: 8.4

  persistence_grade: "mid_term"   # 政策驱动 1-2 周

  golden_window_status:
    triggered_at: "2026-04-29T10:13"
    current: "2026-04-29T10:35"
    elapsed: 22   # 22 分钟
    window_remaining: 8   # 距 30 min 黄金窗口期 8 分钟
    status: "🟢 黄金窗口期内 · 立即评估"

  main_line_alignment: "独立新主线"   # 跟当前 AI 算力 / 中特估 主线无关 · 但跟工程机械 / 电网设备 板块共振

  direction_check:                     # 落在哪几条 active 方向
    in_active_direction: ["equipment_renewal"]   # query_active_directions · 工程机械 = 该方向 key_stocks / 链图节点
    leader_in_key_stocks: false        # 三一重工不在 key_stocks → 研判场「方向内最强票」需替换或并列
  cycle_phase: early_markup            # 三一重工 · 依据:首板→2 板 · 炸板 0 · 人气榜第 35 位未进前 20 · 融资 5 日 +4%
  route: "方向内 → 当晚裁决庭候选面(点火榜自动上榜)· 徐工 / 中联 → 同方向观察 · 本文不产单不给仓位"

  representative_stocks:
    leader: "三一重工(600031)· 连板 2"
    followers: ["徐工机械(000425)", "中联重科(000157)"]
    second_line: ["柳工(000528)", "国电南瑞(600406)"]

  risk_signals:
    - "若政策细则 3 日内未出 → 题材熄火风险"
    - "若工程机械龙头连板 4+ 后散户狂热 → 反向减仓"
    - "若 5 月初无后续政策跟进 → 短期回调"

  reasons:
    - "国务院官方政策 + 3 源全证实 · D1 来源 10/10 [WS:gov.cn@2026-04-29T10:13][WS:cls.cn@2026-04-29T10:18][WS:cctv@2026-04-29T10:25]"
    - "工程机械板块放量 +5.5% + 涨停 8 只 + 三一连板 → 5 维度全 ≥7 = 真热点 [MCP:china-invest-china-market.get_board_trade@2026-04-29T10:35]"
    - "头部游资席位上(章建平 / 章盟主 · 席位读数以库里现算的为准)→ 资金有主人;主力净流入 +12 亿只作同期事实(当日涨跌的镜像)[MCP:get_main_capital_flow@2026-04-29T10:35]"
    - "黄金窗口期 22 / 30 min · 立即评估 · skill-12 跟进题材轮动判断 [MCP:get_theme_sentiment]"
    - "[HIST:decisions skill-72 政策类 5 历史] 类似政策类 70% t5 收益正"

  falsification: "若 30min 内出现:① 政策细则被官方否认 + ② 工程机械龙头连板被打开 + ③ 主力转净流出 5 亿+ + ④ 板块涨停从 8 只缩至 ≤3 只 → hotspot_grade 修正为 hot_fake / cold · 立即撤回武装提案 · 不升级 · 降哨兵事实包"

  citations:
    - "[WS:gov.cn@2026-04-29T10:13] 国务院官方公告"
    - "[WS:cls.cn@2026-04-29T10:18] 财联社快讯"
    - "[MCP:china-invest-china-market.get_board_trade@2026-04-29T10:35] 板块涨停 8 只"
    - "[MCP:china-invest-china-market.get_top_tier_list@2026-04-29T10:35] 三一连板 2"
    - "[MCP:get_main_capital_flow@2026-04-29T10:35] 主力流入 +12 亿"
    - "[MCP:get_lhb_detail today] 章建平 / 章盟主 席位"
    - "[KB:macro/] 历史政策对照"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "2026-04-29T10:35:00+08:00"
    full_decision_yaml: <整段 YAML>
---

## 主分析(本 Skill 5 维度真假 + 持续性)

[5 维度详细 + 持续性 mid_term · 跟主线 independent · 方向内 / 方向外 · cycle_phase 依据]

## 反方(庭主会话的反向最强证据 · 或对话场景自问第 4 条)

[政策细则若不出 · 题材会不会脉冲熄火 · FOMO 突发 / 过度兴奋 / 锚定]

## 综合判断

最终判定:**hot_real · mid_term · 方向内**
- 黄金窗口期 22/30 min · 事实包即时产出
- 三一重工(龙头 · `early_markup`)→ 执行官盘中按盘面判(红旗干净才谈买 · 读法见 `shortterm-playbook-comprehensive` · 边界见 `endgame_plan` spec 权限页 · DEC-338),当晚进方向内点火榜 · 徐工 / 中联 → 同方向观察
- 持仓侧:连板被打开 + 主力净流出 = 本票卖出读数(出货意图 · 进止损与卖出条款、不单独定段;段写 `distribute` 只认本线线状态派发确认 · DEC-312)→ 执行官按持仓剧本卖出条款(到复核点读势头定减不减 · 规则 `holding.realize_checkpoint` / 断板 · 炸板走 / 上移止损)
- 不替决策 · 不直接跟仓

---
```

## 窗口纪律

- 黄金窗口期外(>30min 政策 / >1h 新闻)→ 不产新候选(priced in)· 仅事实包观察持续性
- 仓位与腿不在本文:仓位 = 以损定仓(AGENT_IDENTITY §5)· 载体只经 `record_trade_plan`(DEC-211)· 盘中执行官只按作战计划剧本与程序底线下指令(DEC-283)

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `~~mcp__china-invest-alt-data__*~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)`
- PG 读口:`query_decisions`(skill-72 历史)· `query_active_directions`(方向内 / 方向外)· `query_t1_qualifier`(当日点火资格 · 读数)· `query_limit_list_daily`
- 现役 spec:`endgame_plan`(作战台两场执行官 · 权限页 · 买入五行)· `intraday-ops-desk` skill(作战台三类问题)· `mainline_review`(新簇立项位)
- 知识库:narrative-cases/ + macro/policy_archive/ + data_freshness_windows.md + companies/(若已档)
- 方法联动:本 cluster skill-12 / skill-9 / skill-8 · `limit-move-comprehensive`(skill-25)· `macro-info-comprehensive`(skill-77 / skill-64)
- 反方:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`

## 真投资规则锚点

- **30min 黄金窗口期** · 政策 30min / 题材 1h / 突发新闻 1h · 超时不产新候选(priced in)
- **5 维度真假识别 hard-code** · 不允许凭感觉判真假
- **D1 ≤2(谣言)/ D4 ≤2(散户主导)→ 强制 hot_fake** · 防假热点进候选
- **持续性 4 档** · 脉冲不进候选 / 短期与中期看方向内外(方向内 → 点火榜候选 · 方向外 → 新簇线索)/ 长期 = 研究层资产(入池 + 方向图)
- **仓位与腿归裁决庭与预案层** · 本文不写仓位数字、不定轨道、不产 executable
- **盘中动线** · 作战台两场执行官在程序底线之内按盘面下指令(边界在 spec 权限页 · DEC-338)、对话面归因快核;本文只供事实包与去向判定
- **北极星**(吃透产业链 · lead-lag 找早期)驱动研究层 · 突发热点是主线萌芽窗口,但多数是脉冲(「70%」是印象数 · 待证)· 严格识别

