> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill stress-test · 持仓极端样本压力测试

> 类型:挑战类

## 一句话定位

> 对持仓组合在 4 历史极端样本下模拟 stop_loss 触发 + 流动性枯竭 + 现金缓冲计算 · 给"够不够撑过去"反方答案 · 不出 action。

## 输入契约

- `holdings_snapshot`(必需):持仓清单(stock_code + position_pct)
- `evaluation_window`(可选 · 默认 4 极端样本全跑)

## 输出契约

- `stress_test_grade`:robust / acceptable / vulnerable / extreme_risk(4 档)
- `confidence`:1-10
- `4_extreme_scenarios`:4 极端样本各模拟结果
- `worst_case_drawdown`:最差情况组合最大回撤
- `liquidity_stress`:极端下流动性枯竭风险
- `cash_buffer_required`:所需现金缓冲%
- `stop_loss_triggers`:每持仓 stop_loss 触发情景
- `disconfirming_evidence`:压力测试反方证据
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻)
- `citations`:4 类标签
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- **不出 action**

## 历史极端样本(2026-09-05 PG `benchmark_quotes` 收盘口径复算 · 旧「4 样本」数字整表订正)

| 样本 | 指数 | 峰 → 谷(收盘) | 回撤 | 时长 / 形状 |
|---|---|---|---|---|
| **2008 金融危机** | 上证 | 2007-10-16 6092 → 2008-11-04 1707 | **−72.0%** | 12.6 个月 · 全板块下跌(旧「−65% / 9 个月」是持仓 beta 假设,不是指数) |
| **2015 杠杆牛崩** | 上证 / 创业板 | 06-12 5166 → 2016-01-28 2656 / 06-03 3982 → 09-15 1798 | **−48.6% / −54.9%** | 06-29 已 −21.6%;千股跌停、流动性瞬间冻结(旧「−45% / 创业板 −43%」已订正) |
| **2018 贸易战熊市** | 上证 | 01-24 3559 → 12-27 2483 | **−30.2%** | 全年阴跌(旧「2024 贸易战 −20 ~ −30%」实为 2018) |
| **2020 疫情** | 上证 / 创业板 | 01-13 3116 → 03-23 2660 / 02-25 2287 → 03-23 1827 | **−14.6% / −20.1%** | 10 周;02-03 单日 −7.72%(旧「3115 → 2615 · −16% · 2 周」已订正) |
| **2024-Q1 阴跌** | 上证 / 创业板 / 中证 1000 | 01-26 2910 → 02-05 2702 / 01-02 1856 → 02-02 1550 / 01-16 5539 → 02-05 4293 | **−7.1%(六连跌 · 自 01-02 −8.8%)/ −16.5% / −22.5%** | 小盘 > 成长 > 大盘;成长 / 价值分化(旧「−8% 一季度」只对上证) |
| 2025-04 关税冲击(快速样本) | 上证 | 03-27 3374 → 04-07 3097 | −8.2% | 04-07 单日 · 8 个交易日 |

**读法**:五个样本性质不同(系统性 / 杠杆 / 外部冲击 / 疫情 / 阴跌),必全跑;板块级跌幅(资源 −80% / 银行 −50% / 消费 −25% / 医药 +30% 等旧文数字)**待证**,复算路径:`sw_industry_daily`(2024-01 起)只覆盖 2024 后两个样本,更早的走 WebSearch 并标来源。个股 `daily_quotes` 只有 2024-01 起,beta 用 2024-01 起 60 日回归;指数走 `query_benchmark_quotes`(上证 1990 / 沪深 300 2002 / 中证 500 2005 / 创业板 2010 / 中证 1000 2014 起)。

## 4 档压力测试评级

```
robust:        4 极端样本全部 < -25% (撑得住)
acceptable:    最差 -25% ~ -40%
vulnerable:    最差 -40% ~ -55%
extreme_risk:  最差 < -55% / 流动性枯竭(撑不过去)
```

## 模拟 hard-code 公式

```python
# 对每持仓 / 每极端样本:
for holding in holdings:
    for extreme in [2008, 2015, 2020, 2024]:
        # 计算极端样本下持仓股的预期跌幅
        sector_return = historical_sector_return[holding.industry][extreme]
        company_alpha = company_specific_drawdown[holding.code][extreme]  # 相对板块的 α
        expected_drawdown = sector_return + company_alpha

        # 模拟 stop_loss 触发
        if expected_drawdown < holding.stop_loss_pct:
            stop_loss_triggered = True
            actual_loss = max(expected_drawdown, holding.stop_loss_pct)  # stop loss 兜底
        else:
            actual_loss = expected_drawdown

        # 流动性枯竭检查
        liquidity_under_stress = check_liquidity(holding, extreme)
        if liquidity_under_stress < 0.3:  # 流动性 <30% 正常
            stop_loss_might_fail = True

        portfolio_drawdown[extreme] += holding.position_pct × actual_loss

# 现金缓冲需求
cash_buffer_required = max(0, abs(worst_case_drawdown) - existing_cash_pct + 5%)
```

## D8.2 · MCP 反向数据

```
- mcp__china-invest-china-market__get_realtime_quote_extended([<each_holding>])
- mcp__china-invest-query-intraday__query_daily_quotes(<each_holding>)   # 2024-01 起 · 60 日 beta 回归
- mcp__china-invest-query-intraday__query_benchmark_quotes(<index_code>)  # 指数样本:上证 1990 起 / 创业板 2010 起(2008 / 2015 / 2018 / 2020 / 2024 路径)
- mcp__china-invest-external-markets__get_china_macro()
- mcp__china-invest-china-market__get_industry_members(<each_industry>)
```

## D8.3 · 知识库引用

- `knowledge-base/historical-traps/ariston_28_analogs/`(28 张联储 / 全球宏观历史类比卡 · A2008 / A2020 有「A 股版类似时点」段;**KB 无 A 股 2015 / 2018 / 2024 专档**,这三段走 `query_benchmark_quotes`)
- `knowledge-base/mental-models/`(损失厌恶 · 黑天鹅 · 反人性)
- `knowledge-base/macro/ariston_frameworks/F09_risk_guardrail_4set.md`(风险护栏 4 件套 · 极端样本下的护栏语言)

**永久不引**:EMBA / 商业教学框架 / 个人投资沉淀。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · 4 历史极端样本 + Python 模拟(2026-05-09)

### A · 样本 → 持仓预期回撤(指数收盘 × 组合 beta · 样本数见文首表)

| 样本 | 指数回撤(PG) | 持仓预期(beta 1.0 · 集中度 <30%) |
|---|---|---|
| **2008** | 上证 −72.0% | −72% |
| **2015** | 上证 −48.6% / 创业板 −54.9% | −49% ~ −55%(按持仓板块取) |
| **2018** | 上证 −30.2% | −30% |
| **2020** | 上证 −14.6% / 创业板 −20.1% | −15% ~ −20% |
| **2024-Q1** | 上证 −8.8% / 创业板 −16.5% / 中证 1000 −22.5% | −9% ~ −23%(小盘持仓取高档) |

→ 五个样本覆盖不同性质危机 · 必全跑;旧「持仓 −65% / −45% / −16% / −25%」是把 beta 假设写成了指数数,已拆开。

### B · Python 模拟代码 hard-code(真核)

#### 模拟 4 极端样本

```python
def simulate_stress_test(holdings, sample):
    """模拟 4 极端样本下持仓回撤"""
    sample_drawdown = {          # 指数收盘口径 · PG benchmark_quotes · 2026-09-05
        '2008': -0.72,    # 上证 2007-10-16 → 2008-11-04
        '2015': -0.49,    # 上证 06-12 → 2016-01-28(创业板持仓用 -0.55)
        '2018': -0.30,    # 上证 01-24 → 12-27(贸易战熊市)
        '2020': -0.15,    # 上证 01-13 → 03-23(创业板 -0.20)
        '2024': -0.09,    # 上证 2024-Q1(创业板 -0.165 / 中证 1000 -0.225)
    }
    base_drawdown = sample_drawdown[sample]

    # 持仓 beta 调整
    portfolio_beta = sum(h.weight * h.beta for h in holdings)
    adjusted_drawdown = base_drawdown * portfolio_beta

    # 行业集中度调整
    industry_concentration = max(h.industry_pct for h in holdings)
    if industry_concentration > 0.30:
        adjusted_drawdown *= 1.20  # 集中度高 +20% 回撤

    return adjusted_drawdown
```

### C · 4 等级判定(方法约定 · 现金缓冲是组合侧另一格,不在本文出档)

| 等级 | 阈值(五样本平均) | 读法 |
|---|---|---|
| **robust** | < −25% | 反方证据弱 |
| **acceptable** | −25% ~ −40% | 反方证据中等;`cash_buffer_required` 与现金线并排报 |
| **vulnerable** | −40% ~ −55% | 反方证据强;单股集中与 beta 是反方要点 |
| **extreme_risk** | > −55% | 反方证据最强;流动性枯竭下止损可能失效 |

旧「现金 +5% / +15% / +30% · 减仓单股 · 必降低 beta」动作列已剥:组合能不能装下、现金线怎么定归 AGENT_IDENTITY §5 与裁决庭(`solo_size` 与 `size` 并排);本方法只算回撤与所需缓冲,不出仓位。

### D · 应用示例(方法演示 · 数字按上表)

- 持仓 6 只 · beta 平均 1.05 · 行业集中度 25%(<30% 不加倍)
- 五样本:2008 −72% × 1.05 = −75.6% · 2015 −49% × 1.05 = −51.5% · 2018 −31.7% · 2020 −15.3% · 2024 −9.5%
- **平均 −36.7%** = acceptable 偏 vulnerable;最差 −75.6%(2008)
- 反方证据:最差样本下止损全触发,`cash_buffer_required` 与现金线并排交组合侧

→ 指数收盘 × beta × 集中度 = 压力测试;beta 用 `query_daily_quotes` 60 日回归(2024-01 起)

### E · 防过度悲观 / 过度乐观 4 大铁律

❌ **禁止**:
- 凭"我看好不会跌"忽略压力测试
- 仅跑 1 个样本(只看 2008 / 只看 2020)
- 忽略 beta 调整(组合 beta 1.5 vs 0.7 完全不同)
- 忽略行业集中度调整(全押 AI 算力 vs 分散)

✅ **必做**:
- 4 样本全跑 · 平均值 + 最差值都看
- beta 真核(`query_daily_quotes` 60 日回归 · 2024-01 起)
- 行业集中度 > 30% = 必加 20% 回撤倍数
- 极端情境下回撤 > −50% = 反方证据最强档;beta 与现金线的处置是组合侧另一格(不在本文出档)

## 本方法的判断字段与反方问题

1. **明确反方判断**:stress_test_grade 4 档之一(robust / acceptable / vulnerable / extreme_risk · 不允许"再看看")+ 最差样本与其回撤 + cash_buffer_required
2. **反方证据**(写到读数说完为止):每条含数据(指数样本回撤 [PG:benchmark_quotes] / 持仓 beta / stop_loss 触发数 / 流动性枯竭点)+ 来源
3. **反方证伪条件**:一句机器可判 · 量化 · 明确"什么数据出现就推翻反方判断 · 让压力测试结论失效"(如"6 个月内现金 ≥35% + 单只 ≤ SINGLE_CAP 一半(同时持仓 ≤4 · DEC-283)+ 高 β 持仓 ≤20% + 板块分散 ≥4 → grade 升级 robust")
4. **本方法特有的反方问题**:① 五个样本全跑了还是只跑了最吓人 / 最温和的那个?② beta 是 60 日回归还是拍的;③ 集中度 >30% 的 ×1.2 加过没;④ 流动性枯竭下止损会不会失效(2015 千股跌停 · *ST 类);⑤ 「撑得住」的对偶:样本里哪一个的形状最像今天(杠杆 / 外部冲击 / 阴跌)

## 输出格式

```markdown
[Skill stress-test · L7 历史 3y · 持仓压力测试]

---
challenge:
  skill: skill-stress-test
  holdings_snapshot:
    - {code: "<示例代码>", pct: 7.97, sector: "*ST"}
    - {code: "688256", pct: 6.18, sector: "AI 算力"}
    - {code: "601398", pct: 12, sector: "银行"}
    - {code: "300750", pct: 8.5, sector: "动力电池"}
    cash_pct: 25
    total_position: 75

  stress_test_grade: "acceptable"
  confidence: 7

  4_extreme_scenarios:
    2008_危机:
      sector_drawdowns: {"*ST": -75, "AI 算力": -80, "银行": -50, "动力电池": -65}
      portfolio_drawdown: -47
      stop_loss_triggers: 4    # 全持仓 stop_loss 触发
      cash_buffer_after_stops: 78    # stop_loss 后剩 78% 现金
    2015_股灾:
      sector_drawdowns: {"*ST": -55, "AI 算力": -65, "银行": -25, "动力电池": -55}
      portfolio_drawdown: -35
    2020_疫情:
      sector_drawdowns: {"*ST": -20, "AI 算力": -10, "银行": -8, "动力电池": -5}
      portfolio_drawdown: -8
    2024_微跌:
      sector_drawdowns: {"*ST": -15, "AI 算力": -8, "银行": +2, "动力电池": -5}
      portfolio_drawdown: -5

  worst_case_drawdown: -47   # 2008 样本
  liquidity_stress: "2008 / 2015 极端样本下 *ST 流动性 <30% · stop_loss 可能失败"
  cash_buffer_required: 22   # 当前 25% > 22% 需求 · ✅
  stop_loss_triggers:
    - {holding: "<示例代码>", 2008: true, 2015: true, 2020: false, 2024: false}
    - {holding: "688256", 2008: true, 2015: true, 2020: false, 2024: false}
    - {holding: "601398", 2008: false, 2015: false, 2020: false, 2024: false}
    - {holding: "300750", 2008: true, 2015: true, 2020: false, 2024: false}

  disconfirming_evidence:
    - "[PG:benchmark_quotes] 上证 2007-10-16 → 2008-11-04 −72.0% · 当前持仓在 2008 模拟 -47% · 在 acceptable 档"
    - "[PG:benchmark_quotes 2020 / 2024-Q1] 短样本测试持仓 -8% / -5% 撑得住"
    - "现金缓冲 25% > 必需 22% · 暂时安全"
    - "<*ST 示例标的> 极端样本下流动性枯竭风险高 · stop_loss 可能失败"
    - "[HIST:stress_test 历史] 类似配置历史 5 案例 acceptable 4 / vulnerable 1"

  falsification: "若 6 个月内出现:① 持仓集中度变化(单股超上限[风险预算口径] · 见 SYSTEM_NOW 第2节)+ ② 现金 <15% + ③ 板块仓位失衡(科创板 >30%)+ ④ 新增高 β 持仓 → stress_test_grade 修正为 vulnerable / extreme_risk · 反方证据升档 · cash_buffer_required 与现金线并排交组合侧"

  citations:
    - "[MCP:china-invest-query-intraday.query_daily_quotes 5y]"
    - "[MCP:get_china_macro]"
    - "[PG:benchmark_quotes 2008 / 2015 / 2018 / 2020 / 2024-Q1]"
    - "[KB:historical-traps/ariston_28_analogs/A2008_gfc_one_trillion.md]"
    - "[KB:mental-models/INDEX.md:损失厌恶]"
    - "[HIST:decisions 同配置压力测试历史]"

  training_data_pct: 0.0  # 数据类无来源占比(小数 · 目标 0 · DEC-219)
---

## ═══ Stage 2 · 持仓压力测试 ═══

**acceptable 档**:
- 最差 2008 样本 -47% · 在可承受范围
- 现金缓冲 25% > 必需 22%
- *ST 流动性枯竭风险 = 关注点
- **读法**:现金缓冲 25% > 需求 22%(组合侧另答一格);仓位纪律见 AGENT_IDENTITY §5

---
```

## Dependencies + 真投资规则锚点

- 不出 action · 只挑战
- 4 极端样本 hard-code · 不允许凭感觉判压力
- stop_loss + 流动性枯竭 双重测试
- 现金缓冲是组合保险
- 不识别个人状态 · 永久禁止

