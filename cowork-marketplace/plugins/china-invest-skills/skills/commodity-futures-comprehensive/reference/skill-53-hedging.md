> 📌 **住址变更(DEC-287 L-6 · 2026-10-14)**:本件自 `derivatives-hedging-comprehensive`(入口已降 reference · 留档)迁来,现住 `commodity-futures-comprehensive`;读法入口见本簇 SKILL.md 方法表。

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 53 · Hedging · 「怎么对冲持仓」在本系统怎么答

> 类型:工具类 · **对冲在本系统不是动作**:账户全现金、无融资、无期权 / 期货 / 港股通交易通道(DEC-214);系统性风险的家在三处(哨兵降档 · 持仓法庭离场证据与保护位 · 以损定仓与现金线),本文的产出是**把用户的(略)翻成这三处的现状 + 概念解释**,不出 `hedging_grade` / `combined_strategy` / 覆盖度 / 成本预算。

## 一句话定位

> 先立账户边界一句,再指出「系统性风险」在系统里三个家的当前读数,最后才解释 β / 相关性 / 对冲比例 / 成本类型这些概念 —— 概念是解释,不是方案。

## 输入契约

- `trigger_source`(可选):用户的问法来源(持仓回撤 / 美股大跌 / (略))
- `holdings`(可选):持仓 code 列表(读证据包持仓页,不另查)
- `evaluation_date`(可选)

## 输出契约(判断字段)

- `boundary_line`:一句(全现金 · 无衍生品通道 · 对冲不是动作)
- `risk_home`:三处家各一格现状(哨兵档位 · 每仓保护位 / 兑现腿 / 离场证据 · 现金线与同批敞口),读证据包与持仓页,阈值与时刻见 spec
- `concept_facts`(可选 · 用户追问时):β / 相关性 / 对冲比例算式 · 四类工具的机制与成本类型 · 本系统无对应物
- `market_face`(可选):PCR · 50ETF 实现波动率分位(见 skill-79)
- **不出 hedging_grade / combined_strategy / allocation / cost_pct / expected_protection**

## 系统性风险的三个家(方法论 · 本系统现状式)

| 风险 | 家 | 机制(现状) | 本文怎么答 |
|---|---|---|---|
| 隔夜外盘极端波动 | `overnight_sentinel`「美股隔夜 = 读数不拦 · 竞价腿对自己的带」 | `sentinel_precheck` 读标普 / 纳指期货与现货取更差者(DEC-277 ③)· 市场级只印读数、竞价腿按方向 β 对自己的带(DEC-277 ③′ · 规则住 spec)(cross-market cluster 有 SPX 隔夜桶读数:≤ −2% 次日低开率 92% / 收跌 56%) | 报当日 `_MARKET_` 行档位;不改腿 |
| 单仓结构 / 论点破坏 | 持仓法庭(daily_council 段 A)· `holding_thesis` 五类离场证据 · 保护位只升不降 · 兑现腿 | reduce 必带 `evidence_tag` + 数据;「浮亏 X%」不是理由(闸门 14);到期必办终态(DEC-214 C-4) | 报每仓保护位 / 兑现位 / 到期日与最近一次证据 |
| 组合层敞口 | 以损定仓(DEC-193):仓位 = 风险预算 ÷ 灾难止损宽度(四个数取最小 · `sizing.risk_budget_only`)· 单只上限(`SINGLE_CAP` 与个股成交额容量取小 · 单只合计含已有仓与加仓)· 总敞口对现金线与程序底线、顺势账另过环境档预算表(见规则 `env.gear_system_new_only`)· 持仓只数上限随资金动态(程序底线 · 只管买入侧 · `sizing.holdings_count_dynamic`)· 同批多只自查合计 | 现值见 SYSTEM_NOW §2;`solo_size` 与 `size` 并排 | 报现金线余量与最坏敞口(在途建议印最坏敞口) |

「对冲」在这套设计里被三处家替代:**不建对冲仓,靠仓位、保护位、离场证据和现金线**。用户若在系统之外有期权 / 港美股账户,本文只解释概念,不产指令(账户边界句的依据关账时问)。

## 概念事实(方法论 · 保留算式,删档位规则)

- **组合 β** = Σ(权重 × 个股 β);**对冲比例** = 组合 β × 覆盖度(覆盖度是决策者选的数,本系统不选);**β 中性度** = 1 − |组合 β − 1|(β 1.0 → 100% · 1.3 → 70% · 0.5 → 50%);对冲工具与持仓的相关性要为负且绝对值够大才有效(常用门槛 |ρ| > 0.7 是行业惯例,不是本系统数据)。旧「β > 1.3 → 50% 对冲 / 1.0 ~ 1.3 → 20 ~ 30% / … / 覆盖度 = β × 0.3 ~ 0.5 / 总成本 < 5% / 对冲不超过持仓 80%」是档位规则,无数据面,删。
- **四类工具与本系统对应物**:

| 工具 | 机制 | 成本类型 | 本系统对应物 |
|---|---|---|---|
| ETF 认沽(50 / 300 / 500 / 创业板 / 科创 50) | 买虚值认沽锁下行 | 权利金(近月 P3000 0.9% · 远月更贵 · 现查 · skill-51) | 无期权通道;下行的家 = 保护位 + 现金线 |
| 融券个股 / 板块龙头 | 借券卖出做反向 | 券商费率(合同项)· 2024-07 起融券保证金 100% · 转融券暂停 | 无融资通道;个股风险的家 = 离场证据 |
| 反向 / 跨市场 ETF | 港 / 美股反向 ETF 或跨市场同向对冲 | 管理费 + 账户 | 境内场内无反向 ETF;无港美股通道;外盘的家 = 哨兵美股读数 |
| 板块对冲(多个股 + 空板块 ETF / 期指) | 剥离板块 β | 需融券 / 期指 | 无通道;板块风险的家 = 方向图与研判场主攻线(缝合主线 · DEC-289 P2) |

## 9-24 算式示例(订正 · PG `benchmark_quotes` / `etf_quote_daily`)

- 2024-09-23 → 09-30(六个交易日):上证 2749 → 3336(+21.4%)· 上证 50 2243 → 2755(+22.8%)· 沪深 300 3213 → 4018(+25.1%)· 50ETF 2.330 → 2.909(+24.8%);10-09 单日 上证 −6.62% · 50ETF −7.22%。
- 若持有 10% 等值的指数反向敞口(算式,不是本系统的仓):这六天少赚约 2.2 ~ 2.5pp,10-09 少亏约 0.7pp —— 「对冲是双刃剑」的量级示例;旧「大盘 +12.81% · 持仓 +15% · 对冲反向 −12.81% · 少赚 1.3%」用的是另一窗口(09-20 → 09-27 上证 +12.8%)的数,且「持仓 +15%」无出处。
- 「9-22 持仓 6 只 β 1.05 · 买 50ETF 9 月认沽权利金 0.05 / 股价 2.5」是示例数,不是真案例(50ETF 09-23 收 2.330)。

## 数据面(2026-09-05 核)

- 三处家的读数都在证据包 / 持仓页 / 哨兵预核包里,先用包行;ad-hoc 才 `query_intraday` / `list_active_holdings` / `list_holding_theses`。
- 期权面:期权读口随 options_market 服务器退役(DEC-265 · 2026-10-03) · 链 / PCR 联网现查上交所期权页 · 实现波动率走 PG `etf_quote_daily`(skill-79)。
- 境内反向 ETF:场内无;港股 / 美股反向 ETF 走 `get_hk_stock_daily` / `get_us_stock_daily` 只能看,不能交易。

## 历史决策对照(D8.4)

`decisions` 无 `hedge_used` 字段,`[HIST:decisions where hedge_used=true]` 不存在;历史对照只对持仓票走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`;会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`boundary_line` · `risk_home`(三格带当前读数与指向的 spec)· `concept_facts` · `market_face`。
- 本方法特有的反方:① 「不对冲」不等于「不管风险」—— 三处家有没有真的在动(保护位是不是还在成本下 · 兑现腿有没有挂 · 哨兵档位今天是什么);② 概念算式(β × 覆盖度)最容易被顺手写成方案,写了就是越界;③ 「β 中性」需要做空工具,本账户没有,别用它做承诺;④ 用户若真在系统外做了对冲,系统的仓位与敞口读数不含它,要说明口径。

## 输出格式

```markdown
[Skill 53 · 对冲之问]

hedging_answer:
  date: "YYYY-MM-DD"
  boundary_line: "账户全现金 · 无期权 / 期货 / 港股通通道(DEC-214)· 对冲不是本系统动作"
  risk_home:
    sentinel: "美股极端波动 <档位 · 预核包 _MARKET_ 行> · 阈值与时刻见 overnight_sentinel spec"
    holdings: ["<code name> 保护位 <价> · 兑现腿 <价 / 到期日> · 最近离场证据 <tag · 日期>", "…"]
    envelope: "现金线余量 <%> · 同批最坏敞口 <%> · 单只 ≤ SINGLE_CAP · 顺势账环境档预算 <档 · %>(现值 SYSTEM_NOW §2 · DEC-283)"
  concept_facts: ["组合 β = Σ 权重 × β · 对冲比例 = β × 覆盖度(覆盖度不是本系统的输出)", "…"]
  market_face:
    pcr_volume: <WS>
    rv20_50etf: <PG>
  citations: ["[PG:evidence_pack_daily@<date> 持仓页]", "[PG:mechanical_precheck_daily@<date> us_shock]", "[WS:上交所期权页@<date>]", "[KB:historical-traps/2024-2026/INDEX.md]"]
```

## Dependencies

- MCP:`mcp__china-invest-query-intraday__*`(证据包 / 持仓页)· `mcp__china-invest-ledger-read__*`(持仓论点)· `~~mcp__china-invest-options-market__get_etf_option_pcr~~(期权工具已退役 · DEC-265 · 账户无期权通道 · PCR / IV 联网现查)`
- PG 表:`evidence_pack_daily` · `mechanical_precheck_daily` · `holding_thesis` · `etf_quote_daily`
- 知识库:`historical-traps/2024-2026/INDEX.md`(9-24 前后指数与期权面补数)

## 读法锚点

- **对冲不是动作** · 边界一句先立
- **系统性风险有三个家** · 报现状不报方案 · 阈值与时刻见 spec
- **概念是解释** · β / 覆盖度 / 相关性 只给算式与定义,不给档位
- **9-24 只作算式示例** · 09-23 → 09-30 上证 +21.4% · 50ETF +24.8% · 10-09 −7.22%
