# skill-04-decision-confirm · 原 standalone 入口 · DEC-218 第 6 批(2026-09-05)并入 `devil-bias-comprehensive` reference

> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 04 · 决策落地前自检(确认等级,不是闸)

> 类型:决策类 · 判断材料(DEC-218 第 6e 批整份重写 · 旧「4 步质量门 + 板块约束 + Q5 执行要件核对」形态已退)

## 一句话定位

> 写入 `record_decision` 之前的 LLM 自检清单:要件齐不齐(引用 AGENT_IDENTITY,不复述阈值)、反方与偏见跑过没有、premortem 写不写得出、二次 FOMO 与散户狂热信号有没有进 `cycle_phase`、历史对照拿了没;产出**确认等级**(ready / modified / blocked)+ 缺件清单 + premortem 三死因 + 观察腿条件建议。它不是闸 —— 代码闸门(五件套 / T+1 / name 真核 / `evidence_tag` / 兑现两问 / `cycle_phase` 一致性闸)才是 hard enforce;去重:skill-82 做内容整合 → 本方法做程序自检(顺序 82 → 04);买入裁决在裁决庭段 B、卖出裁决在段 A(白天执行官按作战计划执行 · DEC-283),本方法服务 ad-hoc 对话落地前与庭内自检,不产独立买卖卡、不给仓位。

## 输入契约

- `stock_code`(必需)· `stock_name`(MCP 真核)
- `action_type`(必需):`record_decision` 真枚举(buy / conditional_buy / add / hold / observe / reduce_30 / reduce_50 / sell 等)· 目标权重制 `target_position_pct`
- `decision_class`:candidate_verdict / portfolio_action / execution(execution = 成交事实回报 · 唯一五件套豁免)
- 买入类:`realize_window_td` + `realize_basis`(兑现两问)· `cycle_phase` + 依据 ≥2 条
- 减仓类:`evidence_tag`(五选一)+ 数据
- `scenario`(可选):ad-hoc 对话 / 庭内自检 / 盘中议案

## 输出契约

- `confirm_grade`:ready / modified / blocked(**方法评估 · 不是买入资格**)
- `missing_items`:缺件清单(每件写「谁补 · 补什么 · 从哪个工具拿」)
- `premortem`:`{causes: [{cause, prob_pct, stop: {price, time, signal}} × 3]}`
- `second_fomo_flags` / `crowd_signals`:命中项 + PG 同桶对照
- `cycle_phase` + `cycle_phase_basis`(≥2 条读数)
- `leg_condition_suggest`(modified / blocked 且有入场语义时):`{type: above|below, value, confirm, invalidate, valid_window}`(供裁决庭 · 挂不挂由庭裁)
- `reasons` / `falsification` / `citations`

## 五问自检清单(方法 · 每问答 yes / no + 证据)

| 问 | 核什么 | 家(不在本文复述) |
|---|---|---|
| **Q1 要件齐全** | 买入类:在桌(方向内或主线上桌)∧ 本轮有点火 ∧ 红旗干净(三个机械事实 · DEC-300 A-4)∧ 段 ≠ `distribute`(段位必答不是闸 · DEC-287 E-1;距点火天数 / 离点火位是必答读数,不是条件 · DEC-298) ∧ 兑现两问齐;减仓类:`evidence_tag` + 数据;通用:name 真核 · T+1 状态字段原文 · 引用按五件套内容门(见文件顶部注)| AGENT_IDENTITY §2 / §4 · SYSTEM_NOW §2 |
| **Q2 反方已跑** | skill-39 的核心假设清单 + 最强 disconfirming evidence 在不在 | 本 cluster |
| **Q3 偏见已扫** | skill-49 4 长期偏见 + 6 即时偏置;二次 FOMO / 散户狂热信号(下两节)命中项进 `cycle_phase` | 本 cluster |
| **Q4 premortem** | 三死因 + 概率 + 止损线(价 / 时 / 信号各一)写得出 | 本方法 |
| **Q5 历史对照** | `query_decisions(stock_code, days_back=365)` 同票的历史判断与之后走势(上下文 · 不是胜率)(🔴 本系统分层胜率 / 历史先验不作判断依据 · DEC-272) | D8.4 |

**等级**:Q1 任一缺 → **blocked**(缺的是要件,不是判断;缺件清单写「谁补什么」);Q2 ~ Q5 缺 → **modified**(列具体补法);全过 → **ready**。ready ≠ 可以买 —— 到点了没 / 买多大 / 谁更好 / 别的风险由裁决庭裁,`record_decision` 闸门再核一次;blocked 若有入场语义,写观察腿条件建议而不是硬凑买入。

## premortem(Klein · DEC-092 · 方法保留)

做多 / 加仓判断前**必走**:假设 3 个月后这笔亏 30% → 写死 ① 最可能的 **3 个死因**(业绩暴雷 / 题材证伪 / 大盘系统下杀 / 流动性枯竭 / 解禁减持 / 治理黑天鹅,要具体到这只票)② 每个死因的**概率 %** ③ 对应**止损线**(价格 / 时间 / 信号各一)。写不出具体死因 = 风险认知不足 → 反方权重加大;输出进 falsification 段;与 skill-39 联动(死因 = 反方要去找证据的方向)。

## 二次 FOMO 审计(4 触发 · 方法保留 · 处理改为读数与段 · PG 2026-09-05 `daily_quotes` 2024-01 ~ 2026-09 全市场)

| # | 触发 | 处理(现役) | PG 同桶对照(中位 / 胜率) |
|---|---|---|---|
| 1 | 同股同 trader 当日 30 分钟内重提加仓 | modified · 必答「上次为什么没买 · 这 30 分钟出现了什么**新证据**」;没有新证据 = 锚定 T+0 错失 | — |
| 2 | 持仓股当日 +3% 以上 + 提议 add | 记 `risk_flags` · 作 Q3 素材;**强势不回避**,要件齐仍 ready | 5 日涨幅 0 ~ 10% 桶:t5 −0.14% / 48.2% · t20 +0.05% / 50.0%(n=1,351,161 · 基线) |
| 3 | 候选股 5 日涨幅 >20% + 提议 buy | 强制 Q2 + 反方「为什么不等回调 · 回调到哪个结构位证伪」;拥挤读数照印(进仓位与止损 · 不定段) | 5 日 20 ~ 30%:t5 −2.3% / 41.1% · t20 −1.5% / 46.5%(n=46,645);>30%:t1 −0.85% / 46.2% · t5 −5.2% / 36.3% · t20 −5.0% / 40.8%(n=26,874) |
| 4 | 同主线 5 日内连续 buy ≥3 只 | 组合集中度另答一格(组合侧 · 不打折建议侧 · `solo_size` 与 `size` 并排) | — |

近 30 日涨幅桶更陡:>50% 后买入 t20 −5.6% / 38.1% · t60 −11.1% / 31.7%(n=83,120),25 ~ 50% t60 −5.4% / 39.0%,≤0 桶 t60 +1.2% / 52.4% —— 追涨的代价随窗口拉长而放大。

## 散户狂热 5 信号(方法保留 · 旧阈值 → PG 人气榜等价 · `hot_rank_daily` 2026-06-10 ~ 09-04)

| 信号 | 旧阈值 | 现役读法 |
|---|---|---|
| 雪球热搜排名 | 进 top 10 → 提议 buy 必触发反方 | 进入人气榜 top 10 首日:t1 −1.3% / 42.6% · t5 −4.2% / 43.0% · t20 −14.0% / 25.5%(n=248)→ 拥挤读数(进仓位与止损 · 不定段 · DEC-312);进 top 50 首日 t20 −10.5% / 28.7%(n=847) |
| 热搜 top 5 持续 7 天 | 强制反方 | top 5 连续 ≥5 天:t5 −7.2% / 33.3% · t20 −20.7% / 10.0%(n=14 · 小样本附注) |
| 抖音财经大 V 喊单 | 同股 ≥3 个大 V 一周内 | 抖音无数据面 · 散户情绪反向读法见 macro-info-comprehensive skill-88;签名见大蓝案例 |
| 股吧 / 微信群讨论度 | 7d +200% | 替代数据 · 散户关注度,读法同人气榜(拥挤读数 · 不当确认,也不单独否决);散户类画像的 5 日先验读前瞻校准表 `persona_label` 徽章(DEC-289 P6) |
| 央视 / 大众媒体提及 | 财经版面频繁出现 | 联网现查新闻联播文字稿(alt-data 读口已退役 · DEC-265)· 交 skill-83 模式 2 |

命中 ≥2 项 → 完整 Q2 + Q3,命中证据逐条写进 falsification;**核完零否决证据就照常出结论**(决策不推迟出窗口),拥挤读数进仓位与止损宽度(可作推翻依据之一 · 不定段),不改进场资格 —— 段答 `distribute`(只认本线线状态 · DEC-312)的买入怎么处理住任务 spec,不由本方法拒。人气榜 >100 的基线 t20 +1.4% / 54.9%(n=270,529):无人问津不等于买点(埋伏仓 alpha 为负 · D0),反方也要防「冷 = 好」。旧文「散户狂热顶部 80% 概率 5 信号 ≥3 项命中 + LHB 卖一卖二」**待证**(KB Wave 1 印象 · 复算路径:人气榜 top 10 × `lhb_inst` 卖侧 × T+N)。

**案例(联网核 ✅ 2026-09-05)**:「大蓝」(千万粉丝抖音博主)2024-09 末 ~ 10 初连发荐股视频、号召「全仓猛干」、点名某股,2024-10-11 抖音宣布无限期封号,同期抖音处置涉股违规账号 3,600+(每经 / 新浪 / 21 财经 2024-10-11 ~ 12)。旧文「2024-09 大蓝事件」时间大致对,细节补齐;用作信号 3 的签名,不用作数字。

## 治理黑天鹅 6 项(任一命中 → blocked · 核查走 governance-risk-comprehensive)

实控人涉案 / 留置 · 高管违规 · 股份冻结 · 高比例质押 · 退市风险 · 重大违法;大宗大额折价 + 频繁出现 = 出货信号(接盘方形态与折价 × T+N 读 governance 批 PG,不在本文复述)。工具:`get_actual_controller` / `get_share_pledge_status` / `get_block_trade_history` / `search_announcement`。

## 某股 XXXXXX 案例(2026-09-05 PG + KB 并排核 · 旧文已订正)

旧文「2024-12 主升期 60 日 +61% · 2025-01 业绩预告窗前 30 分钟内二次 FOMO · 两次 modified → rejected · 当日回落 +4 ~ 5%」:
- PG `daily_quotes`:2024-09-30 40.16 → 2024-12-31 39.65(**−1.3%**);+72% 出现在 2025-06-30 42.58 → 09-30 73.47;2025-04-01 → 12-31 +124%(EPS TTM 1.35 → 1.80 · PE TTM 24.3 → 40.7)。
- KB `user_personal_decisions/XXXXXX_huidian/2026_05_06_wait_catalyst_v2.md` 只记 **2026-05-06 一次候选 wait_catalyst**(候选 5 · 未持仓 · 4 条触发 · 06-05 清退判定),**没有「30 分钟内二次提加仓」的记录**。
- 档案后续(`decisions` · 含未执行 · t20 原始收益):05-21 buy → 05-22 reduce_30 → 05-23 sell → 05-25 reduce_50,t20 +13% ~ +43%(卖飞形);06-05 收 133.22(PE 59.6)· 09-04 111.50(PE 42.4)。

→ 下节时间轴保留为**方法模板**,「真案例」标待证;二次 FOMO 的真证据在 PG 追涨桶(上表),不在这个案例里。

## 通用时间轴模板(方法)

| 时点 | 事件 | 本方法输出 |
|---|---|---|
| T0 | 急速冲高 +5% · 提议 add | 第 1 次 modified(等催化 · 写观察腿条件建议) |
| T0 +30 分钟 | 再冲高 +8% · 提议 add | 第 2 次触发二次 FOMO 审计:Q2 反方「30 分钟内两次 · 新证据是什么」 |
| T0 +30 分钟 审计 | 无新证据 · 锚定 T0 错失 | modified 维持;拥挤读数照印(进仓位与止损 · 不定段) |
| T0 +55 分钟 ~ 收盘 | 高位回落 | 偏见验证;催化未出前不加仓 |

同股同 trader 30 分钟内重提加仓 = 大概率 FOMO 锚定;本方法拦的是「没有新证据的重提」,不是「强势」。

## 本方法的判断字段与反方问题

1. **明确判断**:`confirm_grade`(ready / modified / blocked)+ `missing_items` + premortem 三死因(各带概率与止损线)+ `cycle_phase`(四态 · 依据 ≥2 条)
2. **具体证据**:每条含数据与来源(「Q1:realize_basis=theme_ignition · 距点火 3 td [PG:evidence_pack_daily@…]」/「Q3:5 日涨幅 24% → 同桶 t5 41.1% [PG:daily_quotes 2024-01~2026-09 n=46,645]」/「Q5:同票 3 次档案 t20 中位 −4% [HIST:decisions]」)
3. **证伪条件**:一句机器可判 · 量化 · 明确「什么数据出现就改 `confirm_grade`」(如「T+1 竞价撤单率 >30% + 人气榜进 top 10 + 反方核心假设被公告证实 → ready 降 modified;三死因任一触发信号出现 → blocked」)
4. **本方法特有的反方问题**:① 缺的是要件还是判断?要件缺就别硬凑判断;② 这 30 分钟 / 这一天出现了什么**新证据**,还是只有价格?③ 三死因里哪个概率最高、它的止损线在哪、现价离它多远?④ 人气榜与涨幅桶把这票放在哪一桶,同桶 t20 是多少?⑤ 上次同票 / 同 setup 的档案 t20 怎样,这次哪里不一样?

## 工作流(Phase 1-4)

### Phase 1:要件核对(Q1)
读输入的要件字段;缺就写 `missing_items`,不猜、不补。name 走 `get_realtime_quote_extended` / `list_active_holdings` 真核;方向内外走证据包点火榜行 / `query_active_directions`。

### Phase 2:反方与偏见(Q2 / Q3)
skill-39 / skill-49 产出在不在;二次 FOMO 4 触发与狂热 5 信号逐项核,命中项拿 PG 同桶读数摆旁边;翻成 `cycle_phase` 反方读数。

### Phase 3:premortem + 历史对照(Q4 / Q5)
三死因写死;`query_decisions`(同票)。

### Phase 4:输出
`confirm_grade` + 缺件清单 + 观察腿条件建议(若有入场语义);交裁决庭或 ad-hoc 对话的下一步(`record_decision` 由调用方写,本方法不写)。

## 输出格式

```markdown
[Skill 04 · 决策落地前自检]

---
confirm:
  stock_code: "<示例代码>"
  stock_name: "<示例标的 · MCP 真核>"
  action_type: "buy"
  decision_class: "candidate_verdict"
  confirm_grade: "modified"            # ready / modified / blocked · 不是买入资格
  missing_items:
    - "Q2 反方:skill-39 核心假设清单未产 → 反方自查补"
  premortem:
    causes:
      - {cause: "Q2 业绩预告不及共识(共识 EPS 30 天上调 6 家 · 已 priced in)", prob_pct: 35, stop: {price: "<结构位 · 0.01 元>", time: "T+10 td", signal: "共识 EPS 下修 ≥2 家"}}
      - {cause: "题材涨停潮顶次日集体跌停", prob_pct: 25, stop: {price: "<点火位下沿>", time: "T+5", signal: "同概念跌停 ≥10 只"}}
      - {cause: "解禁 / 实控人减持", prob_pct: 10, stop: {price: "—", time: "解禁日前 3 td", signal: "减持预披露"}}
  second_fomo_flags: ["5 日涨幅 24% + 提议 buy"]
  crowd_signals: ["人气榜第 37 位(未进 top 10)"]
  cycle_phase: "early_markup"
  cycle_phase_basis:
    - "距点火 2 td · 首板 · 人气榜第 37 位 [PG:hot_rank_daily@…]"
    - "融资 5 日 +2% · 60 日分位 38 [PG:margin_detail_daily@…]"
  leg_condition_suggest: {type: above, value: "<确认价>", confirm: "撮合前 30 ~ 5 秒 撤单率 <5% + 量比 ≥1", invalidate: "竞价低开 <−1%", valid_window: "t+1_auction"}
  reasons:
    - "Q1 要件齐:方向内 · realize_basis=theme_ignition · 距点火 2 td [PG:evidence_pack_daily@…]"
    - "Q3:5 日涨幅 24% → 同桶 t5 −2.3% / 41.1% [PG:daily_quotes 2024-01~2026-09 n=46,645]"
    - "Q5:同票 09-22 判 observe、之后 5 日 −3.1%(上下文 · 不作胜率)[HIST:query_decisions]"
  falsification: "若 T+1 出现:人气榜进 top 10 + 竞价撤单率 >30% + 反方核心假设(共识已 priced in)被公告证实 → modified 降 blocked;三死因任一触发信号出现 → blocked 并写卖出读数(不定段 · DEC-312)"
  citations: ["[PG:daily_quotes@…]", "[PG:hot_rank_daily@…]", "[KB:mental-models/INDEX.md:FOMO]", "[HIST:decisions …]"]
---

## 五问自检
[Q1 ~ Q5 各一行 yes / no + 证据]

## premortem
[三死因 + 概率 + 止损线]

## 综合
confirm_grade modified(缺 Q2)· cycle_phase early_markup(依据 2 条)· 观察腿条件建议如上 · 能不能买 / 买多大 / 谁更好由裁决庭裁
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*` / `~~mcp__china-invest-alt-data__*~~(alt-data 已退役 · DEC-265 · 人气榜走 `query_hot_rank` · 热搜词走 `query_hot_keywords` · 央视 / 集思录 / 抖音联网现查)` / `mcp__china-invest-ledger-read__*` / `mcp__china-invest-query-intraday__*`
- PG 读口:`query_daily_quotes` · `query_hot_rank` · `query_decisions` · `query_active_directions`
- 知识库:`mental-models/INDEX.md`(FOMO / 锚定 / premortem)· `companies/<CODE>/dossier.md`(只读)· `consensus-tracking/` · `user_personal_decisions/002463_huidian/`
- 联动:skill-39 / skill-49(本 cluster)· skill-82(内容整合在前)· governance-risk-comprehensive(治理 6 项)· macro-info-comprehensive skill-88(散户情绪反向 · DEC-287 L-6 迁入)
