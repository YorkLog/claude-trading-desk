> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。

# Skill 106 · 三大商品所持仓榜读数(会员前 20 · 净多比 · 变动信号 · 席位 · CR4)

> 类型:数据类 · 持仓榜在本系统是**结构与拥挤读数**(产业套保空头集中度 · 席位换手 · 单席异动),不是方向信号 —— PG 65 日复算里「多增空减 → 跟多」是最差桶。本文先写交易所与归档事实,再写五个维度怎么读、每条带 PG 读数;不出 `position_signal` 五档 → 跟多 / 跟空 / 减仓,不出方向。

## 一句话定位

> 用当日榜(SHFE / CZCE 真返 · DCE 坏)与 65 日归档给一个合约的「多空结构 · 前 4 集中度 · 谁在动 · 动得算不算大」四句读数,翻成链上游 / 拥挤背景;方向归研判场与庭。

## 输入契约

- `symbol`(必需):合约代码(`CU2610` / `RB2701` / `CF611` · 郑商所三位月 · 先 `get_position_rank_history(list_symbols=True)` 确认近 30 天有档的写法)
- `exchange`(可选):SHFE / CZCE(DCE 无档 · 走联网)
- `days_back`(可选):趋势窗口(默认 20 · 归档最长到 2026-05-18)

## 输出契约(判断字段)

- `long_short`:前 20 多 / 空总量 · 净多比 (L − S) / (L + S) · 在 65 日窗口内的位置
- `cr4`:多头 / 空头前 4 占前 20
- `change_signal`:ΣΔ多 / ΣΔ空 符号桶 + PG 读数(不当方向)
- `seats`:前 4 席名单 · 是否常客 · 「（代客）」后缀去掉后合并
- `outliers`:单席 |Δ| vs 该品种 p95
- `data_face`:当日 / 历史读口哪个坏 · DCE 缺位
- `background_line`:结构与拥挤一句
- 不出 position_signal 五档 / 跟多跟空 / 减仓

## 交易所与归档事实(2026-09-05 真调 · 联网核 ✅ 交易所 / 中金所 · 2026-09-06)

| 项 | 事实 |
|---|---|
| 披露 | 三大商品所 + 中金所每日**收盘后**公布各合约成交量 / 持买单量 / 持卖单量前 20 名会员(郑商所另有品种汇总行如 `CF`);期货公司无自营,披露的都是经纪(代客)业务 —— 郑商所席位名带「（代客）」后缀,上期所不带,同一家;2020-06-05 四所公告拟按投资者类型(个人 / 产业 / 非产业 / 特殊单位)与前 5 / 前 10 客户占比按品种披露、试点先行(现行公开面仍是会员前 20) |
| 归档 | `futures_position_rank_archive`(🔴 **写方已于 2026-10-13 停用 · 只有历史**,表里最新日以 `get_position_rank_history` 返回的 `writer_status` 为准):SHFE 2026-05-18 起 152 合约 · CZCE 2026-06-10 起 117 合约(含品种汇总行)· **DCE 0 行**(akshare `futures_dce_position_rank` BadZipFile · job retry 3 次仍坏 · 2026-09-05 MCP 真调同错);多头行 `member_rank` 1 ~ 20,空头行 101 ~ 120,SHFE 另有 999 / 1099 合计行(算 CR4 / 净多比时剔除,否则 CR4 被腰斩) |
| 当日读口 | `get_shfe_position_rank('cu')` ✅(含 rank 999 合计行)· `get_czce_position_rank('CF')` ✅(含 `CF` 汇总 + 各合约)· `get_dce_position_rank` ❌ · `get_position_rank_sum` ❌(同一 akshare 错) |
| 历史读口 | `get_position_rank_history(symbol, days_back)` → detail(席位级)+ daily_trend(逐日 L / S 与增减)+ notes + `writer_status`;空 detail = 该合约窗口内无档(非故障);写方已停 ⇒ 趋势空 = 停写(不是多空没变),detail 是停写前的旧数 |

## 五个维度怎么读(每条带 PG · `futures_position_rank_archive` × `futures_daily_archive` 主连 · SHFE + CZCE 18 品种可对齐 · 2026-05-18 ~ 09-04 · 每 variety 取当日 L+S 最大合约 · 剔合计行 · n=709 合约日 · 基线 t20 +2.03 / 63.0% · 2026-09-06 复算)

| 维度 | 怎么算 | PG 读数 | 读法 |
|---|---|---|---|
| ① 多空对比 | 前 20 多 vs 空 · 净多比 (L − S) / (L + S) | 65.8% 的合约日净空(n=2,571)· 净多比 p50 −0.020;桶 → t20:净空 <−10%(64)+3.87 / 67.2% · −10 ~ −3%(296)+2.12 / 60.1% · ±3%(199)+1.80 / 63.8% · +3 ~ +10%(103)+0.71 / 64.1% · 净多 >10%(47)+2.80 / 70.2% | 前 20 净空是常态(产业套保空头集中),桶不单调,不当方向 |
| ② 变动信号 | ΣΔ多 / ΣΔ空 的符号 | 双增(349)+2.61 / 65.0% · 双减(226)+1.52 / 63.3% · **多增空减(76)+0.46 / 55.3%** · 多减空增(57)+2.35 / 59.6% | 旧「多增空减 → 跟多 / 多减空增 → 跟空 / 双增 → 谨慎减仓」方向相反;双增 = 分歧放大 |
| ③ 席位 | 前 4 多头席出现频次(去代客后缀 · 65 日 × 全合约) | 中信 8,069 · 国泰君安 7,461 · 东证 4,376 · 永安 2,255 · 银河 2,083 · 国投 1,910 · 中信建投 1,428 · 华泰 1,398 · 浙商 1,187 · 中粮 1,028;旧名单里的「海通期货」已并入国泰君安(2025 合并) | 头部席位是经纪通道,不是「风格激进 / 稳健」标签;席位同向只说明客户结构同向;名单现查 |
| ④ 单席异动 | \|Δ\| 对品种自己算分位 | 全样本 p50 89 / p90 1,204 / p95 2,306 / p99 6,451 手(n=430,358);p95 分品种 AU 465 · CU 781 · AG 956 · NI 970 · CF 1,633 · SR 2,029 · RB 5,219 · MA 6,900 | 旧「>2,000 手异常 / >5,000 重大」在 AU 是 p99+、在 MA 只是 p80;写「该品种 p95 的 x 倍」 |
| ⑤ CR4 | 前 4 / 前 20 | 多头 p10 0.353 / p50 0.436 / p90 0.534;空头 0.364 / 0.470 / 0.548;CR4 多 <50%(539)t20 +2.40 / 66.0% · 50 ~ 60%(170)+0.88 / 53.5% · ≥60% 从未出现 | 旧「>60% 高集中 / 30 ~ 60 中等 / <30% 散户主导」三档只有中档存在;空头侧更集中 = 套保结构 |

「跟历史持仓榜分位对照(95% 分位反向)」:归档只 65 日,写「窗口内分位 + n」,不写「历史 95%」;65 日是商品普涨窗口(基线 +2.0 / 63%),桶读数只判方向,每季重跑(⑫ 底表)。

## 输出格式

```markdown
[Skill 106 · 持仓榜读数]

position_rank:
  symbol: "CU2610" · exchange: "SHFE" · date: "YYYY-MM-DD"
  long_short: {L: 134583, S: 143058, net_ratio: -0.031, window_pos: "65 日内 p40 · 净空常态"}
  cr4: {long: 0.53, short: 0.42, note: "多头 p90 附近 · 空头 p20"}
  change_signal: {bucket: "双增", dL: 264, dS: 1463, pg_note: "双增桶 t20 +2.61 / 65.0% · 分歧放大 · 不当方向"}
  seats: {long_top4: ["中信期货", "国泰君安", "银河期货", "东证期货"], short_top4: ["中信期货", "金瑞期货", "国泰君安", "中粮期货"], regulars: true}
  outliers: [{seat: "金瑞期货", side: "long", change: -1708, variety_p95: 781, ratio: 2.2}]
  data_face: ["DCE 无档", "rank 999 合计行已剔"]
  background_line: "铜主力前 20 净空 3% · 空头前 4 集中 42% 属套保常态 · 金瑞多头减 2.2 倍 p95 —— 结构读数,不进闸"
  citations: ["[MCP:china-invest-futures-market.get_shfe_position_rank@<date>]", "[PG:futures_position_rank_archive@<date>]", "[PG:futures_daily_archive@<date>]", "[KB:industry-supply-chain/<chain>/chain.md]"]
```

## 历史决策对照(D8.4)

`decisions` 无 `position_signal` 字段;期货域 13 条(2026-05-18 ~ 05-22 · 全 hold · t5 / t20 空)无记分;会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 判断字段与反方问题(替代旧五件套段)

- 判断字段:`long_short` · `cr4` · `change_signal` · `seats` · `outliers` · `data_face` · `background_line`。
- 本方法特有的反方:① 合计行剔了吗(SHFE 999 / 1099 会把 CR4 腰斩、把 L / S 翻倍)?② 郑商所的「（代客）」与上期所的同名席位合并了吗?③ 单席 2,000 手在这个品种是 p80 还是 p99?④ 「多增空减」在库里是最差桶,把它写成看多的理由是什么?⑤ 大商所品种(LH / m / c / i)有没有把「无档」写成「无异动」?

## Dependencies

- MCP:`mcp__china-invest-external-markets__get_shfe_position_rank` / `get_czce_position_rank` / `get_position_rank_history` / `get_futures_main_quotes`;`get_dce_position_rank` · `get_position_rank_sum` 现坏(联网大商所官网)
- PG 表:`futures_position_rank_archive` · `futures_daily_archive`
- 知识库:`industry-supply-chain/<chain>/chain.md`(持仓榜只是链上游节点的一行背景)

## 读法锚点

- **先剔合计行 · 合并代客后缀 · 分位对品种**
- **信号桶方向与旧文相反** · 只写结构与拥挤,不写跟多跟空
- **DCE 缺位如实写** · 「无档」≠「无异动」
