> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 83 · 反共识雷达

> 类型:挑战类

## 一句话定位

> 5 模式反共识扫描 · 第二层思维(市场已经知道什么 · 还没知道什么)· 给反向投资 disconfirming evidence。

## 输入契约

- `subject`(必需):查询主题(stock_code / theme / market_index)
- `mainstream_view`(必需):当前主流共识描述

## 输出契约

- `consensus_judgment`:反向信号强 / 中性 / 共识合理(3 档)
- `pattern_hits`:5 模式触发清单
- `second_layer_thinking`:第二层思维 3 层分析
- `disconfirming_evidence`:反方证据(每条同一行带来源标签 · 写到读数说完为止)—— 本方法产出可直接作反向证据门那条 `disconfirming_evidence` 的引用(门怎么判见任务 spec 与 AGENT_IDENTITY)
- `cycle_phase_counter`:模式命中翻成的段读数(模式 2 / 5 / 6 = 拥挤读数,进仓位与止损、不定段 —— 段写 `distribute` 只认本线线状态派发确认 · DEC-312;模式 1 排除门通过 → `accumulate` 候选;依据 ≥2 条)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻)
- `citations`:4 类标签
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**

## 5 模式定义 hard-code

### 模式 1 · 极度悲观底部

🔴 **跑本模式前必须先过「基本面崩塌排除门」**(2026-08-12 补 · L-FAIL-2026-05-07 三安光电 600703
系统级失败的直接教训 —— 当初写进 `known_limitations.md` 待 RFC,**RFC 从没写成,这条边界丢了 3 个月**)。

**为什么必须有这道门**:「全市场看空 + 估值历史最低 + 卖方评级集中减持 + 散户离场」
在**便宜的好公司**和**正在崩塌的公司**身上**长得一模一样**。600703 那次:实控人国监级留置 +
总经理留置 + 司法处置通道大宗连续折价 −8%~−15% 倾倒,而系统读成「机构冷板凳 → 极度悲观底部 →
反向买入」,还把司法倾倒读成「机构吸筹」。**这是本系统有记录以来离钱最近的一次误判。**

**命中以下任一 ⇒ 本模式直接判 false,禁止出反向买入,改走治理风险路**:
1. 实控人 / 董监高 **留置 / 调查 / 立案**(任何级别)
2. 控股股东股份 **冻结 / 司法处置 / 拍卖**(⚠️ 系统**无冻结数据表**,2026-08-12 用户拍板不建表
   ⇒ 只能靠 `search_announcement` 公告扫 + 大宗接盘方形态判读,**这是已知的降级,不是遗漏**)
3. **卖方覆盖归零 / 卖方弃守**:研报 90 天空窗 **且** 共识 EPS 覆盖 <3 家;或覆盖停更率 `sellside_stale_ratio` ≥0.5(180 日覆盖券商里最近一份 >60 日 · kill 预核 `sellside_abandon`)
   —— ⚠️ **反直觉**:这不是「机构还没发现的冷板凳」,大概率是**卖方主动放弃覆盖**
4. 年报转亏 + 单季净利同比 −50%+
5. 退市风险警示 / ST / *ST(已含 / 提示中 / 预警)
6. 大宗交易连续折价 **且** 接盘方非机构非游资(`seg2.block_30d.buyer_mix` 逐主体看)
   —— ⚠️ **反直觉**:折价 ≠ 机构吸筹;**司法处置倾倒也长这样**

- **特征**(排除门通过后才看):全市场看空 + 估值历史最低 + 散户离场 + 主力悄悄进
- **量化阈值**:
  - 雪球热搜负面 + ETF 申赎流出 ≥3 日累计 -10 亿+
  - 估值历史 5% 分位以下
  - 卖方研报评级集中减持 / 卖出(⚠️ 与上面第 3 条区分:**有覆盖但看空** ≠ **没人覆盖**)
  - 散户开户 / 交易量低位
- **反向信号**:`accumulate` 候选 —— 段位是必答判断不是闸:要下注须写清为什么现在就是买点(≥2 条读数 · DEC-287 E-1),写不出就进方向图挂 advisory 观察腿等点火(埋伏仓 1~4 周 alpha 为负是读数);本方法不出「反向买入」动作 · **排除门未过 ⇒ 无此信号**

### 模式 2 · 极度乐观顶部
- **特征**:全市场看多 + 估值历史最高 + 散户狂热 + 主力撤
- **量化阈值**:
  - 弱手热度三源:人气榜(`query_hot_rank`)+ 热搜词(`query_hot_keywords` · 东财不是雪球)+ 弱手接盘度分位 ≥0.9(博弈表);抖音无数据面,央视联网现查(alt-data 已随 DEC-265 退役)
  - 估值历史 95% 分位以上(指数级读 `query_index_valuation`:创业板 pe_ttm 37.7 · 2023 起分位 68%;个股走 `query_daily_quotes` pe_ttm 序列)
  - 卖方共识 EPS 30 天上调 ≥5 家 / 评级买入同质化 —— 机械读数 = 博弈表卖方覆盖阶段 `sellside_stage = over_consensus`(≥5 家 或 >2 家且 30 日 +≥3 · `query_game_state` · 深页「卖方 过度共识(…)」· DEC-263 E2)
  - 散户狂热(公募爆款 / 行业公募超配 ≥1.5×〔`capital_sponsor` · E3〕+ 人气榜进 top 10:首日 t20 −14.0% / 25.5% · n=248 · `hot_rank_daily` 2026-06 ~ 09)
- **反向信号**:拥挤读数 —— 进仓位与止损、不定段;派发看本线线状态(H 高度断层 · B 广度收缩过半 · L 亏钱效应 · M 昨停股今日亏钱 · 两类同时成立 = 线待分流 · 次日仍成立 = 派发确认 · DEC-312):派发确认的段与动作见 `phase.line_state`,持仓法庭段 A 出终态时 `evidence_tag='distribution'`

### 模式 3 · 政策预期反转
- **特征**:政策预期落空 / 超预期反转
- **量化阈值**:政策落地 vs 预期 ±2σ
- **反向信号**:
  - 政策预期落空 → 标的下跌但已 priced in → 方向图论点(买点等点火,不追跌)
  - 政策超预期 → 跟风共识(此情况非反向;首板日是点火不是派发)

### 模式 4 · 业绩拐点 α
- **特征**:亏损股突然扭亏 / 高增长拐头
- **量化阈值**:
  - 扭亏:连续 4 季度亏损 → Q1 业绩同比 +30%+ 改方向
  - 拐头:连续 4 季度高增长 → Q1 业绩同比 ≤+10% 减速
- **反向信号**:
  - 扭亏 = 方向图候选(`realize_basis='earnings_window'` 的兑现依据;下注仍等点火)
  - 拐头 = 拥挤读数(主流仍乐观 · 进仓位与止损 · 持仓答段;段写 `distribute` 只认本线线状态派发确认)

### 模式 5 · 题材熄火
- **特征**:主线突然没人提 / 媒体停止报道
- **量化阈值**:
  - 雪球热搜从 top 5 跌至 top 30
  - 抖音财经停更 ≥3 日
  - 板块涨停股从 ≥10 只 跌至 ≤3 只
- **反向信号**:
  - 主流认为题材结束但业绩未兑现 → 方向图论点不因短期没涨退役(研究层)
  - 主流认为还行但热度跌 → 拥挤读数转弱(涨停潮顶次日集体跌停:商业航天 2026-01-12 52 只 → 01-13 33 只跌停 = 线状态 B + L 同日成立 · 线待分流 · DEC-312)

### 模式 6 · 利好兑现下跌(2026-05-09 全审计 ship · P0 类 8 中国市场特色补全)

> 案例底座(2026-09-05 PG `benchmark_quotes` + 联网核):GDP 2024-01-17 +5.2% 当日上证 −2.09%,01-26 → 02-05 六连跌 −7.1%(旧「跌 11.74%」对不上上证;中证 1000 01-16 → 02-05 −22.5% · 创业板 −10.8%)+ 茅台 2024-10-26 三季报净利 Q3 单季 +13.23% ✅

**特征**:**A 股最经典"利好陷阱"模式** — 政策利好公布 → 涨 → 基本面验证利好 → 散户追高 → 1-2 周回吐 50-70% 涨幅

**量化阈值**:
- **政策/事件公布后涨幅 +5-15%** 短期
- **机构提前离场**:主力·外资在利好公布当天净卖出(同时散户持续买入·北向 daily 退役·改个股资金流/大宗)
- **估值膨胀**:PE 从 30 倍涨至 80-100 倍 + 业绩验证"不如预期" → 估值回归
- **利好兑现窗口**: 公布后 7-14 天散户接力进场 → 21 天后股价回吐至公布前水平 ±5%
- **共识同质化**: 卖方共识 EPS 30 天上调 ≥5 家 / 评级买入同质化 → 共识 priced in

**反向信号**:
- **政策利好公布当天 + 主力净卖出** → 出货意图读数(单子大小的资金流是意图读数之一 · 同源序列内看方向 · 不定段 · DEC-312;身份读数另读前瞻校准表)
- **业绩超预期但股价跌** → 方向图论点 + 观察腿(过度悲观 · 买点等点火)
- **GDP / CPI / PMI 数据超预期但 A 股跌** → 市场级背景(regime 是背景不是闸 · DEC-212;环境档只是顺势账的预算表(见规则 `env.gear_system_new_only`)· DEC-283 R1)

**真案例**(✅ WebSearch 真核):
- **GDP 2024-01-17 +5.2% 超预期 → 上证当日 −2.09%,01-26 2910 → 02-05 2702 六连跌 −7.1%**(PG `benchmark_quotes`;中证 1000 01-16 5539 → 02-05 4293 −22.5% · 创业板 −10.8%;旧「2 周跌 11.74% / 全 A 最低 3666.03」待证)· 反映"经济好反而利空"散户认知反转
- **茅台 Q3 2024 利好后增速放缓**(2024-10-26 公告 · 联网核 ✅):前三季度营收 1231.23 亿 +16.91%(旧 16.95 已订正)/ 净利 608.28 亿 +15.04% · Q3 单季净利 191.32 亿 +13.23%(增速放缓)· 之前媒体期待 +20% · 利好公布后股价继续阴跌反映共识 priced in
- **某股 XXXXXX 估值膨胀 vs 业绩(2025-04-01 → 12-31 · PG `daily_quotes`)**:股价 +124% · EPS(TTM)+33% · PE(TTM)24.3 → 40.7 · 对数拆分估值 64% / 业绩 36%(旧「+108% · 60 / 40」方向对数订正)· 2026-05-06 候选决策按模式 6 走 wait_catalyst(KB `user_personal_decisions/XXXXXX_huidian/`)

### 6 模式综合判定(命中数 → 段读数 · 动作归庭)

| 模式命中数 | 反向信号强度 | `cycle_phase_counter` | 去向 |
|---|---|---|---|
| 0 命中 | 共识合理 | 不改主分析的段 | 无反方 |
| 1-2 命中 | 中性 | 依据里写命中项 | 观察腿条件写清证伪位 |
| 3-4 命中 | 反向信号强 | 模式 2 / 5 / 6 为主 → 拥挤读数(进仓位与止损 · 不定段;段写 `distribute` 只认本线线状态派发确认 · DEC-312);模式 1(排除门过)/ 3 / 4 为主 → `accumulate` 候选 | 买入侧 = 反向证据门的那条;持仓侧 = 段 A 议案证据 |
| 5-6 命中 | 极度反向 | 同上 · 依据齐 | 主攻排除看所属市场线线状态(派发确认 / 线待分流 ⇒ 不列主攻 · DEC-313);研究层改方向图论点 |

**读法**:治理黑天鹅命中(模式 1 排除门任一条)= 直接判 false,不存在「顺向」(买入侧:走不掉类硬旗由机器拦 · 其余是第 ⑤ 行必答的反向读数;持仓侧:最强离场证据 · AGENT_IDENTITY §5「红旗与治理」);模式 6 + 大 V 喊单 = 拥挤 / 出货读数(不定段 · 进仓位与止损 · 持仓侧交段 A 议案;段写 `distribute` 只认本线线状态派发确认 · DEC-312)。旧「反向减仓 / 反向清仓 / 反向重仓」动作列已剥:本方法只给段与证据,仓位与出场归 AGENT_IDENTITY §5 与裁决庭。

## 第二层思维 hard-code

```
第一层思维:基于公开信息的直觉(主流共识)
   → "AI 算力主线 · 寒武纪上涨 · 应该买"

第二层思维:市场已经知道这个吗?
   → 雪球热搜第 1 + 抖音 + 央视 = 全市场已知
   → 信息已 priced in · 不再是 alpha

第三层思维:那真正还没人知道的是什么?
   → 业绩兑现度 / 估值过高时的均值回归 / 切换信号
   → 反向应该警惕顶部
```

## D8.2 · MCP 反向数据查

```
- mcp__china-invest-query-intraday__query_hot_keywords()
- mcp__china-invest-query-intraday__query_hot_rank(<theme>)
- ~~mcp__china-invest-alt-data__get_cctv_finance_keywords~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()
- ~~mcp__china-invest-alt-data__get_douyin_finance_topics~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()
- ⛔ ~~`get_etf_subscription_flow`~~ **已退役 2026-08-18 · 别调**(它从不返申赎流:不传参 ⇒ akshare 默认 `fund='511280'` 一只债券 ETF 的净值史) ⇒ 「Δ份额=申赎方向」走 `mcp__china-invest-query-intraday__query_etf_fund_daily` 的 `fund_share_wan`(全部场内 ETF · iFinD · DEC-230)/ 旗舰四档 PG `etf_quote_daily.fd_share`
- mcp__china-invest-china-market__get_consensus_eps(<CODE>)
- mcp__china-invest-china-market__get_research_reports(<CODE>, days=90)
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=8)
- mcp__china-invest-china-market__get_main_capital_flow(<CODE>)
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=30)
- mcp__china-invest-china-market__get_theme_sentiment(<theme>)
```

## D8.3 · 知识库引用(反方视角)

- `knowledge-base/historical-traps/ariston_28_analogs/`(极端样本对照)
- `knowledge-base/consensus-tracking/<CODE>/history.md`(共识反转历史)
- `knowledge-base/mental-models/`(逆向思维 + 第二层思维)

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确反方判断**:consensus_judgment 3 档之一(反向信号强 / 中性 / 共识合理 · 不允许"也许")+ pattern_hits X/6(明确数)+ `cycle_phase_counter`(四态 · 依据 ≥2 条)
2. **反方证据**(写到读数说完为止):每条命中模式的具体数据 + 第二层思维证据(如"雪球热搜第 1 + 抖音 + 央视 三源命中 = 全市场已知 priced in" / "人气榜进 top 10 首日 · 同形状 t20 −14.0% / 25.5% [PG:hot_rank_daily n=248]")+ 数据来源
3. **反方证伪条件**:一句机器可判 · 量化 · 明确"什么数据出现就推翻反方判断 · 让主流共识重新成立"(如"30 天内雪球热搜跌出 top 10 + 卖方共识 EPS 修正 ±10% 内稳定 + 估值修复至历史 70% 分位以下 + 人气榜退出前 100 → 反共识信号削弱")
4. **本方法特有的反方问题**:① 模式 1 的排除门六条逐条查了吗 —— 便宜的好公司和正在崩塌的公司长得一样;② 「已 priced in」的证据是三源命中,还是只有一源?③ 模式 4 / 5 的方向图论点,买点在哪(点火),不是「现在便宜」;④ 模式 6 的资金流方向是同源序列吗;⑤ 反向信号强不等于反向动作:段答了吗、动作归庭了吗

## 输出格式

```markdown
[Skill 83 · L1 实时 + L4 30d · 反共识雷达]

---
challenge:
  skill: skill-83-consensus-radar
  subject: "AI 算力主线 / 688256 寒武纪"
  mainstream_view: "AI 算力主线主升 · 寒武纪还有 50% 上行空间"

  consensus_judgment: "反向信号强"
  cycle_phase_counter: "unknown"  # 依据:人气榜第 1 [PG:hot_rank_daily];共识 EPS 30 天上调 8 家 / 评级买入 25 · 增持 0 [MCP:get_consensus_eps / get_research_reports] —— 拥挤读数进仓位与止损、不定段;派发看本线线状态(DEC-312)
  consensus_score: 9   # DEC-109 Phase 7 · 0-10 共识强度(10=极度一致 / 0=信息空白)· 供调用 task 经 record_decision 落 decisions.consensus_score(F-01 接通)· 极度乐观顶部命中=强共识 9
  pattern_hits:
    极度悲观底部: false
    极度乐观顶部: true   # 主流极度乐观
    政策预期反转: false
    业绩拐点 α: false
    题材熄火: false
    hits: 1

  second_layer_thinking:
    第一层: "AI 算力主线 + 寒武纪龙头 = 上涨"
    第二层: "市场已经知道这个吗?是的 · 雪球热搜第 1 + 抖音 + 央视 + 估值 95% 分位"
    第三层: "市场已知 = 信息已 priced in · 反向应该警惕顶部 + 业绩兑现度疑虑"

  disconfirming_evidence:
    - "[PG:hot_keywords_daily@<date>] 寒武纪东财热搜第 1 = 散户极度乐观(拥挤读数)"
    - "[MCP:get_consensus_eps] 卖方共识 EPS 30 天上调 8 家 / 下调 0 = 共识极度乐观"
    - "[MCP:research_reports] 评级买入 25 / 增持 0 = 共识同质化"
    - "[KB:consensus-tracking/] 上次共识极度乐观后 60d 收益 -25%"
    - "[HIST:decisions skill-83 历史] 类似 mode 2(极度乐观顶部)5 案例 · 4 后续 -20%+"

  falsification: "若 30 天内出现:① 雪球热搜跌出 top 10 + ② 卖方共识 EPS 修正 ±10% 内稳定 + ③ 估值修复至历史 70% 分位以下 + ④ 散户情绪降温 → 反共识信号削弱 · 主流共识合理 · 不再警示"

  citations:
    - "[PG:hot_keywords_daily@<date>]"
    - "[PG:hot_rank_daily@<date> AI 算力]"
    - "[MCP:get_consensus_eps 寒武纪]"
    - "[MCP:get_research_reports 90d]"
    - "[KB:consensus-tracking/]"
    - "[HIST:decisions skill-83 5 历史]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## ═══ Stage 2 · 反共识雷达 ═══

**模式 2 极度乐观顶部命中**:
- 雪球热搜 + 抖音 + 央视 三源极度乐观
- 估值 95% 分位 · 卖方共识同质化
- 第二层思维:全市场已知 = priced in
- **反向信号强** · 拥挤读数(进仓位与止损 · 不定段)· 派发看本线线状态(段与动作见 `phase.line_state` · DEC-312)

---
```

## Dependencies + 真投资规则锚点

- 不出 action · 只挑战
- 5 模式 hard-code · 不允许凭感觉判反共识
- 第二层思维核心 · 防顺向 priced in
- 不识别个人状态 · 永久禁止

