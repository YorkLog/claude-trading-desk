> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 68 · 游资历史胜率回测

> 类型:数据类

## 一句话定位

> 基于 PG `hot_money_detail`(tushare 派系口径日明细 · 2026-06-05 起)+ `lhb_inst`(营业部席位)+ `trader_stats_weekly`(周六 · 时刻见 JOBS.md 周度画像)+ 知识库 `trader-profiles/`· 回测特定派系过去 N 次净买后的 t1 / t5 / t20(/ t60)胜率与中位 + 风格漂移检测 · 给 skill-11 / 24 / 65 与 limit-move skill-100 维度 5 提供画像输入 · 不出 action · **不作跟单依据**(账本:全部派系净买后 t20 胜率 27.9%)。

## 输入契约

- `trader_name`(必需):游资名(如"赵老哥" / "章建平" / "量化指数席位")
- `lookback_months`(可选):回测窗口(默认 12 个月)
- `theme`(可选):限定题材(若想看该游资在某题材的胜率)

## 输出契约

- `sample_size`:样本量(过去 N 个月样本数)
- `winrate`:t5 / t20 / t60 三档胜率 + 平均收益
- `style_drift`:是否检测到风格漂移(过去 12m vs 6m 题材偏好差异 >50% → 警示)
- `recent_lhb_samples`:最近 5-10 次 LHB 操作明细
- `sample_confidence`:样本量档(下表 4 档)
- `citations`:4 类标签清单
- **不出 action**(只回测 · 供出口确认与画像)

## 胜率档次 hard-code 阈值

| 档次 | t20 胜率 | t20 收益中位 | 评级 | 读法 |
|---|---|---|---|---|
| **顶级** | ≥ 70% | ≥ +12% | A+ | 2026-06 ~ 09 窗口里没有一个派系达标 |
| **优秀** | 60-70% | +8% ~ +12% | A | 同上 |
| **良好** | 50-60% | +4% ~ +8% | B | 紫阳东路(n=24 · t20 54.2% / +4.3%)小样本附注 |
| **中等** | 40-50% | 0 ~ +4% | C | 成都系 46.0% · 炒股养家 45.7% |
| **差** | < 40% | < 0 | D | 其余全部(全部派系 27.9%);窗口偏弱时按相对排名读,档位阈值待多季度校准 |

档位不映射任何加分 / 仓位(旧「决策类 D4 加分」列已剥);它只回答「这个派系现身,是出口读数还是中性读数」。

## 样本量信心 hard-code 阈值

| 样本量 | 信心度 | 颜色 | 判断 |
|---|---|---|---|
| ≥ 50 | 9-10 | 🟢 | 充足样本 · 胜率可信 |
| 30-49 | 7-8 | 🟡 | 中等样本 · 可参考 |
| 10-29 | 4-6 | ⚪ | 小样本 · 仅辅助 |
| < 10 | 1-3 | ⚫ | 不可信 · 不应作主依据 |

## 风格漂移阈值 hard-code(R30 v7.1 配套)

- **稳定**:过去 12m vs 6m 题材偏好差异 < 30% → 历史胜率参考价值高
- **轻微漂移**:差异 30-50% → 历史胜率参考价值降一档
- **明显漂移**:差异 ≥ 50% → 历史胜率参考价值降两档 + 警示
- **完全转向**:过去 6m 主营题材 ≠ 过去 12m 主营题材 → 历史胜率仅供参考

## D8.2 · MCP 实时数据强制查(主用 PG · MCP 辅助)

```sql
-- 复算口径(本地脚本用 · 会话里临时 SQL 不作依据,用 query_hot_money_detail + query_daily_quotes 按同口径拼;hot_money_detail = 真源 · net_amount 单位元)
-- ⚠️ tN 用**交易日序**取(row_number 排序取第 N 个交易日),不用自然日加天数(遇周末/节假日会取空)
WITH buys AS (
  SELECT h.code, h.trade_date, h.net_amount, q0.close AS base_close
  FROM hot_money_detail h
  JOIN daily_quotes q0 ON q0.code = h.code AND q0.trade_date = h.trade_date
  WHERE h.hm_name = '<TRADER_NAME>'
    AND h.net_amount > 0                       -- 净买入侧
    AND h.trade_date >= CURRENT_DATE - INTERVAL '12 months'
), fwd AS (
  SELECT b.code, b.trade_date, b.net_amount, b.base_close, q.close,
         row_number() OVER (PARTITION BY b.code, b.trade_date ORDER BY q.trade_date) AS n
  FROM buys b
  JOIN daily_quotes q ON q.code = b.code AND q.trade_date > b.trade_date
)
SELECT code, trade_date, net_amount,
       max(close) FILTER (WHERE n = 5)  / max(base_close) - 1 AS t5_pct,
       max(close) FILTER (WHERE n = 20) / max(base_close) - 1 AS t20_pct,
       max(close) FILTER (WHERE n = 60) / max(base_close) - 1 AS t60_pct
FROM fwd WHERE n <= 60
GROUP BY code, trade_date, net_amount
ORDER BY trade_date DESC LIMIT 50;
```

```
# 备用:若 daily_quotes 未填 / PG 无数据 · MCP 拉历史
- mcp__china-invest-query-intraday__query_daily_quotes(<CODE>, limit=60)               # 历史日线
- mcp__china-invest-china-market__get_stock_daily(<CODE>, start, end) # PG 日线备份
- mcp__china-invest-china-market__get_lhb_detail(<CODE>, days=14)     # LHB 数据备份
- mcp__china-invest-query-intraday__query_hot_money_detail(hm_name=<游资名>, stock_code=<CODE>)  # ⭐ DEC-117 游资买卖个股净额(raw feed · 元 · tushare hm_detail)
- mcp__china-invest-query-intraday__query_hot_money_list()  # ⭐ DEC-117 活跃游资名录(hm_name)
```

MCP 调用失败处理(软失败):
- PG 无数据 + MCP 不可用 → 标"⚠️ 数据不足 · 仅依靠知识库历史画像 · 样本量档降两档"

## D8.3 · 知识库引用

- `knowledge-base/trader-profiles/INDEX.md`(包含 auto_profile.md · R7 v7.1)
- `get_trader_profile` MCP(静态画像 · PG `traders` 表 2026-04-27 一次性手填后没动 · 只作线索、不当读数引;胜率与画像读 `trader_stats_weekly` / `hot_money_detail` 现算)
- `knowledge-base/trader-profiles/INDEX.md`(风格段 · 漂移看 PG actions 时序)

**永久不引**:EMBA / 商业教学框架 / 个人投资沉淀。

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票的历史判断与之后走势 · 是上下文不是胜率);🔴 本系统策略的分层胜率 / 历史先验不作判断依据(DEC-272 · 只归周会评估系统);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 本方法的判断字段与反方问题

1. **明确判断**:胜率档次(顶级 / 优秀 / 良好 / 中等 / 差 · 5 选 1)+ 风格漂移(稳定 / 轻微 / 明显 / 完全转向)+ 样本量档(4 档)+ 用户跟随胜率 vs 该派系自身(若 ≥5 协同样本)
2. **具体证据**:每条含数据(如「过去 3 个月 47 个净买样本 [PG:hot_money_detail]」/「t20 中位 −12% 胜率 28% = D 档 · 窗口内全部派系 27.9%」/「题材偏好:AI 算力 30% + 储能 25% [PG:trader_stats_weekly.top_themes]」/「用户协同 8 次 t60 50% vs 该派系 45% [HIST:decisions]」)+ 数据完整度
3. **证伪条件**:一句机器可判 · 量化(如「次月:样本量突降 <20 + 题材偏好差异 ≥50% + 近 6 个月 t20 胜率突降 >20% + 数据完整度 <70% → 降档 / 漂移触发」)
4. **本方法特有的反方问题**:① 窗口市况如何 —— 全部派系 t20 都负时,D 档说明的是市场不是派系;② 我算的是收益中位还是胜率?旧文两者混写;③ 这个派系在派系口径里有没有(章建平 / 拉萨 / 陈小群都没有);④ 胜率高的派系现身在我持仓上,是「看好」还是它要出了(净卖侧 t5 −2.7%)?

## 工作流(Phase 1-3)

### Phase 1: PG 直读 + 数据完整度核

- 查 hot_money_detail 该游资派系过去 12m 全部净买入样本
- 关联 daily_quotes 算 t5/t20/t60 收益
- 核样本量 + 数据完整度(若 t60 滞后则减档)

### Phase 2: 胜率计算 + 风格漂移检测

- 计算 t5/t20/t60 各档胜率 + 平均收益
- 题材聚类(过去 12m vs 6m 偏好对比)
- 判定风格漂移档次

### Phase 3: 输出

- 按输出契约格式化输出
- 显式标注用户跟该游资协同胜率(若 ≥ 5 样本)

## 输出格式

```markdown
[Skill 68 · L2 LHB(T-1) + L7 历史(12m)· 游资胜率回测]

---
trader_winrate:
  trader_name: "赵老哥"
  lookback_months: 12
  evaluation_date: "2026-04-29"

  sample_size: 47                    # 过去 12m LHB 买入样本
  data_completeness: 0.92            # t60 数据完整度

  winrate:
    t5: 0.65                          # 65% 5 日内正收益
    t20: 0.55                         # 55% 20 日内正收益
    t60: 0.45                         # 45% 60 日内正收益
    avg_t5_return: 0.045
    avg_t20_return: 0.080
    avg_t60_pnl_pct: 0.060
    grade: "A"                        # A+ / A / B / C / D(不映射加分 / 仓位)
    window_note: "2026-06 ~ 09 全部派系 t20 胜率 27.9% · 本派系相对排名前 10%"

  style_drift:
    detected: false                   # true / false
    drift_grade: "stable"             # stable / mild / strong / total_pivot
    past_12m_themes:
      - {theme: "半导体", weight: 0.30}
      - {theme: "AI", weight: 0.25}
      - {theme: "数字经济", weight: 0.20}
    past_6m_themes:
      - {theme: "半导体", weight: 0.35}
      - {theme: "AI", weight: 0.28}
      - {theme: "数字经济", weight: 0.18}
    drift_pct: 12                     # < 30% 阈值 · 风格稳定

  recent_lhb_samples:
    - {date: "2026-04-27", stock_code: "<示例代码>", theme: "卫星通信", t5_pending: true, t20_pending: true, amount: 35_000_000}
    - {date: "2026-04-15", stock_code: "XXXXXX", theme: "半导体", t5: 0.06, t20: 0.12, t60: 0.18, amount: 28_000_000}
    - {date: "2026-04-08", stock_code: "XXXXXX", theme: "锂电池", t5: -0.02, t20: 0.05, t60: 0.08, amount: 22_000_000}
    - {date: "2026-03-22", stock_code: "002475", theme: "AI", t5: 0.08, t20: 0.15, t60: 0.10, amount: 45_000_000}
    - {date: "2026-03-10", stock_code: "688256", theme: "AI 算力", t5: 0.04, t20: 0.09, t60: 0.05, amount: 30_000_000}
    # ... 等 47 个样本

  user_co_decisions:                 # 用户跟该游资协同样本(D8.4 输出)
    sample_size: 8
    user_t60_winrate: 0.50           # 用户跟随胜率
    trader_t60_winrate: 0.45          # 该游资自身胜率(同区间)
    user_alpha_vs_trader: +0.05      # 用户跟得稍好 · 不算偏差


  citations:
    - "[MCP:query_hot_money_detail(hm_name=赵老哥)] 47 条样本"
    - "[KB:trader-profiles/zhaolaoge.md] 风格画像 · 半导体 + AI 主导(auto_profile 见 hot-money/traders/auto_profile.md)"
    - "[KB:INDEX.md] 上月更新 · 跟本期一致"
    - "[HIST:decisions seats contains 赵老哥] 8 条用户协同样本"

---

## 游资 赵老哥 · 胜率档次 A · 风格稳定 · 置信度 8/10

**关键判断**:
- 过去 12m 样本 47 条(充足 · 信心 8)· t20 胜率 55% / 平均 +8% → A 档(格式示例 · 数字以 §2026-09-05 PG 复算表与周表为准)
- 风格稳定(差异 12% < 30%)· 主营半导体 + AI · 历史胜率参考价值高
- 用户跟该游资协同 8 次 · t60 胜率 50% · 比该游资自身 45% 略高 → 跟得对

**风险信号**:
- 近 1 个月样本 5 次 · t20 胜率仅 40%(短期回归) · 关注是否进入风格漂移前兆
- 47 个样本中 12 次 t60 收益 < -10%(被打脸样本)· 集中在 2025 Q4 半导体回调期
```

## Dependencies

- MCP:`mcp__china-invest-china-market__*`
- PG 读口:`query_hot_money_detail`(派系主用)/ `query_lhb_inst_detail`(席位)/ `query_daily_quotes` / `trader_stats_weekly`(周度真值)/ `query_decisions`
- 知识库:trader-profiles/<NAME>.md · hot-money/traders/auto_profile.md

## 真投资规则锚点

- **样本量决定信心**:< 10 样本不可信 · ≥ 50 样本充足 · 不允许小样本下结论
- **t5 vs t20 vs t60 三档** = 不同时效的赔率视角(t5 看接力 / t20 看主升 / t60 看完整周期)
- **风格漂移是真核警示**:游资换风格(半导体 → 消费)= 历史胜率参考价值降两档
- **用户协同胜率对照** = 检验用户跟得准不准的真核(若用户 alpha < trader N → 偏差警示)
- **走 query 读口优先**:query_hot_money_detail / query_lhb_inst_detail / trader_stats_weekly 是真权威(seat_relay_chains 已 0085 DROP)
- **不出 action**:只回测胜率 · 供 skill-11 出口确认与 limit-move skill-100 维度 5;档位不映射加分 / 仓位

## 2026-09-05 PG 复算 · 派系净买后 T+N(旧文示例里的「赵老哥 t5 65% / t20 55%」是格式示例,数字以本表与周表为准)

| 派系(`hm_name`) | 净买次数 n | t1 中位 / 胜率 | t5 中位 / 胜率 | t20 中位 / 胜率 |
|---|---|---|---|---|
| 全部派系净买 | 2,205 | 0.0% / 49.6% | −2.3% / 43.5% | −12.5% / 27.9% |
| 量化基金 | 411 | −0.1% / 48.7% | −3.3% / 36.8% | −13.6% / 27.1% |
| 境外机构 | 323 | −0.5% / 47.6% | −3.4% / 36.8% | −13.2% / 28.9% |
| 机构专用 | 200 | +0.1% / 52.0% | +1.2% / 57.0% | −12.8% / 25.5% |
| T王 | 144 | −3.2% / 30.6% | −5.9% / 33.6% | −20.4% / 18.3% |
| 量化打板 | 109 | +1.2% / 60.6% | −0.3% / 46.7% | −12.2% / 29.4% |
| 深股通专用 | 101 | +1.2% / 58.4% | +3.0% / 65.3% | −12.0% / 26.7% |
| 作手新一 | 89 | +0.8% / 52.3% | −4.4% / 38.8% | −9.6% / 28.6% |
| 沪股通专用 | 88 | +2.4% / 60.2% | +4.3% / 59.1% | −12.1% / 27.3% |
| 成都系 | 69 | +1.9% / 58.2% | +1.5% / 57.1% | −3.8% / 46.0% |
| 炒股养家 | 48 | +3.0% / 66.7% | −4.8% / 31.9% | −2.3% / 45.7% |
| 温州帮 | 41 | +0.1% / 51.2% | −3.4% / 40.0% | −15.2% / 18.9% |
| 章盟主 | 29 | 0.0% / 46.4% | −0.8% / 46.4% | −20.3% / 16.0% |
| 紫阳东路 | 24 | +3.3% / 62.5% | +5.2% / 79.2% | +4.3% / 54.2% |
| 山东帮 | 22 | −3.4% / 36.4% | −11.1% / 4.5% | −12.8% / 5.3% |

窗口 2026-06-05 ~ 09-04(`hot_money_detail` × `daily_quotes` · 一个季度 · 全市场偏弱:几乎所有派系 t20 中位 −10% ~ −20%),**读派系间相对差不读绝对值**;n<40 的行只入附注;每季度重跑,现役周度真值在 `trader_stats_weekly`(周六 · 时刻见 JOBS.md)。
