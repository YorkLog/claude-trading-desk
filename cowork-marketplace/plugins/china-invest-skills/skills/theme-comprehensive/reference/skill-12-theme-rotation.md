> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 12 · 题材轮动决策

> 类型:决策类

## 一句话定位

> 主线题材确认 / 退潮 / 切换识别 + 资金动作链 4 阶段 + 生命周期 6 阶段 + 主线 vs 跟风判别 + 10 维度综合评分 · 给该不该轮动决策(launch_full / partial_rotation / hold / exit_partial / exit_full)。

## 输入契约

- `current_theme`(可选):当前主线题材名(如"AI 算力"/"低空经济"/"中特估")
- `candidate_themes`(可选):候选轮动题材清单(N 个)
- `scenario`(可选):触发场景描述(如"主线已涨 30 天 · 想找下一个" / "板块连板梯队断 · 是否切换")

## 输出契约

- `rotation_action`:launch_full / partial_rotation / hold / exit_partial / exit_full(**方向级判断** · 供研判场定明日主攻线挂哪几条研究链作纵深〔主攻 = 缝合主线 · DEC-289 P2〕、裁决庭段 A 读持仓终态证据;不是仓位动作)
- `confidence`:1-10 整数(口径见 AGENT_IDENTITY · 只落库不上卡)
- `current_theme_lifecycle_stage`:萌芽 / 试探 / 共识 / 狂热 / 退潮 / 死亡(6 阶段之一)
- `current_theme_capital_phase`:机构吸筹 / 游资引领 / 机构跟进 / 散户接力 / 顶部退潮(4-5 阶段之一)
- 线的读数:六段对应的线相位(启动 / 发酵 / 高潮 / 分歧 / 退潮)+ 线状态(DEC-312 · 正常 / 待分流 / 派发确认 / 再吸筹)· 带日期;研究方向写它和这条线的关系(`line_relations` · 先手 / 共振 / 跟随补涨 / 脱节 / 独立行情 / 无市场线 · 方向一级不判主力周期段 · DEC-313);票级 `cycle_phase` + `cycle_phase_basis` ≥2 条读数只在答单票时给(六段 → 票级默认段位见「阶段判定 → 票级默认段位」· 只是背景)
- `current_theme_score`:10 维度加权综合(0-10)
- `current_theme_dimensions`:T1-T10 各 1-10 评分
- `candidate_themes_ranked`:候选题材排序(name + 10 维度评分 + 阶段判断 + 信号强度)
- `rotation_signals_5`:5 大切换信号触发清单(主线连板梯队断 / 题材纯度恶化 / 政策反转 / 估值过高 / 散户狂热)
- `main_vs_follow_judgment`:主线 vs 跟风判别(纯度 + 资金 + 龙头 + 板块共振 4 维度)
- `golden_window_status`:阶段 ↔ 主力周期段对照(见「阶段判定 → 主力周期段」· 只写段,不写入 / 出 / 不建议新入)
- `representative_stocks`:每题材代表股 3-5 只(龙头 + 跟风梯队 + 二线)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML(供调用方持久化)

## D8.2 · MCP 实时数据强制查(4 步必走)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  # 题材层数据
  - mcp__china-invest-china-market__get_theme_sentiment(<theme>)             # 题材热度 + 排名变化
  - mcp__china-invest-china-market__get_industry_members(<theme>)            # 题材成分股 + 龙头
  - mcp__china-invest-china-market__get_sector_rotation()                    # 全市场板块轮动表
  - mcp__china-invest-china-market__get_top_tier_list(date=today)            # 涨停梯队当日(连板树)
  - mcp__china-invest-china-market__get_board_trade(date=today)              # 全市场涨停池
  - mcp__china-invest-china-market__classify_stage(<theme>)                  # 题材所处阶段(MCP 实测)

  # 题材内代表股深度
  - mcp__china-invest-china-market__get_realtime_quote_extended(<leader_code>)                   # 龙头实时
  - mcp__china-invest-china-market__get_lhb_detail(<leader_code>, days=14)   # 14 天 LHB
  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<theme>], hours=168)              # 7 天题材新闻
  - mcp__china-invest-china-market__search_announcement(<leader_code>, days=180)  # 180 天龙头公告
  - mcp__china-invest-china-market__get_main_capital_flow(<leader_code>)     # 主力资金流

  # 散户情绪 + alt-data(题材狂热度)
  - mcp__china-invest-query-intraday__query_hot_keywords()                    # 雪球热搜词
  - mcp__china-invest-query-intraday__query_hot_rank(<theme>)             # 同花顺人气榜
  - ~~mcp__china-invest-alt-data__get_cctv_finance_keywords~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()                  # 央视财经关键词
  - ~~mcp__china-invest-alt-data__get_douyin_finance_topics~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)()                  # 抖音财经话题

  # 大盘环境
  - mcp__china-invest-external-markets__get_china_macro()                               # 大盘指数(北向 daily 退役·跨境看南向)

Step 3: VERIFY THE DATE(数据时间戳必须最近 7 天内)

Step 4: CHECK CROSS-REFERENCE(题材热度 / 资金流 / 散户情绪 三源交叉)
```

MCP 调用失败处理(软失败 · 不阻断):
- 单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · 维度 <TX> 数据缺失 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许"用旧数据糊弄"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺)(当前题材 + 同类历史案例)
- `knowledge-base/industries/<related_industry>/profile.md`(题材关联行业)
- `knowledge-base/companies/<leader_code>/profile.md`(代表龙头档案)
- `knowledge-base/trader-profiles/INDEX.md`(若 LHB 主导游资识别)
- `knowledge-base/data_freshness_windows.md`(L9 题材黄金窗口期)
- `knowledge-base/tenbagger-genesis/INDEX.md`(60+ 真十倍股 · 题材爆发案例 · 9 维度索引)
- `knowledge-base/mental-models/`(认知模型 · 第二层思维 · 反共识)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架(SWOT / 五力等理论)
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):
- 引用 narrative-cases 历史案例对照前 · 必先 MCP `get_theme_sentiment` + `get_news_data(7d)` 真核对当前题材最新走势
- KB 仅辅助 · MCP 实时为权威

**知识库缺失处理**:
- 题材档案空 → 输出"⚠️ 知识库无 <theme> narrative-cases 档案 · 本判断仅依靠公开数据 · data_gap(点名缺的源 · DEC-287 E-4)"
- 不允许"假装有知识库"

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:`rotation_action` 5 档之一(launch_full / partial_rotation / hold / exit_partial / exit_full · 与输出契约同名 · 方向级判断,不是仓位动作 · 不允许"看看")+ 主线题材确认 / 退潮 / 切换识别明确 + 题材资金动作链 4 阶段(萌芽资金 / 试探资金 / 共识资金 / 散户资金)+ 题材生命周期阶段
2. **具体证据**:每条含题材轮动数据(如"主线确认:AI 算力涨停股 12 只 + 头部游资 ≥ 3 席 + 卖方研报 ≥ 5 篇 [MCP:get_lhb_detail + research_reports]" / "资金动作链阶段 3 共识:主力净流入 +8 亿 + 散户跟风 < 30%" / "切换信号:中字头从 3 → 10 涨停股 = B→A 切换 [MCP:get_industry_members]" / "题材生命周期:阶段 3 共识(健康)+ 持续 8 个交易日")+ 历史同阶段 t10 alpha
3. **证伪条件**:一句机器可判 · 量化关键词必含 · 明确"什么数据出现就推翻 rotation_action"(如"3 天内出现:① 主线涨停股 < 5(共识破裂)+ ② 资金动作链阶段切换(共识 → 散户接力)+ ③ 切换信号反向(中字头从 10 → < 3 涨停股)+ ④ 题材生命周期进入阶段 5 退潮 → rotation_action 必须重审")
4. **本方法特有的反方问题**:切换 5 信号命中的是「主线在换」还是「主线在分化」(高低切不是退潮);T8 散户狂热读的是题材级还是全市场级;T7 阶段判定有没有用 60 案例真对照而不是印象;候选题材的 10 维评分是不是被「刚涨」抬高了 T2 / T3;资金动作链 D→E 的证据是不是只有资金流一条(主力净额是单子大小的意图读数之一,和价格 · 筹码一起读 · DEC-312;阶段里「谁在接」—— 散户接盘度 / 20 日买方身份 / 席位 —— 是身份读数,另读前瞻校准表)

## 题材生命周期 6 阶段量化指标(hard-code)

| 阶段 | 名称 | 量化指标 | 龙头连板 | 板块涨停占比 | 题材新闻热度 | 散户参与 | 线相位 → 票级默认段位(背景) |
|---|---|---|---|---|---|---|---|
| 1 | **萌芽**(seedling) | 题材首次进入新闻 / 1-3 只异动 | 0-1 板 | <2% | 极低(<10 篇/周) | 极少 | 线还没起 ⇒ 研究方向关系 `lead` 先手 · 票没点火不进庭 |
| 2 | **试探**(testing) | 龙头出现 + 跟风 3-5 只 | 1-3 板 | 2-5% | 上升(10-50 篇/周) | 少 | 线启动 ⇒ `early_markup` · 点火后才是买点 |
| 3 | **共识**(consensus) | 主流认可 + 题材内连板梯队成型 | 龙头 5+ 板 + 二线 3+ 板 | 5-15% | 高(>50 篇/周) | 中 | 线发酵 ⇒ `early_markup` · 庭段 B 候选(票级段位 + 本线线状态) |
| 4 | **狂热**(mania) | 散户大量入场 + 涨停股 >30 只 + 雪球热搜 | 龙头 8+ 板 + 烂板增多 | 15-30% | 极高(>200 篇/周) | 极多 | 线高潮 / 分歧 ⇒ `unknown` · 拥挤读数进仓位与止损 · 派发看本线线状态 |
| 5 | **退潮**(fading) | 龙头连板梯队断 + 涨停股急速下滑 | 龙头被打开 + 二线炸板 | 5-15%(下滑) | 高位回落 | 仍多但开始亏钱 | 线退潮 ⇒ `unknown`(只印读数);本线派发确认(段与动作见 `phase.line_state` · 持仓段 A 出终态)|
| 6 | **死亡**(dead) | 题材指数破位 + 板块基本无涨停 | 0-1 板 | <2% | 衰竭(<10 篇/周) | 套牢 | 线退潮 / 已不在主线页 ⇒ 不是候选面来源 · 不进场 |

**阶段判定 → 票级默认段位(背景不是结论 · DEC-313 · 动作本身不在本文)**:六阶段是**线**(题材)的生命周期,不是票的段位,也不上移成方向的段位;下面是线 → 票的默认映射(与预裁机械段位同一套),依据句写明来源线与日期,判票级段位用本票读数确认或推翻;线状态(DEC-312)优先于相位:线待分流 ⇒ `unknown` · 派发确认(`phase.line_state`)· 再吸筹 ⇒ `early_markup`。
- 阶段 1(萌芽)= 线还没起:研究方向与这条线的关系写 `lead` 先手,没点火的研究票挂 advisory 观察腿等点火(埋伏仓 1~4 周 alpha 为负 · DEC-214);L9 数据淘汰窗口期 24h 黄金信号对应的是「点火」不是「埋伏」
- 阶段 2 / 3(试探 / 共识)= 线启动 / 发酵 ⇒ 票级默认 `early_markup`;裁决庭在候选面裁四件事(距点火天数 · 离点火位是必答读数 · DEC-298)
- 阶段 4(狂热)= 线高潮 / 分歧 ⇒ `unknown`:拥挤读数(人气榜 / 融资 / 本票炸板 / 游资出口 / 户数)照印、进仓位与止损,不单独定段;派发看本线线状态(DEC-312)
- 阶段 5 / 6(退潮 / 死亡)= 线退潮 ⇒ `unknown`(只印读数 · DEC-274);本线派发确认(段与动作见 `phase.line_state` · 持仓段 A 出终态 · 离场证据 `distribution`)
- 答单票时给票级段位 + ≥2 条读数(线 / 市场读数写明量级与日期);答不出写 `unknown`,不许凑

## 资金动作链 4-5 阶段切换识别

| 阶段 | 名称 | 资金特征 | LHB 主导 | 主力资金流 | 散户表现 | 题材层操作 |
|---|---|---|---|---|---|---|
| A | **机构吸筹**(institutional accumulation) | 大单慢慢吸 / 不上 LHB | 无 LHB(不显眼)| 主力净流入 1-3 亿/天(温和) | 不知情 | 萌芽期 · 线还没起 · 研究方向关系 `lead` 先手 |
| B | **游资引领**(top-tier launch) | 游资连续上 LHB · 接力 | 章建平 / 赵老哥 / 章盟主 等头部游资 | 主力净流入 5-15 亿/天(只作同期事实 · 当日涨跌的镜像,不作阶段判据) | 部分跟风 | 试探期 · 线启动(票级默认 `early_markup`)· 游资席位在卖侧作**出口确认 + 定量画像佐证**,在买侧怎么读见 `hot_money.seat_buy_intent_only`(游资跟随 alpha 衰减 24h)|
| C | **机构跟进**(institutional follow) | 机构 + 游资同时上 LHB | 机构席位 + 游资席位混合 | 主力净流入 15-30 亿/天 | 大量跟风 | 共识期 · 线发酵(票级默认 `early_markup`)|
| D | **散户接力**(retail FOMO) | 散户大量买入 / 主力开始撤 | 营业部席位增多 / 主力席位减少 | 主力净流入波动 5-25 亿但开始下滑 | 极度狂热 / 大 V 喊单 | 狂热期 · 线高潮 / 分歧(票级默认 `unknown`)· 拥挤读数进仓位与止损,派发看本线线状态 |
| E | **顶部退潮**(top distribution) | 主力大幅净流出 + 散户接最后一棒 | LHB 卖方主导 | 主力净流出 5-30 亿/天 | 套牢 | 退潮期 / 死亡期 · 线退潮;本线派发确认(段与动作见 `phase.line_state` · 持仓段 A 出终态)|

**资金博弈四阶段对照** `knowledge-base/tenbagger-genesis/INDEX.md`:机构吸筹 → 机构+游资 → 三方共识 → 散户接最后一棒(切换识别 5 因子量化模型)。

## 主线 vs 跟风 4 维度判别

| 维度 | 主线 | 跟风 | 判别方法 |
|---|---|---|---|
| **纯度** | ≥80% 业务跟题材绑定 | <50% 业务相关 | 主营业务关键词 + 财报 + 公告 |
| **资金集中度** | 龙头主力净流入占题材 50%+ | 资金分散 / 跟风股 5+ 只 | `get_main_capital_flow` 题材内 top-3 占比 |
| **龙头清晰度** | 1 只绝对龙头(连板第 1)+ 二线 2-3 只 | 龙头不明显 / 多只并列 | `get_top_tier_list` 连板梯队 |
| **板块共振** | 板块涨停股 ≥10 只 + 板块指数日涨幅 >5% | 涨停股 <5 只 / 板块指数 -1% ~ +3% | `get_industry_members` + `get_board_trade` |

**判别输出**:主线(4 维度全 ≥1 阈值)/ 弱主线(3 维度满足)/ 跟风(2 维度满足)/ 伪概念(0-1 维度满足)

## 题材切换 5 信号(必查 · 任 3+ 命中 = 切换信号强)

1. **龙头连板梯队断 ≥3 天**(LHB 主导游资席位减少 / 涨停被打开 / 烂板增多)
2. **题材资金净流出 5 日 >5%**(板块加权主力资金流 / 整体净流出)
3. **板块涨停股 <5 只持续 3 天**(板块共振瓦解)
4. **散户狂热 + 主力净流出**(资金链 D-E 阶段切换 · 见上表)
5. **政策反转 / 题材负面新闻**(政策窗口期失效 / 行业出现监管负面)

任 3+ 命中 → 切换信号强 → rotation_action = `partial_rotation` / `exit_partial`
任 4+ 命中 → 切换信号极强 → rotation_action = `exit_full`
(线级:所属市场线派发确认 / 线待分流 ⇒ 不列主攻(DEC-313);研究方向写关系与去留判断;持仓侧 = 段 A 的 `distribution` 证据,减仓比例由段 A 出)

## 10 维度题材评分细则

每个维度 1-10 评分 · 加权综合。

### T1 · 题材纯度(narrative purity)
- **评分锚点**:1=伪概念(<30% 业务相关) / 5=中等(50-80%) / 10=极纯(>90% 业务绑定)
- **数据**:主营业务 + 财报 + 公告对照题材关键词
- **权重**:12%
- **红警示**:T1 ≤ 3 触发"⚠️ 伪题材警示 · 反方重点挑战"

### T2 · 资金集中度(capital concentration)
- **评分锚点**:1=资金分散(top-3 占题材资金 <30%)/ 5=中等(30-50%)/ 10=极集中(top-3 占比 >70%)
- **数据**:`get_main_capital_flow` 题材成分股资金 / `get_top_tier_list` 连板集中度
- **权重**:12%

### T3 · 龙头连板梯队结构(leader structure)
- **评分锚点**:
  - 1 = 无龙头 / 全是 1 板 / 散乱
  - 5 = 龙头 3-5 板 + 二线 1-2 板(梯队浅)
  - 10 = 绝对龙头 8+ 板 + 二线 4+ 板 + 三线 2+ 板(梯队 3 层 · 主升典型)
- **数据**:`get_top_tier_list` 当日 + 历史 30 天连板树
- **权重**:11%

### T4 · 板块涨停占比(industry limit-up ratio)
- **评分锚点**:1=<2%(冷)/ 5=5-15%(强)/ 10=15-30%(极强 · 但 >30% 警示狂热)
- **数据**:`get_industry_members` 板块成分股 / `get_board_trade` 涨停占比
- **权重**:8%
- **红警示**:T4 ≥9(>30% 涨停)→ 强制提"⚠️ 狂热阶段 · 反方挑战重点 · 派发看本线线状态读数"

### T5 · 政策催化剂(policy catalyst)
- **评分锚点**:
  - 1 = 无政策 / 政策反转
  - 5 = 行业利好 / 部委级
  - 10 = 国务院级 / 中央顶层 / "国 X 条"
- **数据**:政策档案(国务院 / 行业部委)+ `search_announcement(180d)`
- **权重**:10%

### T6 · 业绩兑现(earnings realization)
- **评分锚点**:
  - 1 = 全题材 1 只兑现业绩 / 财务造假传闻
  - 5 = 部分兑现(龙头业绩好 + 跟风未兑现)
  - 10 = 题材成分股普遍业绩超预期(财报 / 业绩预告) / 行业景气拐点上行
- **数据**:`get_financial_metrics` + 业绩预告 + `get_consensus_eps`
- **权重**:9%

### T7 · 题材生命周期阶段(lifecycle stage)
- **评分锚点**:
  - 1 = 阶段 6 死亡 / 完全衰竭
  - 5 = 阶段 4 狂热 / 阶段 5 退潮(警示)
  - 10 = 阶段 1-3 萌芽-试探-共识(黄金窗口)
- **数据**:6 阶段量化指标对照 + `classify_stage` MCP
- **权重**:11%
- **黄金窗口期标识**:T7 ≥8(阶段 1-3) → 标识 "🟢 黄金窗口期"

### T8 · 散户情绪(retail sentiment)
- **评分锚点**:1=极冷(无人讨论)/ 5=正常(部分关注)/ 10=极热(全民炒作 · **反向信号**)
- **数据**:人气榜 `query_hot_rank` + 东财热搜词 `query_hot_keywords`(PG);央视联播联网现查;抖音无数据面(alt-data 读口已退役 · DEC-265)
- **权重**:7%(注意:过热反向 · 评分 10 触发反方挑战)
- **红警示**:T8 ≥9(全民炒作)→ 强制 "⚠️ 散户极度狂热 · 顶部信号"

### T9 · 主线 vs 跟风地位(main-line vs follow)
- **评分锚点**:
  - 1 = 伪主线(0-1 维度满足主线判别)
  - 5 = 弱主线(3 维度满足)
  - 10 = 绝对主线(4 维度全满足)
- **数据**:主线 vs 跟风 4 维度判别表
- **权重**:11%

### T10 · 系统性风险(systemic risk)
- **评分锚点**:
  - 1 = 大盘强 + 板块强 + 宏观稳
  - 5 = 大盘震荡 + 板块中性
  - 10 = 大盘破位 + 宏观利空(加息 / 汇率 / 地缘)
- **数据**:`get_china_macro` + 全球指数
- **权重**:9%
- **注**:T10 是反向信号 · 高 = 系统性风险大 · 加权时取(10 - T10)

## 维度加权综合

```
总分 = T1*0.12 + T2*0.12 + T3*0.11 + T4*0.08 + T5*0.10 + T6*0.09 + T7*0.11
     + (10 - T8)*0.07 + T9*0.11 + (10 - T10)*0.09  (T8 T10 反向)
权重和 = 1.00
```

**总分 → rotation_action 映射**:
- ≥8.0 + T7≥8(阶段 1-3 黄金窗口)+ T9≥7(主线确认)→ `launch_full`(主线确立 · 全力进入)
- 7.0-7.9 + T7=5-7(阶段 3 共识 / 阶段 4 早段)→ `partial_rotation`(部分轮动)
- 5.0-6.9 → `hold`(持续观察 / 不动)
- 3.0-4.9 + T7≥4(阶段 5 退潮信号显)→ `exit_partial`(部分退出)
- <3.0 / T7=1(阶段 6 死亡)/ 切换信号 4+ 命中 → `exit_full`(全退)

**强制降一档**:
- T1≤3(伪题材)→ rotation_action 强制降一档
- T8≥9(散户狂热)→ 强制降一档
- T10≥8(系统性风险高)→ 强制降一档
- 切换信号 3+ 命中 → 强制降一档

## 龙头炸板(起点读数)→ 线读数确认踩踏 + 资金链崩裂识别

> 案例基础(2026-09-05 PG 复算订正):商业航天 2026-01-13 / 01-15 两日各 33 / 30 只跌停(同花顺 886078 · 525 成员)+ 中国卫星最高 4 连板、峰值后回吐 −38% + 沪电 60 日累计最高 +97.8%(2025-07-29)· 旧文「14 股 / 5+ 连板 / −50% / +61%」四个数均已订正

### 龙头炸板 → 板块踩踏 5 步链式效应(第一步是起点读数 · 后几步才是线的状态)

> 🔴 **读法(DEC-312 · 铁律 51)**:第一步「龙头炸板」只是**起点读数**(一只票的事)—— 线是不是在踩踏,看后几步**这条线自己的读数**:跟风跟跌家数 · 封板家数 ≥10 → ≤5(B 广度收缩)· 梯队断 / 没人接上高度(H 高度断层)· 线内跌停 / 炸板率越过本线自己的滚动门槛(L 亏钱效应 · 缺省 ≥2 只 / ≥40% · `phase.line_state`);两类同时成立 = 线待分流,次日仍成立 = 派发确认。龙头炸板而线在扩张(家数涨 · 有人晋级更高)= 换龙,不是踩踏。

```
T+0 龙头炸板(连板被打开)
       ↓
T+0 跟风股 1-3 只 跟跌(板块共振减弱)
       ↓
T+1 板块涨停股从 ≥10 跌至 ≤5(共振瓦解)
       ↓
T+2 板块内连板梯队断(2 板→3 板全样本次日晋级率 32.9% · n=6,164 · 踩踏情境下的条件晋级率待证)
       ↓
第 3~5 个交易日 集体跌停 / 板块整体回调 -10% 至 -20%
       ↓
板块进入 30+ 日退潮期
```

### 板块轮动加速度量化(2024-2025 vs 2020 对照)

| 时期 | 主线题材切换频率 | 单题材生命周期 | 散户跟风滞后 | 主力撤离速度 |
|---|---|---|---|---|
| **2020 年** | **季度级**(3 个月) | 6 个月-1 年 | 1-2 个月 | 慢(1 个月) |
| **2024-2025 年** | **月级**(1 个月) | 1-3 个月 | 2-3 周 | 快(1-2 周) |

**待证**:「2024-2025 板块轮动加速度 +200%-300%」「散户被套频率 +3 倍」是复盘印象,没有可复核的样本表;复算路径 = `ths_concept_daily` / `sw_industry_daily` 按周取涨幅前 5 板块序列算主线持续天数与切换频次(PG 只有 2024 起的数据,2020 段复算不了)。

**根因分析**:
1. 量化资金加速题材轮动(算法触发 + 高频交易)
2. 信息传播加速(抖音 / 雪球 / 微信群)→ 散户跟风周期缩短但仍滞后
3. 主力 alpha 缩水 → 必须更快撤离 / 切换主线
4. 监管对操纵打击 → 主力主升期长不下去

### 商业航天集体跌停案例(2026-01 · PG 复算)

**背景**:同花顺「商业航天」(886078 · 525 成员)2026-01 上旬涨停潮见顶,龙头中国卫星见顶后板块两日集体跌停。

**5 步踩踏 PG 还原**(`limit_list_daily` × `ths_concept_member` × `daily_quotes` · 2026-09-05 复算):

| 时点 | 板块表现 | 关键信号 |
|---|---|---|
| 2025-12-24 至 12-29 | 中国卫星 1→4 连板(最高 4 板 · 不是 5+)| 主升期 |
| 2026-01-08 / 01-12 | 板块涨停 37 只 / **52 只** · 中国卫星 01-12 再板、01-13 峰值收盘 121.52 | 狂热顶(阶段 4)|
| **2026-01-13** | **33 只跌停**(9 只涨停)| 龙头见顶当日板块踩踏 |
| **2026-01-15** | **30 只跌停** · 中国卫星跌停 | 共振瓦解 |
| 2026-01-22 至 01-23 | 反弹 26 / 30 只涨停 | 阶段 6 反复 |
| 2026-01-26 | 9 只跌停 · 中国卫星再跌停 | 二次退潮 |
| 2026-02 至 04 | 中国卫星 04-07 收 75.40 = 峰值后 −38% | 退潮期 |

**教训**:持仓所属的线出现「涨停潮次日 ≥30 只集体跌停」= 线状态 B 广度收缩 + L 线内跌停同日成立(线待分流 · 次日仍成立 = 派发确认 · DEC-312)的最强形状,派发确认 ⇒ 持仓法庭段 A 必出终态(离场证据 `structure_break` / `distribution`),「等等看反弹」不是理由;该题材至少进入 30 日退潮期。旧文「14 股集体跌停 · 2026-01 末」的家数与日期已订正(14 是用户 2024-11 候选池的口径)。

**数据来源**:PG `limit_list_daily` + `ths_concept_member` + `daily_quotes`(复算脚本形态见 `_eval_workspace/README.md`)。

### 沪电股份 同板块横向领跑案例(PG 复算订正)

**背景**:某股(XXXXXX)60 日累计涨幅最高 **2025-07-29 +97.8%**(Q3)与 **2025-10-27 +56.5%**(Q4)· 同板块横向领跑(主线龙头特征);旧文「2025-Q4 +61%」已订正为 Q4 最高 +56.5%。

**主线 vs 跟风 4 维度**:
- **纯度**:✅(消费电子 + 汽车电子 + AI PCB · 业务跟题材绑定)
- **资金集中度**:待证(「主力净流入 top-3 占题材 60%+」是印象数 · 复算路径 `query_concept_flow` 同源序列按 snapshot_date 累加)
- **龙头清晰度**:✅(同板块横向领跑 · 与第二名的差距用 `query_daily_quotes` 60 日窗口复算)
- **板块共振**:⚠️(同板块涨停股较少 · 板块共振一般)

**判定**:**4 维度 2 ✅ 1 待证 1 ⚠️ = 弱主线**(共振性需观察)。

**教训**:同板块横向 60 日涨幅排名 + 估值膨胀 / 业绩贡献拆解(`valuation-comprehensive` 的 comps / dcf)= 主线 vs 跟风识别核心。

**数据来源**:PG `daily_quotes`(60 td 滚动收益)· 2026-09-05 复算。

### 题材轮动加速度 6 阶段动态识别

```
阶段 0 · 萌芽期(板块涨停股 1-3 只)
        ↓ 加速度信号:政策吹风 + 龙头新闻 + 部分大V 推荐
阶段 1 · 加速期(板块涨停股 5-15 只 + 龙头连板 2-4 板)
        ↓ 加速度信号:涨停股激增 + 卖方研报集中
阶段 2 · 主升期(板块涨停股 15-30 只 + 龙头连板 5-7 板)
        ↓ 加速度信号:全民炒作 + 央视提及
阶段 3 · 分歧期(龙头打开 + 跟风股开始炸板)
        ↓ 加速度信号:涨停股从 30 → 15 减半
阶段 4 · 衰退期(板块涨停股 5-10 只 + 二线连板停滞)
        ↓ 加速度信号:接力链断 + 主力净流出
阶段 5 · 死亡期(板块涨停股 0 + 集体跌停)
```

**段判**:持仓所属的线进入阶段 4 衰退期 / 阶段 5 死亡期 ⇒ 看本线线状态(DEC-312):派发确认 ⇒ 持仓法庭段 A 必出终态(兑现腿上移 / 减仓议案 · 离场证据 `distribution`);减仓比例不在本文(旧「强制减仓 ≥50% / 100% 清仓」已剥,家 = AGENT_IDENTITY §5)。

## 主线 vs 跟风识别 4 模式深度补充(2026-05-09 真核)

### 模式 A · 强主线 + 强跟风(健康共振)

```
龙头连板 5+ + 二线 3+ + 三线 2+
板块涨停股 ≥15 只
主力净流入 ≥20 亿/天
散户参与度 中等
```

**判读**:线在共识段(资金博弈阶段 3 三方共识 · `small-cap-tenbagger` 口径 · 龙头票级默认 `early_markup`,背景 · 庭按本票读数答)· 方向内最强票 = 主线龙头,二线是备选载体;买不买由裁决庭段 B 裁。

### 模式 B · 强主线 + 弱跟风(龙头独行)

```
龙头连板 5+ + 二线 ≤2 + 三线 ≤1
板块涨停股 ≤8 只
主力净流入 集中在龙头(top-3 占 70%+)
散户参与度 集中在龙头
```

**判读**:**警示信号** · 主线见顶前兆 = 线状态 H 高度断层一类读数(单独不定派发 · DEC-312)· 不进二线(龙头独行模式见 `limit-move-comprehensive` 的板块梯队 reference);持仓侧走段 A 议案。

### 模式 C · 弱主线 + 强跟风(炒作疯狂)

```
龙头连板 ≤3 + 二线 ≥5 + 三线 ≥3
板块涨停股 ≥15 只
散户跟风占比 ≥50%
```

**判读**:**散户狂热信号** · 题材末段(阶段 4 狂热 · 线高潮 / 分歧 ⇒ 票级默认 `unknown`)· 派发看本线线状态(段与动作见 `phase.line_state`)。

### 模式 D · 弱主线 + 弱跟风(题材死亡)

```
龙头连板 ≤2 + 二线 ≤2
板块涨停股 ≤5 只
主力净流出
散户开始离场
```

**判读**:题材已死 · 阶段 6(线退潮 / 已不在主线页)· 不再进场 · 30 日内不复跟踪。

## 跟其他方法联动

- **本 cluster**:skill-9 题材生命周期(6 阶段 + 4 阶段操控识别)· skill-10 龙头识别 · skill-99 热点切换速度(板块轮动加速度)· skill-73 单题材归因(商业航天完整周期归因)· skill-38 机会评估(单票)
- **`small-cap-tenbagger`**(skill-7 · 资金博弈 4 阶段)
- **`limit-move-comprehensive`**(skill-25 · 涨停板梯队 / 龙头分化 6 类)
- **`hot-money-comprehensive`**(skill-11 · 6 头部游资 + 接力模式 · 席位是本票资金意图读数 · DEC-312)
- **`position-health-comprehensive`**(skill-41 · 题材进入阶段 4 衰退 = 持仓 kill 证据源)
- **`macro-info-comprehensive`**(skill-88 · DEC-287 L-6 迁入 · T8 ≥9 散户极度狂热 = 拥挤读数极端)

## 工作流(Phase 1-5)

### Phase 1: 数据收集

#### Step 0: 题材识别启动
```
Read knowledge-base/narrative-cases/<年份>_<题材>.md
Read knowledge-base/tenbagger-genesis/INDEX.md(题材爆发案例 9 维度索引)
```

#### Step 1-4: D8.2 MCP 4 步必走
CHECK DATE → SEARCH LATEST(题材层 + 龙头深度 + 散户情绪 + 大盘 4 类 MCP)→ VERIFY DATE → CROSS-REFERENCE

#### Step 5: 同类题材历史案例真匹配
```
Glob knowledge-base/narrative-cases/*
Read 同类题材最相似 3 个案例(萌芽信号 / 主升期 / 死亡触发)
对照当前题材所处阶段 + 资金动作链 + 龙头梯队
```

#### Step 6: PG + 知识库
- PG 读口:`query_decisions`(本题材历史 + 全市场题材轮动样本)· `query_active_directions`(方向图现状)
- 知识库 grep:companies/(代表股 3-5 只) + industries/(关联行业) + traders/(主导游资)

### Phase 2: 6 阶段 + 4 资金链 + 主线判别 + 切换信号

#### 2.1 题材生命周期 6 阶段判定
按 6 阶段量化指标表对照 → 输出 stage_X(1-6)

#### 2.2 资金动作链 4-5 阶段判定
按资金动作链表对照 LHB 主导 + 主力资金流 + 散户表现 → 输出 phase_X(A-E)

#### 2.3 主线 vs 跟风 4 维度判别
按 4 维度判别表 → 输出 main_line / weak_main / follow / fake

#### 2.4 切换 5 信号扫描
按 5 信号 hard-code → 列出命中数(0-5)+ 命中明细

### Phase 3: 10 维度评分

按 T1-T10 评分细则逐项打分 · 输出每维度评分 + 数据来源 + Citations

### Phase 4: 反方

庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;对话场景至少自问本文「本方法的判断字段与反方问题」第 4 条。本文不复述机制。


### Phase 5: 综合输出 + 决策档案

按 YAML 契约格式化输出 · 主分析与反方并排展开 · 输出含 `decision_archive` YAML(供调用方决定如何持久化)

## 输出格式(YAML 契约)

```markdown
[Skill 12 · L1 实时 · L9 黄金窗口期距 X 分钟 · 题材生命周期 阶段 X · 资金链 阶段 X]

---
decision:
  skill: skill-12-theme-rotation
  current_theme: "AI 算力"
  candidate_themes: ["低空经济", "中特估", "AIGC 应用"]
  scenario: "AI 算力主线已 35 天 · 龙头连板梯队断 2 天 · 是否切换"

  rotation_action: partial_rotation  # launch_full / partial_rotation / hold / exit_partial / exit_full
  confidence: 7  # 1-10 整数 · 全弹卡

  current_theme_score: 6.4  # 10 维度加权综合
  current_theme_lifecycle_stage: "fading"  # 萌芽/试探/共识/狂热/退潮/死亡 → 退潮(阶段 5)
  current_theme_capital_phase: "D-散户接力转 E-顶部退潮"  # A-E
  line_phase: ebb               # 线级(退潮)· 依据:切换信号 3/5 命中(龙头梯队断 + 5 日净流出)+ 雪球热搜第 1 / 同花顺人气第 2;派发与否看本线线状态 H / B / L / M(DEC-312)· 票级段位由庭按本票读数答(DEC-313)

  current_theme_dimensions:
    T1_purity: 9          # 题材纯度高(英伟达 + 国产替代真业务)
    T2_concentration: 7   # 资金集中度
    T3_leader_structure: 5  # 龙头梯队断 → 5
    T4_industry_limit_up_ratio: 6  # 涨停占比 8%(下滑)
    T5_policy: 8          # 政策(数字中国 + AI 大模型)
    T6_earnings: 5        # 部分兑现(头部业绩好 + 跟风未兑现)
    T7_lifecycle: 4       # 阶段 5 退潮 → 4
    T8_retail_sentiment: 9  # 散户极度狂热(雪球热搜 + 抖音 + 央视) → 反向警示
    T9_main_vs_follow: 8  # 主线确认(4 维度全满足)
    T10_systemic: 6       # 系统性风险中等(大盘震荡 + 南向小幅流出)

  candidate_themes_ranked:
    - name: "低空经济"
      score: 7.8
      lifecycle_stage: "consensus"  # 共识阶段
      capital_phase: "C-机构跟进"
      main_vs_follow: "main_line"
      ranking: 1
      representative_stocks: ["002023", "300566", "300527"]
      golden_window_status: "🟢 共识期可入"
    - name: "中特估"
      score: 6.5
      lifecycle_stage: "testing"  # 试探阶段
      capital_phase: "B-游资引领"
      main_vs_follow: "weak_main"
      ranking: 2
      representative_stocks: ["601398", "600028", "601857"]
      golden_window_status: "阶段 2 试探 · 线启动(票级默认 early_markup · 点火后才是买点)"
    - name: "AIGC 应用"
      score: 5.2
      lifecycle_stage: "mania"  # 狂热阶段
      capital_phase: "D-散户接力"
      main_vs_follow: "follow"
      ranking: 3
      representative_stocks: ["300364", "002230", "300229"]
      golden_window_status: "阶段 4 后段 · 线高潮 / 分歧(票级默认 unknown · 派发看本线线状态)"

  rotation_signals_5:
    - signal: "龙头连板梯队断 ≥3 天"
      hit: true   # 龙头中科曙光连板梯队断 2 天 + 算力题材内龙头打开率 40%
      evidence: "[MCP:china-invest-china-market.get_top_tier_list@2026-04-29] AI 算力连板梯队从 8 板减为 4 板"
    - signal: "题材资金净流出 5 日 >5%"
      hit: true   # 5 日累计净流出 12 亿
      evidence: "[MCP:china-invest-china-market.get_main_capital_flow@2026-04-29] AI 算力主力 5 日净流出 -12.3 亿"
    - signal: "板块涨停股 <5 只持续 3 天"
      hit: false  # 仍 8 只
      evidence: "[MCP:china-invest-china-market.get_board_trade@2026-04-29] AI 算力涨停 8 只 · 阈值未触发"
    - signal: "散户狂热 + 主力净流出"
      hit: true   # 雪球热搜 第 1 + 主力净流出
      evidence: "[PG:hot_keywords_daily@2026-04-29] AI 算力 第 1 + [MCP:get_main_capital_flow] 主力流出"
    - signal: "政策反转 / 题材负面新闻"
      hit: false  # 政策仍利好
      evidence: "[MCP:china-invest-china-market.search_announcement@2026-04-29] 政策无反转 · 4 月仍延续 AI 大模型"
    hits_count: 3   # 3+ 命中 → 切换信号强 → partial_rotation 触发

  main_vs_follow_judgment:
    purity: 9       # 主线 ≥80% 业务绑定
    capital_concentration: 7  # top-3 占 55% (主线门槛)
    leader_clarity: 5  # 龙头梯队断后清晰度下降
    industry_resonance: 6  # 涨停占比 8%(主线门槛 5%)
    overall: "main_line_weakening"  # 主线削弱中

  golden_window_status:
    current_theme: "阶段 5 退潮 · 线退潮(派发看本线线状态)"
    candidate_themes:
      - "低空经济": "阶段 3 共识 · 线发酵(票级默认 early_markup · 庭段 B 候选 · 庭裁)"
      - "中特估": "阶段 2 试探 · 线启动(票级默认 early_markup)"
      - "AIGC 应用": "阶段 4 后段 · 线高潮 / 分歧(票级默认 unknown · 派发看本线线状态)"

  representative_stocks:
    current_theme:
      leader: "中科曙光(603019)"
      followers: ["寒武纪(688256)", "海光信息(688041)"]
      tier_2: ["浪潮信息(000977)", "工业富联(601138)"]
    candidate_themes:
      - theme: "低空经济"
        stocks: ["002023(中航机载)", "300566(激智科技)", "300527(华丽家族)"]

  reasons:
    - "T7 题材生命周期 4/10 · AI 算力进入阶段 5 退潮 · 龙头梯队断 2 天 + 主力 5 日净流出 12 亿 [MCP:china-invest-china-market.get_top_tier_list@2026-04-29] [MCP:get_main_capital_flow@2026-04-29]"
    - "T8 散户情绪 9/10 · 散户极度狂热 · 东财热搜第 1 + 央视报道 = 拥挤读数极端(顶部形状 · 不定段)[PG:hot_keywords_daily@2026-04-29]"
    - "T1 题材纯度 9/10 · 主线确认(英伟达 + 国产替代真业务)· 但当前阶段不再适合新进 [KB:narrative-cases/]"
    - "切换信号 3/5 命中 · 龙头梯队断 + 资金净流出 + 散户狂热 = 切换信号强 [MCP:china-invest-china-market.classify_stage@2026-04-29]"
    - "[HIST:decisions.id=N] 历史 4 次类似题材狂热末期决策 · 3 次正确退出(t20 收益 ≥+5%)/ 1 次卖飞(t60 +18%)· 偏见 = 易"轮动太晚错过主升""

  falsification: "若 5 月内出现:① AI 算力龙头(中科曙光 / 寒武纪)重新连板 ≥3 天 + ② 主力资金净流入 5 日累计 >+5 亿 + ③ 政策再加码(国务院级 AI 战略 / 大模型基金) + ④ 板块涨停股回升 ≥10 只 → 切换信号失败 · AI 算力重新主升 · 应该按 hold(不轮动)甚至 launch_full 加仓"

  citations:
    - "[MCP:china-invest-china-market.get_theme_sentiment@2026-04-29T15:30:00] AI 算力 热度 排名 1"
    - "[MCP:china-invest-china-market.get_top_tier_list@2026-04-29T15:30:00] 连板梯队断 2 天"
    - "[MCP:china-invest-china-market.get_sector_rotation@2026-04-29T15:30:00] AI 算力跌至板块第 5 名"
    - "[MCP:china-invest-china-market.get_main_capital_flow@2026-04-29T15:30:00] 5 日累计 -12.3 亿"
    - "[PG:hot_keywords_daily@2026-04-29] AI 算力 第 1 热搜"
    - "[PG:hot_rank_daily@2026-04-29] 同花顺人气榜 第 2"
    - "[KB:narrative-cases/] 阶段 5 退潮特征对照 60% 命中"
    - "[KB:industries/] 半导体景气向好 但 AI 算力溢价回落"
    - "[HIST:decisions.id=N] 4 次历史类似决策 · 75% 正确率"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "2026-04-29T15:35:00+08:00"
    full_decision_yaml: <整段 decision YAML>
---

## 主分析(本 Skill 10 维度 + 6 阶段 + 4 资金链)

[10 维度详细评分 + 数据来源 + 6 阶段判定 + 资金链阶段 + 主线判别 + 切换信号 + 线状态 / 方向关系依据]

## 反方(庭主会话的反向最强证据)

[为什么不该轮动 · disconfirming 证据 · FOMO / 锚定 / 处置效应自查]

## 综合判断

最终建议:**partial_rotation**(方向级)
- AI 算力:线退潮(切换信号 3 命中 + 散户狂热 + 主力净流出 · 派发看本线线状态)· 主攻降为观察方向 · 持仓侧 = 段 A 的 `distribution` 证据,终态由段 A 出
- 低空经济:线发酵(共识期主线 + 4 维度全满足)· 建议列主攻 · 方向内最强票 → 裁决庭段 B
- 不全清 AI 算力的理由写进段 A 议案(防主线短期反弹卖飞),比例不在本文
- 不替决策

---
```

## 环节动量透镜(DEC-201 · 题材内谁最肥)

产业链环节按**需求侧结构变化**四分(与卡点强度[供给侧静态]正交互补 · 权威标注在链图 `knowledge-base/industry-supply-chain/<key>/chain.md` §0.5 + 节点表,读到即用,未标则按本透镜自判):
- **增量**(0→1 · 架构/供需格局变化让配角变核心 · BOM/价值量占比跃升 · 如超节点之于交换芯片 5-8%→20-30%)= **每轮行情弹性最肥部位**(角色跃迁 = 认知差 + 最陡业绩斜率 · 2023 光模块→2024 PCB→2025 CCL→2026 超节点)
- **升级**(单位价值量↑ · 如光模块 800G→1.6T、液冷渗透)/ **平移**(随量 · 格局价值量不变)/ **衰减**(占比塌缩 · 退出领先信号)
- **弹性倍数 =(环节增量收入 × 环节毛利率)÷ 公司现有归母基数**;**纯度** = 相关业务收入占比(`query_main_business_segment` · 数据缺位按 C 折中禁硬凑)
- **位置判「兑现进度」**:预期透支(涨幅走完兑现也走完 → 接盘)vs **主升中段**(渗透率 <30% / 放量未至 / 订单刚落地;商品链对应产能投放+库存周期位置 → 等回调武装,**禁一句「已拥挤」否决**)

**题材接线**:题材内「增量环节纯标的」= 题材真度与弹性排序的头部候选(新环节纯度 > 老环节蹭概念);题材扩散段优先扩散到增量环节 —— 判方向内最强票时环节动量与拥挤读数并看。

**龙头回调判别**(题材中段换手回调 vs 题材证伪):走 [KB:swing-pullback-cases/INDEX](case-swing-003 德明利 vs case-swing-101 梦网科技 —— 「回调期间引用不出产业数据」本身就是证伪信号);政策脉冲型题材(低空经济类)= 事件日历驱动,兑现腿必带「事件日」时点([KB:tenbagger-genesis/case-035-2026-低空经济/triggers.md] + case-swing-102 成飞教训)。

**题材黄金窗口期**:阶段 1-2 是研究层埋伏窗(进方向图),阶段 3 是下注窗,阶段 5-6 是出场窗;比例语义(哲学第 4 条)不变,仓位与题材集中度不在本文。

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `~~mcp__china-invest-alt-data__*~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)`
- PG 读口:`query_decisions`(thesis_statement / catalysts 题材归因)/ `list_active_holdings` / `list_candidate_pool` / `query_active_directions` / `query_theme_index` / `query_kpl_concept`
- 知识库:companies/ + industries/ + traders/ + narrative-cases/(主用)+ tenbagger-genesis/INDEX.md(题材爆发案例)+ data_freshness_windows.md + mental-models/
- 反方:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`

## 真投资规则锚点

- **题材生命周期 6 阶段是基础地图** · 萌芽 → 试探 → 共识 → 狂热 → 退潮 → 死亡 · 量化指标必查 · 不允许凭感觉判阶段
- **资金动作链 A-E 5 阶段切换识别** · 机构吸筹 → 游资引领 → 机构跟进 → 散户接力 → 顶部退潮 · 找十倍股入场最佳期 = A 末 + B 早
- **主线 vs 跟风 4 维度判别**:纯度 ≥80% + 资金集中 + 龙头清晰 + 板块共振(4 维度全满足才是真主线)
- **题材切换 5 信号 ≥3 命中 = 切换信号强**(方向级降观察 / 持仓侧段 A 的 `distribution` 证据)
- **散户极度狂热 = 顶部信号**(T8 ≥ 9 强制反向警示 · 雪球热搜 + 抖音 + 央视 三源命中即顶部)
- **黄金窗口期**:阶段 1-2-3 入 / 阶段 5-6 出 · 错过窗口 = 错过主升
- **北极星**(吃透产业链 · lead-lag 找早期 · 动态估值十倍=尾部结果)驱动研究层 · 题材轮动是找十倍股的"船" · 选错船(跟风 / 狂热末期入)= 必亏 · 漏船(看到主升不入)= 错过 100x 机会;研究层不限周期,下注面 = 在桌 · 本轮有点火 · 段 ≠ `distribute` 的票(距点火 / 离点火位与段位是必答读数 · DEC-298 / DEC-287 E-1)
- **大宗交易是组合信号**:折价深度 × 频率 × 接盘方 × 同期减持一起读(单看身份或折价在 5 日尺度无方向差 · `governance-risk-comprehensive` 的 PG 实测)· 不当利好也不单独当出货铁证

