> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 64 · 信息分类路由(元方法 · 归类 + 真实性核查 + 路由)

> 类型:数据类(元方法 · 不出 action)· 宿主:哨兵预核包 `llm_required` 公告 / 快讯语义判读(归类不新增裁决权 · 否决只认四类前缀)· 隔夜机会增量段语义 · 段 0 / 作战台两场 `event_inbox` 行 · 周会周末扫底政策 WebSearch ·用户对话(略)

## 一句话定位

> 调用方粘贴新闻 / 公告 / 研报 / 朋友圈推荐 / 大 V 喊单 → 五类归类 + 四步真实性核查(来源 / 时间戳 / 跨源 / MCP)+ 红旗警示 + `routing_brief` 标准化上下文 → 交给下游 cluster;本方法只路由不裁决,归类结论**不新增裁决权、不加仓位、不出买卖**。两条口径先记住:**新闻 ≠ 披露**(`cls_telegraph` 是媒体快讯,公告是公司披露;证据包「近 3 日公告」主源 2026-08-29 已换官方公告,快讯只作增量)· **查不到 ≠ 没发生**(快讯是 sina / reuters / em / ths / futu / bloomberg 多源并集,单源可用时覆盖面收窄要如实标 —— 2026-08-04 路透光模块禁令中文源 36 小时 0 条的教训)。

## 输入契约

- `raw_text`(必需):原始信息文本(可粘贴 / 链接摘要 / 截图 OCR 文本)
- `source_hint`(可选):来源提示(雪球 / 公告平台 / 朋友圈 / 大 V 名 / 研报)
- `urgency_hint`(可选):紧急度(立即 / 24h / 几日)

## 输出契约(判断字段 · 不出 action)

- `info_category`:五类之一(policy / earnings / theme / circle / research_report)· `subcategory`:子类 · `category_confidence`:归类把握(只落库不上卡 · ≤6 时输出多类候选)
- `entities_extracted`:stock_codes(name 一律 MCP 真核)/ industry_names / theme_names / dates / company_names
- `urgency_grade`:immediate / within_24h / within_7d / longer_term(只描述时效,不写时刻)
- `data_truthfulness_check`:source_reliability(1-10)· timestamp_valid · cross_source_count(独立源数 · 同稿转发不重复计 · 单源标「覆盖面收窄」)· mcp_validation · truthfulness_grade(high / medium / low / fake)
- `recommended_downstream_skills`:下游 cluster 清单(name + reason + priority + 调用顺序)· `routing_brief`:标准化上下文 · `red_flag_warnings`:内幕 / 谣言 / 喊单 / 群发
- `citations` 4 类 · `training_data_pct` = 数据类无来源占比(推理句不计 · 目标 0 · DEC-219);**不出 action**(去向由下游 cluster 与宿主 spec 决定)

## 五类归类(方法 · 关键词只作触发提示 · 路由到 cluster)

| 类 | 子类 | 关键词触发(提示) | 路由(cluster) |
|---|---|---|---|
| 1 政策 policy | 国务院 / 行业部委(科技部 · 工信部 · 国资委 · 证监会)/ 央行 / 财政部 / 地方 | 国务院 · 国办 · 国资委 · 工信部 · 央行 · 财政部 · 证监会 · 发改委 · 新规 / 通知 / 意见 / 部署 | `skill-77`(事实层 · 定价段形态)+ `theme-comprehensive`(政策周期 alpha · 新主线)+ `limit-move-comprehensive` skill-31 / 75(注册制)· `governance-risk-comprehensive` skill-32(退市)+ `cross-market-comprehensive`(全球宏观传导) |
| 2 业绩 earnings | 业绩预告(预盈 / 预亏)/ 正式财报 / 快报 / 卖方共识修正 | 业绩预告 · 净利润 · 营收 · EPS · Q1 ~ Q4 · 披露 · 财报 · 扭亏 / 同比 / 环比 / 超预期 | `earnings-comprehensive`(Preview / Recap / 商誉)+ `valuation-comprehensive` + `company-fundamentals-comprehensive` |
| 3 题材 theme | 新主线萌芽 / 延续切换 / 突发热点 / 轮动加速 / 反共识 | 主线 · 题材 · 概念 · 板块 · 风口 · 赛道 · 热点 · 异动 · 突发 · 涨停潮 | `theme-comprehensive`(生命周期 / 龙头 / 突发热点)+ `devil-bias-comprehensive`(反共识) |
| 4 朋友圈 circle | 牛散 / 同行推荐(合法市场沟通)/ 朋友闲聊 / 大 V 喊单 / 群发转发(默认低可信) | 我朋友说 · 群里推的 · 大 V 喊 · 网红推荐 · 牛散打听 · 内幕 · 消息面 | `skill-13-initiate-coverage`(0 → 1 独立验证)+ `devil-bias-comprehensive`(反共识)+ skill-88(散户情绪反向)+ `skill-78`(人气榜位次) |
| 5 研报 research_report | 卖方深度 / 策略 / 评级跳变 / 海外研报 | 研报 · 评级 · 目标价 · 上调 / 下调 · 买入 / 增持 · 中信 / 中金 / 招商 | `company-fundamentals-comprehensive`(管理层 / 商业模式 / 竞争格局)+ `valuation-comprehensive`(Comps / DCF)+ `cross-market-comprehensive`(海外映射) |

类 4 特殊处理:内幕信息 → 强制警示(法律风险 + 真实性 0);大 V 喊单 → **读数不是规则**:大蓝 2024-10-11 抖音无限期封号(联网核 ✅ 抖音安全中心通报「煽动全仓买入某特定股票」)、陈小群 2026-01-25 每经调查 = 券商 / 行情软件把银河大连黄河路营业部贴成「牛散」标签、抖音「投顾」据此讲盘(联网核 ✅ · 报道后平台与多家券商撤标签),两案说明「标签不可信 + 散户已知」,进 拥挤读数(进仓位与止损 · 不单独定段 · DEC-253 P1)读数,不是「他喊多我就空」;牛散 / 同行推荐仍走 skill-13 独立验证,不当圣旨。人气榜位次的 PG 读数见 SKILL.md(前 10 名 t20 −13.83% / 24.7%)。

### 跨 cluster 指路表(旧「类 6 ~ 9」· 本方法只识别关键词并指路,识别方法住各自 cluster)

| 旧类 | 关键词触发 | 指到 | 案例事实(联网核 · 2026-09-05) |
|---|---|---|---|
| 6 主力操控信号(诱多涨停 / 席位换牌照 / 竞价撤单 / 拉高出货 / K 线陷阱) | 诱多 · 假涨停 · 烂板 · 封单结构 · 席位换 · 假抱团 · 撤单率 · 拉高出货 · 横盘吸筹 · 主力对敲 · 假突破 · 长上影线 | `limit-move-comprehensive`(涨停结构)· `microstructure-comprehensive`(大单 / 撤单率 / 尾盘)· `hot-money-comprehensive`(席位 / 群聚)· `governance-risk-comprehensive`(立案 / 处罚) | 余韩 67 账户操纵博士眼镜 · 2019-06 ~ 2024-08 · 罚没 10.22 亿(证监会 2026 年 1 号 ✅);鲜言操纵多伦股份 · 罚没 34.7 亿(2017-03 ✅);何某儒「封涨停」2.94 亿(2025-05 公告);唐汉博两案逾 12 亿(2017-03);「50 亿伪市值管理 +52.85 亿」「银河大连黄河路 4 亿建仓诱多」「拉萨天团 5 营业部包揽 1 ~ 5 名」**待证** |
| 7 内幕异动(业绩前异动 / 回购 + 减持 / 高管减持前异动 / 老鼠仓 / 会议前异动) | 提前异动 · 内幕 · 减持 · 回购 + 减持 · 高管减持 · 老鼠仓 · 重大会议前 | `governance-risk-comprehensive`(减持 / 质押 / 大宗)· `earnings-comprehensive`(业绩前)· `company-fundamentals-comprehensive`(管理层)· `governance-risk-comprehensive` skill-32(退市) | 「美的 100 亿回购 + 二股东减持」「大秦转债 30.32 亿大宗」「江波龙 548 万股减持」「光迅业绩前异动」**全部待证**(旧文自称「WebSearch 真核」但无来源) |
| 8 大盘择时(RSRS / 期指基差 / 政策埋伏 / 利好兑现 / 4 象限) | RSRS · 阻力支撑 · 大盘择时 · 期指基差 · 政策埋伏 · 利好兑现 · regime · 全天候 | `quant-regime-comprehensive`(4 象限 / 因子 / 周期)· `commodity-futures-comprehensive`(期指基差)· `skill-77`(政策埋伏形态 · 兑现读数) | 9-24 政策包 ✅(降准 0.5 · 7 天逆回购 −0.2 · 互换便利首期 5,000 亿 · 回购增持再贷款首期 3,000 亿);GDP 2024-01-17 当日 −2.09% · t5 −0.45% · 01-29 → 02-05 −6.28%(旧「−11.74%」无出处 · PG);「RSRS 12 年年化 25.82%」「汇金 1.53 万亿 ETF」**待证** |
| 9 反向情绪(大 V 喊单 / 微信群引流 / 散户狂热 / 龙虎榜标签造神 / 期权 IV 偏度) | 大 V 喊单 · 抖音财经 · 微信群推 · 直播间预测 · 散户狂热 · 雪球热搜 · 央视报道 · 互联网战法 · IV 偏度 | `skill-78`(人气榜 / 热搜 / 央视数据面)· skill-88(散户情绪反向)· `devil-bias-comprehensive`(反共识)· `commodity-futures-comprehensive` skill-79(IV / PCR 读法) | 大蓝 2024-10-11 封号 ✅ · 陈小群 2026-01-25 调查 ✅;「抖音治理 3,600+ 账号」「中金上海分公司 2024 龙虎榜成交 −49%」「50ETF 期权年化 13.13 ~ 22.03%」**待证** |

## 4 步真实性核查

### Step 1: 来源可信度核查
- 政策:必须官方渠道(国务院 / 部委网站 / 央视新闻)· 否则警示
- 业绩:必须公告平台(cninfo / sse / szse / bse 官方)· 第三方转述需对照
- 题材:多源(财联社 / 雪球热搜 / 同花顺人气 / 抖音财经)· 单源警示
- 朋友圈:**默认低可信** · 必须独立验证
- 研报:必须正规券商(头部 12 家:中信 / 中金 / 招商 / 国君 / 海通 等)

### Step 2: 时间戳验证
- 信息时间 vs 当前时间
- 是否已定价(政策落地 ≥30 天多半已被市场消化;9-24 型政策反转与常规降息分开看 · skill-77)
- 时效层对照:MCP 返回 `freshness_layer` L1 ~ L3 直接用、L4 ~ L6 标 source、L7 ~ L9 标 stale(不写时刻窗)

### Step 3: 跨源交叉
- 同一事件 ≥2 个独立源 → 真实性 ↑
- 单源孤证 → 警示;`cls_telegraph` 是多源并集,某源挂了时「查不到」要写「覆盖面收窄」而不是「没发生」

### Step 4: MCP 实时数据验证
- 政策类:`get_china_macro` 跟政策大方向一致?
- 业绩类:`get_consensus_eps` 跟业绩数据一致?
- 题材类:`get_theme_sentiment` 题材热度跟信息描述一致?
- 涉及个股:`get_realtime_data` 当前股价 + 异动情况

## 读口(证据包先 · 缺才 query_* · 工具名与签名以 MCP description 为准)

- **第一读数 = 宿主给的原文**:哨兵预核包 `llm_required` 行自带公告 / 快讯原文与机械预核 verdict;`event_inbox` 行带 payload(title / keywords / scoped_to);隔夜机会段带 tier / 关键词 / 标题。证据包里「近 3 日官方公告」段是披露面,§1.6 事件日历段是未来 14 天的披露预告。
- 按 `info_category` 补读(不在包里才调):policy → `get_china_macro(indicator, limit)` · 日程联网查官方页(只记日期)· `query_china_macro(indicator=库内真名)`;earnings → `query_financial_statements` · `get_consensus_eps` · `search_announcement(code, days)` · `query_earnings_forecast` / `query_earnings_express`;theme → `get_theme_sentiment` · `get_industry_members` · `classify_stage` · `get_cls_telegraph(keywords, hours)`;circle → `get_realtime_quote_extended`(name 真核 + 近 5 日涨跌)· `get_company_profile` · `get_lhb_detail(code, days)` · `query_hot_rank(stock_code)` · `search_announcement(code, days=180)`;research_report → `get_research_reports(code, days)` · `query_research_reports` · `get_consensus_eps`。
- 四步核查第 4 步「MCP 验证」= 上面对应工具返回与信息描述是否一致;三源交叉 = 信息源 / MCP / WebSearch。

## 知识库引用(现役路径)

- policy → `knowledge-base/policy-cases/a-share-policy-history/README.md`(5 周期只作背景)· `policy-cases/calendar/README.md`(年度日历 · 只记月份)· `historical-traps/2024-2026/INDEX.md`(9-24 / GDP 案例事实)· `macro/ariston_frameworks/F02_denarrativization.md`(去叙事化归因);`policy-cases/<year>_<topic>.md` 五份是 v1 训练数据占位,只作提示并标。
- earnings → `consensus-tracking/<code>/history.md`(仅 7 只有档);theme → `narrative-cases/<year>_<theme>.md`(历史叙事)· `tenbagger-genesis/INDEX.md`;circle → `trader-profiles/INDEX.md`(游资画像 · 不是「推荐人」档案);research_report → `cross-mapping/INDEX.md`(海外同业)。
- 不存在或已退役:`companies/<code>/profile.md`(`dossier.md` 只读)· `macro/policy_archive/` · `traders/<推荐人>/profile.md`;`mental-models/INDEX.md` 只作偏见检查提示(devil-bias 消费)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- 判断字段:`info_category`(五类之一 · 把握 ≤6 输出多类候选)· `subcategory` · `truthfulness_grade` · `red_flag_warnings` · `recommended_downstream_skills`(cluster 名 + 顺序)· `routing_brief`;每条依据带 `[MCP:…]` / `[WS:url@date]` / `[KB:…]` / `[HIST:decisions]`,数据类陈述零训练数据(推理句自由 · DEC-219);散户喊单类的把握不因「反向」抬高。
- 本方法特有的反方问题(spec 派 devil-bias 时附上):① 归类是不是被标题词带偏(「涨停」在快讯里是结果不是催化);② 「多源」是不是同一稿的转发(跨源 dedup 按 title_hash,`seen_in` 只算独立源);③ 官方源的「利好」市场是不是早已定价(LPR 13 次下调后沪深 300 t20 −2.09% / 30.8%);④ 喊单反向本身是不是也成了共识。

## 工作流(7 step)

### Step 1: 解析输入 + 实体提取
- 读 `raw_text` + `source_hint` + `urgency_hint`
- 实体提取:正则抽 stock_code(6 位数字)/ industry_name / theme_name / 日期 / 公司名

### Step 2: 5 类自动分类
按关键词触发表 + 来源提示 + 子类细分

### Step 3: 4 步真实性核查
来源可信度 + 时间戳 + 跨源 + MCP 验证 → truthfulness_grade

### Step 4: 红旗警示扫描
- 内幕信息 → 法律风险警示 🔴
- 谣言 / 诈骗 → 真实性 0 警示 🔴
- 大 V 喊单 → 反向逻辑警示 🔴
- 朋友圈群发 → 低可信警示 ⚠️

### Step 5: 推荐下游 Skill 链
按 info_category × subcategory 决定下游 Skill 组合 + 调用顺序 + priority

### Step 6: 输出 routing_brief
标准化上下文(下游 Skill 直接接收 · 不需重复解析 raw_text)

### Step 7: 历史决策对照
按上节 MCP 读口输出同票 / 同题材历史判断与 t5 / t20 结果;样本 <10 只入附注

## 输出格式(YAML 契约 · 一个例)

```markdown
[Skill 64 · 信息路由]

---
routing:
  raw_text_summary: "证监会 <日期> 发布《…》"
  source_hint: "证监会官网"
  info_category: "policy"
  category_confidence: 9
  subcategory: "证监会(行业部委级)"
  entities_extracted: {stock_codes: [], industry_names: ["…"], theme_names: ["…"], dates: ["<日期>"], company_names: []}
  urgency_grade: "within_24h"
  data_truthfulness_check:
    source_reliability: 10
    timestamp_valid: true
    cross_source_count: 3          # 独立源数 · 同稿转发不重复计
    mcp_validation: "[WebSearch:<官方日程页>@<日期>] 日程有此事件"
    truthfulness_grade: "high"
  recommended_downstream_skills:
    - {name: "macro-info-comprehensive/skill-77", reason: "政策事实层 · 定价段形态", priority: 1, call_order: 1}
    - {name: "theme-comprehensive", reason: "是否引发新主线 · 政策周期 alpha", priority: 2, call_order: 2}
  routing_brief: |
    类别 policy.证监会 · 实体 … · 时间 <日期> · 披露面(官方公告)与新闻面(快讯)分开写
    市场定价段:<埋伏 / 试探 / 兑现 / 退潮 形态> · PG 兑现读数一句
    历史对照:同类政策 query_decisions 结果(样本 n 标明 · 无则写「该类无可引」)
  red_flag_warnings: []
  citations: ["[WS:csrc.gov.cn@<日期>]", "[MCP:…]", "[KB:policy-cases/a-share-policy-history/README.md]", "[HIST:decisions]"]
  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

朋友圈 / 大 V 喊单例:`info_category: circle` · `red_flag_warnings` 写「散户已知 · 标签不可信(大蓝 / 陈小群两案)」· `recommended_downstream_skills` = skill-13 独立验证 + devil-bias + skill-78 人气榜位次;`routing_brief` 写「读数进 拥挤读数(进仓位与止损 · 不单独定段)」,不写「反向做空」「不顺向跟买」这类动作;旧例里「历史对照 5 次 4 次反向正确(t60 −10%+)」「类似政策 5 次 4 次 t20 +5%+」是占位数字,已删。

## 联动读口

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-query-intraday__*` / `mcp__china-invest-ledger-read__*`(`query_event_inbox`);PG:`cls_telegraph` · `event_inbox` · `intraday_analysis`(隔夜机会行)· `decisions`(D8.4)。
- 下游 cluster(路由表见上):policy → skill-77 + theme + limit-move(注册制)/ governance-risk(退市)+ cross-market;earnings → earnings + valuation + company-fundamentals;theme → theme + devil-bias;circle → skill-13 + devil-bias + skill-88 + skill-78;research_report → company-fundamentals + valuation + cross-market;暗雷类事实 → governance-risk(哨兵 spec 同规)。

## 锚点

- **元方法不出 action**:只归类 + 核查 + 路由;归类不新增裁决权(哨兵只报隔夜事实增量 · 不放行、不否决 · DEC-338 · 「利好」不加仓位)。
- **五类明确归一类**,把握 ≤6 时输出多类候选;跨 cluster 的信号只指路不识别。
- **四步核查缺一不可**:来源 · 时间戳 · 跨源(独立源)· MCP;新闻 ≠ 披露,查不到 ≠ 没发生。
- **喊单是读数不是规则**:散户已知 + 标签不可信 → 拥挤读数(进仓位与止损 · 不单独定段 · DEC-253 P1);独立验证走 skill-13。
- **内幕 = 强制警示**;alpha 源可以是牛散 / 同行的合法市场沟通,不是公司内幕。
- 北极星:把研究优势转化为可度量的超额收益 —— 信息层的活是把「谁说了什么」翻成「披露了什么、定价到哪一段」。

