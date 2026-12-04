---
name: governance-risk-comprehensive
description: |
  提前发现单票会「踩雷」的治理与事件风险:黑天鹅 5 类信号(地缘 / 政策反转 / 财务造假与立案 / 流动性枯竭 / 单股事故)分 4 档警示,治理 4 类(实控人高管涉案留置、高比例质押临近平仓、造假立案 ST 退市、重组失败与业绩暴雷)对照处罚案例核;大宗交易按折溢价档与接盘方身份(机构专用 vs 营业部 vs 个人)反向解读出货 / 承接,与龙虎榜交叉。产出 = kill 证据与 risk_flags 供裁决庭,不裁买卖。Use when 用户或任务问「这只有没有暗雷 / 踩雷风险」「实控人出事了吗」「质押爆仓风险大不大」「会不会造假 / 被立案」「这笔大宗折价是谁在接盘」「回购是不是真看好」,以及哨兵核 llm_required 公告命中、裁决庭红旗复核、持仓法庭 kill 核对时。关键词:暗雷 · 黑天鹅 · 财务造假 · 立案 · 股权质押 · 爆仓 · 高管减持 · 大宗交易 · 折价溢价 · 接盘方。Do NOT use for:商誉减值测算(earnings-comprehensive)、管理层正面评估(company-fundamentals-comprehensive)、退市规则条文(本簇 skill-32 · DEC-287 L-6 迁入)、龙虎榜席位接力(hot-money-comprehensive)。
disable-model-invocation: false
user-invocable: true
allowed-tools: Read Grep Bash mcp__china-invest-china-market__* mcp__china-invest-query-intraday__* mcp__china-invest-external-markets__* mcp__china-invest-ledger-read__*
---

# governance-risk-comprehensive · 治理风险与暗雷预警(挑战类)

## 它在系统里的位置(为什么只给证据不裁)

这个 skill 找的是**事实性、单票、不可分散**的下行:实控人被留置、质押临近平仓、立案、重组失败。它们与价格波动不同 —— 结果是停牌、退市、长期稀释,不是回撤。所以产出直接列为 kill 证据 / `risk_flags` 进裁决庭:治理黑天鹅(实控人减持 ≥30% / 造假坐实 / 实控人变更未披露)在买入侧只有落在走不掉类的(立案 · 退市 / ST · 审计意见无法表示或否定)由硬旗拦、其余是必答读数,在持仓侧是最强离场证据,普通瑕疵 YELLOW = 警示 + 严格止损。买卖裁决、仓位、离场载体全在裁决庭与任务 spec(AGENT_IDENTITY §5「红旗与治理」)。北极星里「吃透产业链」的对偶是「别在链上踩雷」:早期标的的治理瑕疵先分级再定性,不用一票否决把早期信号杀掉。

## 方法表(两个本簇方法 + 一份自 regulatory-specialty 迁入 · L-6)

| 想回答的问题 | 读哪份 | 产出 |
|---|---|---|
| 这只 / 这批持仓有没有极端事件在发生或临近 | `reference/skill-42-black-swan.md` | 5 类信号扫描 + 4 档警示 + 治理 4 类逐项 + 涉及持仓 + 缓冲建议 |
| 这笔 / 这段时间的大宗交易是承接还是出货 | `reference/skill-94-block-trade-tracker.md` | 折溢价档 + 接盘方身份 + 后 5 日 + 与龙虎榜 / 主力资金流交叉验证 + 同周回购组合 |
| 这只 ST 离哪条退市线多远 · 红旗为什么亮 · 摘帽 / 面值退市怎么算 | `reference/skill-32-delisting-risk.md`(自 regulatory-specialty 迁入 · L-6 · 规则事实按生效日期原样搬) | 退市新规四类指标对照 + 距离 + ST 桶读数 → 红旗解释(不判档) |

单笔大宗直接读 skill-94;「有没有雷」类问题读 skill-42,命中大额减持 / 回购公告时再读 skill-94;ST / 退市 / 面值退市读 skill-32(红旗 hard 的解释,不判档)。

## 工作流

1. **定对象**:持仓 ∪ 候选面(`list_active_holdings` / `list_candidate_pool`),或用户点名的票;名字 MCP 真核。
2. **5 类信号扫描**(skill-42 · 先用证据包行,缺才 `query_*`:持仓与入围票先读「持仓风险旗」「持仓主力周期读数」与逐票渲染包的红旗行 / 公告 llm_required 命中,不在包里再走下列读口):公告 24h(`search_announcement` 关键词:立案 / 留置 / 失联 / 辞职 / 减持 / 重组终止)· 快讯(`get_cls_telegraph`)· 实控人与质押(`get_actual_controller` / `get_share_pledge_status` / `query_share_pledge`)· 高管与股东增减持(`get_insider_trades` / `query_holder_trade`)· 财务异常(`query_financial_statements`:应收增速 > 2× 收入 · 经营现金流持续负)· 流动性(成交额分位)。
3. **分档**:🟢 / 🟡 / 🔴 / ⚫ 四档,每档写出触发的类与数据;治理 4 类按表逐项,命中的引用具体读数与工具。
4. **大宗**(skill-94 · 机构专用接盘在博弈表里有三处用途:60 日大宗机构接盘价进**强手成本带**〔DEC-261 ②〕· 20 日大宗机构接盘是**建仓签名第六条**〔DEC-263 E2〕· 市场级大宗机构接盘占比是四分法「机构主导」一格〔DEC-261 D1〕;深页「博弈」行先读):`get_block_trade_history(days=90)` 取折溢价、金额、买卖方营业部;折溢价用小数(−0.08 = 折价 8%);接盘方「机构专用」= 机构席位;与 `query_lhb_list` / `query_individual_capital_flow` 三源交叉。
5. **同周回购组合**:回购公告与大股东减持 / 大宗接盘同期出现时,判「回购承接减持」为中性偏空,不按「回购 = 看好」读。
6. **输出**:kill 证据(`thesis_falsified` / 红旗 hard 类)与 `risk_flags` 分开列;历史对照 `query_decisions(stock_code, days_back=730)`;反方写「什么证据出现就把警示归零」。

## 输出结构

```
## 治理风险扫描 · <日期> · 对象 <持仓 / 候选 / 单票>
- 警示档:🟢 / 🟡 / 🔴 / ⚫ + 触发类(地缘 / 政策 / 造假 / 流动性 / 单股)
- 治理 4 类逐项:涉案留置 · 质押 / 平仓线 · 造假 / 立案 / ST · 重组 / 事故 / 暴雷(每项:命中 / 未命中 + 读数 + 工具)
- 大宗:近 90 天笔数 · 平均折溢价 · 接盘方结构 · 后 5 日 · 三源交叉结论(承接 / 出货 / 中性)
- 进裁决庭:kill 证据(列哪一类 · 附公告号 / 数据)· risk_flags(不否决只提示)
- 反方与证伪:什么公告 / 数据出现就归零(一句可判 · 带数字 · 内容门 DEC-287 E-2)
```

每条证据带来源标签(MCP 工具 @ 时点 / 公告号 / WebSearch 日期);案例只引本文 A–F 与 KB `manipulation-patterns`,不凭训练数据编「某某公司当年」。

## 常见错法(为什么这样规定)

- **把未核实的历史数当规律引**:「2018 年高质押个股平均跌 −65%」「立案后平均跌 −45%」都没有可复核样本(reference 已标待证);现查该票的质押率 / 平仓线距离 / 公告后走势,别引这两个数。
- **把 skill-94 的「后 5 日 +3-5%」当回测结论**:PG `block_trade_history` 只有 2026-04-20 起的样本,分桶实测见 reference;数字随样本变,引用时带 n 与窗口。
- **给治理黑天鹅留底仓 / 抄底**:资格性风险不是价格波动,持仓法庭出终态;本 skill 不写「挂跌停板卖」这类执行动作(那是预案腿与 spec 的事)。
- **回购公告 = 看好**:同期有大股东减持或普通营业部接盘的大宗,回购只是承接工具。
- **折溢价单位混淆**:`premium_rate` 是小数,−0.12 才是折价 12%;写档位时按小数比。
- **用一票否决杀早期信号**:YELLOW 级瑕疵(高管减持 <10% / 质押 <50% / 子公司停产)是警示 + 严格止损,写成读数,不当成不买的理由。

## 评测

`evals/evals.json` 4 个场景(立案公告 · 高质押 · 大宗折价出货 · 回购承接减持);触发评测集在 `backups/skills_global/_eval_workspace/governance-risk-comprehensive/trigger_eval.json`(不随包)。
