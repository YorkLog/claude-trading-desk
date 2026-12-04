> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 63 · 留底仓 vs 清仓

> 类型:决策类

## 一句话定位

> 已有卖出证据(kill 命中 / 到过目标后的残仓 / 题材退潮)时,把「留多少 vs 全清」推演成**两个目标权重候选值并排**(留仓案 / 清仓案)· 6 维度双向对照 + 机会成本量化 + 5 项心理锚定;产出是两案推演供段 A 或用户拍板,不是裁决;`cycle_phase` 每仓必答。

## 输入契约

- `stock_code`(必需):6 位股票代码
- `current_position_pct`(必需):当前仓位 %
- `entry_price`(必需):平均建仓价
- `current_price`(可选 · MCP 自动拉)
- `trigger_scenario`(必需):触发场景(如"题材退潮信号 ≥3 命中" / "S6 治理黑天鹅命中" / "skill-59 总分 7.5 已减 50%")
- `previous_action_chain`(可选):前置减仓链(如"4-15 减至现权重 70%(落库 reduce_30)→ 4-25 减至 50%(落库 reduce_50)→ 当前判断 keep vs clear")
- `holding_thesis`(建议):论点 + kill 清单 + `realize_target`(`list_holding_theses`);兑现位已减仓的残仓走本方法复核

## 输出契约

- `keep_case` / `clear_case`:两个目标权重候选值(留仓案 = 现权重 × 留底比例 · 清仓案 = 0)并排,各带期望收益与主证据;`keep_partial_70/50/30/10` 只是本方法内部档位标签(**不是 PG `action_type_enum` 值** · 落库由段 A 以 `target_position_pct` 归桶 reduce_30 / reduce_50 / clear)
- `cycle_phase` + `cycle_phase_basis`:四态 + ≥2 条读数;`distribute` ⇒ 清仓案权重上升且本仓必出终态(DEC-218 D0)
- `keep_pct_recommended`:建议留仓比例 %(0-30%)
- `confidence`:1-10 整数(落库不上卡)
- `keep_score`:留仓 6 维度加权综合(0-10 · 越高越该留)
- `clear_score`:清仓 6 维度加权综合(0-10 · 越高越该清)
- `decision_margin`:keep_score - clear_score(>2 = 强信号 / -2~+2 = 弱信号)
- `comparison_dimensions`:K1-K6 各 1-10 评分(双向)
- `expected_value_kept`:留仓部分预期收益(数学期望)
- `expected_value_alternative`:清仓后切换到候选池更好标的的期望收益
- `opportunity_cost`:机会成本量化(留仓 vs 切换 alternative)
- `psychological_anchor_check`:心理锚定 5 项识别(成本锚 / 历史最高价锚 / 同业涨幅锚 / 人推荐锚 / 时间锚)
- `historical_similar_cases`:历史相似场景 3-5 案例(后视镜留仓 vs 清仓 谁对)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次决策完整 YAML

## D8.2 · MCP 实时数据强制查(4 步必走)

```
Step 1: CHECK TODAY'S DATE

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  - mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])                          # 实时 + current_price
  - mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=14)          # 14 天 LHB(K1 残留催化剂)
  - mcp__china-invest-china-market__get_main_capital_flow(<CODE>)            # 主力流(K1 K3 用)
  - mcp__china-invest-china-market__search_announcement(<CODE>, days=180)    # 180 天公告(K1 残留催化剂)
  - mcp__china-invest-china-market__get_cls_telegraph(keywords=[<CODE>], hours=168)              # 14 天新闻(K1 K3 用)
  - mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=4)           # 财务变化(K2 长期 thesis)
  - mcp__china-invest-china-market__get_consensus_eps(<CODE>)                # 共识 EPS(K4 估值剩余空间)
  - mcp__china-invest-china-market__get_realtime_quote_extended([<CODE>])    # 精确 PE(K4)
  - mcp__china-invest-china-market__get_theme_sentiment(<theme>)             # 题材热度(K3 题材剩余生命)
  - mcp__china-invest-china-market__classify_stage(<theme>)                  # 题材阶段(K3)

  # 治理黑天鹅必查
  - mcp__china-invest-china-market__get_actual_controller(<CODE>)
  - mcp__china-invest-china-market__get_share_pledge_status(<CODE>)
  - mcp__china-invest-china-market__get_block_trade_history(<CODE>, days=90)

Step 3: VERIFY THE DATE
Step 4: CHECK CROSS-REFERENCE(LHB / 公告 / 新闻 / 题材 四源交叉)
```

MCP 调用失败处理:单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/companies/<CODE>/dossier.md`(覆盖档案 · 论点 / 估值锚三档 / Kill 底稿 · 2026-09-05 核:77 份 dossier.md · 10 份旧 profile.md)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(行业 lifecycle · K3 题材剩余生命)
- `knowledge-base/narrative-cases/<YYYY>_<题材>.md`(同类题材死亡 / 复活案例 · K5 历史相似 · 平铺文件不是子目录)
- `knowledge-base/swing-pullback-cases/INDEX.md`(回调「甜点 vs 中继」三要素 · K2 / K3 用)
- `knowledge-base/tenbagger-genesis/INDEX.md`(60+ 真十倍股 · 留底仓案例)
- `knowledge-base/data_freshness_windows.md`(残留催化剂时点对照)
- `knowledge-base/mental-models/`(认知模型 · 防沉没成本谬误 + 锚定)
- `knowledge-base/consensus-tracking/<CODE>/history.md`(共识 EPS 历史)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时)。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 5 档 keep + K7 心理锚定真核(2026-05-09)

### A · 5 档 keep_action 真核 hard-code

| 档位 | 留底仓比例 | 触发场景 | 真心理 |
|---|---|---|---|
| **留 70% 底仓** | 70% | thesis 完整 + 主线主升 + 估值合理 | 看好长期 · 仅减仓兑现部分浮盈 |
| **留 50% 底仓** | 50% | thesis 半延续 + 主线分化 + 估值偏高 | 平衡兑现 vs 持有 |
| **留 30% 底仓** | 30% | thesis 削弱 + 主线退潮 + 估值高估 | 兑现为主 · 留少量等反弹 |
| **留 10% 底仓** | 10% | thesis 大削弱 + 主线尾声 + 治理风险 | 几乎清 · 留象征性 |
| **全清** | 0% | thesis 死亡 / 治理黑天鹅 / 业绩雷 | 不留底仓 · 立即清 |

> 上表档位只是留仓案的候选值(目标权重 = 现权重 × 留底比例);本方法输出留仓案与清仓案并排,终态由持仓法庭段 A 出。「全清」一行里治理黑天鹅 = 治理 RED 最强离场证据(AGENT_IDENTITY §5「红旗与治理」),终态不是本方法裁的。

### B · 6 维度评分真核

| 维度 | 分值范围 | 真信号 |
|---|---|---|
| **1. 浮盈水平** | 0-10 | +30% 给 6 / +50% 给 8 / +100% 给 10(分越高越要兑现)|
| **2. thesis 持续度** | 0-10 | thesis 完整 8-10 / 半延续 5-7 / 死亡 0-4 |
| **3. 板块仍主升** | 0-10 | 主升 8-10 / 主线退潮 0-4 |
| **4. 估值合理** | 0-10 | PE 历史 30% 分位以下给 8 / 70%+ 给 2 |
| **5. 个股催化** | 0-10 | 财报 / 政策 / 大单 等明确催化给 8 / 无给 2 |
| **6. 流动性** | 0-10 | 拟卖金额 ÷ 30 日日均成交额 <1% 给 8 / >5% 给 2(比例口径 · 哲学 4;旧「>5 亿 / <1 亿」= 全市场 30 日日均成交额前 17.5% / 后 43%,n=5,538 · 2026-07-20 ~ 09-04,不是流动性筛子)|

→ **总分阈值**:
- ≥ 45/60(75%+) = 留 70% 底仓
- 30-45 = 留 50% 底仓
- 15-30 = 留 30% 底仓
- 5-15 = 留 10% 底仓
- < 5 = 全清

### C · K7 心理锚定真核(防 7 种偏见)

| K | 偏见 | 真识别 | 真应对 |
|---|---|---|---|
| **K1** | 锚定买入价 | "我 30 买的 · 涨到 35 才 +16% · 我等 +50% 再卖" | 买入价 ≠ 估值锚 · 看现在估值 |
| **K2** | 处置效应 | 浮亏不止损 / 浮盈急兑现 | 看 thesis · 不看浮盈浮亏 |
| **K3** | 沉没成本 | "我已花了那么多研究 · 不舍得卖" | 沉没不是 keep 理由 |
| **K4** | FOMO 持有 | "我卖了如果再涨怎么办" | 错过收益不是亏损 |
| **K5** | 故事黏着 | "我喜欢这个公司故事" | thesis 量化 · 不看故事 |
| **K6** | 验证偏见 | 只看利好新闻不看利空 | 强制查 5 利空 |
| **K7** | 回归错觉 | "跌了一定会回来" | PG 全市场(`daily_quotes` 2024-01 ~ 2026-09 · n=199,892):距 60 日高点回撤 ≤−30% 后 **60 日内收复前高只有 14.0%**,但 t60 为正 55.3% · 60 日内反弹 ≥10% 72.5% —— 「一定回来」错,「一定不回来」也错;留不留看结构与论点,不看回本 |

→ **真信号**:6 维度评分 + K7 心理锚定双层 · 任一 K 偏见识别命中 = 反方问题里必答(庭主会话的反向最强证据 · DEC-316)

### D · 真案例 · 寒武纪浮盈 +80% keep vs clear 决策

#### 真情境(假设用户持有寒武纪 +80%)

- **6 维度评分**:
  - 浮盈 +80%(分 9 · 强烈兑现)
  - thesis 持续度 7(AI 算力主线 · 但寒武纪是概念龙头 · 真实算力不及海光 / 中科曙光)
  - 板块主升 7(AI 算力仍主升)
  - 估值 pe_ttm 202(分 1 · 2026-09-04 [PG:daily_quotes] · 市值 6,741 亿)
  - 个股催化 5(无明确财报)
  - 流动性 8(日成交 > 10 亿)
- **总分**:9+7+7+1+5+8 = **37/60 · 留 50% 底仓**
- **K7 心理锚定**:
  - K1 锚定:不要锚定买入价 · 看现在 PE
  - K2 处置:浮盈 +80% 急兑现 = 处置偏见 · 但估值确实高估
  - **两案并排**:留仓案 = 现权重 × 50%(K1 / K3 撑)· 清仓案 = 0(K4 估值撑)· decision_margin 与机会成本量化后交段 A;不写「减仓 30% + 现金 20%」这类比例句

### E · 留底仓 vs 全清的 4 类典型场景

| 场景 | keep_action | 真信号 |
|---|---|---|
| **沪电 2025-03-31 32.80 → 07-29 55.18(+68% · PG)** | 留仓案权重高 | thesis 完整 + 到目标兑现位减仓后残仓;旧文「+61%」在 2024-Q4 不存在(40.16 → 39.65)|
| ***ST 摘帽预期前** | 留仓案权重高 | 政策催化明确 + 摘帽后仍有空间(「摘帽失败率 35%」待证)|
| **业绩预告下修** | 全清 | thesis 死亡 + 业绩雷信号 |
| **治理黑天鹅(实控人留置)** | 清仓案排第一 | 治理 RED = 最强离场证据并标 reason(AGENT_IDENTITY §5「红旗与治理」)· governance-risk skill-42 |

## 本方法的判断字段与反方问题

- **判断字段**:`keep_case` / `clear_case` 两个目标权重候选值(带各自期望收益)+ `decision_margin` + K1-K6 双向评分 + K7 锚定命中清单 + `cycle_phase` / `cycle_phase_basis` + 推荐案(哪案更值得段 A 采纳,一句为什么)。
- **理由与证伪**:理由每条挂 K# + 数据来源;证伪写「什么读数出现就推翻推荐案」(一句机器可判 · 带数字);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 留仓案里 K1 残留催化剂是不是已经 priced in(共识 / 研报密度 / 人气榜位次)?② 清仓案切换的候选池 P0 标的现在是不是 `early_markup`,还是只是「看起来更好」?③ K7 命中的锚(成本 / 前高 / 时间)有没有被换成一个看似客观的 K 维度分数偷渡回来?

## 6 维度对照评分细则(双向)

每维度 K1-K6 双向打分:留仓得分(K_keep)+ 清仓得分(K_clear)· 加权综合。

### K1 · 残留催化剂(catalysts remaining)
- **K1_keep 评分锚点**:
  - 1 = 无残留催化剂(已 priced in)
  - 5 = 1-2 个中等催化剂(<3m 时点)
  - 10 = 多个明确催化剂(<1m 时点 + 业绩 / 政策 / 行业事件 共振)
- **K1_clear 评分**:= 10 - K1_keep
- **数据**:`search_announcement(180d)` + `get_news_data(14d)` + 行业政策 + 财报披露窗口
- **权重**:18%
- **红警示**:K1_keep ≥8 触发"⚠️ 残留催化剂强 · 不建议全清 · 防卖飞"

### K2 · 长期 thesis vs 短期 thesis(thesis status)
- **核心问题**:原买入 thesis 是长期 + 短期共振 · 还是单纯短期题材?
- **K2_keep 评分锚点**:
  - 1 = 原 thesis 完全短期(题材已死)
  - 5 = 短期 thesis 死 + 长期 thesis 仍成立
  - 10 = 长期 thesis 完整成立(护城河 + 估值 + 业绩)+ 短期波动
- **K2_clear 评分**:= 10 - K2_keep
- **数据**:`knowledge-base/companies/<CODE>/dossier.md`(只读) 原 thesis 段 + 当前 D9-D14 维度对照
- **权重**:20%
- **红警示**:K2_keep ≤3 触发"⚠️ 长期 thesis 已死 · 不建议留底仓 · 全清切换"

### K3 · 题材剩余生命(theme lifecycle remaining)
- **核心问题**:题材在生命周期哪个阶段?剩余多久?
- **K3_keep 评分锚点**:
  - 1 = 阶段 6 死亡(题材完全衰竭)
  - 3 = 阶段 5 退潮末期(残值 1-2 周)
  - 5 = 阶段 5 退潮初期(残值 1m+)
  - 7 = 阶段 4 狂热末期(可能反弹)
  - 10 = 阶段 3 共识 / 阶段 4 早期(主升期)
- **K3_clear 评分**:= 10 - K3_keep
- **数据**:`classify_stage(<theme>)` + `get_theme_sentiment(<theme>)` + `knowledge-base/narrative-cases/<年份>_<题材>.md`(平铺) 历史死亡 / 复活案例
- **权重**:18%

### K4 · 估值剩余空间(valuation upside remaining)
- **核心问题**:当前价 vs IV(内在价值)· 还有多少上行空间?
- **K4_keep 评分锚点**:
  - 1 = 当前价 ≥ IV bull(已超买)
  - 3 = 当前价 = IV base(合理)
  - 5 = 当前价 < IV base 10-30%(中度低估)
  - 10 = 当前价 < IV base ≥30%(显著低估)
- **K4_clear 评分**:= 10 - K4_keep
- **数据**:三方法 IV(skill-16 / skill-17 / skill-18)+ 共识 EPS + forward PE
- **权重**:14%

### K5 · 历史相似案例(historical similar cases)
- **核心问题**:同类场景历史样本 keep vs clear 谁对?
- **K5_keep 评分锚点**:
  - 1 = 历史样本 80%+ "清仓正确"(t60 收益 <0)
  - 5 = 历史样本 50/50 平分
  - 10 = 历史样本 80%+ "留底仓正确"(t60 收益 >0)
- **K5_clear 评分**:= 10 - K5_keep
- **数据**:`narrative-cases/<YYYY>_<题材>.md` 死亡 vs 复活案例 + `tenbagger-genesis/INDEX.md` 留底仓案例 + `query_decisions`(同票上下文)(🔴 本系统分层胜率 / 历史先验不作判断依据 · DEC-272);示例 YAML 里的 case id 与「6 案例 67%」是格式示例,不是 KB 数据
- **权重**:12%

### K6 · 机会成本(opportunity cost)
- **核心问题**:留仓 vs 清仓后切换到候选池 P0 标的 · 谁期望收益高?
- **K6_keep 评分锚点**:
  - 1 = 候选池 P0 标的预期 t60 >+25% · 远高于留仓预期
  - 5 = 候选池 P0 标的预期 t60 +5-15% · 跟留仓相当
  - 10 = 无候选池 P0 标的 / 候选池预期 ≤0% · 留仓更划算
- **K6_clear 评分**:= 10 - K6_keep
- **数据**:候选池 P0/P1 标的(`list_candidate_pool` · 切换对象读法:当下最强几条线里的前排与中军(盯盘面 · 线卡成员 · 含市场主线龙头与卡位 · DEC-338),所属线不在线待分流 / 派发确认(DEC-312),新的要明显更强(答「新的强在哪一条读数上」);换仓买腿规则住任务 spec(DEC-303 M1)· 段位必答不是闸 · DEC-287 E-1)+ skill-38 机会等级 + 留仓预期(基于 K1+K3+K4)
- **权重**:10%
- **机会成本量化公式**:
  ```
  E[留仓] = keep_pct × (P_up × upside_pct + P_down × downside_pct)
  E[切换] = (full_clear_amount / candidate_pool_P0_price) × P_up_alt × upside_alt_pct
  decision: max(E[留仓], E[切换])
  ```

### K7-辅助 · 心理锚定 5 项识别(anchor check)

不参与加权评分 · 但任 1 项命中 → 强制降低 K_keep 一档(防舍不得卖)

1. **成本锚**(我成本 X 元 · 没回本不卖)→ 处置效应 / 沉没成本谬误
2. **历史最高价锚**(曾涨到 Y · 现在 Y - 30% · 等回到 Y 再卖)→ 锚定偏差
3. **同业涨幅锚**(同行涨 50% · 我没涨 · 等补涨)→ 同业相对性谬误
4. **人推荐锚**(朋友 / 大 V 推 · 不好意思自己卖)→ 群体认同偏见
5. **时间锚**(刚买 N 天 · 不好意思立刻卖)→ 沉没成本时间维度

## 维度加权综合(双向)

```
keep_score = K1_keep×0.18 + K2_keep×0.20 + K3_keep×0.18 + K4_keep×0.14 + K5_keep×0.12 + K6_keep×0.10
            (心理锚定命中 → 总分 -1)

clear_score = K1_clear×0.18 + K2_clear×0.20 + K3_clear×0.18 + K4_clear×0.14 + K5_clear×0.12 + K6_clear×0.10
            (机会成本 K6 高 → 总分 +1)

decision_margin = keep_score - clear_score
权重和 = 0.92(剩 0.08 留给心理锚定 + 机会成本调整)
```

**decision_margin → 留仓档位映射(内部标签 · 不是 `record_decision` 的 action_type 枚举;落库由段 A 以 `target_position_pct` 归桶)**:
- `decision_margin >+3` + K1_keep≥8 + K3_keep≥7 → `keep_partial_70`(强留)
- `decision_margin >+1.5` + K1_keep≥6 + K2_keep≥5 → `keep_partial_50`(中留)
- `decision_margin >0` + K2_keep≥4 → `keep_partial_30`(轻留)
- `decision_margin -1.5 ~ 0` + 心理锚定命中 ≥1 → `keep_partial_10`(保留观察票)
- `decision_margin <-1.5` / K2_keep≤3 / K3_keep≤2 / K6_keep≤2 → `clear`(全清)
- **治理 RED**(实控人涉案 / 财务造假坐实 / 重大事故 / 退市倒计时)→ 最强离场证据并标 reason,清仓案排第一(AGENT_IDENTITY §5「红旗与治理」 · 终态段 A);**`distribute` 段**(DEC-218 D0)→ 清仓案权重上升,本仓必出终态,推演里不许只给「留仓案」

## PG 底座(留仓 vs 清仓的两组数 · 2026-09-05 复算)

- **市场侧**(`daily_quotes` 2024-01 ~ 2026-09 全市场):距 60 日高点 ≤−30% 后 t60 中位 +3.3% / 55.3%,收复前高 14.0%(n=199,892)—— 留仓案的收益预期是「反弹」不是「回本」;60 日涨幅 ≥50% 的票 20 日内先跌 −10% 58.3%、60 日内再涨 ≥10% 62.5%(n=168,215)—— 两头都常见,留一半清一半的形状对着这组数。
- **档案侧**(`decisions` 2026 · voided 除外):sell 建议后 20 日标的仍涨 68.3% / +17.9%(n=62;已执行 22 条 +2.8% · 未执行 28 条 +27.8%)· reduce_50 47.8% / +2.1%(n=40)· hold 42.1% / −2.9%(n=923);hold 且 t5 <−10% 的 t20 胜率 15.1%(n=232)—— 清仓案对的是结构已破的票,留仓案对的是论点未证伪的票,两案的分水岭是 K2,不是浮盈浮亏。

## 5 档留仓比例真业务含义

| 留仓档位(内部标签) | keep_pct | 真业务场景 |
|---|---|---|
| `keep_partial_70` | 70% | 强烈相信长期 thesis 仍在 + 残留催化剂强 + 题材未死 · 仅小幅减仓应对短期波动 |
| `keep_partial_50` | 50% | 长期 thesis 仍在 + 短期 thesis 弱化 · 减一半防风险 + 留一半博后续 |
| `keep_partial_30` | 30% | 长期 thesis 不确定 + 短期残留催化剂 · 多减少留 · 保留观察 |
| `keep_partial_10` | 10% | 长期 thesis 已弱 + 仅有心理锚定不舍得清 · 留 10% 跟踪票(防完全切断) |
| `clear` | 0% | 长期 thesis 死 + 题材死 + 估值高估 + 切换更好标的 · 全清 |

## 工作流(Phase 1-5)

### Phase 1: 数据收集

#### Step 0: 触发场景确认
- 读 `trigger_scenario`(skill-59 卖出评估总分 / 题材切换信号 / 治理黑天鹅 / 浮亏档触发)
- 读 `previous_action_chain`(避免重复减仓判断)

#### Step 1-4: D8.2 MCP 4 步必走
CHECK DATE → SEARCH LATEST(实时 + LHB + 资金 + 公告 + 财务 + 共识 + 题材 + 治理 8 类 MCP)→ VERIFY DATE → CROSS-REFERENCE

#### Step 5: KB 同类历史案例匹配
```
Glob knowledge-base/narrative-cases/* | grep <theme>
Read 同类题材最相似 3-5 案例 · 对照"清仓 vs 留底仓"后视镜
```

#### Step 6: 读口
- `query_decisions(stock_code)`(本股历史 keep vs clear · 卖飞 / 留太久样本 · 上下文)(🔴 本系统分层胜率 / 历史先验不作判断依据 · DEC-272)
- `list_candidate_pool` P0/P1 标的 + 证据包「方向内点火榜」(算 K6 机会成本用 · 候选只能是 `early_markup` 的票)

### Phase 2: K1-K6 双向评分

按 6 维度评分细则逐项打分(每维度同时输出 K_keep 和 K_clear)

### Phase 3: K7 心理锚定识别

按 5 项 hard-code 扫描触发场景文本 / 历史决策 reasons → 命中清单

### Phase 4: 反方 + 期望收益量化
庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`;对话场景用本文三条反方问题;E[留仓] vs E[切换] 按 K6 公式算出并排。

### Phase 5: 综合输出 + 决策档案

按 YAML 契约 · 主分析+单路挑战默认完整展开

## 输出格式(YAML 契约 + 反方并排)

```markdown
[Skill 63 · L1 实时 · 留底仓 vs 清仓二选一]

---
decision:
  skill: skill-63-keep-vs-clear
  stock_code: "<示例代码>"
  stock_name: "<*ST 示例标的>"
  current_position_pct: 3.5  # 已减仓之后剩余
  entry_price: 14.50
  current_price: 17.20
  trigger_scenario: "skill-59 证据强度 6.5 · 段 A 已裁减至 3.5% · 当前推演留仓案 vs 清仓案"
  previous_action_chain: ["2026-04-15 减至 5.58%(落库 reduce_30)", "2026-04-25 减至 3.5%(落库 reduce_50)"]

  keep_case: 1.05                 # 留仓案:现权重 3.5% × 30%(内部档位 keep_partial_30)
  clear_case: 0                   # 清仓案
  recommended_case: keep          # 推荐案(供段 A · 不是裁决)
  cycle_phase: unknown            # 示例:人气榜 >100 · 无连板 · 融资 5 日 0%,段依据读数不足两条 → unknown(不许凑)
  confidence: 6
  keep_score: 5.4
  clear_score: 4.6
  decision_margin: +0.8           # 留仓略胜

  comparison_dimensions:
    K1_catalysts:
      K1_keep: 7    # 摘帽公告窗口 5 月底 · 残留催化剂中等
      K1_clear: 3
      数据: "[MCP:china-invest-china-market.search_announcement@2026-04-29] 摘帽公告窗口 5 月底"
    K2_thesis_status:
      K2_keep: 4    # 长期 thesis 弱(*ST 财务质量 D9=3)+ 短期摘帽 thesis 残留
      K2_clear: 6
      数据: "[KB:companies/<示例代码>/profile.md:risk_factors] *ST 长期治理风险 + 财务质量低"
    K3_theme_lifecycle:
      K3_keep: 5    # 卫星通信主线阶段 4 狂热末期
      K3_clear: 5
      数据: "[MCP:classify_stage 卫星通信] 阶段 4 狂热末期"
    K4_valuation:
      K4_keep: 5    # 当前 17.20 vs IV base 22.00 · margin +27% 中度低估
      K4_clear: 5
      数据: "三方法 IV: comps 20 + dcf 24 + sop n/a · IV 22 · margin +27%"
    K5_historical_cases:
      K5_keep: 6    # narrative-cases/satellite_comm/ 6 案例中 4 个留底仓正确
      K5_clear: 4
      数据: "[KB:narrative-cases/] 6 案例统计 67% 留底仓正确"
    K6_opportunity_cost:
      K6_keep: 5    # 候选池 P0(002023 低空经济)预期 t60 +20% 略高于留仓预期 +15%
      K6_clear: 5
      数据: "候选池 P0 002023 预期 t60 +20% vs 留仓预期 +15%"

  expected_value_kept: 0.158        # 留 30%(1.05% 仓位)预期 t60 收益 +15.8%
  expected_value_alternative: 0.207  # 切换 002023 预期 +20.7%
  opportunity_cost: -0.049           # 留仓 vs 切换 · 留仓略输 4.9%

  psychological_anchor_check:
    成本锚: false    # entry 14.50 < current 17.20 · 已浮盈
    历史最高价锚: true   # 曾 19.5 · 当前 -12% · 等回 19.5 再卖 ⚠️
    同业涨幅锚: false
    人推荐锚: false
    时间锚: false
    hits: 1   # 历史最高价锚命中 → keep_score -1 调整后 5.4

  historical_similar_cases:
    - case_id: "case-2023-某 ST 摘帽"
      decision: "clear"
      t60_pnl_pct: -0.05  # 卖对了
    - case_id: "case-2024-某 ST 摘帽"
      decision: "keep_partial_30"
      t60_pnl_pct: +0.18  # 留对了
    - case_id: "case-2024-某 ST 财务洗澡"
      decision: "clear"
      t60_pnl_pct: +0.25  # 卖飞 (后续摘帽 + 业绩反转)
    summary: "3 案例 · 1 卖对 / 1 留对 / 1 卖飞 · 50/50 · 历史样本支持留 30%"

  reasons:
    - "K1 残留催化剂 7/10 · 摘帽公告窗口 5 月底 · 强催化剂未兑现 [MCP:search_announcement@2026-04-29]"
    - "K2 长期 thesis 4/10 · *ST 长期治理风险高 + 仅靠短期摘帽 thesis 撑 [KB:companies/<示例代码>/profile.md:risk_factors]"
    - "K6 机会成本 -4.9% · 候选池 002023 低空经济预期略高 · 但差距小 · 不强切换"
    - "心理锚定命中 1 项(历史最高价锚 19.5)· 已扣分 · 防舍不得卖 keep_30 合理"
    - "[HIST:decisions 类似 3 案例] 50/50 · 不强信号 · 留 30% 保留摘帽催化剂博弈"

  falsification: "若 5 月底前出现:① 摘帽公告未出 + ② 主力 5 日净流出 >2 亿 + ③ 卫星通信题材进入阶段 5 退潮(连板梯队断 ≥3 天)+ ④ 历史最高价锚 19.5 反向破位 16.0 → 应升级为 clear · 不再保留底仓 · 切换 002023"

  citations:
    - "[MCP:china-invest-china-market.get_realtime_quote_extended@2026-04-29] 当前 17.20"
    - "[MCP:china-invest-china-market.get_lhb_detail@2026-04-29] 14 天 LHB 中性"
    - "[MCP:china-invest-china-market.search_announcement@2026-04-29] 摘帽窗口 5 月底"
    - "[MCP:china-invest-china-market.classify_stage@2026-04-29] 卫星通信阶段 4"
    - "[KB:narrative-cases/] 6 历史案例 67% 留对"
    - "[KB:companies/<示例代码>/profile.md:risk_factors] *ST 治理风险"
    - "[HIST:decisions.id=null] 本股初次 keep vs clear · 全市场 ST 类样本 50/50"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)

  decision_archive:
    archived_at: "2026-04-29T15:30:00+08:00"
    full_decision_yaml: <整段 YAML>
---

## 主分析(K1-K6 双向 + decision_margin)· 反方(反向最强证据:为什么不该 clear / 为什么不该 keep · 锚定命中)· 修正 · 两案

**留仓案 1.05%(现权重 × 30%)vs 清仓案 0 · 推荐留仓案**(置信度 6/10 · 落库不上卡)
- decision_margin +0.8 · 弱信号偏留;K1 残留催化剂(摘帽窗口)撑留仓案,K6 机会成本 −4.9% 撑清仓案
- 心理锚定 1 项命中(前高锚 19.5)已扣分
- cycle_phase unknown(段依据读数不足两条)· 终态由段 A 或用户拍板
- 不替决策
---
```

## 留底仓推演的边界

- 留仓案的候选值 ≤ 现权重 × 70%(推演的是「已有卖出证据之后留多少」,不是「不卖」)
- 留仓 ≤10% 只是跟踪票;全清案必须写明切换到哪只候选(只能是 `early_markup` 的票 · K6 机会成本量化)
- 资金金额无关:一律按比例算(哲学 4)

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*` / `mcp__china-invest-china-market__*` / `mcp__china-invest-china-market__*`
- PG 读口:`query_decisions` / `list_active_holdings` / `list_holding_theses` / `list_candidate_pool` / `query_daily_quotes`
- 知识库:companies/<code>/dossier.md + industries/ + narrative-cases/ + swing-pullback-cases/ + tenbagger-genesis/ + mental-models/(防沉没成本)+ data_freshness_windows.md
- Skill 联动:
  - skill-59-sell-eval(前置触发)
  - skill-60-batch-trim(后续分批执行)
  - skill-38-opportunity(候选池 P0 标的评估 · K6 机会成本用)
  - devil-bias-comprehensive(魔鬼代言 skill-39 + 偏见检查 skill-49 · 研究层压测 / 对话 / 落地前自检的方法库 · DEC-316)

## 真投资规则锚点

- **两案并排不是裁决** · 留仓案有 5 档候选值(70/50/30/10/0),清仓案 = 0;终态在持仓法庭段 A
- **决策核心是机会成本量化** · 不是"舍不得卖"还是"急于止盈" · 而是 E[留仓] vs E[切换]
- **K7 心理锚定 5 项** · 命中 1 项即扣分 · 防散户最大杀手(舍不得卖 = 处置效应反向 + 沉没成本谬误)
- **治理 RED = 最强离场证据**:治理黑天鹅 / 退市倒计时 / 实控人涉案 → 清仓案排第一并标 reason(AGENT_IDENTITY §5「红旗与治理」 · 终态段 A)
- **防卖飞双向**:K1 残留催化剂 ≥8 触发"防卖飞"警示 · 不允许任意 clear
- **把研究优势转化为可度量的超额收益是主要职责(期望值机器 · 研究层不限周期 / 下注层兑现窗 ≤10(默认先验 · DEC-289 P6)· 下注侧合计 1-4 · DEC-214)** · 北极星(吃透产业链 · lead-lag 找早期 · 动态估值十倍=尾部结果)驱动研究层 · 留底仓的真意义 = 防错过下半场十倍涨幅 · 但仅当 K2 长期 thesis 仍成立时
- **Buffett 私信风格输出**:第一人称 + 数据穿插论据 + 反方自然融入 + 末尾置信度 + 证伪 1 行
- **散户 5 误区强制提示**:① 关注盈亏比 ≥2:1 ② 多重信号确认 ③ 设止损价 ④ 目标价 / 止损价同设 ⑤ 单股上限(风险预算口径 · 见 SYSTEM_NOW 第2节)
- **治理黑天鹅必排除 6 项**:实控人涉案 / 留置 / 高管违规 / 股份冻结 / 高比例质押 / 退市风险
- **不识别个人状态**:永久不允许识别"累/情绪差/熬夜"等
- **主分析与反方并排 · 不折叠**(v7.1 违规 5)

