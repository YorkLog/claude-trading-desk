> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 95 · Pattern 相似度召回(方法 · 工具类)

> 类型:工具类(相似情境召回的方法)· 宿主:skill-87 / 103 的相似时点召回 · 用户对话(略);个股十倍案例召回归 `small-cap-tenbagger` skill-7

## 一句话定位

> 把当前情境(市场 / 题材 / 个股)向量化,对历史情境算余弦相似度,取 top-N 并看后视镜 6 / 12 月分布(带 n 与方差)· **不出 action、不出倍数、不出概率式「继续上涨 75%」**;系统里没有跨 24 年的向量库(`daily_analogy` 已退役 · `daily_regime.analogies` 只在自身 2026-05-15 起的历史里找),历史向量由 LLM 按本文维度表手算并写出。

## 输入契约

- `target_type`(必需):stock / theme / regime
- `target_id`(必需):股票代码 / 题材名 / regime 名
- `top_n`(可选):返回 Top N(默认 5)

## 输出契约(判断字段 · 不含倍数 / 概率 / action)

- `top_n_matches`:Top N 历史相似情境(时点或案例 id · 余弦 · 后 6 / 12 月指数或个股收益 · 持续天数 · 数据来源与日期)
- `similarity_vector`:所用维度(市场级 6 维 / 公司级 12 维 · 见 §B)的两侧取值,**必须写出**,不许只报余弦
- `forward_distribution`:后视镜中位 / 方差 / 同向个数 / n(§E 等级)
- `reliability`:强相似 / 偏相似 / 中等 / 偏弱 / 不相似(§A 阈值)+ 后视镜等级
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);置信度只落库不上卡
- **不出 action、不出 `expected_multiplier`、不出 `probability`**(工具类 · 给决策类与背景类调用)

## 个股案例召回归 small-cap(本文只留方法)

- 60 个真十倍股案例(`knowledge-base/tenbagger-genesis/INDEX.md` 9 维度 + 9 规律 + 5 因子)的个股相似召回住 `small-cap-tenbagger/reference/skill-7-tenbagger-hidden.md`:5 因子只排序不预测倍数,`expected_multiplier = 总分 / 50 × 30x` 公式已撤(中国卫星算出 22.2x · 真实 1.79x)。
- 本文服务的是**市场 / regime 级**相似召回(skill-87 切换案例 · skill-103 周期定位)与题材级(theme 消费);向量维度见 §B,历史收益用 `query_benchmark_quotes` 现算。

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- 市场级:证据包 regime 行 → `query_regime_context(latest=True)` · `query_regime(latest=True)`(含自身历史相似 top-3 · 只到 2026-05-15)· `query_benchmark_quotes`(历史时点后视镜收益现算)· `query_china_macro` / `get_china_macro` · `query_margin` · `query_index_valuation`。
- 个股 / 题材级:`query_daily_quotes(<code>, limit=120)`(当前形态 · qfq)· `get_theme_sentiment(<theme>)` · `query_theme_index`;PG 个股日线只有 2024-01 起,更早的个股「后 6 月」收益 PG 无法复核,一律标「待证 · 训练数据」。

## 知识库引用(现役路径)

- `knowledge-base/tenbagger-genesis/INDEX.md`(60 案例 · 个股召回入口 · small-cap 消费)
- `knowledge-base/narrative-cases/`(平铺 10 个题材案例 · 2007 中铝 ~ 2024 商业航天;`<theme>/` 子目录不存在)
- `knowledge-base/historical-traps/ariston_28_analogs/`(美国宏观 analog 的 A 股映射 · 市场级情境)
- `companies/<CODE>/profile.md` 已随档案家族退役,公司档只读 `companies/<code>/dossier.md`(机械渲染)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全(2026-05-09 首版 · 2026-09-05 订正)

### A · 余弦相似度 hard-code

cos(A, B) = A · B / (|A| × |B|)

| 余弦值 | 相似度 |
|---|---|
| **≥ 0.90** | 强相似 |
| **0.70-0.90** | 偏相似 |
| **0.50-0.70** | 中等 |
| **0.30-0.50** | 偏弱 |
| **< 0.30** | 不相似 |

### B · 多维度 Pattern 向量 hard-code

#### 公司层面 12 维度

| 维度 | 含义 |
|---|---|
| 1. 行业 | 申万 / 中信一级行业 |
| 2. 市值 | 大 / 中 / 小 / 微(`mcap_yi`) |
| 3. PE | 行业分位(`pe_ttm`) |
| 4. PB | 行业分位 |
| 5. ROE | 5y 平均 |
| 6. 营收增长 | 5y CAGR |
| 7. 净利增长 | 5y CAGR |
| 8. 经营现金流 | 5y CAGR |
| 9. 商誉占比 | 商誉 / 净资产 |
| 10. 资产负债率 | 总负债 / 总资产 |
| 11. 主线相关性 | 是否在 active 方向内(`query_active_directions` · 链图 §2) |
| 12. 估值阶段 | 自身 250 日 pe_ttm 分位 |

#### 市场 / 题材层面 6 维度

与 skill-103 六维对照同表:大盘位置 / 两融 / 估值分化 / 题材 / 政策 / 宏观 four-box(每维带表源与时点);系统机械面的 5 维(`daily_regime`:上涨占比 · 主力净流入 · 涨停数 · 龙虎榜净额 · 题材集中度)只在自身历史里算 cosine,不跨轮。

### C · 60 个真十倍股样本(来源 · 个股召回归 small-cap)

`tenbagger-genesis/INDEX.md` 收 60 个 2014-2025 案例(杠杆牛 / 创新药 / 新能源 / 半导体 / 锂电光伏 / AI 算力与商业航天 / 跨周期),是个股 pattern 库的源头,不凭训练数据替代;本文不复述案例。

### D · 示例(不是真案例 · 2026-09-05 订正)

旧文「某 PCB 龙头召回 top 5 · 2024 沪电 cos=0.88 后 6 月 +61% / 2020 立讯 +50% / 2017 海康 +30% / 2019 韦尔 +60% / 2021 兆易 −20%」—— 沪电 2024-Q4 PG −1.3%(valuation 批第 ⑩ 型),其余四个 PG 无 2024 前个股日线,全部标**待证(训练数据)**。示例改为形状:5 个相似样本后 6 月收益 {+47, +50, +30, +60, −20} → 中位 +47 · 4 正 1 负 · 方差大 → §E 判「中可信 · 中位作参考 · 不据此行动」。真召回必须每个样本带日期与 PG / MCP 来源。

### E · 后视镜方差识别

| 方差 | 含义 |
|---|---|
| **5 样本走势同向(全正 / 全负)** | 高可信 · 分布可作参考 |
| **5 样本同向但幅度差大(±50%)** | 中可信 · 中位作参考 |
| **5 样本部分异向(3 正 2 负)** | 低可信 · 只写分歧 |
| **5 样本反向(差异大)** | 不可信 · 真新情境 |

### F · 防 Pattern 召回陷阱 5 条

❌ 凭「top 1 相似度高」下结论(必看 top 5 + 后视镜)· 不看方差(均值高但方差大 = 不稳)· 跨周期硬对照(2007 vs 2024 机制不同)· 凭训练数据「似曾相识」(必写向量)· 召回结果与历史决策档案矛盾时凭召回。
✅ 余弦 ≥0.7 才引用召回;top 5 同向 + 方差小才写「分布可参考」;与 skill-103 6 轮周期对照(防过度对照美股);60 样本是源头数据;召回 + 历史决策档案(D8.4)双层验证。

## 本方法的判断字段与反方问题

- 判断字段:`top_n_matches`(带日期 · 来源 · 后 6 / 12 月收益)· `similarity_vector`(两侧取值写出)· `forward_distribution`(中位 / 方差 / 同向数 / n)· `reliability`;每条证据带 `[PG:benchmark_quotes@…]` / `[MCP]` / `[KB:tenbagger-genesis/INDEX]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219)(个股「后 6 月」PG 无法复核的一律标待证)。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 相似度是不是靠行业 + 主线两维撑起来的,财务六维像不像;② 后视镜里有没有一个极端值把中位拉高;③ 样本是不是全选自同一轮牛市(2019-2021),换一轮还成立吗;④ 「像 2024 沪电」这类锚有没有 PG 复核过。

## 输出结构

```
## 相似召回 · <对象:市场 / 题材 / 个股> · <日期> · 维度 <6 / 12>
- 向量:<维度 → 当前取值 | 历史样本取值>(逐维写出)
- top 5:<样本 · 日期 · 余弦 · 后 6 月 / 12 月收益 · 来源 [PG / MCP / KB / 待证]>
- 后视镜:中位 <数> · 方差 <数> · 同向 <n/5> → 等级 <高 / 中 / 低 / 不可信>
- 可信度:<强相似 … 不相似>(余弦 <数>);<0.7 标「不可对照」
- 去向:交 skill-87 / 103 / theme 作背景;不出 action、倍数、概率
```

## 联动

- 同 cluster:skill-87(切换案例召回)· skill-103(周期定位 6 维);个股十倍案例 → `small-cap-tenbagger` skill-7 / skill-8;题材相似 → `theme-comprehensive`;历史对照 → `query_decisions`(同票 · D8.4)(🔴 本系统分层胜率 / 历史先验不作判断依据 · DEC-272)。
- PG:`benchmark_quotes` · `daily_quotes_qfq` · `regime_context` / `daily_regime`(自身历史相似)· `decisions`。

## 锚点

- **余弦真量化 · 向量写出**:不允许凭印象「似曾相识」。
- **top 5 + 后视镜方差**:不只取 1 个样本;方差大就写分歧。
- **PG / MCP 真拉历史价**:个股 2024 前日线 PG 没有,标待证;指数走 `benchmark_quotes`。
- **不出 action、不出倍数、不出概率**:工具类只输出相似信号与分布(公式 `总分 / 50 × 30x` 已撤)。
- **不识别个人状态** · 永久禁止

