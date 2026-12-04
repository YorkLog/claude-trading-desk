> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `sentiment-style-comprehensive`(入口已降 reference · 留档)迁来,现住 `quant-regime-comprehensive`;读法入口见本簇 SKILL.md 方法表。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 69 · 风格切换决策

> 类型:判断材料(风格与大小盘是方向层的背景读数 · 不出仓位、不出减加)

## 一句话定位

> 4 风格切换识别(成长 / 价值 / 动量 / 防御)+ 大盘 vs 小盘市值偏好 + 5 切换信号 + 5 阶段切换识别 + 持仓风格暴露读数。产出给研判场(哪类方向更可能被市场承接 · 定主攻线〔缝合主线 0~3 · 研究方向作纵深 · DEC-289 P2〕的背景)与周会;regime / 风格是显示标签不是闸(DEC-212 §1.5 · 顺势账的预算表另归环境档 · 见规则 `env.gear_system_new_only` · DEC-283 R1),仓位 = 以损定仓(AGENT_IDENTITY §5),本方法不出 rebalance 减加。

## 输入契约

- `current_holdings_style`(可选 · MCP 自动算):当前持仓 4 风格 + 大小盘占比
- `evaluation_window`(可选 · 默认 30d):评估窗口期(7d / 30d / 90d)
- `scenario`(可选):触发场景(美联储利率变化 / 大盘破位 / 主线切换)

## 输出契约

- `style_signal`:强成长 / 偏成长 / 中性 / 偏价值 / 强价值(方向级判断 · 不出仓位动作;旧 `style_switch_action` rotate_* / mixed_rebalance 动作枚举已废,见「风格信号的去向」)
- `confidence`:1-10 整数(落库不上卡)
- `current_style_breakdown`:当前 4 风格 + 大小盘占比
- `style_drift_pct`:风格漂移度(对照上期)
- `switch_signals_5`:5 切换信号触发清单
- `switch_phase`:5 阶段切换识别(萌芽 / 加速 / 主升 / 顶峰 / 反转)
- `cap_size_preference`:大盘 vs 小盘偏好(具体哪类)
- `style_exposure_reading`:持仓风格暴露(4 风格 + 大小盘占比 · 只显形,不出减 / 加)
- `direction_implication`:对研判场定主攻线的背景含义(哪类方向 / 载体更可能被承接 · 一句 · 主攻 = 缝合主线 · DEC-289 P2)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML

## 4 风格定义 + 代表板块

### 风格 1 · 成长(Growth)
- **定义**:营收 / 利润高增速(>20%)+ 业绩弹性大 + 通常估值偏高
- **代表板块**:创业板 + 科创板龙头 / AI 算力 / 新能源车整车 / 创新药 / 人形机器人 / SaaS / 消费电子龙头
- **代表指数**:创业板指 / 科创 50 / 中证成长 / 大盘成长
- **适合阶段**:大盘强 / 美联储降息 / 科技周期上行

### 风格 2 · 价值(Value)
- **定义**:低 PE / PB / 高股息率 + 业绩稳定 + 通常估值偏低
- **代表板块**:银行 / 高股息(电力 / 公路 / 港口)/ 周期(煤炭 / 钢铁)/ 中特估
- **代表指数**:中证红利 / 沪深 300 价值 / 上证 50 / 大盘价值
- **适合阶段**:大盘弱 / 美联储加息 / 通胀走高 / 政策驱动(中特估)

### 风格 3 · 动量(Momentum)
- **定义**:近期涨幅居前 + 趋势主升 + 量价配合
- **代表板块**:阶段性主升题材龙头(随主线变化)
- **代表指数**:中证 1000(小盘成长动量)/ 创业板指(成长动量)
- **适合阶段**:主线明确期 / 题材狂热期

### 风格 4 · 防御(Defensive)
- **定义**:必需消费 / 公用事业 / 高股息 + 低 beta + 抗跌
- **代表板块**:必需消费(食品饮料龙头 / 医药龙头)/ 公用事业(电力 / 水务)/ 高股息(国有银行)
- **代表指数**:消费指数 / 中证红利 / 防御板块
- **适合阶段**:大盘震荡 / 大盘下行 / 黑天鹅事件 / 经济衰退预期

## 大盘 vs 小盘市值偏好

| 偏好 | 流通市值 | 代表 | 适合阶段 |
|---|---|---|---|
| **超大盘** | >2000 亿 | 茅台 / 工行 / 长江电力 / 中石油 | 防御 + 价值期 |
| **大盘** | 500-2000 亿 | 比亚迪 / 宁德时代 / 招行 / 美的 | 平衡期 |
| **中盘** | 100-500 亿 | 中型龙头 + 二线 | 成长期 |
| **小盘** | 50-200 亿 | 小盘龙头 + 题材股 | 流动性宽松期 + 题材狂热期(2014-2015 / 2024+) |
| **微盘** | <50 亿 | 北交所 + 微盘 | 风险高 · 仅小仓位 |

## 5 切换信号(任 3+ 命中 = 切换信号强)

> 🔴 **读法先于信号(2026-10-04 回测 · DEC-270 ⑤ · `docs/audits/evidence/2026-10-04-intraday-style/`)**:2024-01 ~ 2026-09 把量能 / 趋势广度 /
> 赚钱效应 / 资金 / 风格 / 估值 16 个读数对后 20 日的大盘、大小盘、科技相对收益逐一测,**没有一个稳定**(最高 |t| 1.75 < 2 · 约 30 个独立窗)。
> ⇒ 「几个信号命中」是**对当下环境的描述,不是对后 20 日风格的预测**;要回答「现在哪类打法更好做」,读证据包「市场全景页」
> (`query_intraday(task_id='market_panorama_daily')`)里的「当前档位下各打法的表现」—— 每格并印全史与近 120 个交易日,
> 两组方向相反 = 环境在变,以近期为准;这层关系本身也会翻(龙头 5 日四段自相关 +0.26 / +0.28 / +0.04 / −0.18),它是背景不是开关。

1. **大盘趋势**(强 → 进攻成长 / 弱 → 防御价值)
   - 上证 / 沪深 300 60 日均线方向
   - 南向资金·两融 5 日累计(连续流入 → 价值 / 流出 → 成长 / 防御 · 北向 daily 退役·跨境看南向)

2. **美联储利率**(降息 → 成长 + 小盘 / 加息 → 价值 + 大盘)
   - DFF(联邦基金利率)趋势
   - DGS10(10 年期美债收益率)
   - VIXCLS(VIX 恐慌指数)

3. **风格指数 5/20 日均线**(穿越触发)
   - 成长 vs 价值:库里**没有**中证成长 / 中证价值指数(`benchmark_quotes` 只有上证 / 上证 50 / 沪深 300 / 中证 500 / 1000 / 2000 / 创业板指 / 科创 50 / 港美三指)⇒ 用 创业板指(399006)或 科创 50(000688)÷ 上证 50(000016)作代理,并写明是代理
   - 小盘 vs 大盘:中证 2000(932000)或 中证 1000(000852)÷ 沪深 300(000300)· 全景页已印「中证2000 − 沪深300(20 日)」

4. **财报 wave 趋势**(高景气行业 → 成长 / 低景气 → 防御)
   - 28 行业 EPS 同比增速
   - 业绩预告超预期 vs 不及预期 比例

5. **政策驱动**(政策强 → 价值/中特估 / 政策弱 → 成长动量)
   - 国务院 / 国资委级政策(中特估)
   - 央行货币政策(降准 / 降息 → 成长 / 加息 → 价值)

## 5 阶段风格切换识别

| 阶段 | 名称 | 特征 | 读数去向 |
|---|---|---|---|
| 1 | **萌芽**(seedling) | 风格指数刚转向 + 1-2 个信号触发 | 观察 · 研判场备注 |
| 2 | **加速**(accelerating) | 3 个切换信号触发 + 风格指数突破 5 日均线 | 该风格内的方向可列观察方向(方向图) |
| 3 | **主升**(main-rise) | 4-5 个切换信号触发 + 风格指数突破 20 日均线 + 资金大幅流入 | 该风格内的研究方向可挂进主攻线作纵深(研判场判 · 主攻 = 缝合主线 · DEC-289 P2);票怎么买归庭 |
| 4 | **顶峰**(top) | 5 个全触发 + 散户大量入场 + 估值偏离 | 拥挤读数 · 该风格内票进仓位与止损、不定段(段写 `distribute` 只认本线线状态派发确认 · DEC-312) |
| 5 | **反转**(reversal) | 切换信号反转 → 当前风格失效 | 方向层证据(研判场重判主攻);持仓看 kill 与目标,不因风格反转砍仓 |

## D8.2 · MCP 实时数据强制查(4 步必走)

```
Step 1: CHECK TODAY'S DATE

Step 2: SEARCH FOR LATEST(MCP 真名调用 · 2026-10-04 订正:旧版「风格指数」调的是个股表 `query_daily_quotes`、
        代码 000935 / 000934 库里没有;`get_china_macro` 是月度宏观不是指数;`get_top_tier_list` 是一线游资名单不是行业表):
  # 先读一张汇总(DEC-270 ⑤ · 每交易日 20:01 · 0-LLM · 与证据包「市场全景页」同源)
  - mcp__china-invest-query-intraday__query_intraday(task_id="market_panorama_daily", days_back=20)
      # 六轴读数 + 龙头接力快读数 + 状态档 × 各打法表现(全史 / 近 120 日)+ 广度 / 趋势健康

  # 指数日线(benchmark_quotes · 一次一码)
  - mcp__china-invest-query-intraday__query_benchmark_quotes(code="932000", days=120)   # 中证 2000(对 000300 算小 vs 大)
  - mcp__china-invest-query-intraday__query_benchmark_quotes(code="000300", days=120)   # 沪深 300
  - mcp__china-invest-query-intraday__query_benchmark_quotes(code="399006", days=120)   # 创业板指(成长代理 · 对 000016 上证 50)
  - mcp__china-invest-query-intraday__query_benchmark_quotes(code="000688", days=120)   # 科创 50

  # 机构配置 / 被动资金 / 量能轴(谁是边际买家)
  - mcp__china-invest-query-intraday__query_fund_crowding(sector_allocation=True)       # 申万一级公募超配倍数(季度 · DEC-263 E3)
  - mcp__china-invest-query-intraday__query_market_game_state(days=20)                 # 宽基被动净申购 · 两融 · 游资 − 机构 · 量能轴持续度
  - mcp__china-invest-query-intraday__query_etf_fund_daily(fund_code=None, days_back=30)

  # 宏观 + 外部
  - mcp__china-invest-external-markets__get_china_macro()                              # 中国月度宏观(PMI / CPI / 社融 …)
  - mcp__china-invest-external-markets__get_fred_series(["DFF","DGS10","VIXCLS"], days=90)  # 美联储 + 美债 + VIX

  # 板块轮动 + 游资
  - mcp__china-invest-china-market__get_sector_rotation(top_n=30, sort_by="pct_change")   # 同花顺行业热度
  - mcp__china-invest-china-market__get_top_tier_list(limit=30)                            # 一线游资名单(配合龙虎榜看谁在场)

  # 南向资金(跨境情绪 · 北向 2024-08-19 死 · DEC-112)
  - mcp__china-invest-external-markets__get_southbound_flow()

  # 财报 wave(行业 EPS 趋势)
  - mcp__china-invest-query-intraday__query_financial_statements(<each_industry_leader>, n_quarters=4)

Step 3: VERIFY THE DATE
Step 4: CHECK CROSS-REFERENCE(风格指数 / 利率 / 板块 / 南向·两融 四源交叉(北向 daily 退役))
```

MCP 调用失败处理:单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/industries/<each_main_industry>/profile.md`(每行业 lifecycle)
- `knowledge-base/narrative-cases/<YYYY>_<题材>.md`(每主线题材 · 平铺文件)
- `knowledge-base/historical-traps/ariston_28_analogs/`(28 张联储/全球宏观历史类比卡 · 风格/周期切换类比 · DEC-122 复审 SKZIP-4:A股 2014-2015/2020-2021 风格切换行情走 `query_daily_quotes` + `query_industry_index`)
- `knowledge-base/data_freshness_windows.md`
- `knowledge-base/mental-models/`(认知模型 · 防风格漂移)

**永久不引**:EMBA / your-philosophy / 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 4 风格切换 + 沪深 300 / 创业板 PE 比真核(2026-05-09)

### A · 4 风格切换信号 hard-code(真核)

#### 1. 创业板 / 沪深 300 pe_ttm 比(估值分化指标 · 2026-09-05 按 PG 改分位)

旧表阈值「>1.3 偏价值 / <0.9 偏成长」按错口径写(创业板 / 沪深 300 的 pe_ttm 比历史上从不低于 2),已按 PG `index_valuation_daily`(2023-01-03 ~ 2026-09-04 · n=889)改成分位:

| 比值(创业板 pe_ttm ÷ 沪深 300 pe_ttm) | 分位 | 信号 |
|---|---|---|
| ≤2.29 | p10 以下 | 成长相对便宜 → 偏成长 |
| 2.45 ~ 2.92 | p25 ~ p75(中位 2.67) | 中性 |
| ≥3.16 | p90 以上(区间最高 3.76) | 成长相对贵 → 偏价值 |

现值 2026-09-04:创业板 37.73 / 沪深 300 13.68 = **2.76**(约 p60 · 中性偏贵);中证 500 32.72。2015 的比值只有联网数:创业板 pe 峰约 130-135(6e 批联网核)· 沪深 300 「PE 12」待证,旧文「创业板 PE 75 / 比值 6.25」不对。表只覆盖 2023 起,2015 / 2018 极端不在样本内,引用时标窗口。

#### 2. 4 维度切换信号

| 维度 | 偏成长 | 偏价值 |
|---|---|---|
| **PMI** | 上行(50+) | 下行(< 49) |
| **10 年国债利率** | 下行(< 2.3%) | 上行(> 2.8%) |
| **VIX(美股恐慌)** | 下行(< 18) | 上行(> 22) |
| **创业板 / 沪深 300 pe_ttm 比** | ≤ p25(2.45) | ≥ p75(2.92) |

→ **真信号**:4 维度同时偏成长 = 强成长 / 4 维同时偏价值 = 强价值 / 混合 = 中性

### B · A 股 6 个真历史风格切换案例(✅ 真核)

#### 1. 2014-2015(成长狂热 → 价值回归)

- **背景**:2014-09-30 → 2015-06-12 创业板 +153.1%(1541 → 3900)· 沪深 300 +117.7%(2451 → 5335)[PG:benchmark_quotes](旧文「+200% / +90%」不对)
- **估值**:创业板 pe 峰约 130-135(联网 · 6e 批)· 沪深 300 待证;旧「PE 75 / 比值 6.25」不对
- **切换点**:2015-06-12 顶 → t60(09-09)上证 −37.2% · 创业板 −46.9%
- **真信号**:成长估值分位极端 + 杠杆(两融峰 2.27 万亿 · 2015-06-18)= 成长极度高估,风格切换是结果不是预测

#### 2. 2017-2018(漂亮 50 / 价值跑赢)

- **背景**:2017 全年沪深 300 +20.6% / 创业板 −10.7% / 中证 1000 −18.1% · 价值 + 大盘跑赢 [PG:benchmark_quotes]
- **PE 比**:1.5 → 2.5
- **真信号**:茅台 / 美的 / 海康威视 等漂亮 50 +50%+ · 价值年

#### 3. 2019-2020(成长爆发 / 创业板牛市)

- **背景**:2019-09-30 → 2020-09-30 创业板 +58.2% / 沪深 300 +20.3% [PG:benchmark_quotes]
- **PE 比**:1.5 → 0.9
- **真信号**:科技 + 医药 + 新能源主升 · 成长跑赢 · 大盘市值偏好转中小盘

#### 4. 2021-2022(切换混乱 / 风格剧烈漂移)

- **背景**:2021 价值跑赢 / 2022 价值价值都跌
- **真信号**:风格剧烈漂移 · 不适合大额配置任一单风格 · 应防御 + 现金为王

#### 5. 2023(中字头 / 价值跑赢)

- **背景**:2023 全年创业板 −19.7% / 沪深 300 −11.7% / 中证 1000 −8.4% [PG:benchmark_quotes](旧「创业板 −10%」不对;「中字头 +20%+」是 theme 批 PG:2024-09-23 → 10-08 建筑 +32~36% · 军工 +29~33%,2023 全年数待证)
- **真信号**:中特估主线驱动 · 价值跑赢 · 国有大行 + 石油 + 电信跑赢

#### 6. 2024 9-24 后(成长大反弹 + 风格切换)

- **背景**:2024-09-23 → 10-08 创业板 +66.6% / 沪深 300 +32.5%;→ 10-24 创业板 +42.1% / 沪深 300 +22.3% [PG:benchmark_quotes](旧「单月 +21.81% / +20.97%」不对)
- **真信号**:政策驱动 regime 切换 · 成长 + 价值 都涨 · 但成长更强 → 偏成长

### C · 大盘 vs 小盘市值偏好真核

| 大小盘 | 大盘指数 | 小盘指数 | 切换信号 |
|---|---|---|---|
| **大盘跑赢** | 上证 50 / 沪深 300 | 中证 1000 / 中证 2000 | 流动性紧 + 风险厌恶 + 利率上行 |
| **小盘跑赢** | 创业板 / 北证 50 | 中证 1000 / 微盘 | 流动性松 + 风险偏好 + 政策友好 |

#### 真历史(PG `benchmark_quotes` 年度收益 · 当年首日收盘 → 末日收盘 · 2026-09-05 复算)

| 年份 | 沪深 300 | 中证 1000 | 创业板 | 偏好 |
|---|---|---|---|---|
| 2017 | +20.6% | −18.1% | −10.7% | 大盘 |
| 2018 | −26.3% | −37.5% | −29.3% | 大盘(同跌但小盘更惨) |
| 2019 | +38.0% | +26.3% | +46.3% | 大盘 / 成长 |
| 2020 | +25.5% | +17.1% | +61.8% | 大盘 / 成长 |
| 2021 | −6.2% | +17.8% | +7.9% | 小盘 |
| 2022 | −21.3% | −21.3% | −27.8% | 同跌(旧「小盘 −16%」不对) |
| 2023 | −11.7% | −8.4% | −19.7% | 小盘略强 |
| 2024 | +16.2% | +1.8% | +15.4% | **大盘**(旧「9-24 后小盘略强」只看了 9-24 后一个月) |
| 2025 | +21.2% | +31.0% | +55.5% | 小盘 / 成长 |
| 2026 YTD(09-04) | −3.6% | −3.2% | −0.2% | 中性 |

→ **真信号**:2017-2020 大盘 4 年 vs 2021-2023 小盘 3 年 · 2024 大盘 · 2025 小盘 / 成长 —— 「4-5 年一切换」是粗略印象,风格年内就会反复,读数按窗口标。

### D · 风格信号的去向(不出仓位 · 2026-09-05 按 DEC-218 改)

- 旧「强成长 50/10/30/10 · 中性 30/25/20/25 · 强价值 10/50/10/30」四风格仓位配比表与「偏离 >20pp = 风格漂移警示」已废:仓位 = 风险预算 ÷ 止损宽度、单只 ≤ `SINGLE_CAP`(同时持仓 ≤4 · DEC-283),不由任何固定百分比档换算(AGENT_IDENTITY §5);组合层没有风格配比 cap(DEC-206)。
- **现行去向**:`style_signal`(强成长 / 偏成长 / 中性 / 偏价值 / 强价值)+ `switch_phase` + `cap_size_preference` → 研判场定主攻线(缝合主线 0~3)时的背景(哪类方向 / 载体更可能被承接)· 周会 `weekly_review` 的风格暴露一行 · 裁决庭卡面可印标签;**买不买仍看方向 + 点火 + 红旗 + `early_markup`**,风格不是闸也不是排序键。
- **持仓侧**:`style_exposure_reading` 只显形「同一风格 / 同一链的几倍敞口」(与 position-health skill-43 相关性同用),不出减加;持仓离场只看 kill / 目标 / 段。
  🔴 **风格逆风必答(DEC-270 ③ · 2026-10-04)**:量能轴缩量持续 ∧ 持仓所在申万一级公募超配 ≥1.5×(证据包持仓页「🧭 风格逆风必答」行)⇒ 庭对该仓
  `cycle_phase_basis` 必含一条「边际买家:<现在谁在买它 · 读数>」(公募满仓只剩减量时,谁接?被动盘 / 两融 / 游资 / 散户)· 答不出写 `边际买家:unknown`;
  是必答格不是闸,不自动减仓。实证:7~9 月电子 / 通信超配 1.65× / 1.74× 时 main 账户这两类占持仓 82% / 69% / 65%,XXXXXX 07-01 → 09-29 −32.7%(沪深 300 同期 −12.4%)。

## 本方法的判断字段与反方问题

- **判断字段**:`style_signal` 5 档(不允许"再看看")+ `switch_phase` 5 阶段 + `cap_size_preference` + `switch_signals_5` 命中清单(每条带数据)+ `style_exposure_reading` + `direction_implication`。
- **理由与证伪**:理由每条含一个切换信号的数据(PMI / 10 年国债 / VIX / pe_ttm 比分位 / 风格指数均线);证伪写「什么读数出现就推翻风格判断」(一句机器可判,如任 2 信号反向 + pe_ttm 比跨过 p25 / p75);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 风格切换是结果还是预测 —— 5 信号里几条是价格本身(动量 / 均线)?② 「小盘 4 年周期」这类叙事有没有被 PG 年度表推翻(2024 大盘 · 2025 小盘)?③ 风格判断有没有偷渡成仓位句(「减成长 −10% / 加价值 +10%」)—— 仓位归以损定仓。

## 工作流(Phase 1-5)

### Phase 1: 数据收集 + 当前风格盘点
按 D8.2 MCP 拉数据 + 计算当前持仓 4 风格 + 大小盘占比

### Phase 2: 5 切换信号扫描 + 5 阶段判定
按 5 信号 hard-code 扫描 + 5 阶段对照

### Phase 3: 风格信号 + 暴露读数
- `style_signal` 5 档 + `switch_phase` 基于 5 信号触发数 + 当前阶段
- `style_exposure_reading`(持仓 4 风格 + 大小盘占比 · 只显形)+ `direction_implication`(对研判场主攻的一句)

### Phase 4: 反方(庭主会话的反向最强证据(DEC-316))+ 风格暴露对照

### Phase 5: 综合输出 + 决策档案

## 输出格式(YAML 契约 + 反方并排)

```markdown
[Skill 69 · L1 实时 · L4 风格指数 30d · 风格切换决策]

---
decision:
  skill: skill-69-style-switch
  evaluation_window: "30d"
  scenario: "美联储 5 月议息 · 上证连续 5d 跌破 60 日均线"

  style_switch_action: "rotate_to_value"
  confidence: 7

  current_style_breakdown:
    growth: 35     # 当前组合成长占比
    value: 25
    momentum: 15
    defensive: 25
    cap_size: {large: 30, mid: 40, small: 25, micro: 5}

  style_exposure_reading: "成长 35 / 价值 25 / 动量 15 / 防御 25 · 大盘 30 / 中盘 40 / 小盘 25 / 微盘 5(只显形 · 同链几倍敞口见 skill-43)"
  style_drift_pct: 22.5   # 对照上期 · 读数

  switch_signals_5:
    - signal: "大盘趋势(弱)"
      hit: true
      evidence: "[MCP:china-invest-macro.get_china_macro] 上证 60 日均线下行 -3% · 南向连续净流出 + 两融降(北向 daily 退役)"
    - signal: "美联储加息预期"
      hit: true
      evidence: "[MCP:get_fred_series] DGS10 4.5% 接近高位 · 加息预期升"
    - signal: "风格指数穿越"
      hit: true
      evidence: "中证价值 / 成长 比值突破 5 日均线"
    - signal: "财报 wave"
      hit: false
      evidence: "高景气行业 EPS 仍上行 · 跟切防御逻辑反向"
    - signal: "政策驱动"
      hit: true
      evidence: "国资委推出新一轮中特估 · 政策驱动价值"
    hits_count: 4   # 4/5 命中 → 切换信号强

  switch_phase: "main-rise"   # 阶段 3 主升 · 4 信号触发 + 风格指数突破 20 日均线

  cap_size_preference: "向大盘倾斜(超大盘 + 大盘 +15%)"

  direction_implication: "价值 / 中特估类方向更可能被承接;风格背景只作研究层背景,票级段位用本票读数答(拥挤读数照印 · 不定段)"

  reasons:
    - "5 切换信号 4/5 命中 · 大盘弱 + 加息预期 + 风格指数穿越 + 政策中特估 = 切换信号强 [MCP:cross_reference 4 sources]"
    - "上证 60 日均线下行 -3% + 南向·两融转弱 = 防御切换确认(北向 daily 退役) [MCP:get_china_macro@2026-04-29]"
    - "美联储 DGS10 4.5% 加息预期 = 利率敏感成长股不利 [MCP:get_fred_series]"
    - "国资委新一轮中特估政策 = 价值风格政策催化 [WS:国资委@2026-04-29]"
    - "[HIST:decisions skill-69 历史] 类似 4 信号触发 3 次 · 2 次 t60 收益正(切对)"

  falsification: "若 5 月内出现:① 美联储意外降息 25bp + ② 上证回升突破 3200 + ③ 南向连续净流入 + 两融升(北向 daily 退役·改南向/两融) + ④ 中特估政策被冷遇(板块 -3%)→ 切换信号失败 · 应该按 hold_current 不切 / 或 rotate_to_growth(切回成长)"

  citations:
    - "[MCP:china-invest-macro.get_china_macro@2026-04-29] 上证 60 日均线"
    - "[MCP:china-invest-macro.get_fred_series@2026-04-29] DGS10 4.5%"
    - "[MCP:china-invest-query-intraday.query_daily_quotes 风格指数@2026-04-29] 价值 / 成长比值"
    - "[MCP:china-invest-china-market.get_sector_rotation@2026-04-29] 防御板块强"
    - "[MCP:china-invest-hk-market.get_southbound_flow@2026-04-29] 南向流向"
    - "[KB:macro/] 历史风格切换案例"
    - "[HIST:decisions skill-69 3 历史样本]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "2026-04-29T16:00:00+08:00"
    full_decision_yaml: <整段 YAML>
---

## 主分析(5 信号 + 5 阶段 + 当前暴露)· 反方(反向最强证据:是不是过度反应美联储 · 切到价值是不是错过成长反弹 · 锚定旧风格还是 FOMO 新风格)· 修正 · 判断

最终判断:**style_signal 偏价值 · switch_phase 主升 · 大盘倾斜**(置信度 7/10 · 落库不上卡)
- 5 信号 4/5 命中 + 阶段 3 = 切换信号强
- 对研判场:价值 / 中特估类方向更可能被承接;风格背景只作研究层背景,票级段位用本票读数答
- 不出仓位、不出减加;不替决策
---
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*`
- PG 读口:`query_daily_quotes`(风格指数)/ `query_index_valuation`(pe_ttm 比)/ `query_benchmark_quotes` / `list_active_holdings`(暴露读数)/ `query_regime_context`
- 知识库:industries/ + narrative-cases/ + historical-traps/ariston_28_analogs/ + mental-models/(`macro/style_history/` 不存在 · 2026-09-05 核)
- Skill 联动:
  - `weekly_review`(周会风格暴露一行)· `mainline_review`(研判场主攻背景)
  - quant-regime-comprehensive(skill-87 全天候 4 象限)· macro-info-comprehensive(skill-77 政策驱动)
  - devil-bias-comprehensive(研究层压测 / 对话 / 落地前自检的方法库 · DEC-316)

## 真投资规则锚点

- **5 切换信号 ≥3 命中 = 切换信号强** · 不允许凭感觉切风格
- **5 阶段切换识别** · 阶段 1-2 观察 / 阶段 3 研究方向可挂进主攻线作纵深 / 阶段 4-5 拥挤 · 反转 = 方向层证据
- **风格暴露只显形** · 仓位 = 以损定仓,不按风格配比换算
- **大盘 vs 小盘偏好** · 跟流动性 + 利率紧密相关
- **把研究优势转化为可度量的超额收益是主要职责(期望值机器 · 研究层不限周期 / 下注层兑现窗 ≤ `BET_WINDOW_MAX_TD`(默认先验 · DEC-289 P6)· DEC-214)** · 北极星(吃透产业链 · lead-lag 找早期 · 动态估值十倍=尾部结果)驱动研究层 · 风格是主攻线与研究方向的背景
- **散户 5 误区** · ① 盈亏比 ≥2:1 ② 多重信号 ③ 设止损 ④ 目标 / 止损同设 ⑤ 单股上限(风险预算口径 · 见 SYSTEM_NOW 第2节)
- **不识别个人状态** · 永久禁止

**证据包风格面一行(2026-10-31 · DEC-321)**:小盘 vs 大盘(国证 2000 / 沪深 300)· 成长 vs 价值(国证成长 / 国证价值)· 北证 50 vs 中证 A500 的 5 日与 20 日相对收益。读法:只说钱相对偏向哪边,对象是风格面;某一对写「缺」= 没读到,不是没有差别。指数含权重股影响,赚钱效应仍看涨跌家数与环境档。
