> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 43 · 组合相关性

> 类型:工具类

## 一句话定位

> 计算持仓两两相关性矩阵(30/60/250 天)+ 跟大盘 / 主线板块 相关性 + 集中度风险信号 · 不出 action。

## 输入契约

- `holdings`(必需):持仓清单(stock_code 列表)
- `evaluation_date`(可选):评估日期(默认今日)

## 输出契约

- `pairwise_correlation_30d`:N×N 持仓两两 30 天相关性矩阵
- `vs_market_60d`:每持仓 vs CSI300 + 主线板块 60 天 ρ
- `concentration_signals`:高相关性集群(ρ > 0.7) + 整体 beta + 分散度等级(diverse / moderate / concentrated / extreme)
- `recommendations`:读数(高同步性集群 / 整体 beta 警示 · 组合侧读数,不出仓位;是否腾仓位归段 A / 裁决庭,`solo_size` 与 `size` 并排)
- `confidence`:1-10 · 落库不上卡(DEC-171)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(工具类只输出数据信号)

## 输出 3 类信号

1. **持仓两两相关性矩阵**(30 / 60 / 250 天 ρ)
2. **持仓 vs 大盘 / 主线板块 相关性**(看分散度)
3. **集中度风险**(若 ≥3 只持仓 ρ > 0.7 → 警示)

## D8.2 · MCP 实时数据强制查(真名 · 4 调用)

```
- mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=250)              # 250 天历史价(每持仓)
- mcp__china-invest-china-market__get_stock_daily(<CODE>, start, end) # 日线行情备份
- mcp__china-invest-external-markets__get_china_macro()                          # CSI300 等大盘指数
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)    # 主线板块成分股
```

## D8.3 · 知识库引用

- `knowledge-base/industries/<INDUSTRY>/profile.md`(lifecycle 段 · 确认主线板块;旧路径 `lifecycle_stage` 不是文件 · 2026-09-05 核)· 概念成员走 `ths_concept_member`
- `knowledge-base/cross-mapping/`(若涉及跨市场相关性)

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 持仓两两 30/60/250 天相关性 + 集中度真核(2026-05-09)

### A · 相关性矩阵 hard-code

| 矩阵 | 用途 | 真核数据 |
|---|---|---|
| **30 天相关性** | 短期对冲检验 | 持仓两两 30d 日收益 OLS 计算 |
| **60 天相关性** | 中期组合 β | 持仓两两 60d 日收益 |
| **250 天相关性** | 长期结构性 | 持仓两两 250d 日收益(全年) |

### B · 集中度风险 hard-code

| 集中度 | 阈值 | 真信号 |
|---|---|---|
| **单股集中度** | 单只上限(`SINGLE_CAP` 与该票成交额容量取小 · 单只合计含加仓 · `sizing.single_cap`)· 持仓只数上限随资金动态算(`sizing.holdings_count_dynamic`)· 程序底线 · SYSTEM_NOW §2 · 以损定仓 · AGENT_IDENTITY §5| 风险高 · skill-41 资金曲线监控 |
| **单题材集中度** | > 30% | 所属线派发确认(涨停潮顶次日集体跌停 · 线状态 B + L 连续两日 · DEC-312)= 多只同时出终态 · 必标 |
| **风格集中度** | 单一风格 > 60% | 风格漂移风险 |

### C · 持仓两两高相关识别

| 相关性 | 真信号 | 真应对 |
|---|---|---|
| **> 0.9** | 同质化高 · 集中度风险 | 读作同一方向的两倍敞口(组合侧另答一格 · 动作归庭) |
| **0.7-0.9** | 高相关 · 同板块 / 同主线 | 警惕集中度 |
| **0.4-0.7** | 中等相关 | 正常组合 |
| **0.0-0.4** | 低相关 | 真分散 |
| **< 0** | 负相关 · 真对冲 | 真分散(组合稳健) |

### D · 跟大盘 / 主线相关性真核

#### 跟沪深 300

| 相关性 | 含义 |
|---|---|
| **> 0.7** | 高 β 个股 · 跟大盘高度同步 |
| **0.4-0.7** | 中 β · 标准 |
| **< 0.4** | 低 β · 防御 / 周期性 |

#### 跟主线板块

| 相关性 | 含义 |
|---|---|
| **> 0.8** | 主线 β 主导 · 主线退潮 = 大幅回撤 |
| **0.5-0.8** | 中等主线 β |
| **< 0.5** | 弱主线相关 · 个股 alpha 主导 |

### E · 真案例 · 持仓相关性诊断

#### 真情境(假设组合)

- 持仓 5 只:<*ST 示例标的> / 688256 寒武纪 / XXXXXX 茅台 / 600036 招行 / 002475 立讯
- **30 天相关性矩阵**:
  - <*ST 示例标的> vs 寒武纪:0.8(同 AI 算力主线)
  - 茅台 vs 招行:0.5(同价值风格)
  - 立讯 vs 寒武纪:0.6(同消费电子 + AI 关联)
- **真诊断**:
  - AI 算力主线集中:<*ST 示例标的> + 寒武纪 = 35% 仓位 = 集中度高
  - 读法:主线集中 35% = 该方向 `distribute` 时两只同时出终态;是否腾仓位 / 换方向归段 A 与裁决庭(`solo_size` 与 `size` 并排)

### F · 防相关性陷阱 4 大铁律

❌ **禁止**:
- 凭印象判断"我组合分散"(必算真矩阵)
- 30 天相关性低 = 安全(可能是巧合 · 必看 250 天)
- 跟大盘相关性高 = 一定差(高 β 在牛市跑赢)
- 不识别主线集中度(看似不同股票 / 同主线)

✅ **必做**:
- 持仓两两 30/60/250 天相关性矩阵 · `query_daily_quotes`(2024-01 起 · 250 天窗口够)真算
- 单股超 单股上限(风险预算口径 · 见 SYSTEM_NOW 第2节)/ 单题材 > 30% = 必触发 skill-41
- 跟大盘 / 主线相关性双查
- 主线集中度 > 30% = 组合侧警示(动作归庭)

## 本方法的判断字段与反方问题

1. **明确判断**:overall_correlation_grade(diverse / moderate / concentrated / extreme)+ 高相关集群清单 + 整体 beta
2. **理由**:矩阵关键值 + 大盘 ρ + 主线 ρ + 集中度(每条带窗口与数据源 `[PG:daily_quotes@…]`)
3. **证伪条件**:量化(如"30d ρ vs 250d ρ 偏离 >0.3" / "市场状态切换" / "板块轮动 ρ 跨周期不一致")
4. **本方法特有的反方问题**:① 30 天低相关是巧合还是结构(250 天怎么说)?② 看似不同的票是不是同一主线(概念成员表 `ths_concept_member` 核)?③ 高 beta 在牛市是优点,读数不带方向判断;④ 集中度读数有没有被写成「减仓一只」—— 那是段 A 与裁决庭的事

## 工作流(Phase 1-2)

### Phase 1: 数据收集
- MCP 拉每持仓 250 天历史价 + 大盘 / 主线板块历史
- 计算 30/60/250 天 ρ 矩阵 + 每持仓 vs 市场/板块 ρ

### Phase 2: 集中度信号 + 输出
- 识别 ρ > 0.7 集群
- 计算整体 beta + 分散度等级
- 输出 correlation_report

## 输出格式

```markdown
[Skill 43 · L4+L5+L6]

---
correlation_report:
  evaluation_date: "2026-04-29"
  active_holdings_count: 6

  pairwise_correlation_30d:  # N×N 矩阵
    "<示例代码>-688256": 0.45
    "<示例代码>-300450": 0.62
    "688256-300450": 0.78  # 极高 · 警示
    # ...

  vs_market_60d:
    "<示例代码>": { csi300: 0.55, theme: 0.72 }
    "688256": { csi300: 0.68, theme: 0.85 }
    # ...

  concentration_signals:
    high_correlation_clusters:
      - cluster: ["688256", "300450"]
        avg_correlation: 0.78
        warning: "AI 算力高度同步 · 集中度风险"
    market_beta_overall: 0.78  # 持仓加权 beta
    diversification_grade: "moderate"  # diverse / moderate / concentrated / extreme

  recommendations:
    - "688256 + XXXXXX 同步性 0.78 · 加仓任一只前考虑减少另一只"
    - "整体 beta 0.78 · 跟随大盘较强 · stress-test 模拟下行 -39%"

  confidence: 8
  color: 🟡

  citations:
    - "[MCP:china-invest-query-intraday.query_daily_quotes@2026-04-29]"
    - "[MCP:china-invest-macro.get_china_macro@2026-04-29]"
    - "[KB:industries/]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions / holdings(若有)
- 知识库:industries/ + cross-mapping/

## 真投资规则锚点

- **30/60/250 天三窗口** · 不允许只看 30 天 · 跨周期一致性才是真分散
- **ρ > 0.7 = 高集中** · ≥3 只持仓 ρ > 0.7 → 警示集中度风险
- **整体 beta 反映 systematic risk** · beta > 1.0 跟大盘强相关 / beta < 0.5 真分散
- **MCP 真算 ρ** · 不允许凭训练数据编 ρ
- **不出 action**:工具类只输出数据信号 · 由调用方决策类综合

