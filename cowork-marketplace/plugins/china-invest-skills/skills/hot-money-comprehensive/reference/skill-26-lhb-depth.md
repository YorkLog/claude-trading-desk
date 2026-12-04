> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 26 · LHB Depth · 龙虎榜深度

> 类型:数据类

## 一句话定位

> 解析龙虎榜买一买二位级 + 买卖对冲结构 + 净买入资金 + 接力链对照 · 给"龙虎榜接力是真接力还是出货"提供位级证据。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `lhb_date`(可选):龙虎榜日期(默认今日)

## 输出契约

- `top5_buy`:买一-买五席位 + 游资名 + 净买入金额 + 60d 胜率
- `top5_sell`:卖一-卖五席位
- `net_inflow_structure`:总净买入 + net_inflow_pct_volume + type
- `relay_chain`:接力链 ID + 持续天数 + 共识
- `cluster_signal`:抱团信号
- `cycle_phase` + `cycle_phase_basis`:主力周期段四态 + ≥2 条读数
- `pg_reference`:净买额 / 成交额同桶 PG t1 / t5 / t20(表源 + 窗口 + n)
- `citations`:4 类标签清单
- **不出 action**(只算位级)

## 位级深度 hard-code

### 买入 5 席位级判定

| 位级 | 描述 | 真接力信号 | 出货信号 |
|---|---|---|---|
| **买一** | 净买入最大席位 | 只说明谁在:买一类型 × 现身后 PG(机构专用 t5 −5.3% / 32.8% · 拉萨 −4.8% / 31.7% · 沪深股通 −1.8% / 44.3% · 其他营业部 −3.6% / 38.2%)—— 「知名游资 + 净买 >5000 万 + 胜率 >50% = 真接力」不成立(SKILL.md 常见错法) | 不知名席位 + 净买入 <2000 万(读数 · 非档位) |
| **买二** | 第二席位 | 跟买一同游资圈层 / 抱团信号 | 跟买一无关 + 单边买入 |
| **买三-买五** | 跟风梯队 | 跟买一买二同板块 | 散户营业部 / 北向通道 |

PG 对照 (PG `hot_money_detail` / `lhb_list` / `lhb_inst` × `daily_quotes` · 2026-06-05 ~ 09-04 · 窗口一个季度且全市场偏弱:所有桶 t20 中位 −10% ~ −13%,读桶间相对差不读绝对值 · 每季度重跑) —— **买一类型 × 现身后**:机构专用(n=357)t1 −0.7% 胜率 46.9% · t5 −5.3% / 32.8% · t20 −13.4% / 28.0%;沪深股通(n=1,933)t5 −1.8% / 44.3%;拉萨席位(n=178)t5 −4.8% / 31.7%;其他营业部(n=2,475)t5 −3.6% / 38.2%。旧文「买一知名游资 + 净买 >5,000 万 + 胜率 >50% = 真接力」:位级只说明谁在,不说明会涨;机构专用买一反而最差。

### 卖出 5 席位级判定

| 位级 | 描述 | 净卖出 ≥ 净买入 信号(出货警示) |
|---|---|---|
| **卖一** | 净卖出最大席位 | 跟买一对冲 → 接力换手 OR 老资金跑路新资金接 |
| **卖二-卖五** | 跟买入梯队对冲 | 卖出大于买入 → 资金净流出 LHB · 警示 |

## 净买入结构 hard-code

| 类型 | 净买入 / 总成交 | 读法(t1 相对差 · 按下方前瞻读数用 · 和本线状态、次日承接一起读) |
|---|---|---|
| **强接力** | 净买入 / 全天成交 > 15% | 高(主力大资金强势接力) |
| **中等接力** | 5-15% | 中 |
| **弱接力 / 持平** | -5% 到 5% | 低(资金对冲 · 可能换手出货) |
| **强出货** | 净卖出 / 全天成交 > 15% | 反方信号(主力出货) |

PG 对照(`lhb_list.net_rate` × `daily_quotes` · n=5,081):>15%(n=324)t1 +2.7% 胜率 63.7% · t5 +0.8% / 52.9% · t20 −6.8% / 34.8%;5~15%(n=1,038)t1 +0.8% / 54.2% · t5 −2.1% / 43.7%;−5~5%(n=2,828)t1 −1.0% / 44.1%;−15~−5%(n=749)t1 −1.4% / 40.8%;<−15%(n=142)t1 −2.2% / 31.2% · t5 −5.5% / 28.9%。**这是本 cluster 里唯一方向与幅度都成立、且单调的阈值**;但 t5 近平、t20 34.8% ⇒ 按前瞻读数用:短窗拥挤先验,单独不当确认。席位是资金身份 / 意图读数(DEC-312);同类画像 / 一致看多形态的 5 日先验另读前瞻校准表 `forward_calibration_daily`(5 日尺度 · 证据包「同类历史 T+5 超额」徽章 · 先验不是闸 · DEC-289 P6)。

## D8.2 · MCP 实时数据强制查(真名)

```
- mcp__china-invest-china-market__get_lhb_detail("<CODE>", days=1)       # 当日 LHB top5
- mcp__china-invest-china-market__get_trader_recent_actions("<NAME>", days=60)  # 席位 60 天历史
- mcp__china-invest-china-market__get_trader_profile("<NAME>")           # 静态画像(2026-04-27 手填 · 只作线索 · 席位读数以库里现算的为准)
- mcp__china-invest-china-market__get_realtime_quote_extended(["<CODE>"])                      # 当日成交
- mcp__china-invest-query-intraday__query_lhb_list(<CODE>, days_back=N)  # ⭐ DEC-117 龙虎榜净买额/上榜原因(raw feed · 元 · 原因文本两段写法不同:2026-11-06 起 tushare「…达到7%的前5只证券」· 之前问财「…达7%的证券」· 单日原因「;」并一行 · 含「累计」= 窗口累计榜 · skill-11 §6.1)
- mcp__china-invest-query-intraday__query_lhb_inst_detail(<CODE>, side='buy|sell')  # ⭐ DEC-117 营业部/机构席位买卖额 · 每席带 hm_name / identity(席位身份 · skill-11 §6.1)· 2026-11-06 起写方 tushare top_inst(旧 '0|1' 仍兼容)
```

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/trader-profiles/INDEX.md`(游资 profile · 跟 Skill 24 共享)
- `knowledge-base/data_freshness_windows.md` LHB 段

**永久不引**:
- ❌ EMBA 课件
- ❌ 个人投资沉淀

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:lhb_depth_signal 5 档之一(强买 1 主导 / 偏买入 / 净买入对冲 / 偏卖 / 强卖 1 主导)+ 买 1 / 买 2 与卖 1 / 卖 2 位级解读 + 净买入 / 成交比档 + 接力链对照 + `cycle_phase` 四态
2. **具体证据**:每条含 5 位深度数据(如「买 1:国泰君安上海海阳西路 3.4 亿 · hm_orgs 命中 章盟主 [PG:lhb_inst / hot_money_list]」/「买 2:量化基金 3,000 万」/「卖 1:营业部 2,000 万(散户)」/「净买额 / 成交额 18% → 同桶 PG t1 胜率 63.7% · t20 34.8%」)+ 历史同结构对照
3. **证伪条件**:一句机器可判 · 量化(如「次日 LHB:买 1 / 卖 1 角色互换 + 净买入反转(+4,500 万 → −3,000 万)+ 主导席位首次离场 → 降档 · 卖出读数(段写 distribute 只认本线线状态 · DEC-312)」)
4. **本方法特有的反方问题**:① 买一是「机构专用」—— 那是 PG 里 t5 最差的一类买一,我为什么把它读成安全?② 净买入 / 成交比高说明当日主导,但连续上榜第 2 / 3 天的 t1 胜率只有 42% / 38%,今天是第几天?③ 买卖前 3 同圈层是抱团还是对倒?④ 这只票在不在 active 方向内?

## 净买入结构精细 + 第三方算法标签警示

> 底座:PG `lhb_list.net_rate` × T+N(上节)+ 第三方平台标签 2026-01 监管点名(可信度数字待证)

### 净买入结构精细(买一买二 vs 卖一卖二 5 维度对照)

原 4 类型(强接力 / 中 / 弱 / 强出货)升级为 5 维度精细判定 · 防主力对敲伪装 / 假抱团:

#### 维度 1 · 净买入金额绝对值

| 阈值 | 含义 |
|---|---|
| 净买入 > 1 亿 | 强接力(主力大资金真买入) |
| 净买入 5000 万 - 1 亿 | 中接力(中等主力试探) |
| 净买入 2000 - 5000 万 | 弱接力(可能跟风) |
| 净买入 < 2000 万 / 净流出 | 出货 / 对冲(警示) |

#### 维度 2 · 净买入 / 全天成交比

| 阈值 | 含义 |
|---|---|
| > 20% | 极强接力(主力主导)|
| 15-20% | 强接力 |
| 5-15% | 中等接力(普通游资活跃)|
| 0-5% | 弱接力(资金对冲)|
| 负值 | 出货 |

#### 维度 3 · 买一 vs 买二 同圈层判定(抱团真假)

| 信号 | 含义 |
|---|---|
| 买一买二同派系圈层(拉萨多营业部 / 量化派系席位 / 同帮派)| 抱团读数(PG:≥3 派系同日净买 t5 胜率 52% vs 单派系 41%,t20 一样差;拉萨买一 t5 −4.8% / 31.7%)—— 是拥挤读数不是「强接力」 |
| 买一买二异圈(主力游资 + 散户营业部) | 假抱团 / 跟风 |
| 买一买二同营业部不同操盘手 | 警示 · 可能席位换牌照(出货伪装) |

#### 维度 4 · 买卖对冲结构(买 1+2 vs 卖 1+2)

| 结构 | 含义 |
|---|---|
| 买 1+2 净买 > 卖 1+2 净卖 × 2 倍 | 真接力主导 |
| 买 1+2 / 卖 1+2 ≈ 1:1(对冲)| 资金换手出货 / 主力对敲(警示)|
| 卖 1+2 净卖 > 买 1+2 净买 × 2 倍 | 主力出货主导 |

#### 维度 5 · 异常席位 / 时间警示

| 异常信号 | 含义 |
|---|---|
| 买一买二都是不知名小营业部 + 净买入大 | 警示 · 可能内幕交易 / 操纵(governance-risk-comprehensive 联动)|
| 同一席位 30 天内多次出现 | 主力固定操盘 · 抱团强信号(skill-66 联动)|
| 买入席位 60d 胜率 < 30% | 弱跟风 · 不强加权(用 `trader_stats_weekly` 的 t1 / t3 溢价) |
| 卖出席位 = 此前买入席位(角色互换)| 出货警示 · 接力链断裂 |

### 第三方算法标签可信度警示(2026-01 监管点名 · 可信度列数字待证)

**真背景**:2026-01 监管点名部分第三方平台(同花顺 / 东方财富 / 雪球等)的"游资标签 / 主力抱团 / 接力链"算法识别准确性问题 · 部分标签是平台算法推断 · 不一定真。

**真核警示**:

| 第三方标签类型 | 可信度 | skill-26 处理 |
|---|---|---|
| 同花顺 / 东方财富 "游资专属席位"标签 | 60-70%(部分准确)| 标⚠️ "第三方平台算法标签 · 准确度待真核" · 不直接当真 |
| 雪球 / 选股宝 "知名游资 / 龙虎榜大V" 标签 | 50-60% | 走库里现算的席位读数(`query_lhb_inst_detail` 的 `hm_name` / `identity`)+ `get_trader_recent_actions` 60d 历史比对 |
| Wind / 同花顺 L2 "主力抱团" 算法识别 | 70-80% | 跟 KB `trader-profiles/<name>.md` + PG `hot_money_detail` 真核对照 |
| 个人博主 / 公众号"游资抱团"分析 | 30-50% | 拒绝直接引用 · 必走 MCP + KB 真核 |

**操作建议**:
- ✅ 凡引用第三方算法标签的输出 · 必标"⚠️ 数据来源 · 第三方平台算法 · 准确度待证"
- ✅ 席位读数以库里现算的为准(`query_lhb_inst_detail` 的 `hm_name` / `identity`)+ `get_trader_recent_actions(days=60)` 真核 60d 历史;`get_trader_profile` 是 2026-04-27 手填的静态画像,只作线索
- ✅ 跟 KB `trader-profiles/<name>.md` / `hot-money/traders/auto_profile.md` 双向对照(skill-24 联动)

### 案例对照:银河大连黄河路(2026-09-05 PG 核 · 旧「60d 出现 30+ 次」订正)

**PG `lhb_inst`(2026-06-05 ~ 09-04)**:该营业部只在 5 个交易日出现 6 行(06-15 卖 · 06-22 买 1,548 万 · 06-24 买 307 万 · 07-03 买卖各 250 万 · 08-05 买 5,068 万),**不是高频席位**;旧文「2024-2025 高频 · 60d 30+ 次」`lhb_inst` 2026-06 起核不到 → 待证。

**教训**:
- 「主力席位」标签与真实频率对不上时以 PG 为准;第三方标签「可信度 80%+」待证
- 同一营业部背后的主力身份不一定一样(多主力共用 · 不是单一固定操盘手)
- skill-26 引用时标"⚠️ 营业部级 · 主力身份待派系口径进一步识别"

### 跟本 cluster 与其他 cluster 联动

- **skill-11 lhb-decode**:接力链解读
- **skill-24 trader-recognition**:席位 → 派系身份
- **skill-65 seat-rank / skill-66 trader-cluster / skill-68 trader-winrate**:月度画像 · 5 维真假抱团 · 净买后 T+N
- **governance-risk-comprehensive**:异常小营业部 + 大净买入 内幕预警

## 工作流(Phase 1-2)

### Phase 1: 数据收集
MCP 拉买入卖出 top5 + 60 天席位历史 + 游资 profile。

### Phase 2: 位级解读 + 接力链对照
按位级表解读 + 净买入结构判定(同桶 PG 摆旁边)+ `query_hot_money_detail` 序列读接力链 → 输出。

## 输出格式

```markdown
[Skill 26 LHB Depth · L2 盘后 · 位级深度]

---
lhb_depth:
  stock_code: "<示例代码>"
  lhb_date: "2026-04-29"

  top5_buy:
    买一:
      seat_name: "国泰君安上海海阳西路"
      trader_name: "章盟主"
      net_buy_yuan: 85_000_000
      this_seat_recent_60d_winrate: 0.55
    买二:
      seat_name: "华泰证券深圳益田路"
      trader_name: "量化基金"
      net_buy_yuan: 42_000_000
      this_seat_recent_60d_winrate: 0.62
    买三-买五: [...]
    cluster_signal: "章盟主 + 量化基金 双派系同日净买 → 抱团读数(短窗相对优势 · t20 一样差)"

  top5_sell:
    卖一:
      seat_name: "中信证券深圳总部"
      trader_name: unknown
      net_sell_yuan: 22_000_000
    其他: [...]

  net_inflow_structure:
    total_net_inflow_yuan: 95_000_000
    net_inflow_pct_volume: 0.18
    type: strong_relay                # strong_relay / medium / weak / strong_distribution

  relay_chain:
    chain_id: "chain_2026_satellite_comm_<示例代码>"
    continuity_days: 5
    consensus: yes

  reasoning: "章盟主 + 量化基金双派系 + 净买额/成交额 18%(同桶 PG t1 胜率 63.7% · t20 34.8%)· 接力链连续 5 天(PG:连续上榜越久 t1 越差)→ 当日主导明确,但拥挤"
  cycle_phase: early_markup
  cycle_phase_basis: ["净买额/成交额 18% 强主导 · 卖侧散户 [PG:lhb_list / lhb_inst]", "距点火 2 td · 连续上榜 5 天 = 拥挤读数 [PG:lhb_list]"]

  falsification: "若卖一净卖 > 买一净买 / 买卖前 3 席位同游资圈对冲(资金换手出货)/ 净买入 / 全天成交 < 5% / 接力链次日断 ≥ 3 天 → 推翻强接力判定"

  citations:
    - "[MCP:china-invest-china-market.get_lhb_detail@2026-04-29T17:30]"
    - "[MCP:china-invest-china-market.get_trader_recent_actions@2026-04-29 60d]"
    - "[KB:INDEX.md]"
    - "[KB:INDEX.md]"
    - "[MCP:query_hot_money_detail]"

---

## LHB 深度:当日主导明确 · 双派系抱团读数 · 接力链 5 天(拥挤)· cycle_phase early_markup
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 读口:`query_lhb_list`(`net_rate`)/ `query_lhb_inst_detail` / `query_hot_money_detail` / `query_decisions`
- 知识库:trader-profiles/ · hot-money/traders/

## 真投资规则锚点

- **净买入 / 全天成交 > 15%** = 当日主导(PG t1 胜率 63.7% · 单调)/ 5-15% 中等 / <5% 弱 / 净流出 >15% 出货(t1 31.2%);按前瞻读数用(t5 近平 · t20 负 = 短窗拥挤先验),单独不当确认
- **买一买二同派系圈** = 抱团读数(短窗相对优势 · t20 一样差)/ 不同圈 = 普通
- **买卖前 3 同派系** = 换手出货警示
- **连续上榜越久 t1 越差**(第 1 / 2 / 3 天 48.5 / 42.4 / 38.1%)—— 旧「连续 ≥5 天 = 主升期接力链」已订正
- **席位画像用 `trader_stats_weekly`**(t1 / t3 溢价 · 一日游占比)· 不凭印象给胜率

