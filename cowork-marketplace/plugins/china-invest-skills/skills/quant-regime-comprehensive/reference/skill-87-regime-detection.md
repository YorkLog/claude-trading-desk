> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 87 · Regime Detection 全天候 4 象限(背景标签)

> 类型:背景标签类 · 宿主:证据包全局头 regime 行(机械 · 判定源 `regime_context`)· 周会 §2 背景句 · 用户对话 · 封存期货空间 4 象限

## 一句话定位

> Bridgewater 全天候 4 象限(增长 × 通胀)读成**一句背景标签** + 切换 5 信号清单 + 与机械判定源 `regime_context` 的对账 · 市场标签不是闸(DEC-212 §1.5 · AGENT_IDENTITY §5 · 顺势账的预算表另归环境档 = 11 个收盘信号 · 见规则 `env.gear_system_new_only` · DEC-283 R1 · DEC-312 · 不是 4 象限):不出资产配置比例、不出板块占比、不出仓位、不答「该买还是观望」;买不买看三个机械事实 ∧ 段 ≠ `distribute`(DEC-300 A-4 / DEC-287 E-1)。

## 输入契约

- `evaluation_window`(可选 · 默认 90d):评估窗口
- `forecast_horizon`(可选 · 默认 next_quarter):前瞻 horizon

## 输出契约(判断字段 · 不含资产配置 / 板块占比 / 仓位)

- `current_regime`:Q1(高增长低通胀)/ Q2(高增长高通胀)/ Q3(低增长高通胀)/ Q4(低增长低通胀)· 自算值
- `mechanical_quadrant`:`regime_context.macro_quadrant` 现值 + `macro_label` + `source_presence`(判定源 · 两者并印)
- `agreement`:一致 / 背离(背离写明谁 stale · 依据)
- `growth_axis_score` / `inflation_axis_score`:−10 ~ +10(按下节与 `regime_classifier` 同表打分)
- `regime_switching_signals_5`:5 信号逐条命中 + 证据 · `hits_count`(≥3 = 切换信号强 · 只影响背景标签的置信)
- `next_regime_forecast`:下季度最可能象限 + 触发条件(背景前瞻,不是动作)
- `risk_of_misjudgment`:相邻象限误判风险
- `reasons`(增长端 / 通胀端 / 流动性端 / 风险端各看一遍 · 每条同一行带来源标签)· `falsification` 一句机器可判 · `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);置信度只落库不上卡

## 4 象限定义(Bridgewater 全天候 · 历史风格偏好只是背景)

```
                  通胀 ↑
       Q3 (低增长 + 高通胀)         Q2 (高增长 + 高通胀)
       滞胀 / 紧缩                   过热 / 大宗
       历史偏好:黄金 / 现金 / 红利    历史偏好:大宗 / 周期股 / 资源股
                  ┼
       Q4 (低增长 + 低通胀)         Q1 (高增长 + 低通胀)
       衰退                         金发姑娘 / 蜜月期
       历史偏好:国债 / 防御股        历史偏好:成长股 / 科技
                  通缩 ↓
       增长 ↓                        增长 ↑
```

## 4 象限指标 hard-code(与 `src/dec067_phase2/regime_classifier.py` 同表 · 机械面先找代码 · 2026-09-05 对齐)

### 增长轴(Growth Axis · −10 ~ +10)
- **PMI 主导**:≥53 → +7 · ≥51 → +5 · ≥50 → +2 · ≥49 → −2 · ≥47 → −5 · <47 → −8
- **工业增加值 yoy 辅助**:≥6% → +3 · ≥3% → +1 · ≥0 → 0 · ≥−3% → −1 · <−3% → −3
- **GDP yoy 辅助**:≥6% → +2 · ≥4% → +1 · ≥0 → 0 · <0 → −2;三项相加后夹到 ±10
- 数据:`query_china_macro`(PG 月度序列只有 2026-04 起 4 个月)· 历史走 `get_china_macro`;M2 / 信贷 / 社融进「流动性端」理由,不进轴分

### 通胀轴(Inflation Axis · −10 ~ +10)
- **CPI 主导**:≥5% → +8 · ≥3% → +5 · ≥2% → +2 · ≥0 → −2 · ≥−2% → −5 · <−2% → −8
- **PPI 辅助**:≥5% → +3 · ≥0 → +1 · ≥−3% → −1 · <−3% → −3;相加后夹到 ±10
- 大宗 / 原油 / 房价进理由,不进轴分

### 象限判定
`growth ≥ 0 ∧ inflation < 2 → Q1` · `growth ≥ 0 ∧ inflation ≥ 2 → Q2` · `growth < 0 ∧ inflation ≥ 2 → Q3` · 其余 `Q4`。2026-09-04 机械现值:PMI 08 49.8 → −2 · CPI 07 +0.5 → −2 · PPI +3.5 → +1 ⇒ (−2, −1) = **Q4**;自算若与机械不同,先查是不是用了更新的数据(`source_presence.macro`)。

## 4 象限的历史风格偏好(背景 · 不是配置指令)

| 象限 | 历史上跑赢的风格 | 海外类比 | PG 事后读数(`benchmark_quotes`) |
|---|---|---|---|
| Q1 高增长低通胀 | 创业板 / 科创板成长 + 消费 | 美股 2010-2019 | 2019-01 → 2021-09 创业板 +164.1% vs 上证 50 +41.3% |
| Q2 高增长高通胀 | 周期 + 资源 + 大宗股 | 美股 2021 | 2021 上半年周期 / 资源(待现算) |
| Q3 低增长高通胀 | 红利 + 必需消费 + 黄金 | 美股 1970s | A 股无典型样本(2011 ~ 2012 弱通胀) |
| Q4 低增长低通胀 | 防御 + 高股息 + 公用事业 | 日本 1990s | 2016-01 → 2018-12 上证 50 +1.0% vs 创业板 −49.8%(风格分化) |

⚠️ 机械 Q1(2026-06-04 ~ 07-31)期间沪深 300 后 20 日中位 −2.03% / 胜率 20% —— 象限说的是宏观土壤,不是次月涨跌;风格偏好只进「风格背景」一句(与同簇 skill-69(自 sentiment-style 迁入 · DEC-287 L-6)共用),不翻成配置。

## 切换 5 信号

1. **PMI 拐点**:50 上下穿越 · 增长轴拐点
2. **CPI / PPI 拐点**:同比改变方向 ≥1 个百分点
3. **美联储 / 央行政策反转**:加息→降息 / 紧缩→宽松
4. **大宗 / 美元拐点**:CRB 指数 ±5% / DXY 5d ±2%
5. **风格指数突破**:成长 vs 价值 / 大盘 vs 小盘 5d/20d 均线穿越

任 3+ 命中 = 切换信号强(只影响背景标签的置信,不是动作闸;9-24 案例里「政策反转」先于其余四条一个月)

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = 证据包全局头 regime 一行**(`regime_context` stance / 攻防 / conf / 广度 / 宏观象限 / 源 n/4 + `daily_regime` informational);夜链任务读包不自算,对话与周会缺行再走读口。
- 机械判定源:`query_regime_context(latest=True)`(`composite_stance` / `offensive_defensive` / `breadth_regime` / `macro_quadrant` / `macro_growth_score` / `macro_inflation_score` / `national_team_signal` / `margin_signal` / `source_presence`)· `query_regime(latest=True)`(广度标签 + 5 维 + 自身历史相似 top-3)。
- 增长轴 + 通胀轴:`query_china_macro`(PG 2015 起逐月 · 看每行 `source`)· 全球对照 `get_fred_series(["DFF","DGS10","CPIAUCSL","UNRATE","M2SL","PPIACO","DCOILWTICO"], days=365)`。
- 风格与广度验证:`get_sector_rotation(period_days=90)` · `query_benchmark_quotes`(上证 50 / 沪深 300 / 创业板 / 中证 1000 / 科创 50)· `query_index_valuation`(创业板 / 沪深 300 pe_ttm 比 · 2023 起)· `query_margin`(两融 · 2026-06-08 起)。
- 缺位如实标(单 MCP 不可用 → 该端缺位 · 置信降档),不凭训练数据补数。

## 与 `regime_context` 对账(判定源 · 不自动覆盖 · LLM 判断保留)

1. 先读 `regime_context`(证据包行或 `query_regime_context(latest=True)`):`macro_quadrant` + 两轴分是 `regime_classifier` 的机械输出,正是本方法的 codified 对偶;`composite_stance` / `offensive_defensive` 是三源合成(广度 + 宏观 + 汇金代理;两融源现查缺位)。
2. 自算增长轴 / 通胀轴 / 象限(上节同表),**对照**机械值。
3. 一致 → 背景标签置信 +1,Citation 标 `[PG:regime_context@<computed_at>]`。
4. 背离(如自算 Q1、机械 Q3)→ 理由里显式写背离 + 依据(哪端数据更新 · `source_presence` 哪源 stale),两者并印,**不自动改判**;反方问题「自算是否锚定旧 regime / 机械 feed 是否 stale」交 spec 派的 devil-bias。
5. four-box 源 stale(`source_presence.macro=False`)→ 机械 feed 只作广度 / 汇金 anchor,自算主导并标 stale。
6. PG 返空或 `date` 距今 >1 天 → 自算并标「判定源缺位」,不阻断(红线 9)。

## 知识库引用(现役路径)

- `knowledge-base/historical-traps/2024-2026/INDEX.md`(9-24 政策切换案例事实 · 2026-09-05 核补联网数字)
- `knowledge-base/policy-cases/a-share-policy-history/README.md`(5 大政策周期 · 政策反转信号的历史面)
- `knowledge-base/macro/ariston_frameworks/F07_micro_macro_rhythm_switch.md`(微观 / 宏观窗节奏 · 切换信号的日历面)
- `knowledge-base/historical-traps/ariston_28_analogs/`(美国宏观 analog 的 A 股映射 · 只取映射段)
- 不存在的路径别引:`mental-models/`(无 Bridgewater 内容)· `macro/regime_history/` · `macro/policy_archive/` · `data_freshness_windows.md`(留全域体检)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全(2026-05-09 首版 · 2026-09-05 按 PG / 联网核订正)

### A · 4 象限 × A 股风格(背景表 · 无资产配置列)

| 象限 | 增长 | 通胀 | 历史风格偏好 | 机械标签(`regime_classifier.label`) |
|---|---|---|---|---|
| **Q2 过热** | 上行 | 上行 | 周期 + 价值 | 增长 + 通胀(过热) |
| **Q1 理想** | 上行 | 下行 | 成长 + 防御 | 增长 + 紧缩(理想) |
| **Q3 滞胀** | 下行 | 上行 | 防御 + 现金 | 衰退 + 通胀(滞胀) |
| **Q4 衰退** | 下行 | 下行 | 防御 + 高股息 | 衰退 + 紧缩(衰退) |

`regime_classifier` 原有的资产配置输出(股 / 债 / 商 / 现比例)已删(2026-11-24 · 设计稿 §16.3 死件 · DEC-338)—— 现在返回的是象限 · 两轴分数 · 风格与板块背景 · 置信度,环境读数只是背景标签,**不出配置比例、不上卡**(单一 A 股账户 · 全现金无杠杆 · 仓位以损定仓)。

### B · A 股 4 端识别读数(理由里四端各至少一条)

| 端 | 数据 | 读法 |
|---|---|---|
| **增长** | PMI / 工业增加值 / GDP yoy | PMI ≥50 扩张 · <49 收缩(轴分见上) |
| **通胀** | CPI / PPI / 大宗 | CPI ≥2 通胀端上行 · PPI 转正 = 传导早期 |
| **流动性** | M2 / 社融 / LPR / 10Y / 两融 | M2 ≥8% 或 10Y <2.5% = 宽松;两融 `margin_summary_daily` 2026-06-08 起 |
| **风险** | VIX / 南向 · 两融变动 / 沪深 300 波动率 | VIX <20 = 风险偏好高(北向 daily 已退役) |

### C · RSRS 算法层(光大证券 2017 论文 · 系统里**未实现、未回测**)

RSRS = 高价对低价 N 日 OLS 的 beta(常用 N=18)· z-score(20 日)标准化;阈值 >+0.7 强势 / +0.3 ~ +0.7 偏多 / ±0.3 中性 / −0.3 ~ −0.7 偏空 / <−0.7 弱势 —— 全部是论文口径。❌ 不凭感觉写历史 RSRS 数值(「2015 −0.6 → +0.85」「2024-9-24 −0.5 → +0.7」都是编造);任何具体数值必标 ⚠️「待回测」;不加为 skill-90 的第 7 因子(大盘层 vs 个股层维度不一致)。

### D · 真案例 · 2024-09-24 政策 regime 切换(联网核 ✅ 国家统计局 / 央行 · 指数 PG `benchmark_quotes` 收盘)

- **切换前(2024-08 数据)**:PMI 49.1 · CPI +0.6%(9 月 +0.4%)· M2 +6.3% · 机械象限 Q4(衰退 + 紧缩)· 风格背景 = 防御 + 高股息(中字头 / 银行)。
- **2024-09-24 政策日**:降准 50bp + 7 天逆回购降 20bp + SFISF + 存量房贷利率下调 —— 切换 5 信号里只有「政策反转」命中,其余四条(PMI / CPI · PPI / 大宗美元 / 风格指数)当天未翻;**机械 four-box 当天不会翻**。
- **切换后**:10 月 PMI 50.1 · CPI +0.3% · M2 9 月 +6.8% → 10 月 +7.5% ⇒ 机械象限 Q1(增长 + 紧缩 · 理想);指数 09-23 → 09-30 上证 +21.4% · → 10-08 +26.9%(创业板 +66.6% · 科创 50 +59.2%);Q4 全季上证 +0.46%(冲高后横盘)。
- **读法**:政策驱动的切换先于数据一个月,识别靠「政策反转」信号 + 广度骤变(`daily_regime` 上涨占比),不靠等 PMI 过 50;切换后风格背景改成长 + 防御并重,但那是背景句,买什么仍看方向图与点火(DEC-218 D6)。旧文「regime 切换 = 衰退 + 紧缩 → 衰退 + 紧缩(流动性宽松版)」「M2 10 月 +6.8%」已订正。

### E · 防 regime 误判 4 条

❌ 单维度判象限(必须四端 ≥3 同向)· 切换 ≤1 周就改背景标签(稳定 ≥2 周)· 凭感觉给 RSRS 历史值 · 把短期波动当切换(噪声 vs 趋势)。
✅ 四端同向 ≥3 才写「切换信号强」· 与机械判定源对账并印 · 跟历史同象限对照(2008 / 2015 / 2020 · 带 PG 数字)· **稳定与否只决定背景标签的置信,不决定仓位或腿**。

## 本方法的判断字段与反方问题

- 判断字段:`current_regime`(自算)· `mechanical_quadrant`(判定源)· `agreement` · 两轴分 · `regime_switching_signals_5` + `hits_count` · `next_regime_forecast` · `risk_of_misjudgment`;每条理由带 `[PG:regime_context@…]` / `[MCP:get_china_macro@…]` / `[WebSearch@date]`(政策公告)/ `[KB:historical-traps/2024-2026]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 自算是否锚定了上一季的象限(数据已翻,标签没翻);② 机械 feed 是否 stale(`source_presence` 哪源缺);③ 切换信号 3/5 里有没有两条其实是同一件事(PMI 与风格指数同源于同一波涨跌);④ 「Q1 理想」是不是被当成了买入理由 —— 机械 Q1 期间沪深 300 后 20 日 −2.03% / 20%。

## 工作流

1. **读证据包 regime 行**(判定源 + informational);对话 / 周会缺行走 `query_regime_context(latest=True)`。
2. **四端读数**:增长 / 通胀 / 流动性 / 风险各至少一条(读口段),标数据时点与来源。
3. **自算两轴分 → 象限**,与机械值对账(一致 / 背离 · 谁 stale)。
4. **切换 5 信号扫描** → 命中 n/5 + 证据;稳定 ≥2 周才写「已切换」。
5. **风格背景一句**(历史偏好表 + PG 事后读数)交同簇 skill-69 / 周会 §2;不出配置、不出仓位。
6. **证伪一句机器可判 + 反方**(spec 派 devil-bias);输出结构见下节;对话不 `record_decision`。

## 输出结构

```
## 市场环境 · <日期> · 判定源 regime_context@<date>(源 n/4 · stale 标注)
- 背景一句:<stance / 攻防> · 广度 <bull|bear|sideways · 上涨占比> · 宏观 <Qn 标签 · g / i> · daily_regime <标签>(informational)
- 自算:增长轴 <分>(PMI … · 工业 … · GDP …)· 通胀轴 <分>(CPI … · PPI …)→ <Qn>;与机械 <一致 / 背离 · 依据>
- 切换 5 信号:PMI 穿 50 ☐ / CPI · PPI 拐点 ☐ / 政策反转 ☐ / 大宗 · 美元 ☐ / 风格指数 ☐ → 命中 n/5(<强 / 弱> · 稳定 <周数>)
- 风格背景:<成长 / 周期 / 防御 / 现金> · 依据 <历史偏好 + PG 事后读数>(背景,不是配置)
- 下季前瞻:<Qn 维持 / 转 Qm> · 触发条件 <数据阈值>;相邻象限误判风险 <低 / 中 / 高 · 原因>
- 理由 ≥1 条(四端各给读数 · 每条带来源标签)· 反方最强一条 · 证伪一句机器可判(带数字 · DEC-287 E-2)
```

## 联动

- 同 cluster:skill-103(A 股 6 轮周期定位 · 增长 × 流动性象限并印)· skill-90(风格暴露)· skill-95(相似召回方法);风格切换阶段 → 同簇 skill-69;政策事件与宏观数据解读 → `macro-info-comprehensive` skill-77;全球传导 → `cross-market-comprehensive` skill-37;反方 → 任务 spec 派 `devil-bias-comprehensive`。
- PG:`regime_context` · `daily_regime` · `china_macro_monthly` · `benchmark_quotes` · `index_valuation_daily` · `margin_summary_daily` · `decisions`(D8.4);代码对偶 `src/dec067_phase2/regime_classifier.py` · `src/fetch/intel_jobs.py`(`regime_check` / `regime_context_build`)。

## 锚点

- **Bridgewater 全天候 4 象限** · 增长 × 通胀双轴看宏观底层,不只看指数。
- **机械面先找代码**:轴分表与 `regime_classifier` 同表;判定源 `regime_context`,自算只对账不覆盖。
- **切换 5 信号 ≥3 同向才算强**;政策驱动的切换先于数据(9-24)。
- **宏观环境(4 象限)是背景标签,不是闸**(DEC-212 §1.5):不出配置、不出仓位、不裁买卖;顺势账的预算表归环境档(另一回事 · 见规则 `env.gear_system_new_only` · DEC-283 R1)。
- **不识别个人状态** · 永久禁止

