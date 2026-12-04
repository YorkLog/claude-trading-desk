> **本方法在系统里的位置(DEC-218 D3 / D0 · 2026-09-05)**:卖出裁决在持仓法庭段 A(`daily_council` · 夜链 · 每仓写明日剧本,白天执行官按剧本条款执行 · DEC-283);本方法产**卖出证据强度**(S1-S14)、`evidence_tag` 建议(五选一 `structure_break / thesis_falsified / valuation_excess / target_reached / distribution`)与该仓的 `cycle_phase`,并给出**目标权重议案**(`target_position_pct` · 对最优的无偏估计,不打折);终态由段 A 或用户对话拍板落 `record_decision`(`portfolio_action`)。评分是证据强度输入,不查表出档位;「浮亏 X%」不是理由(闸门 14);兑现的轴是目标达成度不是成本的分数(DEC-213 §1.3);派发段持仓必出终态(D0)。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 59 · 卖出评估

> 类型:决策类

## 一句话定位

> 对单只持仓股做卖出 / 减仓的**证据强度评估**:14 维度卖出综合评分(越高越该卖 · 不查表出档位)+ 对照 `holding_thesis` kill 清单 + 每仓答 `cycle_phase` + 防卖飞 / 防死扛双向反方;产目标权重议案与 `evidence_tag` 建议,裁决在段 A。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `current_position_pct`(必需):当前仓位 %
- `entry_price`(必需):平均建仓价
- `current_price`(可选 · MCP 自动拉)
- `scenario`(可选):触发场景描述(如"到目标了想兑现" / "浮亏 -15% 想砍仓" / "题材退潮想减仓")
- `holding_thesis`(建议):`list_holding_theses(status='active')` 返回的论点 + kill 清单 + `realize_target` / `realize_window_td`;缺 ⇒ 标「无论点档 · 最小纪律版」并建议段 A 当场 `upsert_holding_thesis`

## 输出契约

- `action_type`:hold / reduce / clear(议案语义;落库枚举 `reduce_30` / `reduce_50` / `clear` 只是账本按 `quantity_pct` 的机械归桶,不是决策档位)
- `target_position_pct`:目标权重议案 · reduce / clear 必填明确数值(0 = 清仓 · = 现仓 → hold)· 对最优的无偏估计(不因「用户可能不照做」打折 · DEC-181)
- `evidence_tag`:减仓议案必带 ∈ {structure_break, thesis_falsified, valuation_excess, target_reached, distribution}(闸门 14 代码层 enforce)并附数据;`target_reached` 不施反证与资金腿,`distribution` 不施资金腿
- `cycle_phase` + `cycle_phase_basis`:四态 + ≥2 条读数;本票读数(人气榜位次 / 融资 5 日变动 / 连板高度与炸板 / 游资出口席位 / 超大单派发天数 / 股东户数)是卖出 / 拥挤读数、不单独定段,写 `distribute` 引本线线状态读数(DEC-312);答不出写 `unknown`
- `target_progress`:(现价 − 入场) / (`realize_target` − 入场),兑现腿状态(到过 / 未到 / 到期)
- `confidence`:1-10 整数(落库不上卡)
- `total_sell_score`:14 维度卖出综合(0-10 · 越高越该卖)
- `sell_dimensions`:S1-S14 各 1-10 评分
- `pnl_status`:current_price + entry_price + 浮盈% + 浮亏%
- `target_sell_prices`:bull / base / bear 三档(`realize_target` 是单键 · 到达当晚禁上修,要上修 = 记一次兑现失败)
- `stop_loss_price`:止损价(动态 · 基于 entry + ATR)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `tail_risk_check`:对照 skill-38 买入论点是否仍成立(防卖飞)
- `stubborn_check`:浮亏档位 -10/-15/-20% 只分反死扛挑战强度;结论看 kill 核对不看浮亏数字(防死扛)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML(供调用方持久化)

## D8.2 · MCP 实时数据强制查(4 步必走)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  - mcp__china-invest-china-market__get_company_profile(<CODE>)            # 公司画像(S5/S6/S7 用)
  - mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])                         # 实时行情 + current_price(S1/S2 用)
  - mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=250)   # 日线(S1 / S9 · 距 60 日高点 / 60 日涨幅桶 · PG-first)
  - mcp__china-invest-query-intraday__query_hot_rank(<CODE>)                  # 人气榜位次(票级拥挤读数 · 不单独定段 · DEC-312)
  - mcp__china-invest-query-intraday__query_limit_list_daily(<CODE>)          # 连板高度 / 炸板(本票赔率 / 拥挤读数 · 线内炸板率是 L 类线状态读数 · DEC-312)
  - mcp__china-invest-query-intraday__query_lhb_inst_detail(<CODE>)           # 龙虎榜席位(游资出口 = 卖出侧硬证据 · S10)
  - mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=30)         # 30 天龙虎榜(S10 资金离场 用)
  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<CODE>], hours=168)              # 7 天新闻(S3 题材退潮 / S12 拐点 用)
  - mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=8)          # 8 季度财报(S4 财务恶化 用)
  - mcp__china-invest-china-market__search_announcement(<CODE>, days=365)   # 365 天公告(S6 管理层 / S12 用)
  - mcp__china-invest-china-market__get_consensus_eps(<CODE>)               # 卖方共识 EPS(S5 估值过高 用)
  - mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)   # 90 天研报评级跳变(S5 用)
  - mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])   # PE_TTM/精确价(S5 用)
  - mcp__china-invest-china-market__get_main_capital_flow(<CODE>)           # 主力资金流(S10 · 单子大小 · 意图读数之一 · 和价格 · 筹码一起读 · DEC-312;身份读数另读前瞻校准表)
  - mcp__china-invest-external-markets__get_china_macro()                              # 大盘指数(S13 系统性风险 用)

  # 治理黑天鹅必查(候选标的具备治理风险信号时):
  - mcp__china-invest-china-market__get_actual_controller(<CODE>)            # 实控人涉案 / 留置(S6 用)
  - mcp__china-invest-china-market__get_share_pledge_status(<CODE>)          # 股份冻结 / 高比例质押(S6 用)
  - mcp__china-invest-china-market__get_block_trade_history(<CODE>, days=90) # 大宗交易反向解读(S10 用)

Step 3: VERIFY THE DATE(数据时间戳必须最近 7 天内)

Step 4: CHECK CROSS-REFERENCE(LHB / 公告 / 新闻 三源交叉)
```

MCP 调用失败处理(软失败 · 不阻断):
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · 维度 <SX> 数据缺失 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许"用旧数据糊弄"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/companies/<CODE>/dossier.md`(覆盖档案 · 机械渲染 · 「论点 / 估值锚三档 / Kill 底稿」三段 = S1 / S5 / thesis 对照的底;PG 是唯一真相,手改不回流 · 2026-09-05 核:88 目录里 77 份 `dossier.md` · 10 份旧 `profile.md`)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业研究 · S3 题材退潮判断)
- `knowledge-base/trader-profiles/INDEX.md`(若 LHB 涉及游资离场)
- `knowledge-base/narrative-cases/<YYYY>_<题材>.md` + `lifecycle_thresholds.md`(历史叙事退潮案例 · S3 用 · 2026-09-05 核:目录是平铺文件不是 `<theme>/` 子目录)
- `knowledge-base/swing-pullback-cases/INDEX.md`(龙头回调「甜点 vs 中继」三要素 · S9 技术破位先过这张判别再打分)
- `knowledge-base/data_freshness_windows.md`(L9 黄金窗口期警示)
- `knowledge-base/tenbagger-genesis/INDEX.md`(资金博弈四阶段 · 真见顶识别)
- `knowledge-base/consensus-tracking/<CODE>/history.md`(共识 EPS 周快照 · S5 估值用 · 只 5 个 code 有)
- `knowledge-base/mental-models/`(认知模型 · 防止处置效应 / 锚定效应)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架(SWOT / 五力等理论)
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):
- 引用 'industry' / '主营业务' / '财务' 字段写卖出论点前 · 必先调 MCP `get_company_profile` + `search_announcement(days=365)` 真核对最近 1 年真业务

**知识库缺失处理**:
- 档案空 → 输出"⚠️ 知识库无 <X> 档案 · 本判断仅依靠公开数据 · data_gap(点名缺的源 · DEC-287 E-4)"

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`action_type` 议案 + `target_position_pct` 议案 + `evidence_tag` 建议(五选一 · 附数据)+ `total_sell_score`(证据强度)+ `cycle_phase` / `cycle_phase_basis` + `target_progress` + 主导卖出原因(目标到达 / 结构破坏 / 论点证伪 / 估值过热 / 派发)。
- **理由与证伪**:理由每条挂 S# 维度 + 数据来源;证伪写「什么读数出现就推翻本议案」(一句机器可判 · 带数字);通用五件套口径见 AGENT_IDENTITY §4,本文不复述。
- **本方法特有的反方问题**(供庭的反向最强证据):① 防卖飞 —— 原买入论点仍成立、`realize_target` 未到、段仍 `early_markup` 时,卖出证据里有没有一条是「价格波动」而不是「结构 / 论点 / 估值 / 派发」?② 防死扛 —— 浮亏之外,kill 清单里到底哪条命中了?「还没到止损」是不是在等一个没登记过的条件?③ 段的依据 ≥2 条里有没有一条只是资金流镜像?

## 14 维度卖出评分细则

每维度 1-10 评分 · 越高越该卖 · 加权综合。

### S1 · 目标达成度(DEC-213 §1.3 · 轴 = (现价 − 入场) / (realize_target − 入场),不是浮盈 %)
- **评分锚点**:1=达成度 <50% / 5=达成度 70-90% / 10=到过目标(`target_touched`)+ 估值过热 —— 到达 = 信号,本维 ≥8 时议案必产终态(兑现或显式维持并写为什么)
- **数据**:current_price / target_prices(原 thesis bull/base)+ 浮盈%
- **权重**:12%

### S2 · 止损保护度(浮亏%/原止损价 触发度)
- **评分锚点**:1=浮盈 / 5=浮亏 -10~-15% 接近止损 / 10=穿透止损价 -20%+
- **数据**:current_price / stop_loss_price + 浮亏%
- **权重**:12%
- **红警示**:S2 ≥8 触发反死扛(position-health-comprehensive / skill-61)—— 结论仍看 kill 核对:全市场距 60 日高点 ≤−30% 桶 t60 +3.5% / 55.7%,档案 hold 决策 t5 已 <−10% 的 t20 胜率 15.1%(结构已破才继续跌)

### S3 · 题材退潮信号
- **评分锚点**:1=题材正主升 / 5=分歧期 / 10=明显退潮(板块涨停股 <30% 高峰 + 龙头连板梯队断 + 主力资金流出)
- **数据**:`knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺) + 板块涨停比 + 龙头连板梯队
- **权重**:10%

### S4 · 财务恶化
- **评分锚点**:1=ROE 创新高 / 5=ROE 持平 / 10=ROE 连续 2 季下滑 + 现金流负 + 负债率上升
- **数据**:`mcp__china-invest-query-intraday__query_financial_statements(n_quarters=8)`
- **权重**:8%
- **红警示**:S4 ≥8 触发"⚠️ 业绩雷预警"

### S5 · 估值过高(forward PE / PE 历史分位 / Margin of Safety 反向)
- **评分锚点**:
  - 1 = forward PE < 历史 30% 分位(低估)· margin > 30%
  - 5 = forward PE 50-70% 分位(合理)· margin 0-10%
  - 10 = forward PE ≥ 历史 90% 分位(显著高估)· margin < -20% · PE 消化年数 >5y
- **数据**:`mcp__china-invest-china-market__get_consensus_eps` + `mcp__china-invest-china-market__get_realtime_quote_extended` + `mcp__china-invest-china-market__get_research_reports`
- **权重**:10%
- **红警示**:S5 ≥8 触发"⚠️ 估值过热 · `valuation_excess` 候选 · position-health skill-62 反贪婪挑战"

### S6 · 管理层变化(治理黑天鹅 6 项)
- **评分锚点**:
  - 1 = 管理层稳定 + 战略一致
  - 5 = 偶有减持 / 战略微调
  - 10 = 实控人涉案 / 留置 / 高管违规 / 股份冻结 / 高比例质押 / 退市风险 任一命中
- **数据**:`mcp__china-invest-china-market__get_actual_controller` + `mcp__china-invest-china-market__get_share_pledge_status` + 公告
- **权重**:8%
- **红警示**:S6 ≥8 = 治理 RED = **最强离场证据并标 reason**(AGENT_IDENTITY §5「红旗与治理」);议案写 `target_position_pct = 0` 候选,终态由段 A 出

### S7 · 竞争恶化
- **评分锚点**:1=市占率扩张 / 5=持平 / 10=市占率连续 2 季下滑 + 新进入者 + 价格战
- **数据**:`knowledge-base/companies/<CODE>/dossier.md`(只读) 竞争格局段 + 行业对照
- **权重**:6%

### S8 · 护城河失效(skill-38 D13 反向)
- **评分锚点**:1=护城河强化 / 5=持平 / 10=品牌力下滑 / 网络效应弱化 / 转换成本降低 / 监管壁垒被打破
- **数据**:`knowledge-base/companies/<CODE>/dossier.md`(只读) 护城河段的变化(`profile.yaml` 已退役 · `dossier.yaml` 无护城河字段)
- **权重**:6%

### S9 · 技术破位
- **评分锚点**:1=站稳所有均线 / 5=跌破短期均线 / 10=连续跌破 60d/120d/250d 均线 + 量价背离 + 创近 1y 新低
- **数据**:`query_daily_quotes`(PG-first)+ 技术指标计算;「龙头回调」先过 `swing-pullback-cases/INDEX.md` 三要素(产业逻辑未伤 / 见底双信号 / higher low)再打分
- **权重**:7%

### S10 · 资金离场(主力净流出 / LHB 卖出主导 / 大宗折价)
- **评分锚点**:1=主力净流入 / 5=持平 / 10=主力 5 日净流出 ≥5% 流通市值 + LHB 卖出主导 + 大宗大额折价
- **数据**:`get_main_capital_flow` + `get_lhb_detail` + `get_block_trade_history`;⚠️ 主力净流入 / 流出按单子大小分档,只作同期事实(当日涨跌的镜像 · EOD 与当日涨跌 ρ=0.354、与次日 0.009 · 见 `microstructure-comprehensive`)—— 这一维的意图读数是 LHB 卖出主导与大宗折价
- **权重**:9%

### S11 · 时间衰减(持有时间 vs 原 thesis 兑现速度)
- **评分锚点**:1=按 thesis 节奏兑现 / 5=略慢 / 10=远超原 thesis 时间(机会成本高)
- **数据**:entry_date + 当前时间 + 原 thesis target 时点对比
- **权重**:5%

### S12 · 基本面拐点(增长拐头 / 政策反转 / 行业景气向下)
- **评分锚点**:1=高增长持续 / 5=增长放缓 / 10=连续 2 季营收/利润下滑 + 政策反转 + 行业 lifecycle 向下
- **数据**:`query_financial_statements` + 政策跟踪 + `knowledge-base/industries/<INDUSTRY>/profile.md` lifecycle 段
- **权重**:6%

### S13 · 系统性风险(大盘环境 / 板块退潮 / 宏观恶化)
- **评分锚点**:1=大盘强 + 板块强 / 5=震荡 / 10=大盘连续破位 + 南向·两融连续流出(北向 daily 退役) + 宏观利空(加息/汇率/地缘)
- **数据**:`mcp__china-invest-external-markets__get_china_macro` + 南向资金·两融 + 大盘指数(北向 daily 退役)
- **权重**:5%

### S14 · 组合读数(单股权重 vs 单股上限 `SINGLE_CAP` · 同链集中度 · 现值见 SYSTEM_NOW §2)
- **评分锚点**:1 = 单股权重远低于上限且同链敞口单一 / 5 = 接近上限 / 10 = 浮盈把权重推过上限且同链多倍敞口
- **数据**:`list_active_holdings` + 同链 / 申万行业集中度(证据包持仓页三行)
- **权重**:6%
- **角色**:只显形「组合装不装得下」,**不构成 `evidence_tag`**(五类离场证据里没有「仓位超限」);超上限的兑现走兑现腿 `target_reached`,不走「超限即减」(DEC-283 R6:单只 >25% 的仓冻结加仓、可卖,何时降由用户定)

## 维度加权综合

```
总分 = S1*0.12 + S2*0.12 + S3*0.10 + S4*0.08 + S5*0.10 + S6*0.08 + S7*0.06
     + S8*0.06 + S9*0.07 + S10*0.09 + S11*0.05 + S12*0.06 + S13*0.05 + S14*0.06
权重和 = 1.00
```

**总分 = 证据强度,不查表出档位**:
- 总分只回答「卖出证据有多硬」;议案幅度由 ① 哪几个维度 ≥7 作主证据 ② `holding_thesis` kill 清单命中情况(硬命中 = 公告类 / 逻辑证伪类 / ≥2 条并发;单条技术位软命中 = 收紧保护位;资金流不是 kill 类别)③ `cycle_phase`(`distribute` ⇒ 本仓必出终态)共同定;终态由段 A 出。
- S6 ≥8(治理 RED)→ 最强离场证据并标 reason,议案 `target_position_pct = 0` 候选(其他维度照印 · 终态段 A · AGENT_IDENTITY §5「红旗与治理」)。
- S2 ≥8 + kill 硬命中 → 议案必显著下调,禁「维持」;S2 ≥8 但 kill 零命中 → 反死扛挑战后写「维持 = 一句话」(浮亏永不是卖出理由)。
- S1 ≥8(到过目标)→ 本步必产终态:兑现(`target_reached` · 不施反证与资金腿)或显式维持并写为什么;禁当晚上修目标(上修 = 记一次兑现失败)。
- <4.0 且 kill 零命中且段非 `distribute` → `hold`(target_position_pct = 现仓 · 一句话 · 禁重开估值辩论)。
- 中间地带(4.0-8.0)→ 目标权重议案 + `evidence_tag` + 主证据维度(如 S3 题材退潮 + S5 估值过热 + S10 游资出口)· 不允许"看看"。
- **防卖飞反向**:庭的反向最强证据 强 + 原 thesis 仍成立 + 段仍 `early_markup` → 上调目标权重(少卖)并记反方证据。
- **防死扛反向**:kill 硬命中 + 反死扛挑战通过 → 目标权重下调;「再等等」= 展期,被套禁展期(DEC-214 C-4)。
- **档案读数**(`decisions` 2026 · voided 除外 · 2026-09-05 PG):sell 建议后 20 日标的仍涨 68.3% / 中位 +17.9%(n=62;其中已执行 22 条中位 +2.8%,未执行 28 条 +27.8%)· reduce_30 65.8% / +10.9%(n=75)· reduce_50 47.8% / +2.1%(n=40)· hold 42.1% / −2.9%(n=923)。读法:建议侧偏早卖、执行侧无大卖飞;兑现位复核点的纪律(`holding.realize_checkpoint`)对着这组数(DEC-163 的「reduce_30 方向感知胜率 32%」是 t1 时代批量减仓的数,不拿它给兑现加反证)。

## 14 维度对称 38 + 减持烟雾弹反向 + 6 大触发场景(2026-05-09 全审计 ship · P0 类 11 中国市场特色补全)

> 真核基础:WebSearch 真核 ✅ <示例代码> sell-eval 真用(用户浮亏 -15% 触发)+ 减持烟雾弹反向(skill-19 联动)+ 商业航天 2026-01-13 33 只跌停(limit-move 批 PG · 旧文「14 股」是 2024-11 候选池口径)

### <示例代码> sell-eval 真案例完整流程(✅用户真用)

**真背景**:用户持仓 <*ST 示例标的> 7.97% · 浮亏 -15% · 触发 skill-41 -15% 档红警示 · 联动 skill-59 + skill-61 + skill-63。

**真核 14 维度卖出评估对称 skill-38**:

| 维度 | 评分依据 | 真核数据 | 评分 |
|---|---|---|---|
| **D1 止盈兑现** | 不适用(浮亏)| -- | -- |
| **D2 止损保护** | 浮亏 -15% 触发 -15% 档 | 必撤信号 | 8/10 |
| **D3 题材退潮** | 卫星通信指数同期 -8% | 板块退潮 | 7/10 |
| **D4 治理黑天鹅** | *ST 财务洗澡 + 4 年亏损 trigger | high 警示 | 8/10 |
| **D5 板块联动** | 板块涨停股下滑 + 题材分化 | -- | 7/10 |
| **D6 本线状态**(线内封板 / 炸板 · DEC-312) | 板块涨停股下滑 · 本仓孤独逆势 | 不真核(线状态四类未逐类核) | 6/10 |
| **D7 估值偏离** | *ST 估值锚不适用 + 偏高 | -- | 7/10 |
| **D8 流动性** | *ST 涨跌幅限制(本案当时主板 ±5% · 2026-07-06 起 ±10%)+ 中等流动 | -- | 5/10 |
| **D9 反偷懒五件套完整度** | 14 维度全过 | -- | 10/10 |
| **D10 现金需求** | 当前账户结构 | -- | 5/10 |
| **D11 反方挑战** | 5 反方证据全命中 | -- | 8/10 |
| **D12 偏见检查** | 锚定 + 沉没成本 + 处置效应 | -- | 6/10 |
| **D13 历史决策对照** | 全市场 *ST 类 60% 被打脸 | -- | 8/10 |
| **D14 风险量化** | 浮亏单次影响 = 7.97% × -15% × 账户金额 | -- | 7/10 |

**14 维度综合评分**:7.0/10 = **强卖出证据**(示例议案:目标权重 ≈ 现仓一半 · evidence_tag=structure_break[板块退潮]+ 治理证据;终态由段 A)。注:表中 D13「全市场 *ST 类 60% 被打脸」是印象数,待证(复算归周会 · 判断时不引用本系统分层胜率 · DEC-272)。

**示例议案**:目标权重 ≈ 现仓一半(留仓部分等摘帽催化 · 留仓的机会成本用 skill-63 推演)· 反方 / 反死扛 / 偏见挑战全过 · 终态段 A。

**数据来源**:示例(代码脱敏 · 不是 KB 案例);真核走 `search_announcement` + `get_actual_controller`。

### 减持烟雾弹反向识别(skill-19 联动)

A 股**减持烟雾弹反向**:大股东 / 高管减持 ≠ 看空信号 · 部分场景下是**主力出货前信号**:

| 减持类型 | 反向识别 | 读数(S6 / S10 证据)|
|---|---|---|
| **类 1 高送转 + 减持** | 公司公告 10 转 5 / 10 转 10 + 大股东减持 | S6 证据强度 +1 级(看减持规模占总股本 % · 减持原因 · 是否与利好同窗)|
| **类 2 定增 + 减持** | 定增引入战投 + 同期大股东减持 | S6 证据强度 +1 级(看减持规模占总股本 % · 减持原因 · 是否与利好同窗)|
| **类 3 回购 + 减持** | 美的 50~100 亿注销式回购(2025-03 公告 · 2025-12 完成近 100 亿)vs 格力第一大股东珠海明骏 2026-02-25 公告拟减持 2% ≈ 43 亿(原因「偿还银行贷款」· 联网核 ✅;旧文「格力 50-100 亿回购」待证)| S6 证据强度 +1 级(看减持规模占总股本 % · 减持原因 · 是否与利好同窗)|
| **类 4 利好公告 + 减持** | 公司公告重大利好 + 同期大股东减持 | S6 证据强度 +1 级(看减持规模占总股本 % · 减持原因 · 是否与利好同窗)|
| **类 5 业绩预增 + 减持** | 公司公告业绩预增 + 同期大股东减持 | S6 证据强度 +1 级(看减持规模占总股本 % · 减持原因 · 是否与利好同窗)|

**读法**:5 类任 1 类命中 = S6 / S10 证据强度上调一级,**不是自动下调目标权重**;减持公告要看三件事 —— 规模占总股本 %、减持原因(偿还贷款 / 个人资金 vs 战略退出)、是否与利好公告同窗;走 `get_holder_transfers` / `search_announcement` 真核,不凭印象。

### A 股卖出 6 大触发场景 hard-code

> 下方 6 场景是**评估触发条件与读数**(触发本方法评估,不是输出档位);每场景标它对应的离场证据类与主力周期段(DEC-218 D0)。

#### 触发 1 · 止盈兑现(浮盈 +20/+50/+100/+200%)

```
触发轴 = 目标达成度(DEC-213 §1.3):<50% / 50~100% / 到过目标 / 超 100% 未兑现(浮盈 % 只作参考)
       ↓
到过 realize_target = 信号(第四类 target_reached · 不施反证与资金腿):兑现腿到价先交执行官裁(复核点 · 见规则 `holding.realize_checkpoint`)、由成交钩子自动落,本方法只复核残仓(维持 / 清 / 上移保护位)
研究层论点(方向图)不因近期没翻倍 / 翻倍就劝减(DEC-214);下注层到期未兑现 = 必办终态(C-4)
       ↓
联动 position-health skill-62 反贪婪(4 档 · 轴 = 达成度)· PG:60 日涨幅 50~100 / 100~200 / ≥200% 后 t60 中位 −5.5 / −8.4 / −14.4%
```

#### 触发 2 · 止损保护(浮亏 -10/-15/-20%)

```
浮亏 -10 / -15 / -20% = 反死扛挑战强度三档(评估触发 · 不是动作档)
       ↓
每档做同一件事:对照 kill 清单逐条核(命中 / 未命中 / 未核对)+ 答「回撤到哪个结构位证伪 thesis」
kill 硬命中 → 议案下调(evidence_tag = structure_break / thesis_falsified);零命中 → 维持一句话
-20% 档加做 skill-63 留仓 vs 清仓两案推演(两个目标权重候选值并排 · 供段 A)
       ↓
PG:距 60 日高点 ≤−30% 桶 t60 +3.5% / 55.7%(市场不惩罚回撤);档案 hold t5 <−10% 的 t20 胜率 15.1%(结构已破才继续跌)
⚠️ 「浮亏 X%」本身不是 evidence_tag(闸门 14)
```

#### 触发 3 · 题材退潮 / 死亡

```
题材阶段 4 狂热(拥挤读数升)→ 进仓位与止损(上移保护位 · 兑现腿提前)· 证据 = 阶段判定 + 人气榜 / 连板 / 炸板读数(拥挤读数不单独定段)
题材阶段 5 退潮 ∧ 本线线状态连续两日 ≥2 类 → distribute(DEC-312 · 第五类 distribution · 不施资金腿)· 本仓必出终态;只是线待分流 ⇒ 收紧(不加仓 · 冲高减)· 按持仓剧本卖出条款走
板块涨停潮顶次日集体跌停(商业航天 2026-01-12 52 只涨停 → 01-13 33 只跌停 · PG)→ 退潮硬读数 · 执行官按持仓剧本卖出条款给指令 · 段 A 当晚答终态
       ↓
联动 theme-comprehensive(skill-9 / 12)+ limit-move-comprehensive(skill-25)
```

#### 触发 4 · 连板高度(赔率读数 · skill-25 联动)

```
连板高度 = 本票赔率读数,不是清仓档位、不单独定段(用户09-05 拍板方法论按证据改 · DEC-312):
PG limit_list_daily × daily_quotes 2024-01 ~ 2026-08:5 板 T+1 跌停率 16.9% · t20 中位 −15.2%(n=451);6 板 15.9% / 7+ 板 14.7% · t20 −14.3 / −14.5%
       ↓
5 板以上持仓:板位赔率进止损与兑现腿(兑现腿前移 / 上移保护位);本线线状态派发确认才 distribute ⇒ 段 A 必出终态(减仓裁决 · DEC-312)
联动 limit-move-comprehensive(skill-25 天梯 · skill-100 T+1 三口径)
```

#### 触发 5 · 治理黑天鹅(skill-42 联动)

```
实控人涉案 / 留置 · 财务造假 / 立案 · 重大事故 = 治理 RED → 最强离场证据并标 reason(AGENT_IDENTITY §5「红旗与治理」)· 议案 target_position_pct = 0 候选
高质押 + 强平线 · 突发停牌 / 重组失败 = YELLOW → 警示 + 严格止损(上移保护位)+ cooldown,不自动否决
证据源:get_actual_controller / get_share_pledge_status / search_announcement;终态段 A
```

#### 触发 6 · 业绩兑现下跌(skill-83 模式 6)

```
财报披露 D+0 / D+1 业绩 beat 但股价下跌 → 利好兑现下跌警示
共识 12 月已上修 + 财报前股价 +30%+ + beat → 高位兑现 → 显著下调目标权重(evidence_tag=valuation_excess)
财报 miss + 业绩雷 → 大幅下调目标权重 / target_position_pct = 0(evidence_tag=thesis_falsified)
```

### 散户卖出 5 大误区强制提示

```
1️⃣ 关注盈亏比 ≥2:1 · 不只看胜率
2️⃣ 多重信号确认 · 不抄底摸顶 / 不死扛追高
3️⃣ 设止损价 + 止盈价 · 不主观干预
4️⃣ 目标价 / 止损价同设
5️⃣ 单股上限(风险预算口径 · 见 SYSTEM_NOW 第2节) · 不 All-in
```

## 跟其他方法联动(cluster 口径)

- **position-health-comprehensive**:skill-40 kill 逐条核对 · skill-41 回撤档反方 · skill-61 反死扛(浮亏档 = 挑战强度)· skill-62 反贪婪(轴 = 目标达成度)
- **devil-bias-comprehensive**:方法库(skill-39 魔鬼代言 + skill-49 偏见 · 对话与落地前自检用);持仓法庭的反方由庭主会话自写(DEC-316);对话场景用本文「本方法特有的反方问题」三条
- **governance-risk-comprehensive**(skill-42 治理黑天鹅 · 大宗折价)· **company-fundamentals**(skill-19 减持读数)· **theme-comprehensive**(skill-9 / 12 题材阶段)· **limit-move-comprehensive**(skill-25 天梯 · skill-100 T+1 三口径)· **earnings-comprehensive**(skill-15 Recap · 触发 6)
- **本 cluster**:skill-60 执行路径(段 A 定了目标权重之后怎么卖到那儿)· skill-63 留仓 vs 清仓两案推演
- **skill-38 机会评估**:14 维对称(买入侧总分只映射机会等级,不出仓位)

## 工作流(Phase 1-5)

### Phase 1: 数据收集

#### Step 0: 计算盈亏现状(必跑)
- current_price = MCP get_realtime_data
- pnl_pct = (current_price - entry_price) / entry_price
- 标识场景:浮盈兑现 / 浮亏止损 / 题材退潮 / 治理黑天鹅 等

#### Step 1-4: D8.2 MCP 4 步必走
CHECK DATE → SEARCH LATEST → VERIFY DATE → CROSS-REFERENCE

#### Step 5: PG + 知识库
- 读口:`query_decisions(stock_code)`(同票上下文)(🔴 本系统分层胜率 / 历史先验不作判断依据 · DEC-272)+ `list_active_holdings` / `list_holding_theses`(论点 + kill 清单 + `realize_target`)
- 知识库:companies/<code>/dossier.md + industries/ + narrative-cases/(题材退潮案例)+ swing-pullback-cases/

### Phase 2: 14 维度卖出分析
按 S1-S14 评分细则逐项打分 · 每维度评分 + 数据来源 + Citations。

### Phase 3: 反方
庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;ad-hoc 对话里主分析与反方并排展开(不折叠),本方法自带的三条反方问题见上文。

### Phase 4: 综合输出
按 YAML 契约格式化输出 · 主分析+单路挑战默认完整展开。

### Phase 5: 决策档案输出
输出含 `decision_archive` YAML(供调用方决定如何持久化)。

## 输出格式(YAML 契约 + 反方并排)

```markdown
[Skill 59 · L1 实时 · L9 黄金窗口期距 X 分钟 · 14 维度卖出评分]

---
decision:
  skill: skill-59-sell-eval
  stock_code: "<示例代码>"
  stock_name: "<*ST 示例标的>"
  scenario: "持仓 7.97% · 浮盈 +28% · 想止盈"

  pnl_status:
    entry_price: 14.50
    current_price: 18.50
    pnl_pct: 27.6
    holding_days: 45

  action_type: reduce  # hold / reduce / clear(议案)
  target_position_pct: 5.6  # 目标权重议案(现仓 7.97% → 5.6% · 0=清仓 · 终态段 A)
  evidence_tag: valuation_excess  # 五选一 · 未到过 realize_target 所以不是 target_reached · 数据见 S1 / S5
  cycle_phase: early_markup  # 依据 ① 人气榜 >100 位 [PG:hot_rank_daily] ② 无连板 · 融资 5 日 −2% [PG:margin_detail_daily](示例)
  confidence: 6  # 1-10 整数 · 落库不上卡

  total_sell_score: 5.4  # 14 维度卖出加权综合(议案证据强度输入 · 越高下调越有据 · 不查表映射档位)

  sell_dimensions:
    S1_target_progress: 7  # 目标达成度(达 base 目标 70%)
    S2_stop_loss: 1        # 止损保护度(浮盈 · 不触发)
    S3_theme_decline: 4    # 题材退潮(卫星通信主升中)
    S4_financial_decline: 6 # 财务恶化(*ST 风险)
    S5_overvaluation: 5    # 估值过高(P/E 中位)
    S6_governance: 6       # 管理层(*ST 治理风险中)
    S7_competition: 4      # 竞争恶化
    S8_moat_decline: 4     # 护城河
    S9_technical: 3        # 技术(站稳均线)
    S10_capital_outflow: 5 # 资金离场(LHB 中性)
    S11_time_decay: 3      # 时间衰减(45 天 · 节奏正常)
    S12_inflection: 4      # 基本面拐点(摘帽预期未确认)
    S13_systemic: 5        # 系统性风险(大盘震荡)
    S14_portfolio: 4       # 组合读数(7.97% · 单股上限内 · 只显形)

  reasons:
    - "S1 止盈兑现度 7/10 · 浮盈 +28% · 已达 base target 70% [MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29]"
    - "S4 财务恶化 6/10 · *ST 主板风险 · 净利润亏损 [MCP:china-invest-query-intraday.query_financial_statements@2026-04-29]"
    - "S6 治理 6/10 · *ST 摘帽前财务洗澡概率 · 「35% 摘帽失败率」是印象数,待证"
    - "S3 题材退潮 4/10 · 卫星通信仍主升 · 暂不退潮 [KB:industries/]"
    - "[HIST:decisions.id=null] 暂无历史卖出对照 · 本次建立基线"

  target_sell_prices:
    bull: 28.50  # 摘帽 + 业绩超预期 · 不卖(维持目标权重)
    base: 22.00  # 摘帽 + 业绩中性 · 到价再下调目标权重(幅度按届时证据)
    bear: 16.00  # 摘帽失败 · 目标权重大幅下调 / 归零(evidence_tag=thesis_falsified)

  stop_loss_price: 15.50  # entry × 0.93(7% 浮亏触发)

  tail_risk_check:
    skill_38_thesis_status: "原 thesis 摘帽 + 业绩反转 仍成立"
    sell_fly_risk: medium  # low/medium/high · 防卖飞
    sell_fly_evidence: "卫星通信主升期 + 板块连板梯队仍连续 + 龙头未破位"

  stubborn_check:
    pnl_pct: 27.6
    stop_loss_threshold: -10
    stop_loss_triggered: false  # 浮盈中 · 不触发反死扛

  falsification: "若 *ST 摘帽公告在 5 月底前出 + 业绩超预期 (Q1 净利润 ≥0) + 主力资金 5 日净流入 >2 亿 + 卫星通信指数同期 >+5% → 反方论点成立 · 应该 hold(维持现仓目标权重) · 等待 base target 22 元达到再考虑进一步下调目标权重"

  citations:
    - "[MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29T10:30:00] 当前价 18.50 + 浮盈 +28%"
    - "[MCP:china-invest-query-intraday.query_financial_statements@2026-04-29] 2025Q4 净利润 -1200 万 · *ST 风险"
    - "[MCP:china-invest-china-market.get_lhb_detail@2026-04-29] LHB 30 天中性 · 资金不显著流出"
    - "[KB:industries/] 卫星通信 · 阶段 3 主升"
    - "[KB:companies/<示例代码>/profile.md:risk_factors] *ST 摘帽前财务洗澡风险"
    - "[HIST:decisions.id=null] 系统初期 · 无历史对照"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "2026-04-29T10:35:00+08:00"
    full_decision_yaml: <整段 decision YAML>
---

## 主分析(14 维度评分 + kill 核对 + cycle_phase)
[逐维评分 + 数据来源;kill 清单逐条命中 / 未命中 / 未核对]

## 反方(庭主会话的反向最强证据 · 防卖飞 / 反贪婪或反死扛 · 最强一条 disconfirming evidence)

## 修正(按反方调整评分 / reasons / confidence)

## 议案
**目标权重议案 5.6%(现仓 7.97% → 下调 · evidence_tag=valuation_excess · cycle_phase=early_markup)**(置信度 6/10 · 落库不上卡)
- 主证据:S1 达成度 7/10(达 base 目标 70%)· S4 / S6 治理证据 6/10
- 残仓等 base 22 / bull 28.50;到过 realize_target 当晚不上修
- 不全清(防卖飞)· 不死扛(kill 零命中则维持一句话)· 终态由段 A 或用户拍板落 record_decision
- 不替决策

---

### 卖方共识对照(估值类必含)
- 覆盖券商:N 家
- 2026 一致 EPS:X.XX 元
- 评级分布:买入 / 增持 / 持有
- 30 天评级跳变:N 上调 / M 下调
- forward PE = current / consensus_eps = X.X
- PE 消化年数:X 年
- 我们判断 vs 共识差异:[分析]
```


## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 读口:`query_decisions` / `list_active_holdings` / `list_holding_theses` / `query_daily_quotes` / `query_hot_rank` / `query_limit_list_daily` / `query_lhb_inst_detail`
- 知识库:companies/<code>/dossier.md + industries/ + trader-profiles/ + narrative-cases/ + swing-pullback-cases/ + data_freshness_windows.md + tenbagger-genesis/ + consensus-tracking/ + mental-models/
- 联动:devil-bias-comprehensive(研究层压测 / 对话 / 落地前自检的方法库 · DEC-316)+ position-health-comprehensive(skill-61 反死扛 / skill-62 反贪婪)

## 真投资规则锚点

- **防卖飞 + 防死扛双重逻辑**:卖飞(过早清仓 · 错过后续涨幅)和死扛(浮亏不止损 · 损失加深)是两大杀手 · 必须双向对冲
- **议案不是裁决**:本方法产目标权重议案 + `evidence_tag`(五选一)+ `cycle_phase`;卖出裁决在段 A(`daily_council` · 持仓明日剧本),盘中作战台执行官按剧本条款给卖出 / 减半 / 上移止损指令(止损只升不降 · DEC-283)
- **跟 skill-38 对称**:skill-38 买入评分 ≥8 → skill-59 卖出评分 ≤3 时持有 / skill-38 ≤3 + skill-59 ≥8 时清仓
- **资金博弈四阶段尾期识别**:狂热 → 真见顶减仓信号(对照 KB tenbagger-genesis 真见顶 case)
- **把研究优势转化为可度量的超额收益是主要职责(期望值机器 · 研究层不限周期 / 下注层 T≤ `BET_WINDOW_MAX_TD` · DEC-214)** · 北极星(吃透产业链 · lead-lag 找早期 · 动态估值十倍=尾部结果)驱动研究层 · 买点与卖点同为机会,答不出写 `unknown`(DEC-218 ⑨)· 卖出是真兑现盈利的唯一动作,卖飞与死扛同样严重(档案:sell 建议后 20 日标的仍涨 68%;hold 且 t5 <−10% 的 t20 胜率 15%)
- **Buffett 私信风格输出**:第一人称 + 数据穿插论据 + 反方自然融入 + 末尾置信度 + 证伪 1 行
- **散户 5 误区强制提示**:① 关注盈亏比 ≥2:1 ② 多重信号确认 ③ 设止损价 · 不主观干预 ④ 目标价 / 止损价同设 ⑤ 单股上限(风险预算口径 · 见 SYSTEM_NOW 第2节)
- **治理黑天鹅必排除 6 项**(S6 维度):实控人涉案 / 留置 / 高管违规 / 股份冻结 / 高比例质押 / 退市风险 → RED 项 = 最强离场证据并标 reason;YELLOW 项 = 警示 + 严格止损(AGENT_IDENTITY §5「红旗与治理」)
- **大宗交易反向解读**:大额折价 + 频繁出现 = 机构出货信号 · S10 加权
- **不识别个人状态**:永久不允许识别"累/情绪差/熬夜"等

