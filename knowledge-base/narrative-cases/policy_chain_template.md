# 政策事件链模板(R8 · v1)

> ⚠️ **v1 临时**(2026-05-02 ship · 训练数据 + 主方案钦定)
> ⚠️ 后续:Skill 42 实用决策档案校准 → v2

## 政策事件链 5 步

```
Step 1 · 政策出台(T0)
  → 30 分钟内 alpha 最大(L9 黄金窗口期)
  → Skill 77 (macro-events-cn) + Skill 38 (opportunity) 联动

Step 2 · 直接受益板块识别(T0+30min)
  → 政策受益清单 → 题材成分股 (stocks_themes 表 query)
  → Skill 12 (theme-rotation) + Skill 9 (theme-lifecycle)

Step 3 · 龙头筛选(T0-T+1)
  → 龙虎榜入榜 + 大单净流入 + 板块联动强度
  → Skill 10 (leader-track) + Skill 11 (lhb-decode) + Skill 21 (limit-up)

Step 4 · 跟随板块识别(T+1-T+3)
  → 二阶 / 三阶受益 (上下游 / 概念关联)
  → Skill 71 (industry-gap) + 知识库 industries/

Step 5 · 高潮 + 退出节奏(T+7-T+30)
  → Skill 9 高潮 / 分歧 / 瓦解判定
  → Skill 59 (sell-eval) + Skill 62 (anti-greed)
```

## 历史案例对照(policy-cases/)

| 政策 | T0 | T+1 龙头 | T+7 跟随 | 退出 |
|---|---|---|---|---|
| 雄安(2017-04-01)| 4-1 一字板 | 冀东装备 / 韩建河山(15 个一字板)| 河北建设 / 路桥 | 4 月底 |
| 双碳(2020-09-22)| 隆基 / 通威 | 宁德 / 比亚迪 | 锂矿 / 钴矿 | 持续(2 年级)|
| 新质生产力(2024-03)| 铖昌 / 中信海直 | 商业航天链 | 低空经济 | 持续 |

## 反偷懒五件套引用

- **明确判断**:政策受益强度 0-10
- **置信度**:1-10
- **理由 ≥1 条**:每条同一行标 [KB:policy-cases/<key>.md]
- **证伪条件**:政策反转 / 落地不及预期
- ⭐ **Citations**:[KB:policy-cases/] + [KB:narrative-cases/] + [MCP:macro 实时] + [WebSearch:近 30 天政策原文]

## 元数据

- 模板版本:v1(2026-05-02)
- R8 钦定

## 2026-09-06 核(DEC-218 KB 体检 第 1 批 · 用户拍板缩减 · v1 模板处置)

- **处置**:本文是 2026-05-02 用训练数据 + 模板写的 v1 占位件,**不重写**(用户 2026-09-06 拍板:重写要联网查历史,换来的东西没有消费方真在用)。
- **消费方约定**:`theme-comprehensive` / `macro-info-comprehensive` / `sentiment-style-comprehensive` 只引**标题、年份、题材 / 政策名与龙头名**作历史对照;「最大涨幅 / 生命周期分期 / T0 30 分钟 alpha」等数字**一律不引**,要数字走 `daily_quotes`(2024 起)或 akshare 新浪日线现算。
- **数据可复核度**:不可复核(待证)—— 全文无 PG 表源、无联网出处。
