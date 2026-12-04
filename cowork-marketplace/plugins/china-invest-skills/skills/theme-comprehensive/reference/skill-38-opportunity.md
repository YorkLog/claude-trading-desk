# skill-38-opportunity · 原 standalone 入口 · DEC-218 第 6 批(2026-09-05)并入 `theme-comprehensive` reference

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 38 · 机会评估(单票 14 维 + A 股特色 4 维)

> 类型:决策类(判断材料供给 · 买入裁决权在裁决庭段 B)

## 一句话定位

> 对单只候选票做完整的买入机会评估:14 维度评分(+ A 股特色 4 维)· 三档目标价 · 十倍股案例(可选 · 研究层类比)· 真核 vs 妖股 · 主力周期段 `cycle_phase`,产出「值不值得买、谁来推、什么时候推」的判断材料。能不能买 = 在桌(方向内或主线上桌)∧ 本轮有点火 ∧ 红旗干净(三个机械事实 · DEC-300 A-4)∧ 段 ≠ `distribute`(段位必答不是闸 · DEC-287 E-1;距点火天数 / 离点火位是必答读数,不是条件 · DEC-298),由裁决庭段 B 裁;买多大 = 以损定仓(AGENT_IDENTITY §5)。本文不给目标权重、不给仓位数字、不武装腿。

## 它在系统里的位置

- **研判场**:每条研究链必答(主攻线挂的与 watch 都算)「方向内最强 1~2 只是谁」—— 本文 D5 / D6 / D-CN2 与 `skill-12` 的环节动量透镜是判「最强」的材料;没点火的研究票留在 `key_stocks` 等点火,不建议进庭。
- **裁决庭段 B**:候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗(D6) ∪ 强概念 · 大涨不封板(DEC-300);F0 行摆三个机械事实与 D0 读数,本文答「值不值得买 · 谁更好」;每票先答 `cycle_phase`(必答 · 不是买入闸 · 规则见 `phase.must_answer_not_gate`),RR 与保本胜率只印卡面(D7),不是闸不是排序键。
- **投研对话**(「这票该不该买」):按本文评估后如实报「机会等级 + `cycle_phase` + 兑现两问」,去向 = 进今晚研判场 / 裁决庭:方向内写 `append_direction_delta(delta_type='note', text='[adhoc] …')`,入池 `record_decision(action='watch_add')`,方向外只作新簇线索;不当场给买入结论,但要把机会说清楚(红旗态 / 所属方向 / 段 / 位置)。
- **去重**:启动覆盖(`company-fundamentals-comprehensive` 的 skill-13 reference)判「要不要纳入候选池观察」,本文判「现在是不是买点」,顺序 13 → 38;估值锚走 `valuation-comprehensive`,不自算;短线打板票(点火 ≤2 天、吃一板幅)的五维评分见 `limit-move-comprehensive` 的次日接力 reference,本 14 维不适用。

## 输入契约

- `stock_code`(必需):6 位股票代码 / sz.NNNNNN / NNNNNN.SZ 任意格式
- `scenario`(可选):触发场景描述(给上下文 · 不影响核心计算)

## 输出契约

- `opportunity_grade`:strong / medium / observe / reject(总分映射 · 见「总分 → 机会等级」· 供裁决庭「谁更好」排序参考,不是买入资格)
- `cycle_phase`:`accumulate` / `early_markup` / `distribute` / `unknown` + `cycle_phase_basis` ≥2 条读数(资金博弈四阶段 ↔ 段的映射见 `capital_battle_phase`;答不出写 `unknown`)
- `realize_basis`(`earnings_window` / `chain_leadlag` / `capital_accumulation` / `theme_ignition` 四选一)+ `realize_window_td`(交易日估计):谁来推、什么时候推;>窗口的论点是研究层资产,进方向图武装点火触发器,不许把 T 报小
- `total_score`:14 维度加权综合(0-10 · D8 不计入)
- `dimensions`:D1-D14 各 1-10 评分 + D-CN1-4
- `target_prices`:bull / base / bear 三档 + `entry_stop_target`(进场 / 止损 / 目标三价真实价格 · 止损经波动率下限 · 目标引方向图 target_price / 档案锚 / 自报 base_case,禁编造抬目标;RR 只印卡面)
- `redflag_status`:读证据包 F0 红旗列(hard / advisory / no_data 各怎么处理见 AGENT_IDENTITY §5);本文不复述红旗清单
- `tenbagger_cases_matched`(可选 · 研究层类比 · 立项 / 方向图时用;不进票级段位与买卖 · DEC-283 K4):KB 匹配案例(case_id + 5 因子相似条数 + 历史涨幅)
- `real_vs_zoo_judgment`:真核 vs 妖股 5 因子识别
- `capital_battle_phase`:资金博弈四阶段(机构吸筹 / 机构+游资 / 三方共识 / 散户接最后一棒)→ 映射本票 `cycle_phase`(1 = `accumulate` · 2 = `early_markup` · 3 = `early_markup`,拥挤读数照印、进仓位与止损 · 4 = 拥挤〔散户接最后一棒 · 进仓位与止损;定 `distribute` 仍须本线线状态派发确认 · DEC-253 P1 / DEC-312〕)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations` / `training_data_pct` / `decision_archive`(供调用方持久化)
- **不产**:`target_position_pct` / 仓位 % / executable 执行包 / 轨道 —— 仓位与腿归裁决庭与预案层。

## D8.2 · MCP 实时数据强制查(4 步必走)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  - mcp__china-invest-china-market__get_company_profile(<CODE>)            # 公司画像(D9-D11 用)
  - mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])  # 实时行情 + PE_TTM / 涨跌停精确价(D2 D7 D14 用)
  - mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=30)         # 30 天龙虎榜(D4 D6 用)
  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<CODE>], hours=168)   # 7 天新闻(D12 用)
  - mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=8)  # 8 季度财报(D9 D10 用)
  - mcp__china-invest-china-market__search_announcement(<CODE>, days=365)   # 365 天公告(D11 D12 用)
  - mcp__china-invest-china-market__get_consensus_eps(<CODE>)               # 卖方共识 EPS(D14 用)
  - mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)   # 90 天研报(D14 用)
  - mcp__china-invest-china-market__get_main_capital_flow(<CODE>)           # 主力资金流(D4 用 · 意图读数之一 · 单独不当确认 · DEC-312)
  - mcp__china-invest-external-markets__get_china_macro()                              # 大盘指数(D5 用)
  - mcp__china-invest-query-intraday__query_hot_rank / query_margin / query_chip_distribution / query_limit_list_daily   # cycle_phase 读数(人气 / 融资 / 户数与筹码 / 连板与炸板)

  # 治理黑天鹅必查(候选标的具备治理风险信号时):
  - mcp__china-invest-china-market__get_actual_controller(<CODE>)            # 实控人涉案 / 留置
  - mcp__china-invest-china-market__get_share_pledge_status(<CODE>)          # 股份冻结 / 高比例质押
  - mcp__china-invest-china-market__get_block_trade_history(<CODE>, days=90) # 大宗交易(组合信号 · 见 governance-risk-comprehensive 的实测)

Step 3: VERIFY THE DATE(数据时间戳必须最近 7 天内)

Step 4: CHECK CROSS-REFERENCE(LHB / 公告 / 新闻 三源交叉)
```

MCP 调用失败处理(软失败 · 不阻断):
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · 维度 <DX> 数据缺失 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许"用旧数据糊弄"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/companies/<CODE>/dossier.md`(只读)(公司档案)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业研究)
- `knowledge-base/trader-profiles/INDEX.md`(若 LHB 涉及游资)
- `knowledge-base/narrative-cases/<THEME>/`(若涉及历史叙事)
- `knowledge-base/data_freshness_windows.md`(L9 黄金窗口期警示)
- `knowledge-base/tenbagger-genesis/INDEX.md`(60+ 真十倍股案例 9 维度索引)
- `knowledge-base/consensus-tracking/<CODE>/history.md`(共识 EPS 周快照)
- `knowledge-base/mental-models/`(认知模型 · 反方互补)

**十倍股案例库(可选 · 研究层类比 · DEC-283 K4)**:60 个案例是季 / 年尺度的研究层资产,只在立项 / 方向图时作类比;票级段位与买卖按本票读数与本线线状态答,不从案例映射。要对照时:
1. 调 INDEX.md 维度 1+3+5+6 匹配最相似 3-5 真案例(行业 / 启动信号 / 涨幅 / 资金类型)
2. 真读案例 system-lessons.md + triggers.md
3. 真涨幅 5 因子(行业β / 公司α / 业绩弹性 / 资金共识 / 持续时长)只用于**排序与案例对照**,不输出倍数预测 —— 旧公式 `(sum/50)×30x` 已撤(中国卫星按它算 22.2x,真实 +180% = 1.8x)
4. 应用 INDEX 真核 vs 妖股 5 因子识别(业务真核度 / 业绩兑现率 / 启动期资金主导 / 大股东行为 / 持续性)
5. 应用 INDEX 资金博弈四阶段作类比背景(不映射票级 `cycle_phase`)
6. 输出对照报告:case-XXX/case-YYY/case-ZZZ · 候选股满足 N 条相似 · 真核 vs 妖股判定 · 资金博弈阶段(背景)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架(SWOT / 五力等理论)
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):
- 引用 'industry' / '主营业务' / '财务' 字段写投资论点前 · 必先调 MCP `get_company_profile` + `search_announcement(days=365)` 真核对最近 1 年真业务
- KB 仅辅助 · MCP 实时为权威

**知识库缺失处理**:
- 档案空 → 输出"⚠️ 知识库无 <X> 档案 · 本判断仅依靠公开数据 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许"假装有知识库"

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:`opportunity_grade` 四档之一 + `cycle_phase` 四态 + 兑现两问(`realize_basis` / `realize_window_td`)· 不允许"可能 / 也许 / 再看看";答不出「谁来推、什么时候推」如实 observe
2. **具体理由**:每条含数据 / 案例 / 历史,标明来自哪个维度
3. **证伪条件**:一句机器可判 · 量化关键词必含(如 "EPS 下调 ≥X%" / "评级降 ≥N 级" / "PE 消化 >N 年" / "股东户数回升 ≥X%" / "炸板率 >X%")
4. **本方法特有的反方问题**:D1 的三共振是不是只有题材一项在撑;D2 赔率的目标价是引来的还是编的;D6 龙头地位是不是「借光」;D7 / D-CN2 的散户热度是不是已经到派发段;D13 / D14 静态强动态弱(短炒标的)还是反过来(逆向价值标的);案例对照的 3 个 case 相似条数是不是凑的

## 14 维度评分细则

每个维度 1-10 评分 · 加权综合。

### D1 · 确定性(基本面 / 政策 / 题材 三共振)
- **评分锚点**:1=纯故事 / 5=有题材+短期催化 / 10=基本面+政策+题材三共振
- **数据**:基本面(财报)+ 政策(国务院/行业部委)+ 题材(narrative-cases)
- **权重**:13%

### D2 · 赔率(上行空间 / 下行风险)
- **评分锚点**:1=赔率 <1:1 / 5=赔率 2:1 / 10=赔率 ≥3:1
- **目标价**:bull / base / bear 三档(D14 估值给基础)
- **权重**:13%

### D3 · 时效(催化剂时点)
- **评分锚点**:1=远期(>3m)/ 5=近期(7d-3m)/ 10=立即(<7d · L9 黄金窗口期内)
- **数据**:公告 / 新闻 / 政策时点
- **权重**:8%

### D4 · 承载力(流动性 + 主力资金)
- **评分锚点**:1=流动性极差(日成交 <1 亿)/ 5=中等(5-20 亿)/ 10=极优(>50 亿)
- **数据**:日成交额 + LHB 主力资金 + 大单流入(大单流入是意图读数之一,和价格 · 筹码一起读,单独不定买卖 · DEC-312;LHB 席位属身份读数,另读前瞻校准表)
- **权重**:8%

### D5 · 板块(主线等级 A+/A/B)
- **评分锚点**:1=非主线(独立股)/ 5=B 级跟风 / 10=A+ 主线龙头方向
- **数据**:`knowledge-base/industries/<INDUSTRY>/profile.md` lifecycle_stage + 主线判定 + `query_active_directions`(在不在 active 方向内)
- **权重**:6%

### D6 · 龙头地位
- **评分锚点**:1=伪概念 / 5=强跟风(连板梯队第 2-3)/ 10=绝对龙头(连板第一 + 题材绑定)
- **数据**:`skill-10` 龙头识别 4 铁律 + 知识库 narrative-cases + 环节动量透镜(增量环节纯标的优先)
- **权重**:6%

### D7 · 散户情绪(雪球 / 股吧热度)
- **评分锚点**:1=极冷(无人讨论)/ 5=正常 / 10=极热(过度狂热 · 反向信号)
- **数据**:散户情绪数据(可选 · fallback "暂无情绪数据")
- **权重**:4%(注意:过热反向 · 评分 10 是拥挤读数之一 · 进仓位与止损 · 不定段)

### D8 · 板块仓位分布(组合侧读数 · 不计入总分)
- **评分锚点**:1=某板块高度集中 / 10=板块分布均衡有空间
- **数据**:`list_active_holdings` · 计算当前板块占比(主板/创业板/科创板/北交所 分布参考)
- **权重**:0(原 8% · 2026-09-05 改):建议侧只答「值不值得买、该买多大」,组合与时间只答「今天能不能装下」,两个答案并排出现,不许因「今天没位置」给建议侧打折(DEC-206 · AGENT_IDENTITY §2)。本维仍算,作为「今日可装下」那一列的参考提示,写进 reasons 不进总分。

### D9 · 财务质量(ROE / 利润率 / 现金流 / 资产负债率)
- **评分锚点**:
  - 1 = 财务造假风险 / ROE <5% / 现金流为负 / 负债率 >70%
  - 5 = ROE 10-15% / 利润率正 / 现金流正常 / 负债率 40-60%
  - 10 = ROE >20% / 利润率 >20% / 现金流 / 净利润 ≥1.0 / 负债率 <30%
- **4 子项**(每子项 1-10 · 取平均):
  - D9.1 · ROE(净资产收益率)· 近 3 年平均
  - D9.2 · 净利润率 · 近 4 季度平均
  - D9.3 · 现金流 / 净利润比 · 近 3 年平均
  - D9.4 · 资产负债率 · 最新季度
- **数据**:`mcp__china-invest-query-intraday__query_financial_statements` 最近 8 季度
- **权重**:6%
- **红警示**:D9 ≤ 3 触发"⚠️ 财务质量不达标 · 反方重点挑战"

### D10 · 资本结构(现金 / 负债 / 股权融资)
- **评分锚点**:
  - 1 = 极度依赖股权融资(频繁定增 / 配股 · 摊薄 EPS)/ 现金极少
  - 5 = 资本结构稳定 · 偶尔融资
  - 10 = 现金充裕(账面现金 / 总资产 >30%)+ 长期不融资 + 自由现金流强
- **4 子项**:
  - D10.1 · 账面现金 / 总资产 · 最新季度
  - D10.2 · 长期负债 / 净资产 · 最新季度
  - D10.3 · 历史定增 / 配股频次 · 最近 3 年
  - D10.4 · 自由现金流 / 净利润 · 近 3 年平均(读 `fcf` ÷ `net_profit` 各年 Q4 行 · 两列万元 · 年初至今累计;fcf 为空 = 缺数不是零)
- **数据**:`mcp__china-invest-query-intraday__query_financial_statements` + 公告(定增 / 配股 / 回购)
- **权重**:5%

### D11 · 管理层(控股结构 / 历史诚信 / 战略一致性)
- **评分锚点**:
  - 1 = 控股股东多次违规 / 战略反复无常 / 大股东减持频繁
  - 5 = 控股结构清晰 · 战略一致 · 偶有减持
  - 10 = 创始人长期持股 / 无违规历史 / 战略 5 年一致 / 高管增持
- **4 子项**:
  - D11.1 · 控股股东 / 实际控制人持股比例
  - D11.2 · 历史违规记录(证监会处罚 / ST 警示)· 5 年内
  - D11.3 · 战略一致性(主营业务 vs 5 年前)
  - D11.4 · 高管 / 大股东增减持 · 近 1 年
- **数据**:公告 + `knowledge-base/companies/<CODE>/dossier.md`(只读) 管理层段 + `company-fundamentals-comprehensive` 的管理层评估 reference
- **权重**:5%

### D12 · 催化剂(已知 / 待出 / 预期时点)
- **评分锚点**:
  - 1 = 无明确催化剂 / 仅靠题材热度
  - 5 = 1 个明确催化剂 + 时点模糊
  - 10 = 多个明确催化剂(财报 + 政策 + 行业事件)+ 时点清晰(<7d L9 黄金窗口期)
- **4 子项**:
  - D12.1 · 已知催化剂数量(财报 / 公告 / 政策 / 行业事件)
  - D12.2 · 待出催化剂(预期但未发生 · 时点模糊度)
  - D12.3 · 时点清晰度(<7d / 7-30d / >30d)
  - D12.4 · L9 黄金窗口期对照(对应 `knowledge-base/data_freshness_windows.md`)
- **数据**:公告(已知)+ 新闻 / 行业研报(待出)+ MCP `search_announcement` + `get_research_reports`
- **权重**:5%
- **与兑现两问的关系**:D12 的时点就是 `realize_window_td` 的来源;时点 >窗口 = 研究层论点,进方向图而不是报小

### D13 · Moat strength 护城河强度(Buffett 5 类经典框架)
- **评分锚点**(1-10 · 越高护城河越强):
  - 1 = 无护城河(纯竞争 · 价格战 · 业务可替代性高)
  - 5 = 中等护城河(1-2 类弱护城河)
  - 10 = 强护城河多类共振(3+ 类强护城河 · 10+ 年可持续 · Buffett 茅台 / 段永平 LV 类)
- **5 子项**(每子项 0-10 · 取最高 2 项平均 · 不是全 5 取均 · 因为护城河多数公司只在 1-2 类强):
  - D13.1 · **品牌**(brand)· Buffett 茅台 / 海天 / Coca-Cola / 段永平 LV / Apple
  - D13.2 · **网络效应**(network effect)· 平台型 · BAT / 美团 / 抖音 / Visa / Mastercard
  - D13.3 · **转换成本**(switching cost)· SAP / Salesforce / Oracle / 用友 / 金蝶 / 微信
  - D13.4 · **成本优势**(cost advantage)· Costco / Walmart / GEICO / 福耀玻璃(规模)/ 海螺水泥(资源)
  - D13.5 · **监管壁垒**(regulatory)· 中烟 / 中石油 / 中国移动 / 公用事业 / 银行(牌照)/ 中药保护品种
- **数据来源**:
  - `knowledge-base/companies/<CODE>/dossier.md`(只读) 护城河段(`profile.yaml` 的 `moat_score` / `moat_type` 已随档案家族退役;评分由 valuation-comprehensive skill-55 现算)
  - `knowledge-base/industries/<INDUSTRY>/industry_moat_template.md`(行业 moat 框架)
  - 训练数据 fallback(Buffett 5 类经典框架 · L8 红线 <10%)
- **权重**:6%
- **红警示**:D13 ≤ 3 触发"⚠️ 无护城河 · 不适合长期持有 · 仅短期催化剂逻辑可玩 · 反方重点挑战"

**跟其他维度的互补**:
- D9 财务质量 = **当前**财务状况(ROE 现金流 负债)· **静态**
- D10 资本结构 = **当前**资本健康度(融资 现金 自由现金流)· **静态**
- D11 管理层 = **当前**人(谁在掌舵)· **变化中**
- **D13 Moat = 长期护城河可持续性**(为什么过去 10 年赚钱 · 未来 10 年还赚钱)· **动态/可持续**

→ D9-D11 静态强 + D13 动态弱 = 高确定性短期 + 长期堪忧(短炒标的)
→ D9-D11 静态弱 + D13 动态强 = 短期阵痛 + 长期可持续(逆向价值标的 · Buffett 风格)
→ D9-D11 + D13 全强 = 顶级标的(Buffett "wonderful businesses at fair prices")

### D14 · Intrinsic Value 内在价值 + Margin of Safety
- **评分锚点**(1-10 · 越高安全边际越大):
  - 1-3 = 当前价 ≥ IV 中枢(高估)· margin_of_safety_pct < 0
  - 4-5 = 当前价 = IV 中枢 ±10%(合理)· margin_of_safety_pct -10% ~ +10%
  - 6-7 = 当前价 < IV 中枢 10-30%(中度低估)· margin_of_safety_pct 10-30%
  - 8-10 = 当前价 < IV 中枢 ≥30%(显著低估)· margin_of_safety_pct ≥ 30%

- **IV 计算**(三方法加权 · 走 `valuation-comprehensive` cluster:comps skill-16 / dcf skill-17 / sum-of-parts skill-18):
```python
# 一次 valuation-comprehensive 调用 → comps(skill-16)/ dcf(skill-17)/ sop(skill-18) 三方法估值中枢
IV_comps = ...   # comps 中枢
IV_dcf = ...     # dcf 中枢
if has_multi_business:
    IV_sop = ...  # sop 中枢(多业务才算)

# 加权 IV(单业务 SOP 权重归 0)
if has_multi_business and sop_applicability == "high":
    IV = 0.4 * IV_comps + 0.4 * IV_dcf + 0.2 * IV_sop
elif has_multi_business and sop_applicability == "medium":
    IV = 0.42 * IV_comps + 0.43 * IV_dcf + 0.15 * IV_sop
else:  # 单业务
    IV = 0.5 * IV_comps + 0.5 * IV_dcf

margin_of_safety_pct = (IV - current_price) / IV
```

- **权重**:7%
- **红警示**:D14 ≤ 3 触发"⚠️ 当前价高估 · margin_of_safety_pct < 0"
- **特别说明**:DCF applicability=low(成长股早期 / 周期股 / 亏损公司)时 D14 置信度自动降一档 · 显式标"D14 confidence=low · 估值方法 fit 度差"

## 维度加权综合

```
总分 = (D1*0.13 + D2*0.13 + D3*0.08 + D4*0.08 + D5*0.06 + D6*0.06 + D7*0.04
       + D9*0.06 + D10*0.05 + D11*0.05 + D12*0.05 + D13*0.06 + D14*0.07) ÷ 0.92
(D8 组合侧读数不计入;各维相对权重不变,÷0.92 把权重和回归 1.00 · 满分自检:全维 10 分 → 总分 = 10.0)
```

**总分 → 机会等级**(供裁决庭段 B「谁更好」排序参考 · 不是买入资格 · 不映射任何仓位档):

- ≥8.0 + D13≥5(护城河中等以上)+ D14≥5(估值不显著高估)→ `strong`
- 7.0-7.9 + D14≥4 → `medium`
- 5.0-6.9 → `observe`(进方向图 / 观察腿 · 写清缺哪一项)· 3.0-4.9 → `observe`(不入池 · 写 skip 理由)· <3.0 → `reject`
- D14≤3 / D13≤3 → **等级强制降一档**(高估不给强机会 / 无护城河不当长线;降档理由写 risk_flags,不写"降 conf")
- **点火票口径**(本轮点火 · 距点火天数是必答读数 · 吃结构与催化时点、不吃十年护城河):D13 / D14 权重减半计入总分,D13≤3 / D14≤3 不强制降档,改输出警示行;点火本身是买点的来源,不是加分项 —— 已 2 板以上不新开、上午封板优先、强封单次日还能买 = 逆向选择(裁决庭 spec 的证据数字,别当阈值抄)
- **等级之外的必答**:`cycle_phase` 与兑现两问;`strong` 但段 `distribute`(本线派发确认)⇒ 动作按段位规则(AGENT_IDENTITY §2);`strong` 但答不出「谁来推」= observe;达标却缩手要附什么见反向证据门(AGENT_IDENTITY §2)

## 14 维度 D1-D14 完整版 + 中国 A 股特色加权

> 基础:大白马标杆 D1-D13 真用案例 + 中国 A 股特色补全 LHB / 题材 4 阶段 / 集合竞价
> ⚠️ **持仓真案例已迁 KB**(防 in-context 偏好微调污染)· 详见 `knowledge-base/user_personal_decisions/<code>_<name>/<YYYY_MM_DD>_*.md`

### C1-C14 大白马通用检查单模板(详见 KB 真案例 · ⚠️ 与 D1-D14 评分维度不同命名空间)

大白马标杆是 14 项检查单的通用模板 · 综合评分 9.0/10 = ⭐⭐⭐⭐⭐ P0 候选池(估值修复期 P0 / 现状偏贵 P1)。

| 检查项 | 真案例锚点 | 评分锚点 |
|---|---|---|
| **C1 确定性** | 长品牌历史 + 高 ROIC + 现金牛 | 9-10 |
| **C2 行业景气** | 成熟期 + 集中度提升 | 7-8 |
| **C3 时效** | 季节性 + 消费复苏 | 6-8 |
| **C4 承载力** | 机构主流持仓 + 外资核心(北向 daily 流向退役) | 8-9 |
| **C5 板块联动** | 行业龙头 + 板块共振 | 7-8 |
| **C6 龙头地位** | 4 项铁律全满足(市值龙头 + 资金集中 + 题材绑定 + 品牌)| 9-10 |
| **C7 安全边际** | DCF + Comps + SOP 三方法 + IV 区间 | 6-8(看时点)|
| **C8 板块分布参考** | 组合侧读数 · 不硬约束 | 8 |
| **C9 卖出条件清晰** | 3 类卖出(估值高 / 业绩雷 / 题材见顶)| 8-9 |
| **C10 仓位纪律** | 以损定仓(AGENT_IDENTITY §5)+ Stress test | 8-9 |
| **C11 反偷懒五件套** | 五件套内容门齐(见文件顶部注)| 9-10 |
| **C12 催化剂** | 季节性 + 提价 + 政策(中字头 + 国资改革) | 7-8 |
| **C13 护城河 5 类** | 品牌(10)+ 渠道(10)+ 规模(8)+ 监管(8)+ 成本(7)= 全 5 类齐全 | 9-10 |
| **C14 估值 IV** | DCF + Comps + SOP 三方法 + 安全边际 -10% 至 -20% | 6-8(看时点)|

**检查单锚点说明**:上表原用 D1-D14 编号,与上方评分细则的 D1-D14 是**两套不同含义**(旧表 D7=安全边际/D9=卖出条件/D10=仓位/D11=五件套 ≠ 评分维度 D7=散户情绪/D9=财务质量/D10=资本结构/D11=管理层)—— 先改标 R1-R14(DEC-158 A6),2026-09-05 再改 **C1-C14**(R 系列与已退役的 R4 漏斗撞名)。上表仅为大白马真案例的检查单锚点(参考基准 · **非第二套映射**)· 评分与机会等级映射唯一权威 = D1-D14 评分细则 + 上方「总分 → 机会等级」。

**真核教训通用**:
- 大白马标杆是 14 维度全 ≥7 的极少数标的
- D1+D6+D11+D13 全 10 = 真核绝对龙头特征
- D7+D14 估值偏贵 = 决策类强制降一档

**真案例引用**:具体 600519 茅台 14 维度 D1-D14 真案例完整数据(综合 9.0/10 + 各维度真分值)详见 KB `knowledge-base/user_personal_decisions/600519_maotai/2026_05_09_skill_58_dispatch_test.md`

### 中国 A 股特色加权 4 大维度(D1-D14 之外)

A 股决策类 Skill 38 在传统 D1-D14 之外 · **必加 4 中国特色加权维度**:

#### A 股特色 D-CN1 · LHB 接力质量(权重 0.05)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 9-10 | 6 头部游资 ≥3 席 + 头部进散户出 + 4 模式连续接力 | 真接力质量(`hot-money-comprehensive` 联动) |
| 7-8 | 头部游资 1-2 席 + 模式 2 抱团 | 中等接力 |
| 4-6 | 普通营业部主导 + 模式 3 接力断档 | 弱接力 |
| 1-3 | 量化指数席位群聚 + 模式 4 高位弃流 / 假抱团 | 反向警示(游资席位是本票资金意图读数,和本线状态、次日承接一起读 · DEC-312) |

#### A 股特色 D-CN2 · 题材生命周期阶段(权重 0.10)

题材阶段是**线**的读数;下表「真核含义」列是线 → 票的默认段位,只是背景(依据句写明来源线与日期 · 用本票读数确认或推翻 · DEC-313)。

| 评分 | 阶段 | 真核含义 |
|---|---|---|
| 9-10 | 阶段 1-2 萌芽 / 试探(`skill-9` 联动) | 线还没起 / 刚启动:没点火的研究票挂观察腿等点火,点火后线启动 ⇒ 票级默认 `early_markup`(资金博弈阶段 1-2) |
| 7-8 | 阶段 3 共识 | 线发酵 ⇒ 票级默认 `early_markup` · 庭段 B 候选 |
| 4-6 | 阶段 4 狂热 | ⚠️ 线高潮 / 分歧 ⇒ 票级默认 `unknown`(散户大量入场 · 拥挤读数进仓位与止损 · 派发看本线线状态 · DEC-312) |
| 1-3 | 阶段 5-6 退潮 / 死亡 | ⚫ 线退潮(只印读数);本线派发确认(段与动作见 `phase.line_state`) |

#### A 股特色 D-CN3 · 集合竞价 + 尾盘微观(权重 0.05)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 9-10 | 竞价冻结末段 撤单率 <5% + 收盘前 10 分钟尾盘大单买入 | 真主力(`microstructure-comprehensive` 联动) |
| 7-8 | 中性微观(撤单率 5-15%)| 中等 |
| 4-6 | 撤单率 15-30% | 警惕 |
| 1-3 | 撤单率 >30% / 何某某式封涨停 | ⚫ 反向警示 |

#### A 股特色 D-CN4 · 治理黑天鹅(权重 0.10)

| 评分 | 阈值 | 真核含义 |
|---|---|---|
| 9-10 | 0/4 类命中(`governance-risk-comprehensive` 联动) | 治理清白 |
| 7-8 | 1/4 类轻警示 | 中性偏弱 |
| 4-6 | 2/4 类警示 | 警示 |
| 1-3 | 3+/4 类命中(实控人 / 质押 / 财务造假 / 突发停牌) | ⚫ 强反向(走不掉类硬旗命中由机器拦 · 其余是第 ⑤ 行必答 · AGENT_IDENTITY §5「红旗与治理」) |

### 修正后的 14 + 4 维度综合公式

```
传统 D1-D14 综合(70% 权重 · D8 不计)+ 中国特色 D-CN1 + D-CN2 + D-CN3 + D-CN4(30% 权重)

总分 = 0.70 × Σ(D1-D14 加权 ÷ 0.92) + (D-CN1×0.05 + D-CN2×0.10 + D-CN3×0.05 + D-CN4×0.10)

⚠️ 算术订正(2026-08-19 审计 A7):D-CN 内层权重 0.05+0.10+0.05+0.10=0.30 已是块权,
旧公式再外乘 0.30 = 双重折价(D-CN 块满分只贡献 0.9 ⇒ 全维满分总分 7.9 < 8.0,
「≥8.0 → strong」结构性不可达 = 算术怯懦)。
满分自检:全维 10 分 → 总分 = 0.70×10 + 10×0.30 = 10.0(必须恰为 10 · 算不出 10 = 公式抄错)

强制降档(中国特色 · 作用于机会等级并写 risk_flags · 不写"降 conf X"):
- D-CN1 ≤3(假抱团 / 假接力)→ 等级强制降一档
- D-CN2 ≤3(题材退潮 · 线退潮只印读数)→ 本线派发确认(段与动作见 `phase.line_state`);未到派发确认 ⇒ 写 risk_flags 交庭裁(DEC-312)
- D-CN3 ≤3(诱多 / 何某某式)→ 等级强制降两档
- D-CN4 ≤3(治理黑天鹅)→ 最强反向读数:落在走不掉类(立案 · 退市 / ST · 审计意见无法表示或否定)的由硬旗拦买入(`redflag.hard_no_bet`),其余写进第 ⑤ 行
```

## 中国 A 股 D14 估值 IV 三方法加权细化

A 股估值需考虑中国特色:

### IV_Comps(同业可比)

```
target_pe_industry × consensus_eps = IV_comps
target_pe_industry = 行业 PE 历史 30%-50% 分位(中性偏便宜)
margin_of_safety_comps_pct = (IV_comps - current_price) / current_price × 100
```

### IV_DCF(中国特色调整)

```
WACC = 国债收益率(2-3%)+ 股权风险溢价(中国特色 4-6%)= 6-9%
g(永续增长率) = 行业景气 + 政策支持 + 国产替代度调整
FCFF 5 年预测(中国特色) → 终值(20% 加权)
```

### IV_SOP(分部估值 · A 股控股折扣)

```
多业务公司分部估值(每 segment Comps 或 DCF)+ 总和 + 控股折扣(A 股惯例 -10%)
```

### 三方法加权

```
IV_blended = IV_comps × 0.4 + IV_dcf × 0.4 + IV_sop × 0.2

D14 安全边际%:
- ≥+30%(已便宜) → 9-10
- +10% 至 +30%(便宜) → 7-8
- ±10%(合理) → 5-6
- -10% 至 -30%(偏贵) → 3-4
- <-30%(过贵) → 1-2
```

## 跟其他方法联动

- **反方**:庭主会话自写反向最强证据(DEC-316 · 最强反方 / 最强加强证据各写到读数说完 + 叙事有无订单 / 产能 / 报表支撑);本文不复述
- **启动覆盖**:`company-fundamentals-comprehensive`(skill-13 · 14 维度 D1-D13 真案例 · 顺序 13 → 38)
- **十倍股**:`small-cap-tenbagger`(skill-7 · 资金博弈 4 阶段 + 真核 vs 妖股 5 因子)
- **龙虎榜**:`hot-money-comprehensive`(skill-11 · 6 头部游资 + 4 模式 · 席位是本票资金意图读数 · DEC-312)
- **题材阶段 / 龙头**:本 cluster `skill-9` / `skill-10` / `skill-12`(环节动量透镜)
- **微观结构**:`microstructure-comprehensive`(集合竞价 + 尾盘)
- **治理黑天鹅**:`governance-risk-comprehensive`(skill-42 · 治理黑天鹅 4 类 + 大宗交易组合信号)
- **估值**:`valuation-comprehensive`(D14 三方法)

## 工作流(Phase 1-4)

### Phase 1: 数据收集

#### Step 0(可选 · 研究层类比):KB 十倍案例
```
Read knowledge-base/tenbagger-genesis/INDEX.md
```
读 60+ 真十倍股案例 9 维度索引 + 跨案例规律 + 真核 vs 妖股 5 因子识别 + 资金博弈四阶段切换识别。

#### Step 1-4: D8.2 MCP 4 步必走
CHECK DATE → SEARCH LATEST → VERIFY DATE → CROSS-REFERENCE

#### Step 5(可选 · 研究层类比 · 不进段位与买卖):KB 案例对照
```
Glob knowledge-base/tenbagger-genesis/case-*
Read knowledge-base/tenbagger-genesis/case-XXX-<相似最高>/system-lessons.md
Read knowledge-base/tenbagger-genesis/case-YYY-<相似次高>/triggers.md
Read knowledge-base/tenbagger-genesis/case-ZZZ-<第三相似>/system-lessons.md
```

#### Step 6: PG 读口 + 知识库
- PG 读口:`query_decisions`(同票历史判断)/ `list_active_holdings`(D8 组合侧)/ `list_candidate_pool` / `query_active_directions`(在不在方向内)
- 知识库 grep:companies/ + industries/ + trader-profiles/ + narrative-cases/

### Phase 2: 14 + 4 维度分析
按 D1-D14 与 D-CN1-4 评分细则逐项打分 · 输出每维度评分 + 数据来源 + Citations;同时答 `cycle_phase`(资金博弈四阶段 + 拥挤读数 ≥2 条)。

### Phase 3: 反方
庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;对话场景至少自问本文「本方法的判断字段与反方问题」第 4 条。

### Phase 4: 综合输出 + 决策档案
按 YAML 契约格式化输出 · 主分析与反方并排展开 · 输出含 `decision_archive` YAML(供调用方决定如何持久化)。

## 输出格式(YAML 契约)

```markdown
[Skill 38 · L1 实时 · L9 黄金窗口期距 X 分钟 · 14 + 4 维度评分]

---
decision:
  skill: skill-38-opportunity
  stock_code: "<示例代码>"
  stock_name: "<示例标的 · MCP 真核>"
  scenario: "方向内点火榜候选 · 裁决庭段 B"

  opportunity_grade: medium          # strong / medium / observe / reject
  cycle_phase: early_markup          # accumulate / early_markup / distribute / unknown
  cycle_phase_basis:
    - "人气榜第 41 位(未进前 20)[PG:hot_rank_daily@<日期>]"
    - "融资余额 5 日 +3%(60 日分位 38%)[PG:margin_detail_daily@<日期>]"
    - "距点火 2 个交易日 · 首板 · 炸板 0 次 [PG:limit_list_daily@<日期>]"
  realize_basis: theme_ignition
  realize_window_td: 5               # 交易日 · 谁来推:板块共振 + 龙头 2 板;什么时候推:5 td 内

  total_score: 7.4                   # 14 维(D8 不计)+ A 股 4 维
  dimensions:
    D1_certainty: 7
    D2_odds: 7
    D3_timing: 9
    D4_capacity: 6
    D5_sector: 8                     # 在 active 方向内 · 方向与所在线关系 = 共振(线发酵)
    D6_leader: 7                     # 增量环节纯标的 · 4 铁律 7/6/7/8
    D7_sentiment: 5
    D8_position: 6                   # 组合侧读数 · 不计总分 · 写进「今日可装下」提示
    D9_quality: 6
    D10_capital: 6
    D11_management: 7
    D12_catalyst: 8
    D13_moat: 4                      # 点火票口径:权重减半 · 不强制降档 · 输出警示行
    D14_safety_margin: 5
    D_CN1_lhb: 7
    D_CN2_lifecycle: 8
    D_CN3_micro: 7
    D_CN4_governance: 9

  target_prices:
    bull: 28.50
    base: 26.50                      # 目标源:方向图 target_price → 档案锚 → 自报 base_case
    bear: 22.00
  entry_stop_target: {entry: 24.30, stop: 22.90, target: 26.50}   # 三价真实价格 · RR 只印卡面(D7)

  redflag_status: "F0 红旗列:hard 无 · advisory 1(质押 38% · 已答:非平仓风险,附公告)"

  tenbagger_cases_matched:          # 可选 · 研究层类比(立项 / 方向图用 · 不进段位与买卖 · DEC-283 K4)
    - {case_id: "case-XXX-NNNNNN-名称-题材", similarity_count: 4, historical_multiplier: "X.Yx", key_lesson: "对应 case-XXX/system-lessons.md 关键启示"}
    - {case_id: "case-YYY-...", similarity_count: 3, historical_multiplier: "X.Yx", key_lesson: "..."}
    - {case_id: "case-ZZZ-...", similarity_count: 3, historical_multiplier: "X.Yx", key_lesson: "..."}
  real_vs_zoo_judgment:
    business_real_pct: 80            # 0-100% 业务真核度
    earnings_realized_pct: 60        # 0-100% 业绩兑现率
    institution_led_at_start: true   # 启动期机构主导
    insider_no_sell: true            # 启动前 90 天无减持
    judgment: "真核"
  capital_battle_phase:
    phase: "阶段 2 机构+游资"
    evidence: "股东户数连续两季下降 + 首板日游资席位 2 席 + 机构席位 1 席"
    maps_to: early_markup

  reasons:
    - "D12 催化剂 8/10 · 行业事件 3 个交易日后落地 + 龙头 2 板 [MCP:china-invest-china-market.search_announcement@<日期>]"
    - "D5 / D6 · 在 active 方向 <direction_key> 内且为增量环节纯标的(相关收入占比 72% [PG:main_business_segment@<日期>])"
    - "D9 财务质量 6/10 · ROE 12% / OCF 净利比 1.1 [PG:financial_statements@<报告期>]"
    - "D13 护城河 4/10 · 点火票口径减半计入 · 警示:不当长线 [KB:companies/<CODE>/dossier.md:护城河]"
    - "[HIST:decisions.id=N] 同票 180 日内 1 次 observe · t20 +6%"

  falsification: "若 3 个交易日内出现:① 炸板率 ≥50% 或首板被打开 + ② 人气榜进前 10 且融资 5 日 +15% + ③ 板块涨停股从 ≥10 降到 <5 + ④ 股东户数趋势回升 → 拥挤 / 卖出读数转强(段写 distribute 只认本线线状态)· 机会等级降 observe · 已挂观察腿撤"

  citations:
    - "[MCP:china-invest-china-market.get_company_profile@<时点>]"
    - "[PG:financial_statements@<报告期>]"
    - "[KB:companies/<CODE>/dossier.md:护城河]"
    - "[KB:industries/<INDUSTRY>/profile.md:lifecycle_stage]"
    - "[WS:<域名>@<日期>]"
    - "[HIST:decisions.id=N]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "<ISO8601>"
    full_decision_yaml: <整段 decision YAML>
---

## 主分析(本 Skill 14 + 4 维度)
[逐维评分 + 数据来源 + cycle_phase 依据]

## 反方(庭主会话的反向最强证据 · 或对话场景自问第 4 条)
[最强反方 · 最强加强(各写到读数说完)· 叙事有无订单 / 产能 / 报表支撑]

## 综合判断
机会等级 **medium** · `cycle_phase` **early_markup** · 兑现两问 theme_ignition / 5 td
- 值不值得买:值得(D12 + D5/D6 + 案例 4 条相似);谁更好:方向内最强票对照 skill-10 4 铁律
- 能不能买 / 买多大:裁决庭段 B 按三个机械事实与以损定仓裁;本文不给权重
- 不替决策

---

### 卖方共识对照(估值类必含)

- 覆盖券商:N 家(头部 12 家:中信/中金/招商/...)
- 2026 一致 EPS:X.XX 元(min Y / max Z · 行业均值 W)
- 评级分布:买入 X 家 / 增持 Y / 持有 Z / 减持 0 / 卖出 0
- 30 天评级跳变:N 上调 / M 下调
- forward PE = 当前价 / 共识 EPS = X.X(vs 行业 Y.Y)
- PE 消化年数(target_pe=30):X 年(已便宜 / 便宜 / 合理 / 偏贵 / 过贵)
- D14 安全边际%:(target_pe × consensus_eps - current_price) / current_price × 100 = +X%
- 我们判断 vs 共识差异:[这里写分析]
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 读口:`query_decisions` / `query_financial_statements` / `query_hot_rank` / `query_margin` / `query_chip_distribution` / `query_limit_list_daily` / `query_active_directions` / `list_active_holdings` / `list_candidate_pool`
- 知识库:companies/ + industries/ + trader-profiles/ + narrative-cases/ + data_freshness_windows.md + tenbagger-genesis/ + consensus-tracking/ + mental-models/
- 反方:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`

## 真投资规则锚点

- **北极星**:吃透产业链 · lead-lag 找早期 · 动态估值十倍 = 尾部结果;载体不静默(任何判断都推 · 不按置信度截断)· 判断不硬凑(答不出写 `unknown` · DEC-218 ⑨)
- **段与动作一致**:<!-- rule:phase.must_answer_not_gate -->段位(主力周期哪一段)是必答判断,不是买入闸:自己答了 `distribute` 的票不新买(自洽核 · 对象的派发确认另是默认拦、先改判再买 · `gates.default_block_overridable`);`unknown` 必附 `unknown_kind` + `unknown_resolver`,`accumulate` 下注须写清为什么现在就是买点(≥2 条读数)。 庭对候选票的观察 / 否与票卡判断栏不答段位(DEC-327 A-3);执行官每笔买入(五行第 ② 行 `stock.cycle_phase` · `desk.buy_five_lines`)、持仓法庭每仓照旧必答。<!-- /rule:phase.must_answer_not_gate --> 持仓侧派发确认必出终态(段 A)
- **治理黑天鹅必排除 6 项**:实控人涉案 / 留置 / 高管违规 / 股份冻结 / 高比例质押 / 退市风险 / 重大违法违规 → 候选标的具备其中 1 项 = Top 1 排除(证据走 `governance-risk-comprehensive`)
- **大宗交易是组合信号**:折价深度 × 频率 × 接盘方 × 同期减持 / 回购一起读;身份与折价单看在 5 日尺度无方向差(governance-risk 的 PG 实测),不当利好也不单独当出货铁证
- **目标价不编**:方向图 target_price → 档案锚 → 自报 base_case,缺目标价不是落选理由(点火票默认一个板幅,方向票默认方向图内十天可达位)
