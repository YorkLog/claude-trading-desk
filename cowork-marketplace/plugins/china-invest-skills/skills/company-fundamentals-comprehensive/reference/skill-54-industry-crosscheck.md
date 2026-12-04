> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 54 · 产业信息交叉验证

> 类型:数据类 · 分析支持(双向交叉验证产出证据强度 · 不出 buy/sell action · 去向 = 研判场每链「龙头与成员 · 环节动量档」/ 方向内最强票候选 / key_stocks 要件 · 买卖在庭 · 所属 company-fundamentals-comprehensive)

## 一句话定位

> 双向闭环(公司 → 行业 / 行业 → 公司)产业链验证 · 防"个股利好但产业整体走弱(伪命题)" + "产业利好但龙头公司订单不对(伪复苏)"误判 · 输出 `crosscheck_action` 四态 + 证据强度 + 链位 / lead-lag + 环节动量档;反方由庭主会话自写反向最强证据(DEC-316),本文不编排辩论。方向内成员 = key_stocks ∪ 链图全节点(`industry-supply-chain/<key>/chain.md` §2)∪ 映射概念成员(DEC-218 D6),本方法答的是「这只票在链里的位置与它跟行业是否互证」。

> ⭐ **北极星 · 产业链 lead-lag(DEC-109 Edge)**:双向一致性验证之外 · 沿产业链上下游吃**信息扩散时间差** — 上游(原材料 / 设备 / 零部件)的景气或订单变化常**领先**下游(整车 / 终端 / 品牌)数周至数季 · 龙头确认后**沿链找早期、尚未被定价的上下游标的**(Cohen-Frazzini:被忽视的链节传导更强)· 验证时标注每个标的的链位(上游 / 中游 / 下游)+ 预估 lead-lag 时间差 · 早中段优先、末端接盘降级。

## 输入契约

- `target_type`(必需):stock_to_industry / industry_to_stock / bidirectional
- `stock_code`(可选 · stock_to_industry / bidirectional 必需):6 位股票代码
- `industry`(可选 · industry_to_stock / bidirectional 必需):行业名称

## 输出契约

- `crosscheck_action`:consistent / partial / divergent / contradicted(4 选 1)
- `confidence`:1-10 整数 · 落库不上卡
- `company_dim_signals`:公司维度(财务质量 / 护城河 / 竞争位 / 营收 / 利润率)
- `industry_dim_signals`:行业维度(PMI / 题材生命周期 / 龙头连板 / 板块涨跌)
- `momentum_tier`:环节动量档 增量 / 升级 / 平移 / 衰减(链图 §0.5 已标则照读,未标自判并注明)
- `cycle_phase_inputs`:≥2 条读数(板块共振 · 研报密度 · 调研 · 户数 · 人气)
- `disconfirming_signals`:反方信号(若有)
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)

## 双向闭环判定矩阵 hard-code

| 公司维度信号 | 行业维度信号 | crosscheck_action | 证据强度 / 段读数 / 去向 |
|---|---|---|---|
| 公司基本面强(财务质量 ≥7)+ 龙头位 ≥7 | 行业 PMI 高(>52)+ 题材主升 | **consistent**(一致) | 论点强度 高 · 方向内候选;拥挤读数(研报密度 / 人气)另行照印(进仓位与止损 · 不定段) |
| 公司强 / 行业弱(PMI <50 / 题材衰退) | — | **partial**(部分一致) | 反方重点:「逆周期 alpha」还是「造假」;论点强度 中 · 兑现依据只能是公司级(`earnings_window`) |
| 公司弱(财务 ≤4)/ 行业强(题材主升 + PMI ≥52) | — | **partial**(部分一致) | 载体不选它:方向内最强票另找(D6);它的 β 归 theme-comprehensive |
| 公司强 + 行业强 + 题材主升 + 龙头一致 | 全信号同向 | **consistent**(强一致) | 论点强度 高;「全信号同向」同时是拥挤读数(进仓位与止损 · 不定段;派发看本线线状态 · DEC-312),不是「强买入信号」 |
| 公司弱 + 行业弱 | 全信号同向 | **divergent**(反向一致) | 不进候选面;持仓侧 = `thesis_falsified` 候选(段 A) |
| 公司宣称利好 / 行业数据 / 政策直接证伪 | 矛盾 | **contradicted**(矛盾) | 交叉 governance-risk(造假 / 信披);持仓侧 kill 候选;研究层论点撤 |

## 读口(证据包方向信号页 / 方向内点火榜 / 链图先 · 缺才调 · 时刻见 spec)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d)

Step 2: SEARCH FOR LATEST(MCP 真名调用):

  公司维度:
  - mcp__china-invest-china-market__get_financial_statement(<CODE>, period="latest")
  - mcp__china-invest-china-market__search_announcement(<CODE>, days=365)
  - mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=14)
  - mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=8)
  - mcp__china-invest-china-market__get_company_profile(<CODE>)
  - mcp__china-invest-query-intraday__query_main_business_segment(<CODE>)  # ⭐ DEC-117 分部收入/分段毛利率(产业链卡点环量化 · 皇冠明珠 · DEC-116)

  行业维度:
  - mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)
  - mcp__china-invest-china-market__get_theme_sentiment(<INDUSTRY>)
  - mcp__china-invest-china-market__get_sector_rotation()
  - mcp__china-invest-external-markets__get_china_macro()  # PMI 等景气度
  - mcp__china-invest-query-intraday__query_research_reports(report_type='industry', days=30)  # ⭐ DEC-117 行业研报(产业链 lead-lag · 卖方覆盖密度=景气确认 · report_type='industry')

Step 3: VERIFY THE DATE(数据时间戳必须最近 7 天内)

Step 4: CHECK CROSS-REFERENCE(公司 / 行业两侧交叉对比 · 矛盾时强制标)
```

MCP 调用失败处理:单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)" · 不阻断 · 不允许凭感觉。

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/industry-supply-chain/<key>/chain.md`(权威链图 · §0.5 环节动量档 · §2 链结构与成员 · 2026-09-05 核:四条链 + INDEX)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(13 目录 · v1 训练数据 · lifecycle / 龙头清单 / 政策)
- `knowledge-base/companies/<CODE>/dossier.md`(历史底稿 · 只读 · 无 `profile.md`)
- `knowledge-base/cross-mapping/INDEX.md`(全球同业对照 · 无分行业 INDEX)
- `knowledge-base/narrative-cases/<年份_题材>.md`(平铺文件 · 无 `<theme>/` 目录)

**KB 静态字段引用前必先 MCP 真验证**(防 KB 过时):引用"主营业务 / 财务 / 行业"字段写论点前 · 必先调 MCP `get_company_profile` + `search_announcement(days=365)` 真核对最近 1 年真业务。KB 仅辅助 · MCP 实时为权威。

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

知识库缺失处理:档案空 → 输出"⚠️ 知识库无 <X> 档案 · 仅依靠公开数据 · data_gap(点名缺的源 · DEC-287 E-4)" · 不假装。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 双向闭环 · 环节动量档 · 案例复算(2026-05-09 首写 · 2026-09-05 按 PG 订正)

### A · 双向闭环(公司 ↔ 行业 · 不允许单向偏见)

#### 公司 → 行业方向

发现公司利好 → 必查全行业是不是同时利好:
- 单股利好(财报超预期 / 大单 / 中标)
- → 行业内其他股票同步反应吗?(MCP `get_industry_members` + `get_realtime_data`)
- 板块共振 ≥ 3 只 = 真行业利好 · 仅 1 只 = 假利好(可能内幕 / 操控)

→ **真信号**:某 PCB 龙头突破涨停 · 必查 PCB 行业其他 5 只 · 板块涨幅 > +3% = 真共振 · < +1% = 该龙头独立行情

#### 行业 → 公司方向

发现行业利好 → 必查具体公司是不是受益:
- 行业利好(政策 / PMI 上行 / 商品价格涨)
- → 行业内龙头 / 二线 / 三线 哪些真受益?(MCP `get_industry_members` + `get_financial_metrics`)
- 龙头不受益 / 二线小盘股先涨 = 题材炒作 · 不是真行业景气

→ **真信号**:低空经济政策利好 · 必查龙头(万丰 / 中信海直 / 中航机载 / 山河智能 + 亿航为美股 EH · `search_us_peers`)· 龙头先涨 = 真景气 · 二线先涨 = 题材炒作(成员名单以链图 §2 / `get_industry_members` 现查为准)

### B · 环节动量档(DEC-201 · 链图 §0.5 权威标注 · 未标则自判)

产业链环节按**需求侧结构变化**四分(与卡点强度[供给侧静态]正交互补):**增量**(0→1 · 架构 / 供需格局变化让配角变核心 · BOM / 价值量占比跃升 · 如超节点之于交换芯片)= 每轮行情弹性最肥部位(角色跃迁 = 认知差 + 最陡业绩斜率);**升级**(单位价值量↑ · 如光模块 800G→1.6T)/ **平移**(随量 · 格局价值量不变)/ **衰减**(占比塌缩 · 退出领先信号)。**弹性倍数 =(环节增量收入 × 环节毛利率)÷ 公司现有归母基数**;**纯度** = 相关业务收入占比(`query_main_business_segment` 真核 · 缺位按 C 折中不硬凑)。位置判「兑现进度」:预期透支(涨幅走完兑现也走完)vs 主升中段(渗透率 <30% / 放量未至 / 订单刚落地);拥挤读数照印(进仓位与止损 · 不定段),不一句「已拥挤」否决。**产业交叉接线**:双向印证时显式问「下游架构 / 格局变化会让本公司环节的 BOM 占比升还是降」——将跃升(增量)则商业模式弹性上修,将塌缩(衰减)则为退出领先信号(持仓 `thesis_falsified` 候选)。

### C · 案例复算(PG `daily_quotes` · 2026-09-05)

#### 公司 → 行业(2024 Q4 PCB · 旧文「沪电 +61% 龙头 alpha · 5 只全涨 >15% · 板块平均 +32%」PG 不存在)

- 沪电 XXXXXX · 2024-09-30 → 12-31 **−1.3%**;11-29 → 2025-01-27 +11.4%
- 同期(11-29 → 01-27):生益科技 600183 **+41.6%** · 深南电路 002916 **+32.0%** · 鹏鼎控股 002938 +20.6% · 兴森科技 002436 −9.5%
- 读法:板块共振成立(4 / 5 上涨)但**龙头不是沪电**——公司 → 行业方向验证时,「哪只是方向内最强」要现算,不按名气定;沪电的 +97.8%(60 日累计最高 · 2025-07-29)在 2025-Q3(valuation 批)
- 模板保留:单股利好 → 查行业内 ≥5 只同期表现 → 板块共振 ≥3 只 = 行业利好 · 仅 1 只 = 独立行情(内幕 / 操控嫌疑 → governance-risk)

#### 行业 → 公司(AI 算力 · 旧文「2024-12 至 2025-01 行业整体 +30% · 寒武纪 +50% / 海光 +35% / 曙光 +25%」PG 不存在)

- 真实的行情在 2024-Q4(09-30 → 12-31):寒武纪 688256 **+127.6%** · 中科曙光 603019 +51.6% · 海光信息 688041 +45.0% · 浪潮信息 000977 +25.0% · 紫光股份 000938 +15.3%
- 11-29 → 2025-01-27 五只只剩 浪潮 +8.7% / 寒武纪 +2.0% / 海光 +1.7% / 紫光 −0.7% / 曙光 −21.0%——写案例时的「12 ~ 1 月 +30%」是把 Q4 的涨幅记到了后一个窗口
- 读法:行业利好 → 查龙头 / 二线 / 三线谁真受益(`get_industry_members` + `query_financial_statements`);「PE 200+ 概念龙头 vs 真实算力受益方」的分化用 `query_main_business_segment` 纯度与共识 EPS 方向判,不用「性价比」一句带过

### D · 防偏见红线

❌ **禁止凭感觉**:
- 公司利好不查行业 → 错把内幕当真利好
- 行业利好不查公司 → 错把题材当真景气
- 只看龙头不看二线 → 错过龙头 alpha + 二线 β 分化

✅ **必查 4 维度**:
- 行业景气 PMI / 价格指数(MCP `get_china_macro` 或 `get_industry_members`)
- 公司财务真核(MCP `get_financial_statement`)
- 板块共振(同板块 5 只同步)
- 资金流向(MCP `get_main_capital_flow` 是真主力还是游资)

## 本方法的判断字段与反方问题

- **判断字段**:`crosscheck_action` 四态 + 公司 → 行业 / 行业 → 公司 各 verified yes / no + 链位(上游 / 中游 / 下游)+ lead-lag 预估 + `momentum_tier` + `cycle_phase_inputs` ≥2 条 + 去向(研判场每链「龙头与成员」/ 方向内最强票候选 / key_stocks 要件 / `thesis_falsified` 读数)。
- **理由与证伪**:理由每条一侧数据带来源(`[MCP:get_industry_members@…]` / `[PG:research_reports …]` / `[KB:industry-supply-chain/<key>/chain.md §2]`);证伪写「什么数据出现就推翻 crosscheck_action」(一句机器可判);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① 「方向内最强」是现算的还是按名气填的(2024-Q4 PCB 最强是生益 / 深南不是沪电)?② 板块共振 ≥3 只有没有真查 5 只以上?③ 环节动量档是链图 §0.5 标的还是自判的(自判要注明)?④ 卖方研报密度是不是被当成了「景气确认」——PG 2026-06 ~ 08 · 30 日内被覆盖的票 t20 跑输同日基线 3 ~ 5 pp,它是拥挤读数。

## 工作流(Phase 1-5)

### Phase 1: 公司维度数据
并行调:get_financial_statement / search_announcement / get_lhb_detail / get_company_profile / get_financial_metrics → 公司维度 5 信号

### Phase 2: 行业维度数据
并行调:get_industry_members / get_theme_sentiment / get_sector_rotation / get_china_macro → 行业维度 4 信号

### Phase 3: 双向闭环交叉验证
按双向闭环判定矩阵 → 初步 crosscheck_action 候选

### Phase 4: 反方
庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`(本文不 invoke);本方法只在 `disconfirming_signals` 里列自己看到的反向数据。

### Phase 5: 综合
综合双向数据 + 环节动量档 + 历史决策对照 → `crosscheck_action` + 证据强度 + 去向 + Citations;不出 action。

## 输出格式

```markdown
[Skill 54 · 双向闭环验证 · 时刻见 spec]

---
industry_crosscheck:
  date: "YYYY-MM-DD"
  target_type: "stock_to_industry"  # stock_to_industry / industry_to_stock / bidirectional
  stock_code: "002475"
  company_name: "立讯精密"
  industry: "tech_consumer(消费电子)"

  company_dim_signals:
    financial_quality: 7
    moat_score: 6
    competition_pos: 8
    revenue_yoy: 0.18
    profit_margin: 0.085

  industry_dim_signals:
    pmi_latest: 52.4
    theme_lifecycle: "main_rally"
    leader_consec_limit_up: 4
    industry_index_30d_change: 0.12

  crosscheck_action: partial  # consistent / partial / divergent / contradicted
  momentum_tier: 平移        # 增量 / 升级 / 平移 / 衰减(链图 §0.5 或自判)
  cycle_phase_inputs: ["研报 30 日 6 家(拥挤)", "户数+4.0%(06-30→08-26·57d)"]
  confidence: 7
  color: 🟡

  reasons:
    - "公司基本面强(财务质量 7 / 护城河 6) + 行业强(PMI 52.4 + 题材主升)= 一致信号 [MCP:china-invest-china-market.get_financial_statement@<date>]"
    - "立讯营收增速 18% < 行业平均 25% → 公司增长可能跟不上行业平均 [MCP:china-invest-china-market.get_industry_members@<date>]"
    - "苹果客户营收占比 60%+ · 单一客户依赖风险 [KB:companies/002475/profile.md:risk_factors]"
    - "[PG:research_reports 2026-06~08] 30 日内 4 家以上机构覆盖 · 研报密度是拥挤读数(被覆盖票 t20 跑输基线 3 ~ 5 pp)"
    - "反向数据:行业利好若苹果占比下降反而是风险(交庭主会话的反向最强证据 · DEC-316)"

  disconfirming_signals:
    - "若立讯 Q2 财报营收增速跌至 10% · 推翻一致 → contradicted"
    - "若苹果 iPhone 销量 5 月公布同比 -10% · 推翻行业主升前提"

  falsification: "若 1) 立讯 Q2 营收增速 <10% + 2) 苹果 iPhone 销量同比 -10% + 3) 消费电子板块指数 30 天 -8% + 4) 行业 PMI 跌破 50 任一成立 → crosscheck_action 改 contradicted · 论点强度降 · 持仓侧进 thesis_falsified 核对"

  citations:
    - "[MCP:china-invest-china-market.get_financial_statement@2026-04-29 002475]"
    - "[MCP:china-invest-china-market.search_announcement@2026-04-29 002475 7d]"
    - "[MCP:china-invest-china-market.get_industry_members@2026-04-29 tech_consumer]"
    - "[MCP:china-invest-macro.get_china_macro@2026-04-29 pmi=52.4]"
    - "[KB:companies/]"
    - "[KB:industries/]"
    - "[KB:cross-mapping/INDEX.md]"
    - "[HIST:decisions industry_crosscheck 30]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions
- 知识库:companies/ + industries/ + cross-mapping/ + narrative-cases/
- 反方:庭主会话自写反向最强证据(DEC-316);研究层压测与对话可调 `devil-bias-comprehensive`
- 本 cluster:skill-56(龙头分化 · 选载体)· skill-20(纯度 / 弹性)· **theme**(题材生命周期 · 板块 β)

## 真投资规则锚点

- **双向闭环必走**:公司 → 行业 + 行业 → 公司 两个方向交叉验证 · 单向是缺陷
- **量化证伪**:证伪条件必含数据阈值(营收 / 利润 / PMI / 板块指数)
- **矛盾时强警示**:contradicted 状态必须显式标"可能财务造假 / 信披违规"
- **不替决策**:输出 crosscheck_action 与证据强度 · 载体选择在研判场(D6 方向内最强票必答)· 买卖在庭

