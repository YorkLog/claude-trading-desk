> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 71 · 产业差距分析

> 类型:数据类

## 一句话定位

> 覆盖债盘点 = 周会 §1「主线级漏机会对账」(DEC-201 · 宿主 `weekly_review` · 时刻见 spec)的方法:`query_industry_flow(days_back=20)` + `query_concept_flow(days_back=20, limit=30)` 读 `avg_change_pct_compound` 取 20 日涨幅 top15(涨幅是结果的直接度量,不依赖分类学)→ 逐行判有无对应 active 方向 / 链图覆盖(`query_active_directions(summary=true)` + 链图 §2 · 归属模糊算已覆盖)→ 「覆盖债清单」固定段(板块 | 20 日涨幅 | 归属判定 | 上周是否在榜)→ 逐条 `record_scout_eval(concept_key, verdict='watch', source_task='weekly_review', …)` 落 `mainline_scout_ledger`;连续 2 周在榜 = 强制处置(深研评估 / 书面排除 / dated 待办 三选一 · 处置由 `industry_chain_research` 做)。「防御排除」= 排除避险 β 流入,不是排除防御分类标签。另加中外产业差距(海外已兑现 / A 股未定价)与关键事件落空;输出 industry_gap_report · 不出 action。

> ⭐ **北极星 · lead-lag 视角(DEC-109 Edge)**:中外产业差距 = 海外龙头**领先** A 股映射股的信息扩散时间差 · 扫描时优先标注"海外已兑现 / A 股尚未定价"的早期映射标 + 产业链上下游覆盖盲点(上游已异动但下游链节系统未覆盖)· 喂漏斗找早期机会(仍不出 action · 数据类供决策类综合)。

## 输入契约

- `evaluation_date`(可选):评估日期(默认今日)
- `lookback_days`(可选):回看天数(默认 30 天)

## 输出契约

- `industry_coverage_matrix`:已覆盖 vs 未覆盖
- `uncovered_high_alpha`:未覆盖但近 30 天涨幅高
- `key_events_missed`:重大行业事件但系统未推卡
- `coverage_debt_list`:覆盖债清单(板块 · 20 日涨幅 · 归属判定 · 上周在榜 · 连续周数)→ `record_scout_eval`
- `recommendations`:补盲建议(处置三选一 · 由当晚研判场新簇位做(线索源 ⑥ · DEC-279 ③))
- `confidence`:1-10 · 落库不上卡(DEC-171)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类)

## 输出 3 类信号

1. **行业覆盖矩阵**:全部行业 vs 持仓 / 候选池
2. **未覆盖高 alpha**:近 30 天涨幅 ≥ +20% 但持仓 + 候选池都没有
3. **关键事件落空**:近 30 天重大行业事件(政策 / 财报 / 突发)但系统未推卡

## 读口(证据包方向信号页 / 周会产物先 · 缺才调 · 时刻见 spec)

```
- mcp__china-invest-query-intraday__query_industry_flow(days_back=20) / query_concept_flow(days_back=20, limit=30)  # 20 日涨幅 top15 双口径(avg_change_pct_compound)
- mcp__china-invest-query-intraday__query_active_directions(summary=true)  # 有无家(方向 / 链图)
- mcp__china-invest-ledger-read__query_scout_ledger / mcp__china-invest-record-decision__record_scout_eval  # 覆盖债台账(上周在榜 · 连续周数)
- mcp__china-invest-china-market__get_sector_rotation()  # 板块轮动
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)
- mcp__china-invest-china-market__get_lhb_detail(period_days=30)
- mcp__china-invest-china-market__search_announcement("", days=30)
- mcp__china-invest-china-market__get_cls_telegraph(keywords=[<INDUSTRY>], hours=168)  # 行业新闻(快讯 + 外媒 · 库存档)
- mcp__china-invest-external-markets__search_us_peers(<INDUSTRY>)  # 美股同业
- mcp__china-invest-query-intraday__query_research_reports(report_type='industry', days=30)  # ⭐ DEC-117 行业研报(产业链 lead-lag · 行业景气差=卖方覆盖密度跃迁 · report_type='industry')
```

## D8.3 · 知识库强制引用

- `knowledge-base/industry-supply-chain/INDEX.md` + `<key>/chain.md` §2(方向成员 · 「有没有家」的权威 · 2026-09-05 核)
- `knowledge-base/industries/`(13 目录 · v1)· `narrative-cases/<年份_题材>.md`(平铺)· `cross-mapping/INDEX.md`(中外对照 · 无分行业 INDEX)

**永久不引**:EMBA / 商业教学框架。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 行业差距盲点扫描 + 茅台 D2 真案例(2026-05-09)

### A · 28 中信一级行业 + 上证 35 板块覆盖度 hard-code

#### 必扫盲点的 5 大类

| 类别 | 必查行业 | 真信号 |
|---|---|---|
| **政策驱动主线** | 中字头 / 国资委 / 中特估 / 央企改革 / 数字经济 / 低空经济 | 政策落地后 30 天内必入候选池 |
| **国产替代主线** | 半导体设备 / 半导体材料 / EDA / 数据库 / 工业软件 / 高端医疗器械 | 国产化率 < 50% 的卡脖子领域 |
| **产业升级主线** | AI 算力 / AI 应用 / 创新药 / 高端制造 / 商业航天 / 新能源 | 产业 5-10 年高景气方向 |
| **周期回归主线** | 煤炭 / 钢铁 / 化工 / 农业 / 养殖 / 水泥 | 周期底部反转信号 |
| **消费复苏主线** | 白酒 / 食品饮料 / 家电 / 旅游 / 免税 | 消费复苏 + 政策刺激 |

→ 读法:5 大类是扫描清单;覆盖债由 20 日涨幅 top15 现查决定,不按类别硬凑;处置三选一由当晚研判场新簇位做(线索源 ⑥ · DEC-279 ③),起底走 company-fundamentals skill-13

### B · 茅台 D2 行业景气真案例(✅ 真核 真用)

#### 真情境(用户2024 历史真用)

- **背景**:茅台(600519)2024 Q3 财报披露
- **D2 行业景气分析**:
  - 白酒行业 PMI:消费复苏 50.5 → 51 上行
  - 茅台 Q3 营收 +13.23% YoY(✅ 真核 数字纠正 · 不是 Agent 凭感觉的 20→12)
  - 飞天茅台批发价稳定 2700-2900 元
  - i 茅台 2024 年 200.24 亿 **同比 −10.51%**(2024 年报 · 联网核 2026-09-05;旧「+267.16%」错)
- **读法**:行业景气(白酒 PMI 上行 · 批价稳)与龙头分渠道数据要分开核;单渠道 −10.5% 不推翻行业景气,但「i 茅台 +267%」这种数字不能当行业景气证据。旧「候选池 P0 倾斜 + 长期重仓」删(动作在庭 / 研判场)。

→ 来源:`600519_maotai/2026_05_09_skill_58_dispatch_test.md` 是调度测试用例(company-fundamentals 批已标),不是真用记录

### C · 主流题材覆盖度真扫描(每月必查)

#### 主流题材清单(2026-05 快照 · 已过期 · 现查 `query_active_directions(summary=true)` + `industry-supply-chain/INDEX.md`,本表只作扫描格式示例)

| 题材 | 系统覆盖 | 覆盖深度(0-10) | 真信号 |
|---|---|---|---|
| **AI 算力(NVDA + 国产 GPU + ASIC)** | ✅ | 8 | 寒武纪 / 海光 / 中科曙光 / 浪潮 |
| **创新药(出海 + License-out)** | ✅ | 7 | 恒瑞 / 百济 / 信达 |
| **机器人(具身智能 + 工业)** | ⚠️ | 5 | 缺龙头深度跟踪 |
| **低空经济(eVTOL + 通用航空)** | ✅ | 7 | 亿航 / 万丰 / 中信海直 |
| **商业航天(火箭 + 卫星)** | ⚠️ | 5 | 14 股已识别但深度不够 |
| **中字头 + 中特估** | ✅ | 8 | 工 / 建 / 中 / 农 / 交 + 中石油 / 中石化 |
| **半导体国产替代** | ✅ | 8 | 中芯 / 北方华创 / 中微 |
| **新能源(光伏 + 锂电 + 风电)** | ✅ | 8 | 隆基 / 宁德 / 比亚迪 |
| **生猪 / 农业周期** | ✅(skill-105 专门) | 8 | LH 期货 + 牧原 / 温氏 |
| **军工(航空发动机 + 海工)** | ⚠️ | 5 | 中国航发 / 中船 |
| **白酒消费复苏** | ✅ | 8 | 茅台 / 五粮液 / 国窖 |
| **大金融(银行 + 保险 + 券商)** | ✅ | 7 | 招行 / 平安 / 中信 |
| **数字经济(数据要素)** | ⚠️ | 4 | 缺龙头深度跟踪 |

→ 读法:覆盖深度 < 6 进覆盖债清单;补深度由研判场重研位(ICR 配方)/ skill-13 起底做

### D · 行业差距分析的 4 个真信号触发

| 信号 | 触发条件 | 真应对 |
|---|---|---|
| **新主线诞生** | 政策落地 + 板块涨停股 ≥ 5 | 覆盖债清单 → 深研评估(当晚研判场新簇立项位 · DEC-279 ③) |
| **老主线退潮** | 主线龙头连板梯队断 + 主力净流出 | 方向退役硬判据在研判场 / ICR(D8);持仓侧 `cycle_phase` 读数进段 A |
| **跨市场新机会** | 美股 / 港股新主线 + A 股映射 1:N ≥ 3 | cross-market 映射 → 覆盖债清单 |
| **题材融合** | 2-3 个老主线融合(如 AI + 半导体 + 国产替代)| 链图 `[adjacent]` 回流 · 龙头识别归研判场 |

### E · 防系统盲点 4 大铁律

❌ **禁止**:
- 长期不扫主线变化(超过 1 个月)
- 只盯持仓 / 现有候选池 · 不主动扫新主线
- 凭印象判断"这个行业不重要 · 不扫"
- 错过新主线后再补 → 已 chase 高位

✅ **必做**:
- 每周会 §1 固定段:20 日涨幅 top15 双口径 → 覆盖债清单 → `record_scout_eval`
- 连续 2 周在榜 = 强制处置三选一(当晚研判场新簇位做(线索源 ⑥ · DEC-279 ③))
- 每月复盘 28 行业景气(月末档)
- 不允许「再观察一周」拖延

## 本方法的判断字段与反方问题

- **判断字段**:`industry_coverage_matrix` + `uncovered_high_alpha` + `coverage_debt_list`(板块 · 20 日涨幅 · 归属 · 上周在榜 · 连续周数)+ `key_events_missed` + `recommendations`(处置三选一);通用五件套口径见 AGENT_IDENTITY §4;数字 echo 工具返回值,n<20 标「样本积累中」。
- **本方法特有的反方问题**:① 涨幅榜是双口径(行业 + 概念)都拉了还是只拉一个?② 「归属模糊算已覆盖」有没有被滥用成「都覆盖了」?③ 连续 2 周在榜的有没有真落 `record_scout_eval`?④ 「防御排除」排的是避险 β 还是防御标签?

## 输出格式

```markdown
[Skill 71 · 覆盖债盘点 · 周会 §1 固定段 · 时刻见 spec]

---
industry_gap_report:
  evaluation_date: "YYYY-MM-DD"
  lookback_days: 30

  industry_coverage_matrix:
    covered:
      - { industry: "AI 算力", holdings: 3, candidates: 5 }
      - { industry: "半导体", holdings: 2, candidates: 3 }
      - { industry: "新能源", holdings: 1, candidates: 2 }
    uncovered:
      - { industry: "机器人", reason: "未启动覆盖" }
      - { industry: "低空经济", reason: "未启动覆盖" }
      - { industry: "黄金有色", reason: "周期股偏好低" }

  uncovered_high_alpha:
    - { industry: "机器人", month_return: "+28%", missed_alpha: "+25%" }
    - { industry: "低空经济", month_return: "+22%", missed_alpha: "+19%" }

  key_events_missed:
    - event: "2026-04-15 工信部低空经济政策"
      impact: "板块当日 +8% · 持续 5 日 +15%"
      missed_reason: "机械事件哨兵关键词未配置低空经济"

  coverage_debt_list:
    - { concept: "机器人", ret_20d: "+28%", ownership: "无家", on_list_last_week: true, weeks: 2, disposition: "强制处置 → 当晚研判场新簇位深研评估" }
    - { concept: "低空经济", ret_20d: "+22%", ownership: "无家", on_list_last_week: false, weeks: 1, disposition: "watch · record_scout_eval" }
  recommendations:
    - "机器人:连续 2 周在榜 → 当晚研判场新簇立项位深研评估(三选一)"
    - "低空经济:record_scout_eval(verdict='watch') · 下周再看"

  confidence: 8
  color: 🟡

  citations:
    - "[MCP:china-invest-china-market.get_sector_rotation@<date>]"
    - "[MCP:china-invest-china-market.search_announcement@<date> 30d]"
    - "[KB:industries/]"
    - "[HIST:decisions 30d]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## 行业差距:覆盖 N / 未覆盖 M(其中 K 个高 alpha)/ 事件落空 X
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions
- 知识库:industry-supply-chain/ + industries/ + narrative-cases/ + cross-mapping/INDEX.md
- 联动:**industry_chain_research**(处置三选一 · 新簇立项位)· 本 cluster skill-45(错过的主线)· **cross-market**(海外映射)· **theme**(题材生命周期背景)

## 真投资规则锚点

- **涨幅是结果的直接度量**:20 日 top15 双口径,不依赖分类学;能力圈只作标注不作排除理由
- **量化阈值**:20 日涨幅 top15 / 事件落空 ≥1 次 / 月;连续 2 周在榜 = 强制处置
- **MCP 真算行业涨幅** · 不允许凭训练数据估
- **重复未覆盖警示** · 同样行业每月列 = 系统设计问题
- **不出 action**:数据类只输出差距盘点;处置三选一由当晚研判场新簇位做(线索源 ⑥ · DEC-279 ③),起底由 skill-13 做

