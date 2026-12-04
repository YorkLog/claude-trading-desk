> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 10 · Leader Track · 龙头识别 4 项铁律

> 类型:数据类

## 一句话定位

> 基于 4 项铁律识别题材龙头 · 区分绝对龙头 / 强主线龙头 / 二线 / 跟风 · 给本 cluster 的决策方法(skill-12 题材轮动 / skill-38 机会评估 D6 龙头地位)、`limit-move-comprehensive`(涨停板梯队)与研判场「方向内最强票」提供龙头判定输入 + 龙头切换信号 · 不出 action。

## 输入契约

- `theme_name`(必需):题材名(中文)
- `industry_code`(可选):对应板块代码
- `as_of_date`(可选):判定基准日(默认今日)
- `candidate_codes`(可选):候选股票代码列表(若不传则全板块扫描)

## 输出契约

- `current_leader`:当前题材绝对龙头(stock_code + 名称 + 4 铁律总分)
- `candidates`:候选龙头清单(按 4 铁律加权排序)
- `iron_law_scores`:每候选 4 铁律评分(连板天数 / 板块份额 / 资金集中度 / 题材绑定 · 各 1-10)
- `total_score`:4 铁律加权后综合得分(1-10)
- `classification`:4 档分级(绝对龙头 / 强主线龙头 / 二线 / 跟风)
- `leader_change_signals`:龙头切换信号(连板梯队断 / 主力撤 / 二线接力)
- `disconfirming_signals`:反方信号(写到读数说完)
- `confidence`:1-10 整数(口径见 AGENT_IDENTITY · 只落库不上卡)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只算评分 · 龙头判定是研判场「方向内最强票」与裁决庭「谁更好」的材料;买入由段 B 裁)

## 4 项铁律 hard-code

### 铁律 1 · 连板第 1(连板天数 ≥5 个交易日)

| 评分 | 阈值 | 含义 |
|---|---|---|
| 9-10 | 连板 ≥5 天 + 题材内最高板 | 绝对龙头候选 |
| 7-8 | 连板 3-4 天 + 题材内排名前 3 | 强主线龙头候选 |
| 4-6 | 连板 1-2 天 | 二线 / 跟风 |
| 1-3 | 0 板 / 烂板 | 伪概念 |

### 铁律 2 · 板块份额(单股贡献板块涨幅 ≥30%)

| 评分 | 阈值 | 含义 |
|---|---|---|
| 9-10 | 单股贡献 >30% 板块涨幅 | 绝对龙头(题材 alpha 主载体)|
| 6-8 | 贡献 15-30% | 强主线龙头(板块共振)|
| 3-5 | 贡献 5-15% | 二线 / 跟风 |
| 1-2 | 贡献 <5% | 伪概念(借光)|

### 铁律 3 · 资金集中度(主力净流入占题材 top-3 ≥50%)

> ⚠️ 主力净流入按单子大小分档,是当日涨跌的同期镜像(EOD 与当日涨跌 ρ=0.354、与次日 0.009 · n=351,429 · 只作同期事实 · 见 `microstructure-comprehensive`):这条铁律读到的「资金集中」和「涨得最多」大体是同一件事,别把它当独立于价格的证据;认当天龙头另有一把尺(首封时刻 · 带动 · 封单 · `shortterm-playbook-comprehensive` 的 `pick-within-line.md`)。

| 评分 | 阈值 | 含义 |
|---|---|---|
| 9-10 | 日均净流入 >5000 万 + 5 日累计 >2 亿 + 占题材 top-3 ≥50% | 绝对龙头(主力锚)|
| 6-8 | 日均 1000-5000 万 + 占 top-3 30-50% | 强主线龙头 |
| 3-5 | 日均 <1000 万 / 占 top-3 <30% | 二线 / 跟风 |
| 1-2 | 净流出 | 伪概念 / 弃流 |

> 资金流是意图读数之一(AGENT_IDENTITY §4 · DEC-312):这里读题材内**相对**集中度,和价格 · 筹码一起读,单独不当买入确认;跨 vendor 不可比,同源序列内比。

### 铁律 4 · 题材绑定(主营业务收入 ≥80% 跟题材直接相关)

| 评分 | 阈值 | 含义 |
|---|---|---|
| 9-10 | 主营 ≥80% 跟题材直接相关 + 财报关键词高密度 | 绝对龙头(纯正题材)|
| 6-8 | 30-80% 相关 | 强跟风(题材主营之一)|
| 3-5 | 10-30% 相关 | 弱跟风(借题材)|
| 1-2 | <10% 相关或仅"概念" | 伪概念(蹭题材)|

### 综合评分(4 铁律加权)

```
total_score = (铁律1 × 0.30 + 铁律2 × 0.25 + 铁律3 × 0.30 + 铁律4 × 0.15)
```

权重逻辑:连板天数 + 资金集中度是市场端核心信号(各 30%)· 板块份额次之(25%)· 题材绑定是基本面验证(15%)。

### 4 档分级

| 分级 | total_score | 含义 |
|---|---|---|
| **绝对龙头** | ≥9 | 4 铁律全满足 · 题材 alpha 唯一锚 · skill-38 D6 = 10 |
| **强主线龙头** | 7-8.9 | 3/4 满足 · 题材主线之一 · skill-38 D6 = 7-9 |
| **二线** | 5-6.9 | 2/4 满足 · 跟风但量足 · skill-38 D6 = 4-6 |
| **跟风 / 伪概念** | <5 | 0-1/4 满足 · 借题材但无实质 · skill-38 D6 = 1-3 |

**龙头 ≠ 买点**:绝对龙头 + 连板 ≥5 + 炸板率抬头 + 人气榜前列 + 融资激增 = **拥挤读数**(进仓位与止损 · 不单独定段 · DEC-253 P1);本方法只答「谁是龙头 / 会不会换」,段由派发判据答(本线线状态 · DEC-312:H 高度断层 · B 广度收缩过半 · L 亏钱效应 · M 昨停溢价显著转负;龙头断板 / 换龙只是 H 的一个事实 · 口径见 AGENT_IDENTITY §2),买不买由裁决庭段 B 裁;主线前 10 簇的 climax 龙头机械段位 = `unknown`(机器不替你定段 · DEC-272 ⑦;DEC-298 起高潮龙头是必答读数:读数照印、庭必答,不再默认否决 · 回建 n=577 次日开盘入场 t5 超额中位 −4.31%;「过热五项」封单 / 流通 >1.5% · 换手 >15% · 量比 >2.2 · 5 日 >38% · 距 MA20 >37% 踩得越多越差,情绪 / 簇读数 / 涨停原因分不开好坏)。

## 龙头切换识别

### 切换 3 信号(同时满足 ≥2 个 = 切换确认)

1. **连板梯队断**:当前龙头连板被打开(炸板 / 跌停 / 大幅低开)+ 二线候选连板 ≥3 天
2. **主力撤**:当前龙头 5 日主力净流出 + 二线候选 5 日主力净流入 + LHB 头部游资从龙头转二线
3. **二线接力**:二线候选连板天数追上当前龙头 + 板块份额提升 + 题材纯度更高

### 切换警示等级

| 等级 | 触发 | 含义 |
|---|---|---|
| 🔴 红 | 3 信号全满足 | 龙头切换已确认 · 老龙头评分降到二线 / 跟风 |
| 🟡 黄 | 2 信号满足 | 龙头切换信号强 · 警觉观察 |
| ⚪ 灰 | 1 信号满足 | 边缘信号 · 不构成切换 |

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_top_tier_list(date=today)               # 涨停梯队 + 连板天数
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)            # 板块成分股
- mcp__china-invest-china-market__get_main_capital_flow(<CODE>, days=10)      # 主力资金 10d
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=10)             # LHB 头部席位
- mcp__china-invest-china-market__get_company_profile(<CODE>)                 # 主营业务结构
- mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>...])    # 实时价 + 量比 + 振幅
- mcp__china-invest-china-market__search_announcement(<CODE>, days=90)        # 公告 90d(题材关键词密度)
- mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=10)                        # 10 天 K 线(连板天数)
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>)                         # 主营收入结构
```

## D8.3 · 知识库引用

- `knowledge-base/companies/<CODE>/dossier.md`(只读)(主营业务段 + 题材绑定历史)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(板块龙头历史 + 切换 case)
- `knowledge-base/tenbagger-genesis/INDEX.md` 维度 5(龙头持续性规律)
- `knowledge-base/tenbagger-genesis/case-XXX/lifecycle.md`(60 案例 6 阶段生命周期 · 龙头确认段 · DEC-122 复审 SKZIP-3:leader.md 从未存在)

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:`classification` 4 档之一(绝对龙头 / 强主线龙头 / 二线 / 跟风 · 与输出契约同名)+ 4 项铁律(连板第 1 / 板块份额 / 资金集中度 top-3 / 题材绑定)分别 yes / no 明确
2. **具体证据**:每条覆盖 4 项铁律具体数据(如"连板第 1:本股 5 连板 + 同板块第 2 仅 3 连板 [MCP:get_top_tier_list]" / "题材纯度:主营业务 85% 集中在 AI 算力 [MCP:get_company_profile]" / "资金集中度:top-3 主力净买入 +1.5 亿 占总流入 65% [MCP:get_main_capital_flow]" / "持续时长:5 个交易日连续涨停 + 板上换手率稳定 < 10%")+ 历史同 4/4 项满足 t10 alpha
3. **证伪条件**:一句机器可判 · 量化关键词必含 · 明确"什么数据出现就推翻 classification"(如"3 天内出现:① 4 项铁律中任 ≥ 2 项失效(题材纯度跌破 70% / 资金集中度跌破 30%)+ ② 同板块新龙头出现连板超本股 + ③ 板上换手率突升 > 20%(炸板边缘)+ ④ 主力 1d 净流出 +5 亿 → classification 必须降档")
4. **本方法特有的反方问题**:连板第 1 是不是靠一字板堆出来的(封单质量走 `limit-move-comprehensive`);板块份额是不是单股独涨、板块其实没共振;资金集中度是不是同源序列内比的;题材绑定是不是「概念」而非主营;切换信号是不是只命中 1 条就被当成了切换

## 工作流(Phase 1-3)

### Phase 1: 候选股扫描(D8.2)

- 若传 candidate_codes:直接对这些股票做评分
- 若未传:MCP 拉板块成分股 + 当日涨停梯队 + 题材关键词匹配 → 候选清单(典型 5-15 只)

### Phase 2: 4 铁律评分

- 铁律 1 连板:get_top_tier_list + `query_limit_list_daily` / `query_daily_quotes` 算最近 10 天连板天数
- 铁律 2 板块份额:计算单股 5 日涨幅 / 板块 5 日涨幅 × 100
- 铁律 3 资金集中度:get_main_capital_flow 算 5 日累计 + 占题材 top-3 比例
- 铁律 4 题材绑定:get_company_profile + 主营收入(`query_main_business_segment`)+ search_announcement 关键词密度

### Phase 3: 综合评分 + 切换识别 + 输出

- 加权综合 → 4 档分级
- 对照前 5 日龙头历史 → 切换 3 信号扫描
- 历史龙头案例对照(KB tenbagger-genesis 维度 5)
- 输出 YAML + markdown 摘要

## 输出格式

```markdown
[Skill 10 · L1+L4+L7 · ⏰ 龙头判定时效 24h · 4 铁律]

---
leader_track:
  theme: "卫星通信"
  industry_code: "satellite_comm"
  as_of_date: "2026-04-29"

  current_leader:
    stock_code: "<示例代码>"
    stock_name: "<*ST 示例标的>"
    total_score: 8.45
    classification: 强主线龙头
    confidence: 8
    color: 🟢

  candidates:
    - stock_code: "<示例代码>"
      stock_name: "<*ST 示例标的>"
      iron_law_1_consecutive_limit_up: 9      # 连板 6 天 · 题材内最高
      iron_law_2_sector_share: 8              # 单股贡献板块 28%
      iron_law_3_capital_concentration: 9     # 日均净流入 5800 万 + 5 日累计 2.9 亿 + 占 top-3 55%
      iron_law_4_business_bind: 7             # 卫星通信主营 65% + 财报关键词密度高
      total_score: 8.45                       # 9×0.30 + 8×0.25 + 9×0.30 + 7×0.15
      classification: 强主线龙头

    - stock_code: "002544"
      stock_name: "杰赛科技"
      iron_law_1: 7
      iron_law_2: 6
      iron_law_3: 7
      iron_law_4: 5
      total_score: 6.55
      classification: 二线

    - stock_code: "002463"
      stock_name: "沪电股份"
      iron_law_1: 5
      iron_law_2: 4
      iron_law_3: 5
      iron_law_4: 3
      total_score: 4.55
      classification: 跟风

  leader_change_signals:
    overall_alert: 🟡 黄
    triggered_signals_count: 1
    detail:
      signal_1_consecutive_break: false   # 当前龙头 <*ST 示例标的> 仍在连板
      signal_2_capital_shift: true        # 杰赛科技 5 日主力净流入超过铖昌的 60%
      signal_3_secondary_relay: false     # 二线连板天数仍落后

  disconfirming_signals:
    - "若 <*ST 示例标的> 明日炸板或大幅低开 → 切换 3 信号触发 2 个 → 升级到红警 · 龙头切换确认"
    - "若杰赛科技连板继续追上(达到 5 天)+ 主力继续净流入 → 二线接力信号成立"
    - "若卫星通信题材进入退潮(skill-9 阶段 5)→ 龙头评分整体降级"
    - "若 <*ST 示例标的> 公告减持或卫星业务剥离 → 铁律 4 题材绑定降到 ≤4 · 评分跌出强主线"

  citations:
    - "[MCP:china-invest-china-market.get_top_tier_list@2026-04-29]"
    - "[MCP:china-invest-china-market.get_main_capital_flow@2026-04-29]"
    - "[MCP:china-invest-china-market.get_lhb_detail@2026-04-29]"
    - "[MCP:china-invest-china-market.get_company_profile@2026-04-29]"
    - "[KB:tenbagger-genesis/case-002-300308-中际旭创-AI光模块/lifecycle.md]"
    - "[KB:industries/]"
    - "[HIST:decisions thesis_statement~satellite_comm]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## 龙头判定:<*ST 示例标的> 强主线龙头 · 总分 8.45/10 · 置信度 8/10 🟢

**4 铁律评分**:
- 铁律 1 连板第 1:9/10(连板 6 天 · 题材内最高板)
- 铁律 2 板块份额:8/10(单股贡献 28% 板块涨幅)
- 铁律 3 资金集中度:9/10(日均 5800 万 / 5 日 2.9 亿 / 占 top-3 55%)
- 铁律 4 题材绑定:7/10(主营 65% + 财报关键词高密度)

**对照历史**:case-002 中际旭创主升期铁律 3 资金集中度峰值读 `[KB:tenbagger-genesis/case-002-300308-中际旭创-AI光模块/lifecycle.md]` 真值(示例里的 60% 待证)· 当前 55% 接近顶点 = 拥挤读数,喂 `cycle_phase`。

**切换警示** 🟡 黄:杰赛科技主力流入抬头 · 但连板天数仍落后 · 暂未构成切换。

**反方关注**:若 <*ST 示例标的> 明日炸板 + 杰赛连板继续 → 升级红警。
```

## Dependencies

- **MCP**:china-invest-china-market(涨停梯队 / 板块 / 资金流 / LHB / 公司画像 / 公告) · china-invest-query-intraday(K 线 / 财报物化)
- **PG 读口**:`query_decisions`(读历史)· `query_limit_list_daily`(连板与炸板)· `query_daily_quotes` · `query_main_business_segment`
- **知识库**:tenbagger-genesis/(60 案例 lifecycle.md/profile.md/triggers.md) + companies/ + industries/ + narrative-cases/
- **配套方法**:本 cluster skill-9 题材生命周期 / skill-12 题材轮动 / skill-38 机会评估 D6 · `limit-move-comprehensive`(涨停板梯队)· `hot-money-comprehensive`(skill-11 LHB 接力解读 · 席位是本票资金意图读数 · DEC-312)

## 真投资规则锚点

- **绝对龙头是题材 alpha 唯一锚** · 4 铁律全满足才能给绝对龙头(铁律 1-4 全 ≥9)
- **跟风 / 伪概念严禁误判为强主线** · 铁律 4 题材绑定 <30% 直接降到跟风(防"借光"陷阱)
- **龙头切换 3 信号至少 2 个才确认** · 单一信号不足以切换(防错杀)
- **数据类不出 action** · 龙头判定是「方向内最强票」与「谁更好」的输入;买入由裁决庭段 B、卖出由段 A 裁
- **推送纪律不在本文**(卡归任务 · 红线 9 见任务 spec);本方法给全 4 铁律评分细节
