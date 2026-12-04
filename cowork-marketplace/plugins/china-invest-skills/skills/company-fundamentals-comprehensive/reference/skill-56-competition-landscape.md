> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 56 · 竞争格局分析

> 类型:数据类

## 一句话定位

> 行业竞争格局深度分析 · 输出集中度(CR3 / CR5)+ 龙头 vs 二线分化 + 新进入壁垒 + 国产替代度 + 5 年格局演化 · 不出 action(数据类)。去向:研判场每链「龙头与成员」与「方向内最强 1~2 只」(D6 · `campaign_role='hot_money_vehicle'` 必答)· key_stocks `link_role='leader'` 的依据 · 起底 C9;格局类型翻成**论点持续性**,不翻成持有期。CR3 / CR5 与国产化率表全是训练数据印象,引用前 `get_industry_members` + `query_main_business_segment` 现算或 WebSearch 标日期。

> ⭐ **研报潜台词解码(DEC-109 U5.5 · 不信名义评级)**:读券商行业/竞争研报时 · A 股有强制乐观偏差(减持/卖出几乎绝迹)· 看实质 > 名义 —「中性」≈ 实质看空 /「增持」≈ 中性偏谨慎;**EPS 一致预期方向 + 斜率 > 评级**;**覆盖机构增减 = 卖方覆盖阶段读数,不是早期信号**(DEC-263 E2 取代 DEC-109 §1「卖方叙事 = 早期信号」:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367;30 日内被 1 家覆盖 t20 −2.9% vs 同日基线 +0.5% · n=1,958)· 过度共识(≥5 家 或 >2 家且 30 日 +≥3)= 拥挤读数 · 覆盖撤出 / 停更率 ≥50% = 卖方弃守(kill 预核 `sellside_abandon`)· 早期信号看机构脚印(建仓签名),不看卖方 · 措辞层层降级(买入 → 增持 → 中性)= 集体转向。**PG 注脚(2026-09-05 · `research_reports` 2026-05-16 起 · 六至八月每周二)**:30 日内被 1 家覆盖 n=1,958 t20 −2.9% / 42.3%,2 ~ 3 家 n=324 −4.3% / 41.7%,同日全市场基线 +0.5% / 51.3%——「新增覆盖 = 早期信号」在 20 日窗不成立,覆盖密度是拥挤读数;潜台词解码只读 EPS 方向 + 斜率 + 目标价隐含空间。

## 输入契约

- `industry`(必需):行业名称(如 "semiconductor_design" / "consumer_electronics")
- `eval_date`(可选):评估日期(默认今日)

## 输出契约

- `concentration`:CR3 / CR5 数值 + pattern(stable_oligopoly / divergent_oligopoly / fierce_competition / domestic_substitution)
- `leaders`:龙头清单(代码 / 名称 / 市占率 / 营收增速)
- `divergence_5y`:龙头 vs 二线 5y 增速差 + pattern
- `new_entry_barrier`:level(high / medium / low)+ notes
- `domestic_substitution`:current_pct + growth_5y + target_pct + pace
- `confidence`:1-10 · 落库不上卡(DEC-171)
- `risk_signals`:格局变化警示
- `citations`:4 类标签清单
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**(数据类只输出格局信号)

## 竞争格局 4 维度 hard-code

| 维度 | 描述 | 评分 |
|---|---|---|
| **集中度**(CR3 / CR5) | 行业前 3 / 前 5 公司市场份额 | CR3 ≥ 70% = 寡头 / CR3 30-70% = 集中 / CR3 <30% = 分散 |
| **龙头 vs 二线分化** | 龙头跟二线营收 / 利润 / 估值差距 | 差距扩大(强者愈强) / 差距缩小(竞争激烈) |
| **新进入壁垒** | 新公司能否快速侵蚀份额 | 高(资本密集 / 监管 / 技术) / 中 / 低 |
| **国产替代度**(中国特色) | 行业中国产份额 vs 海外 / 增速 | 0%(全靠进口) / <30%(萌芽) / 30-70%(替代中) / >70%(完成) |

## 行业格局类型 hard-code

| 格局类型 | CR3 | 演化 | 论点含义(不是持有期) |
|---|---|---|---|
| **稳定寡头** | ≥70% | 5y 稳定 | 龙头论点持续性高 · 载体 = 龙头 · 与 moat_score 互证 |
| **分化寡头** | 50-70% | 龙头扩 + 二线衰 | 龙头 vs 二线分化是选载体依据(方向内最强票) |
| **激烈竞争** | <50% | 多家拉锯 | 论点持续性低 · 兑现依据只可能是 `theme_ignition` / `chain_leadlag` 短窗 |
| **国产替代加速** | 国产 30→70% | 5y 内 | 政策周期 alpha(theme-comprehensive)· 渗透率位置判兑现进度 |

## 读口(证据包方向信号页 / 链图先 · 缺才调 · 时刻见 spec)

```
- mcp__china-invest-china-market__get_industry_members(<INDUSTRY>)
  # 行业成分股 · 用于市场份额计算
- mcp__china-invest-china-market__get_financial_statement(<CODE>, period="latest")
  # 各成分股财报 · 计算市占率
- mcp__china-invest-query-intraday__query_financial_statements(<CODE>, n_quarters=20)
  # 5y 季度财报 · 龙头 vs 二线分化趋势
- mcp__china-invest-china-market__get_sector_rotation()
  # 板块轮动
- mcp__china-invest-china-market__search_announcement("", days=365, keyword="<INDUSTRY>+并购|进口替代|新工厂")
  # 行业事件公告
- mcp__china-invest-query-intraday__query_main_business_segment(<CODE>)
  # ⭐ DEC-117 各公司分部收入/分段毛利率(竞争格局:谁占产业链皇冠明珠环=最高毛利环节 · DEC-116 卡点)
```

## D8.3 · 知识库强制引用

- `knowledge-base/industry-supply-chain/<key>/chain.md`(§2 成员与链位 · `link_role` · 2026-09-05 核)
- `knowledge-base/industries/<INDUSTRY>/profile.md`(13 目录 · v1 训练数据 · 5y 格局 / 政策)
- `knowledge-base/cross-mapping/INDEX.md`(全球同业对照 · 无分行业 INDEX)
- `knowledge-base/narrative-cases/<年份_题材>.md`(平铺 · 国产替代历史案例按文件名找)

**永久不引**:EMBA / 商业教学框架 / 个人投资沉淀。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## CR3 / CR5 与国产替代度(2026-05-09 首写 · 2026-09-05 核:B / C / D 表数字全是训练数据 · 未核 · 方法保留)

### A · CR3 / CR5 集中度 hard-code(真核标准)

| 集中度 | CR3 | CR5 | 行业类型 | 投资含义 |
|---|---|---|---|---|
| **寡头** | ≥ 70% | ≥ 85% | 龙头双寡 / 三寡 | 利润高 + 议价强 + 龙头 alpha 持续 |
| **集中** | 50-70% | 70-85% | 龙头突出 | 龙头 alpha 仍存 · 二线机会少 |
| **适度分散** | 30-50% | 50-70% | 多元化竞争 | 龙头 alpha 不显著 · 看个股 alpha |
| **极度分散** | < 30% | < 50% | 行业碎片化 | 缺乏龙头 · 小盘机会多 · 风险大 |

### B · 中国主要行业 CR3 / CR5(训练数据 2024 印象 · 未核 · 引用前现算:`get_industry_members` 成员营收 ÷ 行业合计,或 WebSearch 行业协会 / 卖方数据并标日期)

| 行业 | CR3 | CR5 | 集中度 | 龙头 |
|---|---|---|---|---|
| **白酒(高端)** | 75% | 90% | 寡头 | 茅台 / 五粮液 / 国窖 |
| **手机(国内)** | 65% | 85% | 集中 | 华为 / 苹果 / 小米 / OV |
| **新能源车** | 50% | 70% | 集中 | 比亚迪 / 特斯拉 / 理想 / 蔚来 / 小鹏 |
| **光伏(组件)** | 45% | 70% | 集中 | 隆基 / 通威 / 晶澳 / 晶科 / 天合 |
| **锂电池** | 65% | 85% | 集中 | 宁德 / 比亚迪 / 中创新航 / 蜂巢 / 国轩 |
| **半导体设备** | 30-40% | 50-60% | 适度分散 | 北方华创 / 中微公司 / 拓荆 / 盛美 |
| **互联网平台** | 80%+(头部) | 90%+ | 寡头 | 腾讯 / 阿里 / 字节 / 京东 / 美团 |
| **白色家电** | 60% | 80% | 集中 | 美的 / 格力 / 海尔 / 海信 / TCL |
| **银行(国有大行)** | 60% | 80% | 集中 | 工 / 建 / 中 / 农 / 交 |

### C · 国产替代度真核(必查 · 中国市场特色)

#### 国产替代典型行业(训练数据 2024 印象 · 未核 · 引用前 WebSearch 工信部 / 海关 / 卖方并标日期)

| 行业 | 国产化率 | 5y 趋势 | 关键龙头 |
|---|---|---|---|
| **半导体设备** | 28-35% | +5pp/年(深化) | 北方华创 / 中微公司 |
| **半导体材料** | 30-40% | +3pp/年 | 沪硅产业 / 中环股份 |
| **光刻胶** | 10-15% | +1pp/年(慢) | 上海新阳 / 晶瑞电材 |
| **EDA 软件** | 5-10% | +2pp/年(慢) | 华大九天 / 概伦电子 |
| **数据库** | 30-40% | +3pp/年 | 武汉达梦 / 人大金仓 |
| **航空发动机** | 60-70% | +2pp/年 | 中国航发 / WS-15 |
| **机器人(工业)** | 40-50% | +3pp/年 | 埃斯顿 / 汇川 / 新松 |
| **医疗器械(高端)** | 20-30% | +5pp/年 | 联影 / 迈瑞 |

→ **真信号**:
- 国产化率 < 30% + 5y 趋势 +5pp/年 = 国产替代龙头 · 估值溢价合理
- 国产化率 > 60% + 趋势 +1-2pp/年 = 替代后期 · 估值修复
- 国产化率 + 趋势 双低 = 卡脖子领域 · 政策扶持必出

### D · 龙头分化识别真核(CR1 vs CR2 vs CR3)

#### 真案例 · 锂电池 2024-2025

- **宁德时代(CR1)**:全球市占率 36%(2024 Q3 · SNE 口径 · 训练数据待核)· 利润率 17%(`query_financial_statements` 现核)
- **比亚迪(CR2)**:全球市占率 16% · 利润率 11%(同上待核)
- **CR1 vs CR2 利润率差 6pp** = 龙头分化显著 · CR1 是真龙头

#### 真案例 · 新能源车 2024-2025

- **比亚迪(CR1)**:国内 35%+ 销量 · 真盈利
- **特斯拉(CR2)**:国内 7-10% · 受蔚来 / 小鹏冲击
- **理想 / 蔚来 / 小鹏(CR3-5)**:国内 5%+ 各自 · 主要在 SUV / 增程式细分
- **真信号**:CR1 是方向内选载体的依据(D6 方向内最强票),不是买入信号;CR2 - CR5 分化 + 内卷 = 二线论点持续性低

### E · 5 年新进入壁垒真核

| 壁垒类型 | 案例 | 5y 新进入概率 |
|---|---|---|
| **技术 + 资本(高)** | 半导体设备 / 锂电池 / 创新药 | 极低(0-1 家) |
| **政策准入(高)** | 银行 / 券商 / 保险 / 烟草 | 0(政策保护) |
| **品牌 + 渠道(中)** | 白酒 / 家电 / 化妆品 | 1-3 家 |
| **资本 + 规模(中)** | 钢铁 / 水泥 / 化工 | 2-5 家 |
| **技术(低)** | 互联网应用 / 消费品 | > 10 家 |

→ **真信号**:5 年新进入者 ≤ 1 家 = 真壁垒 · 龙头 alpha 长期稳定

## 本方法的判断字段与反方问题

- **判断字段**:`competition_grade` 4 档(寡头 / 集中 / 适度分散 / 极度分散)+ 龙头位 + `domestic_substitution`(current / growth / target / pace · 每个数带来源日期)+ 壁垒等级 + 格局类型 → 论点持续性 + 去向(方向内最强票候选 · key_stocks `link_role` · 起底 C9)。
- **理由与证伪**:理由每条一个维度的数据带来源(`[MCP:get_industry_members@…]` / `[PG:main_business_segment …]` / `[WS:工信部 …@日期]`);证伪写「什么数据出现就推翻 competition_grade」(一句机器可判);通用五件套口径见 AGENT_IDENTITY §4。
- **本方法特有的反方问题**:① CR3 是现算的还是抄的 B 表(B 表是 2024 训练数据印象)?② 「龙头」是市占率龙头还是股价龙头(2024-Q4 PCB 股价最强是生益 / 深南,不是市占率口径的沪电)?③ 研报「新增覆盖」有没有被当成早期信号——PG 2026-06 ~ 08 · 30 日内被 1 家覆盖 t20 −2.9% vs 同日基线 +0.5%,读 EPS 方向与斜率,不读覆盖数。

## 工作流(Phase 1-3)

### Phase 1: 行业成分股数据
get_industry_members + get_financial_statement → 成分股财报 + 市占率

### Phase 2: 4 维度计算
- CR3 / CR5
- 龙头 vs 二线 5y 增速差
- 新进入壁垒(资本 / 技术 / 监管)
- 国产替代度(海关数据 + 公告)

### Phase 3: 格局类型识别 + 输出

## 输出格式

```markdown
[Skill 56 · 行业格局 · 时刻见 spec]

---
competition_landscape:
  date: "YYYY-MM-DD"
  industry: "semiconductor_design(半导体设计)"

  concentration:
    cr3_pct: 0.45
    cr5_pct: 0.62
    pattern: "fierce_competition"  # stable_oligopoly / divergent_oligopoly / fierce_competition / domestic_substitution

  leaders:
    - {code: "603501", name: "韦尔股份", market_share: 0.18, revenue_yoy: 0.25}
    - {code: "603160", name: "汇顶科技", market_share: 0.15, revenue_yoy: 0.08}
    - {code: "603986", name: "兆易创新", market_share: 0.12, revenue_yoy: 0.35}

  divergence_5y:
    leader_vs_secondary_growth_diff: 0.15
    pattern: "divergent_growing"

  new_entry_barrier:
    level: "high"
    notes: "EUV 光刻机 + 先进制程 资本壁垒 100 亿+"

  domestic_substitution:
    current_pct: 0.35
    growth_5y: 0.18
    target_pct: 0.70
    pace: "accelerating"

  reasoning: "半导体设计 CR3 45% · 激烈竞争但分化(龙头扩大优势) · 国产替代加速(35% → 70% 目标) · 龙头确定性溢价"
  confidence: 8
  color: 🟢

  risk_signals:
    - "若海外大厂技术代差缩小 5%+ · 国产替代逆转风险"
    - "若 CR3 下行至 35% · 格局碎片化警示"
    - "若政策反向(放开外资) · 替代速度回落"

  citations:
    - "[MCP:china-invest-china-market.get_industry_members@<date>]"
    - "[MCP:china-invest-china-market.get_financial_statement@<date> 603501/603160/603986]"
    - "[MCP:china-invest-china-market.get_sector_rotation@<date>]"
    - "[KB:industries/]"
    - "[KB:cross-mapping/INDEX.md]"
    - "[HIST:decisions competition 20]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## 竞争格局:半导体设计 CR3 45% 激烈分化 + 国产替代 35→70% 加速 · 置信度 8/10
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 表:decisions
- 知识库:industries/ + cross-mapping/ + narrative-cases/

## 真投资规则锚点

- **CR3 阈值**:70%(寡头)/ 30%(分散)
- **国产替代度阈值**:30%(萌芽)/ 70%(完成)
- **龙头 vs 二线分化**:5y 增速差 ≥10% = 强者愈强
- **MCP 真算市占率** · 不允许凭训练数据估
- **不出 action**:数据类只输出格局信号 · 载体选择在研判场(方向内最强票)· 买卖在庭

