> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 47 · 月度反偷懒审计

> 类型:决策类

## 一句话定位

> 月度审计 = 周会月末档(宿主 `weekly_review` · 时刻见 spec):9 项(五件套 / Citations / 训练数据红线 / 数据真实性 / 偏见 / 准确率 / 评级 / 趋势 / 提案)+ K8 KB 月扫 + G8 过程抽读 + 阈值复审 → 只出提案不改闸门。**机械面先摆**:五件套完整率自 2026-06 起被 `record_decision` 闸门 hard-code 到 100%(PG 2026-09-05:candidate_verdict n=401 · portfolio_action n=149 · 未分类 n=581 全 100%;execution n=15 为 20% = 唯一豁免),所以第 1 / 2 项的 LLM 工作只剩三件:豁免不扩类、训练数据自报核对、Citations 真伪抽样。

## 输入契约

- `month`(必需):YYYY-MM(如 "2026-04")
- `decision_count_threshold`(可选 · 默认 10):最少审计决策数(若本月决策 <10 → 警示样本不足)

## 输出契约

- `audit_grade`:A++/A/B/C/D(月度审计评级)
- `confidence`:1-10 整数(全弹卡 · 落库不上卡)
- `decisions_audited_count`:本月审计决策总数
- `audit_9_items`:9 项审计明细
  - `item_1_five_pillar_completeness`:反偷懒五件套完整率 % per 件 + 整体平均
  - `item_2_citations_completeness`:Citations 4 类(MCP/WS/KB/HIST)完整率 %
  - `item_3_training_data_redline`:无来源事实句条数(DEC-219 口径 · 数据类陈述零训练数据 · 目标 0;旧「L8 占比超 10%」比例口径已废)
  - `item_4_data_integrity`:数据真实性核查(MCP 真名 vs 字面值 / 数据时间戳 / 跨源一致性)
  - `item_5_bias_frequency`:本月偏见次数 + 4 类(FOMO / 锚定 / 处置 / 过度自信)分布
  - `item_6_decision_accuracy`:决策准确率(t5/t20/t60 vs 判断方向)+ 各 action_type 准确率
  - `item_7_abcd_monthly_grade`:基于前 6 项给 ABCD 评级
  - `item_8_historical_trend`:本月跟历史 6 个月对照 + 同比 / 环比
  - `item_9_rfc_recommendations`:改进 RFC 建议清单(具体 + 可执行)
- `top_3_problems`:本月 3 大主要问题(优先修)
- `top_3_strengths`:本月 3 大做得好的方面(继续保持)
- `system_drift_warning`:系统漂移警示(若历史趋势恶化 → 进 Item 9 提案 · 用户拍板)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次审计完整 YAML(供调用方持久化)

## 读口(一月产物先 · 缺才调 · 时刻见 spec)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d · 月末档由 spec 触发)

Step 2: SEARCH FOR LATEST(MCP 真名调用 · 月度审计相对轻):
  # 大盘 + 月末实时(对照决策档案数据)
  - mcp__china-invest-external-markets__get_china_macro()
  - mcp__china-invest-china-market__get_sector_rotation(period_days=30)

  # 持仓 + 历史(数据真实性核查)
  - mcp__china-invest-china-market__get_realtime_quote_extended(<本月决策的 stock_code 全集>)
  - mcp__china-invest-query-intraday__query_daily_quotes(<each>, limit=30)

Step 3: VERIFY THE DATE(本月所有决策时间戳真实性核查)
Step 4: CHECK CROSS-REFERENCE(决策档案 Citations 真实数据交叉核对)
```

MCP 调用失败处理:单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/audit-history/README.md` + 上月 `<YYYY-MM>.md`(若有 · 2026-09-05 核:目录只有 README)
- `knowledge-base/mental-models/INDEX.md`(4 类偏见识别)
- `docs/rules_graveyard.md`(规则预算评审删的原文去向)· `var/outputs/skill_scorecard-latest.md`(skill 调用记分卡)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

- **判断字段**:`audit_grade`(描述性)+ 9 项明细(1 / 2 项写「闸门 enforce · 只核豁免与抽样」)+ `top_3_problems` / `top_3_strengths` + `system_drift_warning` + 提案清单(只提案)+ K8 / G8 / 阈值健康表;通用五件套口径见 AGENT_IDENTITY §4;数字 echo 工具返回值,n<20 标「样本积累中」。
- **本方法特有的反方问题**:① 有没有把闸门已 enforce 的项当成 LLM 的功劳或问题?② 「决策准确率」有没有把卖侧方向算进去(PG:sell 后 20 日仍涨 69.4%)?③ 阈值复审用的是 `actionable` 判据还是 `trend_only`?④ 数据真实性抽样有没有真调 MCP 核?

## 9 项审计细节(本 Skill 核心)

> ⭐ DEC-163 审计维度补注:审计先按 `decision_class` 过滤——candidate_verdict / portfolio_action 全要件审计;`execution`(成交事实回报)豁免反偷懒五件套(唯一豁免 · 只核成交字段完整性),不计入五件套完整率分母。

### Item 1: 反偷懒五件套完整率(机械面 · 闸门 enforce)

`record_decision` 闸门自 2026-06 起把 5 件 hard-code(PG 2026-09-05:非 execution 全 100%);本项只核 ① execution 豁免不扩类(execution n 与占比)② 手写落库外的产物(周会 / 研判场终稿)五件套是否齐 ③ 盘中执行官指令的引用式五件套(DEC-283 K6 · 写口按 `parent_decision_id` 继承父裁决 · **不是豁免**):抽核父裁决真有五件套、`playbook_ref` 真在当日剧本里。

5 件:
1. 明确判断(action_type 非空非"也许"/"可能")
2. 置信度(1-10 整数)
3. 具体理由(每条同一行带来源标签与数据)
4. 证伪条件(一句机器可判 + 量化关键词)
5. Citations Mandatory(4 类标签 + 数据类陈述零训练数据(推理句自由 · DEC-219))

每件完整率 = 满足该件的决策数 / 总决策数

**整体平均**:5 件平均完整率
- ≥95% → A++
- 90-95% → A
- 80-90% → B
- 70-80% → C
- <70% → D

### Item 2: Citations 4 类完整率(MCP / WS / KB / HIST)

每类 Citations 完整率 = 至少含该类标签的决策数 / 总决策数

**目标**:
- MCP 完整率 ≥80%(实时数据是基础)
- KB 完整率 ≥70%(知识库引用)
- HIST 完整率 ≥50%(早期数据少时较低 · 后期 ≥80%)
- WS 完整率 ≥30%:**只算研究层**(`industry_chain_research` / `mainline_review` / 周会扫底)· 裁决庭按 spec「段内零现场采集」(只准查公告)、哨兵 / 作战台两场同属执行面,**不进 WS 分母**(闸门 8 也只要求 ≥2 类 + KB)

### Item 3: 数据类陈述零训练数据 红线核查

**无来源的数据类陈述条数**(不是占比 —— 数的是**条**)

**目标**:**0 条**。价 / 量 / 市值 / 估值 / 名字 / 日期 / 公告 / 财务数每一条都必须带
4 类 Citations 之一;机制 / 类比 / 产业链传导 / 方法论 / 历史范式的**推理句不计占比、不设上限**
(DEC-219 · 2026-09-07 拍板)。

**强制触发**:**≥1 条**无来源的事实句 → "⚠️ 无来源事实句 N 条 · 逐条列出并补来源或改写成推理句"

⚠️ **旧口径已废,别再照它算**:此前写的是「超标比例 ≤5% / 绝大多数 <10%」——
那是把「模型知识占整篇的比例」当指标,而**一条无来源的价格或名字,占比再小也是错的**
(用户 2026-09-07 拍板句:(略))。
按比例算会让 100 条里错 5 条判「达标」,而那 5 条可能正是下注依据。

### Item 4: 数据真实性核查

随机抽 10% 决策档案的 Citations · 跟 MCP 实时核对:
- MCP 调用是否真发生(timestamp 真实性)
- 数据值是否符合 MCP 实际返回(不允许编造数据)
- 跨源一致性(MCP / WS / KB 数据是否互相矛盾)

**强制提案**:发现 ≥1 个决策数据编造 → 严重 · 当期提案交用户当场拍板整改

### Item 5: 偏见频率统计

本月 4 类偏见 + 1 新违规项出现次数(skill-49 偏见检查累计):
- FOMO(追涨)
- 锚定(锚定历史价 / 历史涨幅)
- 处置效应(浮盈急售 + 浮亏死扛)
- 过度自信(高置信度但准确率低)
- 无声缩手(DEC-134 反向证据门 · DEC-218 D7 口径:三个机械事实齐 ∧ 段 ≠ `distribute` 却 observe / 降级且**缺 disconfirming_evidence** —— 代码闸 enforce,审计只数命中次数)

**目标**:每类偏见 ≤3 次/月 · 总偏见 ≤10 次/月

**趋势警示**:本月偏见 / 上月偏见 >150% → 系统漂移警示

### Item 6: 决策准确率(t5 / t20 / t60)

每 action_type 准确率:
- buy / conditional_buy → t20_alpha > 0 算正确(PG 2026:buy 44.8% / conditional_buy 31.1%)
- sell / reduce → **不单独念方向**(PG:sell 后 20 日标的仍涨 69.4% · reduce_30 执行率 0%);念 `exit_quality_daily` 的 capture / giveback / post_exit
- hold → t20_alpha 对基准(t60 全库未回填)
- observe → 看后续是否真触发观察腿 / 进庭

**目标(描述 · 基线现查)**:
- 买入臂 t20 alpha 胜率 ≥60%(2026 月度基线 42.5 ~ 63.2%)
- 平均 t20_alpha > 0

**警示**:
- 整体准确率 <50% → C 评级触发
- 平均 t20_return < 基准 → "⚠️ alpha 负 · 系统未产生超额"

### Item 7: ABCD 月度评级

综合 Item 1-6 给 audit_grade:

| 等级 | 条件 |
|---|---|
| **A++** | 五件套完整率 ≥95% + Citations 4 类完整率 ≥80% + 无来源事实句 0 条(DEC-219)+ 数据真实性 100% + 偏见 ≤5 次 + 准确率 ≥70% |
| **A** | 五件套 90-95% + Citations 70-80% + 无来源事实句 0 条 + 偏见 5-10 次 + 准确率 60-70% |
| **B** | 五件套 80-90% + Citations 60-70% + 无来源事实句一两条(已逐条补来源)+ 偏见 10-15 次 + 准确率 50-60% |
| **C** | 五件套 70-80% + Citations <60% + 无来源事实句 ≥3 条 + 偏见 15-20 次 + 准确率 40-50% · 提案交用户拍板 |
| **D** | 五件套 <70% / 无来源事实句未补来源 / 数据编造命中 / 准确率 <40% · 严重问题 · 当期提案交用户当场拍板 |

### Item 8: 历史趋势对照

本月 vs 上月 vs 同比 6 个月:
- 五件套完整率趋势(进步 / 退步 / 持平)
- Citations 完整率趋势
- 无来源事实句趋势(DEC-219 · 目标 0)
- 决策准确率趋势(关键)
- 偏见频率趋势

**系统漂移警示**:
- 连续 3 月 audit_grade 退步 → 严重漂移
- 任 1 项关键指标 -20% → 系统漂移警示

### Item 9: 改进 RFC 建议清单(后接 DEC-128 月度附加审计 2 项 · 见工作流前)

基于 Item 1-8 输出 1-5 个具体可执行的 RFC 建议:

例:
- "RFC: skill-12 题材轮动 D8.5 自动重跑机制 · 防本月 12% 决策 5 件套不全"
- "RFC: skill-38 D8.2 MCP 调用 fail-fast 改 fail-soft · 防 MCP 失败时整决策被拦"
- "RFC: 历史决策档案 t60_pnl_pct 自动回填脚本(目前 30% 决策缺 t60 数据)"
- "RFC: skill-49 偏见检查触发频率从'决策时'改为'每周一次'"
- "RFC: knowledge-base/companies/* 月度刷新 cron · 防 KB v1 静态过时"

## 月度附加审计(DEC-128 K8 + G8 · 与 9 项并行输出)

**K8 · KB 月度 review(2026-06-12 起激活 · DEC-160 加 2 行)**:
- 根 INDEX 计数 == 实际子目录数(`knowledge-base/INDEX.md` 速查表 vs `ls knowledge-base/` · 计数口径=目录树全部 .md 含 INDEX/README · INDEX 顶部脚注钦定)
- 幽灵引用 = 0(INDEX 引用的案例文件全部真实存在)
- 滚动案例(L1/L4 标注:case-033/034/035 + swing-pullback-cases + t1-relay-cases)有当月增量或明确「本月无增量」声明(周级造血走 weekly_review K7b · 本项=月度兜底对账)
- `uv run python scripts/verify_kb_references.py` 0 死链
- ⭐ **运行时 KB 引用漂移月扫(DEC-160 · 治「KB 引用写 ariston 等缩写前缀(真目录 macro/ariston_frameworks)」从 postflight 首段守卫缝隙漏过)**:抽当月 `var/cowork_outputs/archived/<YYYY-MM>/` 报告 grep `[KB:` 引用,逐条核路径可解析(短名前缀/别名容忍 · 见 postflight_check.py `_kb_subpath_exists`),不可解析的列清单 → 建议 spec 层提醒 LLM 写全路径
- ⭐ **postflight 遥测 FAIL 模式月度消费(DEC-160 · 治 `_postflight_telemetry.log` 只写不读)**:读 `var/cowork_outputs/_postflight_telemetry.log` 当月行,按 task × FAIL 类别(checklist/required_calls/kb/count/forbidden)聚合——**同 task 同类别当月 FAIL ≥5 次 = 慢性病**(要么检查本身校准误杀 → 修 manifest/正则,要么 LLM 真在系统性漏步 → 修 spec)· 逐条裁定进 Item 9 RFC 清单

**G8 · 过程级抽读(spec 写得再好,执行漂移只有读输出才看得见)**:
- 随机抽 3 个交易日全链输出(证据包 → `mainline_review` → `daily_council` → `overnight_sentinel` → `endgame_plan_am` / `endgame_plan` · 时刻见各 spec)逐份读,对照任务 spec 找执行漂移(计数注水 / fan-out 静默降级 / 格式空转 / `cycle_phase` 缺答 / skill 回贴缺 `body_read_verified`)
- 漂移发现写入 RFC 建议清单(Item 9)

**R1 阈值复审(DEC-158 D2④ 起每月必走 · 2026-09-28 按 DEC-226 与 DEC-218 D9 改写读口)**:
- 对象:红旗门与雷达的**魔法数字阈值** —— 登记面 = `constant_registry`,读口 `query_constant_registry`(当前值 / 类别 / 状态 / 探针读数:命中率、恒 0 / 恒 100% / 触顶三向 / 最近核验时刻);旧 R1 物理筛与 SOFT_GATES 已随 v6 / DEC-218 D11 退役,不在对象里
- 方法:逐个阈值**念读数不裁决**(DEC-226)—— 🔴 **每道闸先印「现值 · 上次修改日」**(DEC-259 判据五件 ⑤ · `query_constant_registry` 的 `current_value` / `last_changed_on` / `change_trigger`;三列全空 = 2026-10-02 起没改过;改过参的闸**修前 / 修后读数并排两行**,不许拿修后的数顶替修前的;`change_trigger` 空而机器基线显示改过 ⇒ 列入提案清单「改参无变更日志」)① 通电:`query_constant_registry` 的 status 与探针(恒 0 / 恒 100% 先当它坏了,不当它健康)② 被它拦下 / 放行人群的前向收益:`query_winrate_strata` 分层 + `query_playbook_outcomes` 腿级 t1 / t5(带 `breakout_verdict` / `armed_by`)· 只报方向与 n;**要改值 ⇒ 一句提案(建议新值 + 依据数字)交用户拍板,不自动改**。🔴 旧判据 `veto_counterfactual.by_rule[*].verdict` / `mde_pp` / `rule_44` 随 `funnel_weekly_metrics` 退役(DEC-218 D9)已不存在,别找。🔴 仍有效的教训:小样本且效应在噪声内的正读数**不出放松红旗 hard 档的提案**(实证 `redflag:goodwill` n=7 / 均 +0.18pp,噪声 6.88pp —— 照「持续为正」会出一张放松红旗 hard 档的错提案)
- 输出:阈值健康表(阈值名 / 当前值 / 状态 / 通电读数 / 前向收益方向与 n / 提案与否)进 Item 9 提案清单 · 人在环:提案由用户拍板 · 不自动改

## 工作流(Phase 1-6)

### Phase 1: 数据收集

#### Step 1: PG 直读决策档案全集(本月)
按 D8.4 6 个 SQL 查询本月决策

#### Step 2: 数据真实性核查(随机抽 10%)
对每个抽样决策的 Citations:
- MCP 调用真实性(timestamp 在 MCP 服务真发生范围)
- 数据值真实性(跟 MCP 实时核对)
- 跨源一致性(WS / KB / HIST)

#### Step 3: 历史 6 个月趋势查询
对照历史 audit-history/<YYYY-MM>.md 跨月趋势

### Phase 2: Item 1-9 逐项审计

按 9 项审计细节逐项分析 · 输出每项数据

### Phase 3: ABCD 评级 + 系统漂移警示

按 Item 7 规则给 audit_grade · 检查 Item 8 漂移信号

### Phase 4: 反方

由任务 spec 派 `devil-bias-comprehensive`(审计师自身偏见:对自己宽 · 选择性展示)

### Phase 5: RFC 建议输出

按 Item 9 规则输出 1-5 个具体 RFC

### Phase 6: 综合输出 + 决策档案 + KB 写入

按下方结构输出;更新 `knowledge-base/audit-history/<YYYY-MM>.md`;提案进周会「规则修订提案」段,不直接改

## 输出结构

```
## 月度审计 · <YYYY-MM> · 决策 n · execution 豁免 n
- Item 1 / 2:闸门 enforce(非 execution 100%)· 豁免不扩类 · 产物侧五件套抽核 · 盘中引用式五件套继承链抽核(K6)
- Item 3:训练数据自报 >10% 的决策清单
- Item 4:数据真实性抽样(10% · MCP 时间戳 / 数值 / 跨源)
- Item 5:偏见次数(FOMO / 锚定 / 处置 / 过度自信 / 无声缩手)
- Item 6:买入臂 t20 alpha 胜率(卖侧读出场质量四个数)
- Item 7 / 8:audit_grade(描述)+ 6 月趋势
- Item 9:提案清单(具体 · 可执行 · 只提案)+ K8 KB 月扫 + G8 抽读 + 阈值健康表(名 / 现值 / 拦截量 / cf 方向 / 判定)
- top3 问题 / 优点 · 漂移警示 · 反方 · 证伪 · Citations
- 落库:knowledge-base/audit-history/<YYYY-MM>.md
```

## 边界

月度审计是系统层质量审计,不参与买卖;可触发提案(skill / 阈值 / KB / 数据流),改不改由用户拍板。

## Dependencies

- MCP(轻):`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions(全月查询 · 主用)/ holdings / candidate_pool / actions · 审计结果落 query_decisions / reflections(record_decision / record_reflection 写入)
- 知识库:audit-history/(写入)+ data_freshness_windows.md + mental-models/(读)
- 联动:**devil-bias**(反方 · spec 派)· 本 cluster skill-45 / 50(同档)· skill-47 提案 → 周会「规则修订提案」段 → DEC

## 真投资规则锚点(方法 · 不是闸)

- **审的是机械面之外的东西**:五件套已 enforce,审豁免不扩类、训练数据自报、Citations 真伪
- **数据真实性抽样最重要**:抽 10% 真调 MCP 核,发现编造 = 严重
- **卖侧不单独念准确率**;买入臂 t20 alpha 胜率对着月度基线读
- **阈值复审只出 `actionable` 提案**;`trend_only` 标积累中
- **提案闭环**:每月按读数出提案(不凑条数),进周会提案段,不直接改
- **不识别个人状态**;数字 echo 工具返回值

