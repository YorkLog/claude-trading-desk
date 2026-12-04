> **数据读口 · PG-first**:同一类数据先调 `mcp__china-invest-query-intraday__query_*` PG 读口(iFinD 单写灌库 · DEC-230),真返非空且新鲜(`data_freshness` L1 / L2)用 PG 并标 `[PG:<表>@<时点>]`;返空或 stale 才 fallback 原 MCP 并标 `[MCP:<server>:<tool>]`;实时报价 / 公司画像 / 共识 EPS / 新闻全文没有 PG 副本,直接调原 MCP。工具名、签名、金额单位以系统提示里的 MCP description 为准,本文不抄工具表(清单单一真相 = `docs/generated/MCP_TOOLS.md`)。
> **通用纪律不在本文**:反偷懒五件套内容门(<!-- rule:content.five_piece_gate -->分析判断类输出必带 明确判断 + 置信度 + 理由 ≥1 条且每条同一行带来源标签 + 证伪一句机器可判 + 引用 ≥1 条归四类且值要真 + 数据类陈述零训练数据。 盘中买入指令 = 五行必答(不是豁免 · `desk.buy_five_lines`):判断 · 置信度 · 带源理由 · 证伪都在五行里 —— 置信度他自己答,`reasons` / `citations` / `falsification` 没写由写口从五行回填后照过本门(回填的理由同样核来源标签 · 出处不是表的键带不上标签照拒);用户坚持的买入与卖出 / 做T 照写全套;卖出指令 = 引用式(引持仓剧本那一条 · 写口按 `parent_decision_id` 继承 · 只补触发了哪一条 + 读数 + 时点)。 庭对候选票 = 核硬事实,线级最强票另写一句带来源标签的论点与机器可判的复核点(票卡判断栏 · `court.hard_fact_and_thesis`),不裁买 / 观察 / 否;历史上庭的观察 / 否行(一句因果 + `verdict_falsifier` · DEC-327 A-3)照读照结算。 观察 / 否类裁决(庭不再对候选票写 · 历史行按此口径结算)的证伪写**你在等的那个条件**:等线走强 ⇒ 上行型 `cluster_count`(`direction:'up'` · 本线封板到 N 家即命中;不写方向 = 跌破型,意思正相反)· 等龙头表态 ⇒ `leader_break`;价格线(`close_above` 现价 +x%)只作补充 —— 它量的是涨了没有,普涨日会被批量触发,说不清你等的事来没来(写法要求 · 不是闸 · DEC-328 ⑥)。<!-- /rule:content.five_piece_gate --> · DEC-287 E-2)、置信度只落库不上卡、反向最强证据(庭主会话自写 · 只认硬事实与本票日尺度读数 · DEC-316)、下注 / 仓位 / 出场 / 候选面纪律,全部住在任务 spec 与 `_shared/AGENT_IDENTITY.md`;本文只写这一个方法怎么做、看什么数据、怎么判。


# Skill 50 · alpha 归因

> 类型:决策类

## 一句话定位

> 月度 / 季度 alpha 归因方法:Brinson-Fachler 4 维(AE / SE / IE + 择时残差)+ 因子代理(A 股无现成 Fama-French 因子,用指数差代理:SMB = 中证 1000 − 沪深 300 · HML = 上证 50 − 创业板 · 标「代理」)+ 4 类归因 + 风险指标;给周会月末 / 季末档与 competence 用。产出是归因表,不给配置动作;组合权重与行业收益走 `list_active_holdings` / `query_industry_flow` / `query_benchmark_quotes` 现查。

## 输入契约

- `period`(必需):monthly / quarterly / annual
- `start_date`(必需):YYYY-MM-DD
- `end_date`(必需):YYYY-MM-DD
- `benchmark`(可选 · 默认 CSI300):基准指数(CSI300 / 中证 500 / 中证 1000 / 创业板指 / 科创 50 / 北证 50)

## 输出契约

- `total_return_pct`:期间组合总收益
- `benchmark_return_pct`:基准期间收益
- `alpha_pct`:alpha = total - benchmark
- `confidence`:1-10 整数(全弹卡 · 落库不上卡)
- `brinson_attribution`:Brinson 4 维归因
  - `allocation_effect`:配置效应
  - `selection_effect`:选股效应
  - `interaction_effect`:交互效应
  - `total_alpha`:= 三者之和
  - `per_industry_attribution`:每行业 4 维明细
- `style_factor_attribution`:Fama-French 5 因子归因
  - `growth_exposure_alpha`:成长因子贡献
  - `value_exposure_alpha`:价值因子贡献
  - `momentum_exposure_alpha`:动量因子贡献
  - `quality_exposure_alpha`:质量因子贡献
  - `size_exposure_alpha`:规模因子(大盘 vs 小盘)贡献
- `four_attribution_categories`:4 类归因
  - `stock_picking_alpha`:择股贡献
  - `timing_alpha`:择时贡献
  - `theme_alpha`:题材贡献
  - `size_alpha`:规模(小盘溢价 vs 大盘溢价)贡献
- `risk_metrics`:风险指标
  - `max_drawdown_pct`:最大回撤
  - `sharpe_ratio`:夏普比
  - `information_ratio`:信息比(alpha / tracking error)
  - `beta_vs_benchmark`:跟基准 beta
  - `correlation_with_benchmark`:跟基准相关性
- `style_drift_check`:风格漂移检查(对照上期)
- `top3_alpha_sources`:本期 alpha top 3 来源(行业 / 个股 / 主线)
- `top3_alpha_drains`:本期 alpha top 3 拖累
- `reasons`:具体理由(每条同一行带来源标签 · 写到读数说完)
- `falsification`:证伪一句机器可判(写明什么读数到什么数就推翻 · 量化关键词必含)
- `citations`:4 类标签清单(MCP / WS / KB / HIST)
- `training_data_pct`:可选 · 数据类陈述中无来源引用的占比(小数 · 推理句不计 · 目标 0 · DEC-219)
- `decision_archive`:本次归因完整 YAML

## 读口(证据包 / 产物先 · 缺才调 · 时刻见 spec)

```
Step 1: CHECK TODAY'S DATE(date +%Y-%m-%d)

Step 2: SEARCH FOR LATEST(MCP 真名调用):
  # 持仓 + 基准历史
  - mcp__china-invest-query-intraday__query_daily_quotes(<each_holding>, limit=<period_days>)  # 持仓历史
  - mcp__china-invest-china-market__get_stock_daily(<each>, start, end)      # 日线行情备份
  - mcp__china-invest-external-markets__get_china_macro()                                # CSI300 / 中证 500 / 1000 等基准

  # 行业 + 板块基准
  - mcp__china-invest-china-market__get_sector_rotation(period_days=<period>) # 28 行业基准

  # 风格因子基准(Fama-French)
  - mcp__china-invest-query-intraday__query_daily_quotes(<style_index_codes>, limit=<period>)
    # 大盘成长 / 大盘价值 / 中盘成长 / 中盘价值 / 小盘成长 / 小盘价值 等风格指数

Step 3: VERIFY THE DATE(数据时间戳必须最近 7 天内)
Step 4: CHECK CROSS-REFERENCE(持仓 / 基准 / 行业 / 风格 四源交叉)
```

MCP 调用失败处理:单 MCP 调不通 → 标"⚠️ MCP <name> 不可用 · data_gap(点名缺的源 · DEC-287 E-4)"

## D8.3 · 知识库强制引用

至少引用:
- `knowledge-base/monthly-attribution/` · `quarterly-attribution/`(跨期对照 · 2026-09-05 核:目录只有 README,首份由月末 / 季末档写)
- `knowledge-base/industry-supply-chain/<key>/chain.md`(方向 → 成员 · 归因的「行业」用方向或申万行业,标口径)
- `knowledge-base/mental-models/INDEX.md`(后视镜 / 自利归因偏见)
- 不存在(别引):`companies/<code>/profile.md`(是 `dossier.md` 只读)· `data_freshness_windows.md`(留全域体检)

**永久不引**:
- ❌ EMBA 课件 / 商业教学框架
- ❌ 个人投资沉淀 / 个人哲学

## 历史决策对照(D8.4)

历史对照走 `mcp__china-invest-ledger-read__query_decisions(stock_code=<code>, days_back=365)`(同票 / 同题材的历史判断与 t5 / t20 结果)与 `mcp__china-invest-ledger-read__query_winrate_strata`(同型 setup 桶的历史胜率 · 样本 <10 只入附注);会话里临时 SQL 算的历史数不作依据(DEC-309 · 同类基率只认 `query_form_base_rate`),不凭印象写「历史上…」。

## 中国市场特色补全 · Brinson-Fachler + Fama-French 5 因子真核(2026-05-09)

### A · Brinson-Fachler 4 维归因公式真核 hard-code

总 alpha = 配置效应(AE) + 选股效应(SE) + 交互效应(IE) + 择时效应(TE)

#### 公式 + 真案例(✅ 真核)

| 维度 | 公式 | 示例算式(数字为示例 · 旧「沪电 +61%」PG 不存在:2024-Q4 沪电 −1.3%,同期生益 +41.6% / 深南 +32.0% 才是 PCB 最强) |
|---|---|---|
| **AE 配置效应** | Σ(w_p,i - w_b,i) × (R_b,i − R_b) | 超配 PCB 8%(基准 5%)· PCB +30% / 基准 +20% → AE = 3% × 10% = **+0.30%** |
| **SE 选股效应** | Σ w_b,i × (R_p,i - R_b,i) | 基准权重 5% · 持仓票 +45% / 板块 +30% → SE = 5% × 15% = **+0.75%** |
| **IE 交互效应** | Σ(w_p,i - w_b,i) × (R_p,i - R_b,i) | 3% × 15% = **+0.45%** |
| **TE 择时残差** | 实际 PnL − 期初权重静态 PnL | 加减仓时点贡献 · 单独列 |

→ 读法:AE 用 (R_b,i − R_b) 的 Brinson-Fachler 口径(下方代码块同);三维同为正 = 选对板块又选对票,但先问是不是 β 主导的月份(2024-09 创业板 +37.62%)。

### B · Fama-French 5 因子模型真核

#### 5 因子定义

| 因子 | 定义 | A 股本土化解读 |
|---|---|---|
| **MKT(市场)** | Rm - Rf(沪深 300 - 一年期国债) | 大盘 β |
| **SMB(规模)** | 小盘 - 大盘 | 中证 1000 - 沪深 300 |
| **HML(价值)** | 高 BV/MV - 低 BV/MV | 上证 50 vs 创业板指 |
| **RMW(盈利)** | 高 ROE - 低 ROE | 优质成长 vs 烧钱模式 |
| **CMA(投资)** | 低投资率 - 高投资率 | 高 FCF 公司 vs 大举扩张 |

#### A 股因子代理(PG `benchmark_quotes` 年初 → 年末 · 2026-09-05 复算 · 旧「2020-2025 印象表」删)

| 年 | MKT(沪深 300) | SMB 代理(中证 1000 − 沪深 300) | HML 代理(上证 50 − 创业板) | 创业板 | 科创 50 |
|---|---|---|---|---|---|
| 2023 | −11.7% | +3.3 | +7.8 | −19.7% | −13.1% |
| 2024 | +16.2% | −14.4 | +1.7 | +15.4% | +17.8% |
| 2025 | +21.2% | +9.8 | −39.4 | +55.5% | +40.7% |
| 2026 YTD(09-04) | −3.6% | +0.4 | −5.5 | −0.2% | +12.4% |

→ 读法:2024 是大盘价值年(SMB −14.4 · HML +1.7),2025 是成长年(HML −39.4);RMW / CMA 无指数代理,要算走 `query_financial_statements` 的 ROE / CapEx 分组(标待算);2024-09 后一个月 MKT 暴涨主导(创业板 +37.62%),因子分化弱化。

### C · 4 类归因真案例

#### 案例 1 · 配置效应正贡献(✅ 真核)

- **2024-09 后**(示例):重仓中字头 / 高股息板块 8% · 中字头当月 +30% · 沪深 300 +20.97%(PG)
- **AE = 8% × 10% = +0.8%**(超额贡献)
- **真信号**:配置正确 = top-down 能力强

#### 案例 2 · 选股效应负贡献(典型坑)

- **重仓某 AI 股 5%** · AI 板块当月 +25% · 我持的个股仅 +15%
- **SE = 5% × (15% - 25%) = -0.5%**(选股拉胯)
- **真信号**:选错龙头 · 知识库需补该行业龙头识别

#### 案例 3 · 交互效应大正贡献(✅ 真核 沪电案例)

- **重仓 PCB 板块 8%(超基准 5%)+ 持沪电 +61%(超板块均值 +31%)**
- **IE = 8% × 31% = +2.48%**(配置 × 选股共振)
- **真信号**:既选对板块 · 又选对龙头 = 完美 alpha

#### 案例 4 · 择时残差(待证)

- 旧文「9-24 早盘加仓 +4% vs 等收盘 −2% = 择时 +6%」无决策档案可核(`decisions` 从 2026-05-12 起),盘中时刻也不进 skill;择时残差 = 实际 PnL − 期初权重静态 PnL,用 `holding_cycles` / `record_execution` 成交回报按周期算,标窗口。

### D · alpha 归因 4 等级 hard-code

| alpha 等级 | 月度 alpha | 季度 alpha | 年度 alpha | 行动 |
|---|---|---|---|---|
| **优秀** | +3%+ | +5%+ | +20%+ | 长期保持配置 + 选股方法论 |
| **合格** | 0~+3% | 0~+5% | +5%~+20% | 微调 · 跟基准对照微优化 |
| **持平** | ±2% | ±3% | ±5% | 检验是不是真 alpha · 还是运气 |
| **失败** | -2%- | -3%- | -5%- | 重大归因 · 是不是配置 / 选股 / 择时 都错 |

→ **真信号**:连续 3 月 alpha = "失败" → 全面复盘 + 知识库重做

## 本方法的判断字段与反方问题

- **判断字段**:`alpha_pct` + `brinson_attribution`(AE / SE / IE · per_industry · 口径标方向或申万行业)+ `style_factor_attribution`(代理 · 标「代理」)+ `four_attribution_categories` + `risk_metrics`(MDD / Sharpe / IR / β / 相关)+ `style_drift_check` + top3 来源 / 拖累 + `alpha_grade`(描述);通用五件套口径见 AGENT_IDENTITY §4;数字 echo 工具返回值,n<20 标「样本积累中」。
- **本方法特有的反方问题**:① 基准选对了没(沪深 300 还是中证 1000 · 持仓多小盘时基准错会把 β 当 α)?② 「行业」用的是方向还是申万口径,前后期一致吗?③ 因子贡献是代理还是被当成了真因子?④ 交互效应大正是不是单月 β 造成的?

## Brinson-Fachler 完整 4 维公式(本 Skill 核心)

```python
# Brinson-Fachler 模型(行业级归因)

# 输入:
# - portfolio_weight_i: 组合行业 i 权重
# - benchmark_weight_i: 基准行业 i 权重
# - portfolio_return_i: 组合行业 i 收益率
# - benchmark_return_i: 基准行业 i 收益率
# - benchmark_total_return: 基准总收益

# 1. 配置效应(Allocation Effect)
# 超 / 低配相对基准 + 板块表现相对基准
allocation_effect = sum(
  (portfolio_weight_i - benchmark_weight_i) *
  (benchmark_return_i - benchmark_total_return)
  for i in industries
)

# 2. 选股效应(Selection Effect)
# 板块内选股能力(板块均值之上 / 之下)
selection_effect = sum(
  benchmark_weight_i *
  (portfolio_return_i - benchmark_return_i)
  for i in industries
)

# 3. 交互效应(Interaction Effect)
# 配置 + 选股 的交互(超配的板块同时选股能力强)
interaction_effect = sum(
  (portfolio_weight_i - benchmark_weight_i) *
  (portfolio_return_i - benchmark_return_i)
  for i in industries
)

# 4. 总 alpha
total_alpha = allocation_effect + selection_effect + interaction_effect

# 5. 验证
total_portfolio_return = benchmark_total_return + total_alpha
# = sum(portfolio_weight_i * portfolio_return_i)
```

**4 维归因解读**:

| 4 维 | 正贡献含义 | 负贡献含义 |
|---|---|---|
| **配置(Allocation)** | 超配跑赢板块 / 低配跑输板块 | 超配跑输板块 / 低配跑赢板块(看错板块) |
| **选股(Selection)** | 板块内选对个股(均值之上) | 板块内选错个股(均值之下) |
| **交互(Interaction)** | 超配的板块选股能力强(双正反馈) | 超配的板块选股弱(双负反馈) |
| **总 alpha** | 真超额(基准外的多余收益) | 真损失(基准外的多余损失) |

## Fama-French 5 因子归因

```python
# Fama-French 5 因子模型(暴露度 + 因子收益)

factors = ["MKT-RF", "SMB", "HML", "RMW", "CMA"]
# MKT-RF: 市场超额(beta)
# SMB: 小盘 - 大盘
# HML: 价值 - 成长
# RMW: 高质量 - 低质量(盈利)
# CMA: 保守投资 - 激进投资

# 持仓暴露度(回归 / 滚动 30d)
# portfolio_return = alpha + beta_mkt * MKT-RF + beta_smb * SMB + beta_hml * HML + beta_rmw * RMW + beta_cma * CMA + epsilon

# 每因子贡献 = beta_factor * factor_return
mkt_contribution = beta_mkt * mkt_factor_return  # 市场 β 贡献
smb_contribution = beta_smb * smb_factor_return  # 规模因子贡献
hml_contribution = beta_hml * hml_factor_return  # 价值因子贡献
rmw_contribution = beta_rmw * rmw_factor_return  # 质量因子贡献
cma_contribution = beta_cma * cma_factor_return  # 投资风格因子贡献

# 风格因子总贡献
total_style_contribution = sum([mkt, smb, hml, rmw, cma])

# 真 alpha = 总收益 - 风格因子贡献(去掉风格 β 部分 · 剩下的才是真 alpha)
true_alpha = total_return - total_style_contribution
```

**5 因子解读**:

| 因子 | 正暴露含义 | A 股语境 |
|---|---|---|
| MKT-RF | 跟大盘正相关(beta >1) | 大盘上涨期超额 |
| SMB | 小盘溢价(2014-2015 / 2024 +) | 小盘股暴涨期超额 |
| HML | 价值溢价(中特估 / 高股息) | 价值风格期超额 |
| RMW | 高质量溢价 | 蓝筹龙头主升期超额 |
| CMA | 保守投资溢价 | 衰退期防御 |

## 4 类归因(择股 / 择时 / 题材 / 规模)

| 类别 | 计算 | 解读 |
|---|---|---|
| **择股 alpha**(stock_picking) | = 选股效应 + 部分交互效应(超配板块内选股) | 个股选择能力 |
| **择时 alpha**(timing) | = 跟大盘 beta 调整 + 加减仓时机 alpha | 大盘节奏判断 |
| **题材 alpha**(theme) | = 主线题材的配置效应 + 个股 alpha | 主线判断能力 |
| **规模 alpha**(size) | = SMB 因子贡献(小盘 vs 大盘溢价) | 大小盘风格选择 |

## 风险调整指标

```python
# 1. 最大回撤
max_drawdown = max((peak - trough) / peak for peak in equity_curve)

# 2. Sharpe Ratio(年化)
sharpe = (annualized_return - risk_free_rate) / annualized_volatility

# 3. Information Ratio(IR)
information_ratio = annualized_alpha / tracking_error

# 4. Beta vs Benchmark
beta = covariance(portfolio, benchmark) / variance(benchmark)

# 5. Correlation
correlation = covariance(portfolio, benchmark) / (std(portfolio) * std(benchmark))
```

**风险指标解读**:
- Sharpe >1.5 = 优秀 / 1.0-1.5 = 良好 / 0.5-1.0 = 中等 / <0.5 = 差
- IR >0.75 = 强 alpha / 0.5-0.75 = 中等 / <0.5 = 弱
- Beta ~1.0 = 跟随大盘 / >1.2 = 杠杆型 / <0.8 = 防御型
- 相关性 <0.7 = 真分散 / 0.7-0.9 = 中等 / >0.9 = 高度集中

## 工作流(Phase 1-6)

### Phase 1: 数据收集

#### Step 0: 期间确认
- start_date / end_date / period 确认
- benchmark 选择(默认 CSI300)

#### Step 1-4: D8.2 MCP 4 步必走
拉持仓历史 + 基准历史 + 行业基准 + 风格因子基准

#### Step 5: PG 直读
- decisions 期间所有决策
- 历史持仓快照(算 weight)

### Phase 2: Brinson 4 维计算

按 Brinson-Fachler 公式:
- 计算 allocation_effect
- 计算 selection_effect
- 计算 interaction_effect
- 验证 total_alpha = total_return - benchmark_return

### Phase 3: Fama-French 5 因子归因

- 持仓收益时间序列 vs 5 因子收益时间序列回归
- 输出 5 因子 beta 暴露度
- 计算每因子贡献
- 真 alpha = total_return - 5 因子总贡献

### Phase 4: 4 类归因 + 风险指标

- 择股 / 择时 / 题材 / 规模 4 类
- 最大回撤 / Sharpe / IR / Beta / 相关性

### Phase 5: 风格漂移检查 + 反方
上期 vs 本期因子暴露占比 → drift_pct;反方由任务 spec 派 `devil-bias-comprehensive`(归因偏见 · 后视镜)。

### Phase 6: 综合输出
按下方结构输出;归因表进月末 / 季末档

## 输出结构

```
## alpha 归因 · <窗口> · 基准 <指数> · 断点标注
- 总收益 / 基准 / alpha
- Brinson:AE / SE / IE / TE 残差 · per_industry(口径:方向 | 申万行业)
- 因子代理:MKT · SMB(中证 1000 − 沪深 300)· HML(上证 50 − 创业板)· RMW / CMA 待算 · 真 alpha = 总 − 代理贡献(标「代理」)
- 4 类:择股 / 择时 / 题材 / 规模
- 风险:MDD · Sharpe · IR · β · 相关
- 风格漂移:上期 vs 本期 · drift_pct
- top3 来源 / 拖累 · alpha_grade(描述)· 反方 · 证伪(一句机器可判 · 带数字)· Citations
```

## 边界

归因是事后度量,不参与买卖;结果进能力圈标注与风格漂移提案。

## Dependencies

- MCP:`mcp__china-invest-china-market__*` / `mcp__china-invest-external-markets__*`
- PG 表:decisions(当前持仓走 list_active_holdings · 行业走 query_industry_flow)
- 知识库:companies/ + industries/ + monthly-attribution/ + quarterly-attribution/ + mental-models/
- 联动:本 cluster skill-46 / 45(季 / 月档调用)· competence(归因数据 → 标注)· **quant-regime**(因子与环境背景)· **devil-bias**(反方 · spec 派)

## 真投资规则锚点(方法 · 不是闸)

- **Brinson 是归因金标准**:不许凭感觉说「靠选股」;AE 用 (R_b,i − R_b) 口径
- **真 alpha = 总收益 − 因子代理贡献**,并标「代理」;A 股无现成 Fama-French 因子
- **基准与「行业」口径前后一致**:持仓偏小盘时基准错会把 β 记成 α
- **Sharpe + IR 比裸 alpha 重要**;风格漂移进反方与提案
- **不识别个人状态**;数字 echo 工具返回值

