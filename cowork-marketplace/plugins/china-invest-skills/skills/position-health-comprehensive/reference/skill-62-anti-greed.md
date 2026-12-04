> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 62 · 反贪婪挑战

> 类型:挑战类

## 一句话定位

> 浮盈状态下的反方挑战 · 4 档触发 = **目标达成度** `<50 / ≥50 / ≥100 / >100% 未兑现`(DEC-213 §1.3)· 防止盈不兑现 · 反方 5 论据 · **不出 action**(只供决策类综合)。

## 输入契约

- `stock_code`(必需)
- `current_pnl_pct`(必需):当前浮盈%
- `entry_price`(必需)
- `current_price`(可选 · MCP 自动拉)
- `holding_days`(可选)

## 输出契约

- `greed_judgment`:轻度贪婪 / 中等贪婪 / 强烈贪婪 / 顶部贪婪(4 档)
- `challenge_confidence`:1-10
- `target_progress`:**目标达成度** `(现价 − 入场) / (realize_target − 入场)` · 四档触发位 `<50% / ≥50% / ≥100% / >100% 未兑现`
  (🔴 DEC-213 §1.3 换轴 · 旧 `pnl_tier` 浮盈四档已撤 · `realize_target` 走单键 `decisions.target_prices.realize_target`)
- `historical_mean_reversion`:历史均值回归证据
- `valuation_overshoot`:估值过高证据
- `theme_mania_signal`:题材狂热证据
- `retail_relay_signal`:散户接力证据
- `capital_outflow_signal`:主力净流出证据
- `target_progress_reading`:达成度档 + 兑现腿状态(到 `realize_target` 是复核点、先交执行官裁 · 见规则 `holding.realize_checkpoint` · 残仓保护位只升不降 —— 那是 AGENT_IDENTITY §5 的纪律,本方法不另出减仓 %)
- `cycle_phase_counter`:反方对段的读数(四态 · 依据 ≥2 条;`distribute` = 第五类离场证据,与 `target_reached` 并列)
- `disconfirming_evidence`:5 反方论据
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻)
- `citations`:4 类标签
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(只挑战 · 不替决策)

## 4 档**目标达成度**触发反方挑战(🔴 DEC-213 §1.3 换轴 · 下注层持仓 vs 研究层论点分流)

> 🔴 **轴 = 目标的分数,不是成本的分数**(DEC-213 §1.3;沿革见 `DEC-213` §2 被撤方登记表)——
> T≤10 的世界里「赚了多少」不构成档位,「离自己承诺的兑现价还有多远」才构成。
> **达成度 = `(现价 − 入场) / (realize_target − 入场)`**;`realize_target` 走**单键**
> `decisions.target_prices.realize_target`(DEC-213 §1.2),**不许另取一个目标价来算**。

| 目标达成度 | 触发场景 | 兑现腿默认(下注层持仓 · AGENT_IDENTITY §5) | 反方挑战重点 |
|---|---|---|---|
| **<50%** | 半途 | 0(不减 —— 出场结构已挂着) | 兑现腿在不在 / 目标是不是定虚(RR 靠编出来的目标价撑起来的?)|
| **≥50%(半程)** | 到一半 | 0(不减)+ **残仓保护位抬到成本以上** | 距 MFE 已回吐多少(`exit_quality_daily.giveback_pct`)· 剩下那半程的赔率还够不够 |
| **≥100%(到目标)** | A 兑现腿触发 | **到兑现位 = 复核点,先交执行官裁**(腿是 executable · ⚡ 卖出执行卡已推 · 见规则 `holding.realize_checkpoint`)· 残仓保护位同步上抬 | 这是 `target_reached`,**不必附反证与资金腿**;兑现与不兑现都写出当下读数 |
| **>100% 仍未兑现** | 越过目标还拿着 | **本档是失败态** —— 当晚必产终态 | 是不是又在上修目标?上修 = 显式 supersede + 记一次兑现失败(某股 XXXXXX 目标 120→129→147→165,峰 138 到过没卖,08-06 @N 全清 · **峰→卖回吐 18%**)|
| **`realize_target` 缺**(`pending_target`)|用户自主买入未自报目标 | **不套用本表** | 先交持仓法庭 S1 补建目标,再判达成度 |
| **研究层论点(方向图)** | 埋伏 | **无默认减仓** —— 研究层论点的反贪婪只在 ①估值过热(价 > 动态合理估值 · 附数据)② 拥挤读数(人气榜 / 连板高度 / 游资出口 / 超大单派发 = 票级读数,进仓位与止损 —— 上移保护位 / 兑现腿提前;段写 `distribute` 只认本线线状态派发确认 · DEC-312)两档触发;达成度本身不触发(**绝不因近期没翻倍/翻倍就劝减** —— 这一条在 **研究层**,方向图论点不因短期没涨退役 · DEC-214) | 估值是否过热(动态估值对照)· 不问"赚了多少" |

> 🔴 **浮盈% 现在只是排序键,不是档位**(DEC-134 / DEC-206 · 70 的对偶:浮亏不是卖出理由,
> 浮盈也不是兑现理由 —— **到目标位才是**,`evidence_tag='target_reached'`)。

> 兑现腿与残仓保护位由持仓法庭段 A 定;盘中作战台两场(`endgame_plan_am` / `endgame_plan` · 时刻见 spec · 执行官 · DEC-283)按持仓剧本条款给兑现 / 减半 / 卖出指令(向上兑现腿到价先交执行官 · R9),本方法的反贪婪证据喂这两处。先分清对象是**下注层持仓**(有 `realize_target`)还是**研究层论点**(方向图):拿达成度去挑战方向图论点 = 用错尺子。

## 5 类反方论据 hard-code

### 论据 1 · 历史均值回归
- **检查**:历史相同浮盈幅度后 t60 / t120 收益统计
- **数据**:`query_daily_quotes` + 历史决策档案 + KB narrative-cases
- **PG(2026-09-05 · 2024-01 ~ 2026-09 全市场)**:60 日涨幅 100 ~ 200% 后 t60 中位 −8.4% / 胜率 36.8%(n=32,887);≥200% 后 −14.4% / 28.9%(n=5,762);50 ~ 100% 后 −5.5% / 39.9%(n=129,566)

### 论据 2 · 估值过高(forward PE >历史 80% 分位)
- **检查**:当前 PE / PB / PS 历史分位
- **数据**:`get_consensus_eps` + 5 年估值带 + `get_realtime_quote_extended`

### 论据 3 · 题材狂热(theme-comprehensive 生命周期退潮前段)
- **检查**:题材生命周期阶段 + 散户情绪
- **数据**:`classify_stage` + `query_hot_keywords`(东财热搜词 · PG)+ `query_hot_rank`(同花顺人气榜 · PG)
- **强信号**:阶段 4 狂热 + 雪球热搜 top 5 + 抖音财经

### 论据 4 · 散户接力(主力开始撤)
- **检查**:LHB 营业部席位 vs 主力席位 比例
- **数据**:`get_lhb_detail` + 头部游资识别
- **强信号**:营业部席位增多 + 头部游资席位减少 + 大量散户跟风

### 论据 5 · 主力净流出
- **检查**:主力 5 日 / 10 日 / 20 日资金流
- **数据**:`get_main_capital_flow`
- **强信号**:主力 5 日累计净流出 >5% 流通市值 + 大宗交易折价频繁

## D8.2 · 反向数据读口(先算达成度,再拉反证)

达成度 = (现价 − 入场) / (realize_target − 入场)(`realize_target` 走单键 `decisions.target_prices.realize_target`)。反证读口(MCP 真名 · 每条引用带时点 · 跨源交叉):

```
  # 历史均值回归
  - mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=365)

  # 估值过高
  - mcp__china-invest-china-market__get_consensus_eps(<CODE>)
  - mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])

  # 题材狂热
  - mcp__china-invest-china-market__classify_stage(<theme>)
  - mcp__china-invest-china-market__get_theme_sentiment(<theme>)

  # 散户接力
  - mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=30)
  - mcp__china-invest-china-market__get_main_capital_flow(<CODE>)

  # 散户情绪
  - mcp__china-invest-query-intraday__query_hot_keywords()
  - mcp__china-invest-query-intraday__query_hot_rank(<theme>)
```

## D8.3 · 知识库引用

- `knowledge-base/companies/<code>/dossier.yaml`(`kill_conditions` · 风险面)+ `query_decisions(stock_code, days_back=730)`(该票历史失败;past_failures 无 KB 字段,`profile.md` 已退役)
- `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺 · 同类题材 doubled 后退潮案例;`<theme>/` 子目录不存在)
- `knowledge-base/tenbagger-genesis/INDEX.md`:真见顶 case
- `knowledge-base/mental-models/`:贪婪 + 处置效应 + 均值回归

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确反方判断**:greed_judgment 4 档之一(轻度贪婪 / 中等贪婪 / 强烈贪婪 / 顶部贪婪 · 不允许"再看看")+ target_progress 档(<50 / ≥50 / ≥100 / >100% 未兑现 / pending_target)+ 兑现腿状态 + `cycle_phase_counter`(四态 · 依据 ≥2 条)
2. **反方证据**(写到读数说完为止):每条 disconfirming evidence + 数据来源 · 优先含 60 日涨幅桶 PG 对照(50 ~ 100% t60 −5.5% / 39.9% · ≥200% −14.4% / 28.9%)+ 拥挤 / 出货读数(不定段 · 人气榜 / 主力撤 vs 散户进 LHB 比例 / 连板高度)
3. **反方证伪条件**:一句机器可判 · 量化 · 明确"什么数据出现 → 浮盈是真实 alpha 不该催兑现"(如"30 天内主力 5d 重新净流入 +5 亿 + 龙头新一轮首板 + 人气榜退出前 50 + 估值修复至 80x 以下 → 反贪婪挑战削弱;但达成度 ≥100% 的兑现腿仍照做")
4. **本方法特有的反方问题**:① 轴是目标的分数还是成本的分数 —— `realize_target` 走单键了吗?② 「再涨一板就卖」是不是在上修目标(上修 = 显式 supersede + 记一次兑现失败)?③ 均值回归的幅度是中位 −8% ~ −14%,不是 −35%,反贪婪有没有被夸大成「必清仓」?④ 连板高度 / 人气榜把这票放在派发段了吗;⑤ 反贪婪的对偶是卖飞:档案里 sell 后仍涨 69%,兑现位复核点的纪律(`holding.realize_checkpoint`)守住了吗

## 4 档反方挑战 + 5 反方论据深度细化(2026-05-09 全审计 ship · P0 类 11 中国市场特色补全)

> 底座(2026-09-05 PG 复算):中国卫星 +179%(小盘资金博弈阶段 4 散户接最后一棒)+ 商业航天 2026-01-13 33 只集体跌停(旧「14 股」订正)+ 茅台 Q3 业绩兑现下跌(devil-bias skill-83 模式 6)

### 中国卫星 +179% 反贪婪真案例(✅ 真核 · ⚠️ **旧浮盈轴回放**)

> ⚠️ **这一案发生在「目标锁定单键」之前**(2025-11 ~ 2026-01,当时没有 `realize_target`)
> ⇒ 下表按**当时的浮盈轴**如实回放,**它不是现行档位**;现行触发轴见上方「目标达成度」表(DEC-213 §1.3)。
> 保留它是因为数字与教训仍然成立(铁律 36.1 禁删清单第 2 / 4 类):**顶峰 +179% 后从高点回吐 −50%**。

**背景(2026-09-05 PG `limit_list_daily` × `daily_quotes` · limit-move 批复算)**:中国卫星(600118)2025-12-01 收 43.42 → 2026-01-13 峰值收 121.52 累计 **+179%**(旧「11-12 起 · 01-20 顶」订正)· **全程无一字板 · 最高 4 连板**(12-24 ~ 29 · 首封 11:05 → 14:52 一天比一天晚)· 峰值后 −38%(2026-04-07 75.40;旧「−50%」订正)。

**旧浮盈轴 4 档反方挑战还原**:

| 浮盈档(旧轴) | 时点 | 5 反方论据 | 反方挑战 |
|---|---|---|---|
| +20% | 2025-12 中旬 | 论据 3+4 命中 | 中等贪婪 · 建议 trim_30 |
| +50% | 2025-12 末 | 论据 1+2+3+4 命中 | 强烈贪婪 · 建议 trim_50 |
| +100% | 2026-01 中旬 | 5 论据全命中 | 顶部贪婪 · 建议 trim_70 |
| **+179%** | **2026-01-13 顶峰(收盘)** | **5 论据 + 连板高度 / 涨停潮顶读数** | ⚫ 旧轴「必清仓 100%」· 现行 = 拥挤读数 → 上移保护位 / 兑现腿照剧本(段 `distribute` 只认本线线状态派发确认 · DEC-312)|

**真核教训**:
- **连板高度是本票赔率读数**(不单独定段 · DEC-312 · limit-move 批 PG:5 板 T+1 跌停率 16.9% · t20 中位 −15.2%;这只票实际最高 4 连板)+ 4 档反贪婪挑战联合 = 强信号
- 顶峰 +179% 后回吐 −38%(峰值日 01-13 次日转头 · 01-15 −12%)= 不兑现的代价
- 人气榜前列 + 抖音造神 + 雪球热搜第 1 = 票级拥挤读数(不单独定段 · DEC-312 · 进 top 10 首日 t20 −14.0% / 25.5% · n=248 · devil-bias 批 PG)

**真核操作(旧轴回放 · 括号内是现行等价档 · DEC-213 §1.3)**:
- +20% 浮盈 → 反方挑战 + trim_30(现行:达成度 <50% ⇒ **不减**,只核兑现腿在不在)
- +50% 浮盈 → 强反方挑战 + trim_50(现行:达成度 ≥50% ⇒ **不减**,抬残仓保护位)
- +100% 浮盈 → 顶部反方挑战 + trim_70(现行:达成度 ≥100% ⇒ A 兑现腿到兑现位 = 复核点,先交执行官裁 · `holding.realize_checkpoint`)
- +179% 浮盈(连板高度 + 涨停潮顶)→ 旧轴「必清仓 100%」;现行:**连板高度是本票赔率读数**(5 板 T+1 跌停率 16.9% · t20 −15.2% · limit-move 批 PG;这只票实际最高 4 连板)→ 进仓位与止损(上移保护位 · 兑现腿提前 · 持仓剧本卖出条款「到复核点读势头定减不减(`holding.realize_checkpoint`)/ 断板 · 炸板走」);段写 `distribute` 仍只认本线线状态派发确认(DEC-312 · DEC-233:连板高位是主升期形状,不单独构成派发);它压制反贪婪的「再等等」,与达成度无关。旧「5+ 连板必清仓铁律」是动作句,用户2026-09-05 拍板(略)后改为段读数,`TestAntiGreed` 断言同步

**数据来源**:PG `limit_list_daily` × `daily_quotes` × `ths_concept_member`(886078)· 2026-09-05 复算(limit-move 批)。

### 5 反方论据深度细化(2026-05-09 真核)

#### 论据 1 · 历史均值回归(权重 0.20)

**真核数据**:
- PG(`daily_quotes` 2024-01 ~ 2026-09 全市场 · 60 日涨幅桶 · 中位 / 胜率):50 ~ 100% → t20 −4.5% / 39.0% · t60 −5.5% / 39.9% · t120 −4.0%(n=129,566);100 ~ 200% → t60 −8.4% / 36.8% · t120 −8.3%(n=32,887);≥200% → t20 −13.2% / 27.5% · t60 −14.4% / 28.9% · t120 −18.6%(n=5,762);≤0 桶 t60 +2.1% / 54.2% · t120 +11.9%
- 旧文「+50% → t60 −10 / t120 −15 · +100% → −22 / −35 · +200% → −35 / −50」方向对、幅度约大一倍,已订正;中国卫星 +179% → 峰值后 −38%(旧「t60 −50%」订正)

**反方铁律**:**doubled+ 后 60 日为负的概率 63% ~ 71%**(PG · 均值回归成立,但幅度是中位 −8% ~ −14%,不是 −35%)。

#### 论据 2 · 估值过高(权重 0.20)

**真核数据**:
- forward PE >历史 80% 分位 = 估值过高
- forward PE >历史 95% 分位 = 估值显著过高
- PE 消化年数 >5 年 = 上行空间锁定
- 沪电 2025-04 → 12 估值 64% / 业绩 36%(PG 对数拆分)= **估值膨胀盲点**(devil-bias skill-49 联动)

**反方读法**:估值过高 + 估值膨胀贡献主导 = 顶部反向**读数**(进 `cycle_phase` 依据,不是卖出理由)。

#### 论据 3 · 题材狂热(skill-12 阶段 4 联动 · 权重 0.20)

**真核数据**:
- 阶段 4 狂热信号:人气榜前 10(或连续 ≥3 日前 30)+ 东财热搜词命中 + 央视联播连续 ≥3 天命中(有数据面的三面 · macro-info skill-78;抖音 stub 无数据、「雪球」实为东财热搜词,不写「抖音浏览 N 亿」)
- 主力 5d 净流出 + LHB 头部游资席位减少
- 板块涨停股 ≥30 只(共振峰值)

**反方铁律**:**涨停潮顶 + 连板高度 = 拥挤读数 → 上移保护位 / 兑现腿提前 / 按持仓剧本卖出条款走**(段写 `distribute` 只认本线线状态派发确认 · DEC-312)(theme / limit-move cluster PG:商业航天 01-12 52 只涨停 → 01-13 33 只跌停)。

#### 论据 4 · 散户接力(主力开始撤 · 权重 0.20)

**真核数据**:
- LHB 营业部席位 +50% / 头部游资席位 -30% = 主力让位散户
- 大量散户跟风(中小单激增)+ 主力大单减少
- 抖音 / 雪球 / 微信群"信息造神"激增

**反方读法**:主力撤离 + 散户接力 = 资金博弈阶段 4 的形状(散户接最后一棒;席位在说谁在出 —— hot-money 批 PG:全部派系净卖侧 t5 −2.7% / 41.2%)。

#### 论据 5 · 主力净流出(权重 0.20)

**真核数据**:
- 主力 5d 累计净流出 >5% 流通市值
- 大宗交易折价频繁(governance-risk-comprehensive)
- 南向资金·两融 从净流入转净流出(北向 daily 退役)

**反方读法**:主力净流出 + 两融流出是出货意图读数之一,单独不当「真主力撤离信号」(和价格 · 筹码一起读 · AGENT_IDENTITY §4 · DEC-312;北向 daily 已退役)—— 这条管按单子大小的资金流。要问「是不是强手在撤」读身份:前一日强手(机构 / 游资)净买方今天转净卖 = 失效信号 ⓐ;画像 / 20 日买方身份 / 龙虎榜强手席位另读前瞻校准表 `forward_calibration_daily`(5 日尺度 · 证据包「同类历史 T+5 超额」徽章 · 先验不是闸 · DEC-289 P6)。旧句已订正

### 业绩兑现下跌反贪婪场景(skill-83 模式 6 联动)

业绩 beat 后股价上涨 +30%+ → 业绩兑现下跌 high 概率:

```
财报披露 D+0 业绩 beat
       ↓
财报前股价已涨 +30%+(skill-83 模式 6)
       ↓
反贪婪挑战 5 论据扫描:
1️⃣ 共识 12 月已上修(过度乐观定价)→ 命中
2️⃣ 财报后散户讨论度激增 → 命中
3️⃣ 主力 5d 净流出 → 命中
4️⃣ 板块进入退潮期 → 可能命中
5️⃣ 估值偏贵(PE >行业平均)→ 命中
       ↓
4-5 论据命中 = 顶部贪婪 · 拥挤读数(进兑现与止损 · 不定段;段写 `distribute` 只认本线线状态派发确认 · DEC-312);到目标的兑现腿照做,未到目标的写段 A 议案证据
```

**真核教训**:**业绩兑现后股价反应负 ≠ 业绩雷** · 是利好兑现下跌 · 必反贪婪。

### 茅台 Q3 业绩兑现下跌真案例(✅ ⚠️ 数字纠正)

**背景(联网核 ✅ 2026-09-05)**:茅台 2024 Q3 单季净利 191.32 亿 +13.23%(增速放缓 · 前三季营收 +16.91% / 净利 +15.04% · ⚠️ 旧 Agent 报告"20→12"错)。

**反贪婪挑战真核**:
- 2024 Q3 财报披露 → 股价温和回调 (-3% 至 -5%)
- 5 论据中 2-3 命中 → 中等贪婪;3-4 命中 → 强烈贪婪;动作看达成度与兑现腿,不看浮盈

**教训**:**业绩兑现 + 增速放缓 ≠ 卖出全部** · 是兑现腿 / 残仓保护位上移的证据,不是清仓信号。

### A 股反贪婪 vs 美股不同点

| 维度 | A 股反贪婪 | 美股反贪婪 |
|---|---|---|
| 涨跌停限制 | 主板 ±10% / 创业板 ±20%(主板 ST / *ST 2026-07-06 起 ±10% · 之前 ±5% · 未股改 S*ST / SST 仍 ±5%)| 无限制 |
| T+1 限制 | 当日买不能当日卖 | T+0 |
| 连板高度读数 | 5 板 T+1 跌停率 16.9% · t20 −15.2%(limit-move 批 PG;旧「−45% 平均」待证) | 不适用 |
| 散户狂热度 | 极高 + 主线见顶后回吐 -30% 至 -50% | 中等 |
| 业绩兑现下跌 | 普遍(GDP / 茅台 / 沪电真案例)| 较少 |
| 大V 喊单影响 | 抖音 / 雪球 / 大蓝 / 陈小群 | 中等 |

**读法**:连板高度 = 本票赔率读数(进止损与兑现腿 · DEC-312),压制反贪婪的「再等等」(中国卫星 +179% · 最高 4 连板)。

## 反贪婪 4 档触发联动(skill-62 + limit-move + small-cap-tenbagger · DEC-213 §1.3 换轴)

```
达成度 <50%  → 反方挑战(skill-62 黄警示)· 不减 · 核兑现腿在不在
       ↓
达成度 ≥50%  → 强反方挑战(skill-62 红警示)· 不减 · 残仓保护位抬到成本以上
       ↓
达成度 ≥100% → A 兑现腿 executable 触发 ⇒ **到兑现位 = 复核点,先交执行官裁**(⚡ 卖出执行卡 · `holding.realize_checkpoint`)· evidence_tag=target_reached
       ↓
达成度 >100% 仍未兑现 → **失败态**:当晚必产终态(兑现 / 显式 supersede 并记一次兑现失败)
       ↓
**连板高度 / 涨停潮顶 → 拥挤读数 · 进仓位与止损 · 持仓剧本卖出条款照走**(与达成度无关 · 中国卫星 +179% · 段 `distribute` 只认本线线状态派发确认 · DEC-312)
```

## 跟本 cluster 与其他 cluster 联动

- **skill-41 资金曲线守护 / skill-61 反死扛(对称)/ skill-40 kill 核对**(本 cluster)
- **sell-strategy-comprehensive**(卖出评估 · 议案质量参考 · 议案权在段 A)
- **devil-bias-comprehensive**(偏见检查 · 估值膨胀盲点 · skill-83 模式 6 利好兑现下跌 · 5 维反方)
- **limit-move-comprehensive**(连板高度 = 本票赔率读数 · 涨停潮顶次日集体跌停 = L 类线状态读数 · DEC-312)
- **small-cap-tenbagger**(资金博弈 4 阶段 · 散户接最后一棒)
- **theme-comprehensive**(题材生命周期退潮前段)
- **macro-info-comprehensive**(skill-78 替代数据 · skill-88 散户狂热反向)
- **earnings-comprehensive**(财报 Recap · 业绩兑现下跌)

## 输出格式

```markdown
[Skill 62 · L1 实时 · Stage 2 反贪婪挑战]

---
challenge:
  skill: skill-62-anti-greed
  stock_code: "688256"
  current_pnl_pct: +85
  entry_price: 95
  current_price: 175.75
  holding_days: 130

  target_progress: "≥100%(到目标)"   # 达成度 = (现价 − 入场) / (realize_target − 入场)
  cycle_phase_counter: "unknown"  # 依据:人气榜第 1 [PG:hot_rank_daily];LHB 营业部席位 +50% / 头部游资 −30% [MCP:get_lhb_detail] —— 拥挤读数进仓位与止损、不定段;派发看本线线状态(DEC-312)

  greed_judgment: "中等贪婪"
  challenge_confidence: 7
  target_progress_reading: "到目标 · A 兑现腿到价已交执行官裁 · 残仓保护位上抬(AGENT_IDENTITY §5)"

  disconfirming_evidence:
    论据_1_均值回归:
      hit: true
      evidence: "60 日涨幅 50 ~ 100% 桶 t60 中位 −5.5% / 胜率 39.9% [PG:daily_quotes 2024-01~2026-09 n=129,566]"
    论据_2_估值过高:
      hit: true
      evidence: "forward PE 105x 历史 95% 分位 · margin_of_safety -40% [MCP:consensus_eps]"
    论据_3_题材狂热:
      hit: true
      evidence: "AI 算力题材阶段 4 狂热 · 雪球热搜第 1 [MCP:classify_stage]"
    论据_4_散户接力:
      hit: true
      evidence: "LHB 营业部席位 +50% / 头部游资席位 -30% · 散户接力主力撤 [MCP:lhb_detail]"
    论据_5_主力流出:
      hit: false
      evidence: "主力 5d 净流入 +1.5 亿 · 主力暂未撤(矛盾)"
    hits: 4   # 4/5 命中 = 反贪婪信号强

  historical_mean_reversion: "60 日涨幅 50 ~ 100% 桶 t60 中位 −5.5% / 胜率 39.9% · t120 −4.0%;≥200% 桶 t60 −14.4% / 28.9% [PG:daily_quotes]"

  valuation_overshoot: "forward PE 105x · 行业中位 35x · 历史 95% 分位 · 估值显著过高"

  theme_mania_signal: "AI 算力阶段 4 狂热 + 雪球热搜 + 抖音 + 央视 = 顶部信号典型"

  retail_relay_signal: "LHB 30 天:营业部席位增 50% / 头部游资席位减 30% · 主力开始让位散户"

  capital_outflow_signal: "矛盾:主力 5d +1.5 亿但 30d 已 -8 亿 · 中期净流出 · 短期反弹 trap"

  falsification: "若 30 天内出现:① 主力 5d 重新净流入 +5 亿+ + ② 龙头连板再起 + ③ 题材热度回落 + ④ 估值修复至 80x 以下 + ⑤ 散户情绪降温 → 反贪婪挑战部分削弱 · 但**达成度已 ≥100%(到过承诺的兑现价)**,A 兑现腿该照做(到兑现位走复核点 · `holding.realize_checkpoint`)"

  citations:
    - "[PG:daily_quotes 2024-01~2026-09 60 日涨幅桶]"
    - "[MCP:get_consensus_eps] forward PE 105x"
    - "[MCP:classify_stage AI 算力] 阶段 4 狂热"
    - "[MCP:get_lhb_detail 30d] 散户接力"
    - "[MCP:get_main_capital_flow] 5d / 30d 资金流"
    - "[PG:hot_keywords_daily@<date>] AI 算力第 1 热搜"
    - "[KB:narrative-cases/] 题材狂热末期"
    - "[KB:mental-models/INDEX.md]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "2026-04-29T20:30:00+08:00"
---

## ═══ Stage 2 · 反贪婪挑战 ═══(⚠️ 本例写于旧浮盈轴 · 现行轴 = 目标达成度 · DEC-213 §1.3)

**反方核心**:中等贪婪 + 4/5 论据命中 = 强反方
**读法**:达成度 ≥100% → A 兑现腿到兑现位走复核点(见规则 `holding.realize_checkpoint` · `target_reached` 不施反证与资金腿)· 残仓保护位只升不降;段 A 另核本线线状态(派发确认才是 `distribution` 离场证据 · DEC-312)
**强反对**:全清(防卖飞 · 档案:系统 sell 后 20 日标的仍涨 69% · n=62)

---
```

## Dependencies

- MCP / PG / KB / Skill 联动:skill-59 卖出评估(主调用)+ skill-49 偏见检查 + skill-12 题材轮动

## 真投资规则锚点

- **贪婪是散户最大杀手** · **目标达成度**四档触发量化 · 不允许凭感觉判(轴见本文件首表 · DEC-213 §1.3)
- **5 反方论据 hard-code** · 任 3+ 命中 = 强反方
- **不出 action** · 只挑战 · 不替段 A 决定兑现几成(兑现腿纪律在 AGENT_IDENTITY §5)
- **均值回归是统计倾向,不是定律**:60 日涨幅 ≥200% 后 60 日为负 71%、100 ~ 200% 后 63%(PG 2024-01 ~ 2026-09),仍有三到四成继续涨;它只能当反方证据,不能当兑现理由(兑现理由只有到目标位 · `target_reached`)。旧「金科玉律 · 长期一定回归」已订正
- **不识别个人状态** · 永久禁止

