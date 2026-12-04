> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 11 · LHB Decode · 龙虎榜接力解读

> 类型:数据类(对接 `query_hot_money_detail` 每日游资买卖 + LHB MCP · ⚠️ seat_relay_chains 已退役归档·审计 H 组 2026-06-17)


> **席位数据三用途(现役)**:① 持仓 / 观察池的席位解读第一优先 —— 谁在买卖 · 意图定性(锁仓 / 一日游 / 出货 / 接力)· 头部撤 + 散户接 = 出口确认,交持仓法庭段 A(`evidence_tag='distribution'` 的证据 · 提示不裁决);② 龙头确认 / 切换信号 `{theme, leader_code, signal: confirmed|switched|contested, evidence}` —— 方向内最强票是否换人(D6),供研判场与裁决庭;③ 结构化喂料 `hotmoney_actions{hm_name, code, side, net_amount, behavior: lock|one_day|relay|coop|dump, note}` 给 `trader_stats_weekly`(周六 · 时刻见 JOBS.md · 本地 0-LLM · 30 天净买 t1 / t3 溢价 · 一日游占比 · 题材偏好 · 联手网络)作定性补充。**不产「跟随买入」**(账本:全部派系净买后 t1 胜率 49.6% · t5 43.5% · t20 27.9%,见下);发现级标的 `record_decision(action='watch_add')`,方向内的进方向图等点火。方法论(4 模式 / 4 阶段 / 真假抱团 5 维 / 对冲分析)完整保留 —— 用于解读,不用于下买入结论。
## 一句话定位

> 解读龙虎榜数据 · 识别头部派系席位 + 4 模式接力链 + 4 阶段跨日接力 + 买卖盘对冲 · **数据源两层**:`query_hot_money_detail`(tushare 派系口径 · 74 个 hm_name · 量化基金 / 境外机构 / 机构专用 / 章盟主 / 作手新一 … · 2026-06-05 起)+ `query_lhb_list` / `query_lhb_inst_detail` / `get_lhb_detail`(营业部口径)· **接力链由你读每日 hm_name 序列推理判读**(同一派系跨日跨股进出 = 接力;旧 `seat_relay_chains` 预算表已退役归档)· 产出 = 出口确认 + 龙头确认 / 切换信号 + 结构化喂料 + `cycle_phase`,给证据包资金段 / 裁决庭游资出口读数 / 持仓法庭 / 同 cluster 的 skill-24 / 26 / 25 消费 · 不出 action 不产买入建议。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `lookback_days`(可选):回溯天数(默认 14 天)
- `theme_name`(可选):所属题材(用于跨股聚类分析)

## 输出契约

- `relay_chain`:接力链时序(每日 LHB 席位 + 买卖方向 + 金额)
- `relay_pattern`:4 模式之一(positive_relay / cluster / broken_relay / top_exit)
- `current_stage`:4 阶段之一(t1_top_entry / t2_secondary_relay / t3_retail_relay / t4_main_exit)
- `dominant_traders`:主导游资清单(派系口径 `hm_name` · 席位身份读 `query_lhb_inst_detail` 的 `identity` · §6.1)
- `bid_ask_offset`:买一买二 vs 卖一卖二对冲分析(头部 vs 营业部方向)
- `relay_win_rate`:本股 + 主导游资历史接力胜率(t5 / t20 / t60)
- `signal_strength`:1-10 整数(综合 4 模式 + 4 阶段 + 对冲分析)
- `holdings_seat_focus`:持仓 / 观察池标的席位聚焦解读(第一优先 · 席位意图定性 + 出口确认证据[提示不裁决 · 交持仓法庭段 A])
- `leader_switch_signal`:龙头确认 / 切换信号 `{theme, leader_code, signal: confirmed|switched|contested, evidence}`(方向内最强票是否换人 · D6 · 供研判场与裁决庭)
- `hotmoney_actions`:结构化游资行为 `{hm_name, code, side, net_amount, behavior: lock|one_day|relay|coop|dump, note}`(喂 `trader_stats_weekly` 定量对账)
- `cycle_phase` + `cycle_phase_basis`:主力周期段四态 + ≥2 条读数(游资出口席位是 D0 读数之一)
- `pg_reference`:同信号全样本 t1 / t5 / t20(表源 + 窗口 + n)
- `disconfirming_signals`:反方信号(写到读数说完)
- `citations`:4 类标签清单(MCP / KB / HIST / PG)
- **不出 action 不产买入建议**(只算接力链 · 解读供证据包资金段 / 裁决庭游资出口读数 / 持仓法庭 / skill-24 / skill-25 消费 · 买入裁决唯一归裁决庭段 B)

## 核心游资清单(风格印象 · 不是识别表)

> 派系口径 `hot_money_detail.hm_name`(2026-06-05 起 · 74 个名)里没有「章建平」「拉萨天团」「陈小群」;赵老哥 / 方新侠 / 小鳄鱼 三个月各 10~12 行(<40 只入附注),章盟主 55 行;高频派系是 量化基金 / 境外机构 / 机构专用 / T王(SKILL.md 常见错法 · 2026-09-05 PG 复算)。席位归属先读 `query_lhb_inst_detail` 每席的 `hm_name` / `identity`(§6.1)再 `get_trader_profile` 校对;下表席位关键词是历史印象,席位名随时间变(skill-24 §派系名录),不当匹配表用。

| 游资 | 主席位关键词 | 风格特征 |
|---|---|---|
| **章建平** | "章建平" / "浙商证券绍兴营业部" / "浙商证券萧山" | 中线 + 重仓单股 + 波段 |
| **赵老哥** | "西藏赵老哥" / "国金证券" + 赵老哥关联 / "拉萨财通" | 短线 + 题材龙头 + 接力 |
| **章盟主** | "国泰君安上海海阳西路"(2025-02 · 联网核;旧席位「顺德德民路」已换)/ "章盟主" 关联 | 短中线 + 题材主升 + 大资金(PG 2026-06 ~ 09 净买 29 次 · t20 −20.3% / 16.0%) |
| **方新侠** | "西藏东方财富广州天和路" / "方新侠" 关联 | 中线 + 龙头股 + 趋势 |
| **小鳄鱼** | "招商证券深圳上步中路" / "小鳄鱼" 关联 | 短线 + 高换手 + 题材爆发 |
| **量化指数** | "华泰证券" / "国金证券深圳福田香梅路" / 多家量化席位 | 量化打板 + 高频接力 + 分散 |

⚠️ 席位名识别以库里现算的为准(`query_lhb_inst_detail` 每席 `hm_name` / `identity` · `query_hot_money_list` · `get_trader_recent_actions` · 席位归属可能变动);`get_trader_profile` 是 2026-04-27 一次性手填的静态画像,只作线索、不当读数引 · 不允许凭训练数据匹配。

### 6.1 🔴 席位身份 —— 读 `identity`,别再看 `dept_type`(2026-11-06 龙虎榜换 tushare 单写起 · 判法单一出处 = 规则 `data.lhb_seat_identity_by_faction`)

**读法**:`query_lhb_inst_detail` 每一行已带两列 —— `hm_name`(两家游资派系表〔iFinD `hot_money_detail` ∪ tushare `hot_money_detail_ts`〕按归一席位名认出的派系 · 认不出 = null)
与 `identity`(`inst` 机构专用 / `foreign` 股通·境外 / `hotmoney` 游资 / `quant` 量化 / `retail` 拉萨散户 / null 普通营业部);派系日明细走
`query_hot_money_detail(stock_code)`(每行同样带 `identity`)。名字匹配(上表关键词)只在两列都空、又要说「像谁」时作附注。

**为什么不再读 `dept_type`**(历史上下文 · 不是判据):这一列是问财「龙虎榜营业部席位明细」的「营业部类型」(2026-09-08 接入 · `pending_work #487`),
只在 2026-09-17 ~ 11-06 的问财行里有值,tushare 行恒空;而且它很宽 —— 10-20 ~ 11-06 标「游资营业部」的非股通 / 非机构席位 2,638 行,
派系名判游资的只有 762 行(问财把沪深股通、瑞银上海花园石桥路、量化通道都标成游资营业部)。系统读数(周期读数「游资买N卖M」· 博弈表身份净额 ·
主线卡位票首棒)2026-11-06 起新旧行同一把尺,数字比以前印的小,是口径变了、不是游资变少。

**两条照旧**:「机构专用」= 交易所给的字面席位名(同名多家是不同机构 · `actions` 里按金额编号);认不出派系名(`identity` 为 null)**不可读成「这是机构」** ——
它就是普通券商营业部。

**原因文本**(两段写法不同 · 读时别按字面比):tushare「日涨幅偏离值达到7%的前5只证券」、问财「日涨幅偏离值达7%的证券」;
同一只票同日的几个单日原因并成一行(「;」拼接 · 同一组席位),窗口累计榜(原因含「累计」· 三日 / 严重异常期间)另一行、另一组席位、金额是窗口累计。

## 4 模式接力链 hard-code

### 模式 1 · 连续接力(positive_relay)

**特征**:连续 2-3 天 LHB · 主导游资同一系或不同系都买入

| 维度 | 阈值 |
|---|---|
| LHB 出现天数 | 连续 2-3 天 |
| 主导席位 | 头部游资 ≥1 + 知名营业部 ≥2 |
| 买卖方向 | 净买入连续 |
| 接力链健康度 | 高 |
| 信号强度 | 8-10 |

### 模式 2 · 抱团(cluster)

**特征**:单日 LHB 出现 3+ 头部游资席位 · 题材内多股同步抱团

| 维度 | 阈值 |
|---|---|
| 单日头部席位数 | ≥3 |
| 同题材股 LHB | 同时段 3+ 股 |
| 净买入金额 | 单股 >示例金额 + 题材 >2 亿 |
| 信号强度 | 9-10(信号清晰度 · 不是赔率)|

PG 对照 (PG `hot_money_detail` / `lhb_list` / `lhb_inst` × `daily_quotes` · 2026-06-05 ~ 09-04 · 窗口一个季度且全市场偏弱:所有桶 t20 中位 −10% ~ −13%,读桶间相对差不读绝对值 · 每季度重跑):同日同票 ≥3 个派系净买(n=102)t5 中位 +0.8% 胜率 52.0% vs 单派系(n=1,201)−2.9% / 41.1%;t20 −13.5% / 27.1% 与单派系一样差 —— 抱团是短窗拥挤读数(进仓位与止损 · 不定段),不进买入理由。

### 模式 3 · 接力断档(broken_relay)

**特征**:前 1-2 日 LHB 主力买入 · 当日变卖出 / 没出现

| 维度 | 阈值 |
|---|---|
| 前 1-2 日席位 | 头部游资买入 |
| 当日席位 | 同席位卖出 / LHB 未出 |
| 净买入趋势 | 由正转负 |
| 信号强度 | 1-3(警示)|

### 模式 4 · 高位弃流(top_exit)

**特征**:已主升 5+ 天 + LHB 主力席位卖出 + 跟风游资接盘

| 维度 | 阈值 |
|---|---|
| 主升天数 | ≥5 天 + 涨幅 >30% |
| LHB 卖一卖二 | 头部游资席位 |
| LHB 买一买二 | 普通营业部 / 散户席位 |
| 信号强度 | 1-2(强警示)|

## 4 阶段跨日接力 hard-code

| 阶段 | 名称 | 特征 | T+N 含义 |
|---|---|---|---|
| **t1** | 头部进场(top_entry) | LHB 出现头部派系买入(章盟主 / 作手新一 / 炒股养家 等)| 首日 · 全部派系净买后 t1 胜率 49.6%(PG)—— 不是「高接力胜率」 |
| **t2** | 二线接力(secondary_relay) | 知名营业部跟进 + 头部部分继续 + 部分撤出 | 第 2-3 日 · 接力中段 |
| **t3** | 散户接力(retail_relay) | 普通营业部为主 + 头部已撤 + 散户接盘 | 第 3-5 日 · 接力末段 · 警觉 |
| **t4** | 主力撤(main_exit) | LHB 卖一卖二头部游资 + 营业部仍买 | 第 4-7 日 · 高位出货 · 强警示 |

## 买一买二 vs 卖一卖二对冲分析

| 模式 | 买方 | 卖方 | 含义 |
|---|---|---|---|
| **头部进 / 散户出** | 头部游资 | 普通营业部 | 看好(主力锚 + 散户被洗)|
| **头部撤 / 散户接** | 普通营业部 | 头部游资 | 警示(主力出货 + 散户接盘)|
| **头部互倒** | 头部游资 A | 头部游资 B | 中性(分歧 · 看后续)|
| **散户互倒** | 普通营业部 A | 普通营业部 B | 弱(无主力锚)|

## D8.2 · MCP + PG 双源拉(真名)

```
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=14)              # LHB 14 天明细
- mcp__china-invest-china-market__get_trader_profile(<seat_name>)              # 静态画像(2026-04-27 手填 · 只作线索 · 席位归属读 query_lhb_inst_detail 的 hm_name / identity)
- mcp__china-invest-china-market__get_trader_recent_actions(<trader>, days=30) # 游资近期动作
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)             # 同题材股(抱团判定)
- mcp__china-invest-china-market__get_top_tier_list(date=today)                # 涨停梯队对照
- mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=10)                         # 主升天数对照
- mcp__china-invest-query-intraday__query_lhb_list(<CODE>, days_back=N)  # ⭐ DEC-117 龙虎榜净买额/上榜原因(raw feed · 元)
- mcp__china-invest-query-intraday__query_lhb_inst_detail(<CODE>, side='buy|sell')  # ⭐ DEC-117 营业部/机构席位买卖额 · 每席带 hm_name / identity(席位身份 · skill-11 §6.1)· 2026-11-06 起写方 tushare top_inst(旧 '0|1' 仍兼容)
```

⚠️ **接力链数据源(审计 H 组 2026-06-17 · seat_relay_chains 已退役归档)**:不再读 `seat_relay_chains`(517 行全单跳半残·建在营业部级 actions.seat_id 非游资名)。改走 `query_hot_money_detail` 真游资名级数据 + 你自己读序列推理接力:

```text
# 1 · 拉本股近 N 日游资买卖明细(hm_name = 真游资名 · 含章盟主/赵老哥等)
mcp__china-invest-query-intraday__query_hot_money_detail(stock_code='<CODE>')
  → list[{trade_date, hm_name, buy_amount, sell_amount, net_amount, hm_orgs}]
# 2 · 接力链由你读这个序列推理(代码不预算 · LLM 判):
#   - 同一 hm_name 跨日加码(net 连续为正)= 正接力(positive_relay)
#   - 头部游资 day1 净卖 → 另一头部 day2 净买 = 接力切换(cluster/relay)
#   - 头部游资净卖出 + 散户席位接 = 主力撤散户接(top_exit · 危险)
# 3 · 游资名录/画像:query_hot_money_list()(活跃游资花名册 hm_name+orgs)
#   + knowledge-base/trader-profiles/<name>.md(平铺 6 份 · 历史风格)+ hot-money/traders/auto_profile.md(自动画像);胜率看 trader_stats_weekly / PG,KB 无胜率档
# 4 · 营业部席位级(非游资名)仍可用 get_lhb_detail / query_lhb_inst_detail 辅证
```

## D8.3 · 知识库引用

- `knowledge-base/trader-profiles/INDEX.md`(6 头部游资真档案 · 风格 + 历史胜率 + 偏好题材)
- `get_trader_recent_actions` MCP(近 30 天动作 · PG 实时 · KB 无此档案)
- PG `query_lhb_list(stock_code, days_back)` / `query_lhb_inst_detail(stock_code, side='buy|sell')`(本股历史 LHB · 每席带 `identity`;KB 无 companies/<code>/lhb_history.md)
- `knowledge-base/data_freshness_windows.md`(LHB 黄金窗口期)
- `knowledge-base/tenbagger-genesis/INDEX.md` + 各案例目录 `triggers.md` / `system-lessons.md`(60 案例的 LHB 接力段;案例目录只有 profile / lifecycle / triggers / system-lessons 四份,无 lhb.md)

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:lhb_signal 5 档之一(强接力链 / 偏接力 / 中性 / 偏散户接力 / 主力撤散户接)+ 主导派系识别 + 接力链阶段(4 阶段之一)+ 出口确认(有 / 无)+ `cycle_phase` 四态
2. **具体证据**:每条含 LHB 具体数据(如「头部派系入榜:章盟主 + 量化基金 2 席 [PG:hot_money_detail]」/「接力链阶段:第 5 天 + 同一派系 T+1 加码 = 正接力」/「净买入结构:买 1 + 买 2 = 8,000 万 / 卖 1 + 卖 2 = 3,000 万 [PG:lhb_inst]」/「净买额 / 成交额 18% → 同桶 PG t1 胜率 63.7% · t20 34.8%」)+ 派系 `trader_stats_weekly` 最新一周画像
3. **证伪条件**:一句机器可判 · 量化 · 明确「什么数据出现就推翻 lhb_signal」(如「次日 LHB:头部派系反向(章盟主加码 → 次日现身卖侧)+ 净买入结构反转(买 1 −50% / 卖 1 +50%)+ 接力链断裂 + 一日游模式确认 → 降档 · 卖出读数(段写 distribute 只认本线线状态 · DEC-312)」)
4. **本方法特有的反方问题**:① 我看的是派系口径(`hot_money_detail`)还是营业部口径(`lhb_inst`)?两层名字不通用;② 头部在买侧 —— 那谁在卖侧?头部撤 + 散户接才是这张榜最有信息量的形状;③ 这只票在不在 active 方向内?方向外的接力链只是新簇线索;④ 抱团 / 连续接力的 t20 与单席位一样差,我把它读成「强」还是「拥挤」?

## 席位换牌照识别 + 真假抱团 5 维 + 营业部地理特征

> 底座:PG `lhb_inst` 席位类型 × T+N(2026-06-05 ~ 09-04)+ 四个案例(大连黄河路 · 拉萨席位 · 量化派系 · 陈小群);案例里能 PG 的已订正,不能的标待证(见各小节)。

### 席位换牌照识别(同主力多席位 / 多营业部同主力)

| 模式 | 信号 | 含义 | 真案例 |
|---|---|---|---|
| **同营业部多席位** | 同营业部 1 天内出现 3-5 个席位(席位号差 1)| 单营业部内**1 个主力借多席位**伪装"机构集中"| 部分大营业部典型 |
| **多营业部同主力** | 不同营业部席位但席位编号 / 资金时序高度相关 | 1 个主力借多券商账户分散登记 | 余某 67 账户案 联动 |
| **拉萨群聚**(西藏多营业部)| 西藏 5+ 营业部同日同一只股票 LHB | 量化资金 / 部分游资集中地 | 拉萨天团 ✅ |
| **量化指数席位群聚** | 国金 / 华泰 / 中信深圳 / 中金多席位群聚 | 量化资金团队作业 + 算法交易 | 量化指数 ✅ |

**真查**:席位归属读库里现算的(`query_lhb_inst_detail` 每席 `hm_name` / `identity` · `get_trader_recent_actions` · 席位归属真在变动);`get_trader_profile` 是 2026-04-27 手填的静态画像,只作线索。

### 真假抱团 5 维度识别

| 维度 | 真抱团(主力共识)| 假抱团(操纵嫌疑) |
|---|---|---|
| **1 时序相关性** | 多游资席位入场时间分散(1-3 天先后)| 多席位**同分钟内**集中入场(<5 分钟)|
| **2 资金对冲** | 买一买二集中头部 + 卖一卖二散户 | 买一买二头部 A + 卖一卖二头部 B(对倒嫌疑)|
| **3 地理多样性** | 多地多券商分布(全国性) | **集中地理**(西藏 / 深圳 / 上海)|
| **4 主营业部跟随** | 同营业部历史持续真买入头部游资 | 短期突击(1-3 天)+ 缺少历史关联 |
| **5 题材纯度** | 单股 LHB 跟题材龙头同步 | 跨多题材分散 LHB(资金分散嫌疑)|

**真核**:5 维全 ✅ = 真抱团 · 信号强度 9-10 / 5 维 3-4 ✅ = 中性 / 5 维 ≤2 ✅ = 假抱团警示。

### 银河证券大连黄河路诱多案例(2026-01-26 · **待证**)

**旧文背景**:2026-01-26 银河证券大连黄河路营业部 LHB 大手笔买入 4.32 亿 / 卖出 5,300 万 / 净买入 3.79 亿 · 表象是"主力大笔进场看好"。**PG `lhb_inst` 2026-06-05 起才有**,2026-01 核不到;2026-06 ~ 09 该席位只在 5 个交易日出现 6 行(最大单笔买 5,068 万 · 001229 · 08-05),不是「高频席位」。手法描述保留作签名,数字待证(复算路径:补 2026-01 龙虎榜后 `lhb_inst where exalter like '%大连黄河路%'`)。

| 真核维度 | 数据 | 真识别 |
|---|---|---|
| 表象 LHB | 净买入 3.79 亿(高位)| 散户跟风诱导 |
| 5 维抱团真核 | 1 营业部独力买入 + 无其他头部游资协同 | **假抱团**(单 1 营业部诱多)|
| 资金对冲 | 买卖均在同营业部 | 对倒嫌疑 |
| 撤单率(microstructure-comprehensive 联动)| 集合竞价撤单率(诱多)| 假涨停信号 |
| **次日表现** | 高开 +3% 后快速跳水至跌停 | 散户接盘 = 主力出货完成 |

**教训**:LHB 单 1 营业部大手笔 ≠ 真主力进场 · 必查 5 维抱团 + 撤单率(microstructure-comprehensive)交叉验证。

**数据来源**:旧文引新浪财经 2026-01;PG 无法复核 → 待证。

### 拉萨天团真排名(✅ WebSearch 真核 2024 龙虎榜前 5)

**真核数据**:**拉萨天团**(西藏多营业部群聚)2024 年龙虎榜活跃度排名 **前 5** · 主要席位包括:
- 西藏赵老哥(国金证券 / 财通证券拉萨)
- 拉萨财通(财通证券拉萨营业部)
- 西藏东方财富广州天和路(方新侠关联)
- 多家西藏小营业部群聚

**操作风格**:
- 偏好题材龙头股 + 涨停板接力 + T+1 短线博弈
- 资金体量:单股 5000 万 - 5 亿(待证)
- **PG 复算(`lhb_inst` 11 个含「拉萨」席位 · 2026-06-05 ~ 09-04)**:买侧现身(n=1,820)t1 中位 −2.4% 胜率 37.0% · t5 −5.8% / 33.0% · t20 −11.2% / 28.5%;净买 >0 的(票,日)(n=879)t1 −2.3% / 38.0% · t5 −5.9% · t20 −10.8% · t40 −19.1%;群聚 ≥3 席位净买(n=250)t1 −2.6% / 37.4% 更差。旧文「t5 +5-8% / t20 +3-5% / t60 +1-3%」已订正:三个月窗口里 t1 起就是负的。

**解读口径**:拉萨席位现身 = 本票资金意图读数(题材情绪后段 / 短期高潮的出货形状),进四问与仓位 · 止损,和本线状态、次日承接一起读,不定段(DEC-312);对持仓 = 出口确认证据;对发现级标的只 `record_decision(action='watch_add')`。「2024 龙虎榜前 5」待证(`lhb_inst` 2026-06 起)。

**数据来源**:PG 2026-09-05 复算;旧文 WebSearch 2024 综述部分待证。

### 量化游资衰落识别(✅ WebSearch 真核)

**数据**:
- 「中金上海量化席位 2024-2025 累计 −49%」「华泰深圳益田路 −73%」「量化席位整体 +30% → −20%」三条**待证**(PG `lhb_inst` 2026-06 起;复算路径:补 2024-25 龙虎榜后按 exalter 聚合净买后 t20)
- **PG 可引**(`hot_money_detail` 2026-06-05 ~ 09-04):派系「量化基金」净买(n=411)t1 −0.1% 胜率 48.7% · t5 −3.3% / 36.8% · t20 −13.6% / 27.1%;「量化打板」(n=109)t1 +1.2% / 60.6% · t5 −0.3% / 46.7% · t20 −12.2% / 29.4% —— 量化派系 t1 略好、t5 起转差

**根因分析**:
1. 2024 监管加强(高频交易费率 + 申报撤单费)
2. 题材轮动加速(月级 vs 2020 季级)→ 量化模型 alpha 衰减
3. 个人投资者 / 主观游资 alpha 优势复苏

**读法**:**LHB 出现量化派系 ≠ 看好信号**;「跟单胜率从 60% 跌至 45%」待证(行业回测无来源);席位数据是本票资金意图读数,用于解读与出口确认,和本线状态、次日承接一起读(DEC-312)。

**数据来源**:PG 2026-09-05 复算;旧文 WebSearch 2025 综述部分待证。

### 营业部地理特征 hard-code

| 地理 | 主导游资 / 资金 | 特征 |
|---|---|---|
| **浙江(浙商绍兴 / 萧山)** | 章建平 | 中线 + 重仓单股 + 波段(浙江主力) |
| **广东(国泰君安顺德 / 招商深圳)** | 章盟主 / 小鳄鱼 | 题材主升 + 短线打板(华南游资) |
| **西藏(财通证券 / 国金证券)** | 拉萨天团 | 群聚短线 + T+1 接力 |
| **深圳(国金福田香梅 / 华泰益田路)** | 量化指数 / 量化群体 | 量化打板 + 高频接力 |
| **上海(中金 / 中信)** | 机构 + 部分量化 | 机构主导 + 量化跟随 |
| **北京(国泰君安总部 / 中信总部)** | 大资金 / 国家队 | 长线机构 + 国家队 |

### 陈小群信息造神识别(✅ 真案例)

**真背景**:2024-2025 陈小群通过抖音 / 雪球 / 微信群"信息造神" · 散户跟单 · LHB 出现"陈小群关联席位" · 但实际是**借势营销**。

**识别 5 维**:
1. **席位归属真核**:库里现算的派系口径(`query_lhb_inst_detail` 的 `hm_name` / `identity` · `query_hot_money_list`)vs 大V 自称(`get_trader_profile` 静态画像 2026-04-27 手填,只作线索 · `hot_money_detail` 74 个派系名里**没有「陈小群」**,`auto_profile.md` tier1 有条目但操作数 0 → 画像**待证**)
2. **历史胜率回测**:派系口径无此名 → 走营业部口径 `lhb_inst` 按 exalter 聚合(复算路径),不引印象数
3. **资金体量对照**:大V 喊单后 LHB 实际买入资金 vs 喊单宣称的"亿级抢筹"
4. **跟单衰减**:「t1-t5 看似有效 · t20-t60 普遍衰减」待证
5. **替代数据反向**(macro-info-comprehensive 替代数据 + skill-88 散户情绪):大V 喊单激增 + 散户讨论度激增 = 拥挤读数

## 跟本 cluster 与其他 cluster 联动

- **skill-24 游资识别**:席位 → 派系名 + 风格识别
- **skill-26 LHB 深度**:本方法输入 → 位级综合解读
- **skill-65 席位月度 / skill-66 游资群聚 / skill-68 派系胜率**:月度画像 · 5 维真假抱团 · 净买后 T+N
- **limit-move-comprehensive**(skill-25 梯队 · skill-67 时点 · skill-100 五维评分维度 5「游资出口」):LHB 阶段喂接力结构评估(出口确认口径 · 非必接力依据)
- **`trader_stats_weekly`(周六 · 时刻见 JOBS.md · 本地 0-LLM job)**:本方法 hotmoney_actions 结构化喂料 = 其定量画像(30 天净买 t1 / t3 溢价 · 一日游占比 · 题材偏好 · 联手网络)的定性补充;证据包资金段已带最新一周

## 工作流(Phase 1-3)

### Phase 1: PG + MCP 双源拉(D8.2)

- query_hot_money_detail 拉本股近 14 天派系买卖(hm_name · 替退役 seat_relay_chains · 审计 H)
- MCP 拉实时 LHB 14 天明细(防 PG 滞后)
- 席位身份读 `identity` / `hm_name`(§6.1 · 派系名认人 · 席位读数以库里现算的为准;`get_trader_profile` 静态画像只作线索);派系名以 `query_hot_money_list()` 的 hm_name 为准(样本 <40 的派系只入附注)

### Phase 2: 4 模式 + 4 阶段 + 对冲分析

- 模式判定:连续接力 / 抱团 / 接力断档 / 高位弃流(对照阈值)
- 阶段判定:t1 头部进 / t2 二线接 / t3 散户接 / t4 主力撤
- 买卖盘对冲分析:买一买二 vs 卖一卖二席位归属
- 主导派系识别:hm_name 派系 + 知名营业部(`lhb_inst.exalter`)
- 接力胜率查询:本股 + 主导派系 PG t1 / t5 / t20(`trader_stats_weekly` 最新一周)

### Phase 3: 综合信号强度 + 反方信号 + 输出

- `signal_strength` 1-10:按 4 模式 / 4 阶段 / 对冲结构三项定性合成(不做加权算术 —— 模式 / 阶段 / 对冲没有分值定义;数字是读数强度,不是赔率 · SKILL.md 常见错法「抱团 信号强度 9-10」);同形状 PG 行(t1 / t5 / t20 · 表源 + 窗口 + n)摆在旁边
- 列反方信号(可能让接力链推翻的量化条件)
- 输出 YAML + markdown 摘要

## 输出格式

```markdown
[Skill 11 · L1+L4+L7 · LHB 公布后当晚(研判场前) · 接力链 14 天]

---
lhb_decode:
  stock_code: "<示例代码>"
  stock_name: "<*ST 示例标的>"
  as_of_date: "2026-04-29"

  relay_pattern: 1_positive_relay   # 1_positive_relay / 2_cluster / 3_broken_relay / 4_top_exit
  current_stage: t2_secondary_relay  # t1_top_entry / t2_secondary_relay / t3_retail_relay / t4_main_exit
  signal_strength: 8
  cycle_phase: early_markup
  cycle_phase_basis: ["头部派系买侧 + 散户卖侧 · 净买额/成交额 18%(同桶 PG t1 胜率 63.7% · t20 34.8%)[PG:lhb_list]", "距点火 2 td · 人气榜 60 位 [PG:hot_rank_daily]"]

  relay_chain:
    - date: "2026-04-27"
      stage: t1_top_entry
      seats:
        - {name: "西藏赵老哥", trader: "赵老哥", side: buy, amount_yuan: 58_000_000}
        - {name: "浙商证券绍兴营业部", trader: "章建平", side: buy, amount_yuan: 32_000_000}
        - {name: "国泰君安顺德德民路", trader: "章盟主", side: buy, amount_yuan: 28_000_000}
      net_inflow_yuan: 95_000_000
      lhb_count_today: 3

    - date: "2026-04-28"
      stage: t2_secondary_relay
      seats:
        - {name: "西藏赵老哥", trader: "赵老哥", side: buy, amount_yuan: 42_000_000}
        - {name: "招商证券深圳上步中路", trader: "小鳄鱼", side: buy, amount_yuan: 26_000_000}
        - {name: "国金证券深圳福田香梅路", trader: "量化指数", side: buy, amount_yuan: 18_000_000}
      net_inflow_yuan: 78_000_000
      lhb_count_today: 5

    - date: "2026-04-29"
      stage: t2_secondary_relay
      seats:
        - {name: "国金证券深圳福田香梅路", trader: "量化指数", side: buy, amount_yuan: 28_000_000}
        - {name: "西藏赵老哥", trader: "赵老哥", side: sell, amount_yuan: -12_000_000}
        - {name: "华泰证券深圳益田路荣超", trader: "知名营业部", side: buy, amount_yuan: 15_000_000}
      net_inflow_yuan: 31_000_000
      lhb_count_today: 7

  dominant_traders:
    - trader: "赵老哥"
      lhb_appearances_3d: 3
      cumulative_buy_yuan: 88_000_000
      historical_win_rate_t5: 0.62
      historical_win_rate_t20: 0.55
      historical_win_rate_t60: 0.48
      profile_ref: "[KB:INDEX.md]"
    - trader: "量化指数"
      lhb_appearances_3d: 2
      cumulative_buy_yuan: 46_000_000
      historical_win_rate_t5: 0.58
      historical_win_rate_t20: 0.50
      profile_ref: "[KB:INDEX.md]"

  bid_ask_offset:
    pattern: "头部进 / 散户出"
    detail: "买一买二 = 赵老哥 + 量化指数(头部)· 卖一卖二 = 普通营业部 + 散户席位 → 看好信号"
    offset_score: 8

  relay_win_rate:
    本股_lhb_history_t5: "+8.5% (n=12)"
    本股_lhb_history_t20: "+12.3% (n=12)"
    主导游资_combined_t5: "+10.2% (1y · n=58)"
    主导游资_combined_t20: "+8.8% (1y · n=58)"

  disconfirming_signals:
    - "若 T+1 LHB 赵老哥变卖一(已经今日有 12M 卖出)+ 营业部接盘 → 升级到模式 4 高位弃流 · 信号强度跌到 1-2"
    - "若题材 skill-9 进入阶段 5 退潮 → 接力链断档可能性 +50%"
    - "若 <*ST 示例标的> 主升累计 >30% + 跟风游资接盘比例 >40% → 跟模式 4 阈值接近"
    - "若量化指数席位 5 日累计变卖出 → 接力链转向"

  citations:
    - "[MCP:query_hot_money_detail(stock_code=<示例代码>)]"
    - "[MCP:china-invest-china-market.get_lhb_detail@2026-04-29]"
    - "[PG:query_lhb_inst_detail@2026-04-29] 席位 hm_name / identity(库里现算 · 静态画像 get_trader_profile 只作线索)"
    - "[MCP:china-invest-china-market.get_trader_recent_actions@2026-04-29]"
    - "[KB:INDEX.md]"
    - "[KB:INDEX.md]"
    - "[PG:lhb_list stock_code=<示例代码> days_back=30]"
    - "[HIST:decisions skill_name=skill-11 stock_code=<示例代码>]"

---

## LHB 解读:模式 1 连续接力 · 阶段 t2 二线接力 · 信号 8/10 · cycle_phase early_markup

**接力链 3 天证据**:
- T-2 头部进:赵老哥 5800 万 + 章建平 3200 万 + 章盟主 2800 万 · 头部抱团 9500 万净流入
- T-1 二线接:赵老哥继续 4200 万 + 小鳄鱼 2600 万 + 量化指数 1800 万 · 接力健康
- T+0 信号转变:赵老哥变卖 1200 万 + 量化指数继续 + 营业部接盘 → t2 进 t3 边缘

**主导游资历史胜率**:赵老哥 t5=62% / 量化指数 t5=58%(对照 KB profile)

**对冲分析**:头部进 / 散户出 · offset_score 8 · 看好

**反方关注**:T+1 LHB 若赵老哥继续卖 → 升级模式 4 高位弃流。
```

## Dependencies

- **MCP**:china-invest-china-market(LHB / 席位画像 / 同题材股 / 涨停梯队) · china-invest-query-intraday(K 线 query_daily_quotes)
- **数据源**:query_hot_money_detail(每日游资买卖 hm_name 真名 · 替退役 seat_relay_chains · 审计 H)· decisions(读历史)
- **知识库**:trader-profiles/<name>.md(平铺 6 份)+ hot-money/traders/auto_profile.md + tenbagger-genesis/INDEX.md(案例目录 profile / lifecycle / triggers / system-lessons 四份)+ data_freshness_windows.md;本股历史 LHB 走 PG `query_lhb_list` / `query_lhb_inst_detail`
- **配套**:skill-24 / 26 / 65 / 66 / 68(本 cluster)· limit-move-comprehensive(skill-25 / 67 / 100)· theme-comprehensive(龙头识别)
- **下游消费方**:证据包资金段 · 裁决庭 D0 游资出口读数 · 持仓法庭段 A 出口确认 · `trader_stats_weekly`(周六 · 时刻见 JOBS.md 定量画像对账)

## 真投资规则锚点

- **头部派系是接力链锚** · 头部买一买二 = 主力锚 · 头部撤 + 散户接 = 出口确认(买侧席位怎么读见 `hot_money.seat_buy_intent_only`)
- **LHB 公布后当晚是解读窗口**(T+1 早盘前解读完);「错过窗口 alpha 衰减 50%」待证
- **4 模式的差别是读数不是赔率**:PG 里模式 1 / 2(连续接力 / 抱团)只在 t1 ~ t5 有相对优势,t20 与单席位一样差;模式 3 / 4 是出货形状(本票资金意图读数 · 不定段 · DEC-312)
- **接力胜率必查真历史** · `trader_stats_weekly` 最新一周 + `query_hot_money_detail` 序列 · 不允许凭印象给胜率
- **不出 action 不产买入建议** · 接力链是解读输入 · 买入裁决唯一归裁决庭段 B · 持仓出口确认交段 A · 发现级标的 `watch_add`
- **推送纪律不在本文**(卡归任务 · 红线 9 见任务 spec);本方法给完整接力链细节

