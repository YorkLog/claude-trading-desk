# 真涨停 vs 假涨停识别(KB · 🔴 P0)

> 主调用 Skill:limit-move-comprehensive(skill-21 / skill-22 / skill-100)· microstructure-comprehensive(集合竞价撤单率)· devil-bias-comprehensive(反方)
> 核心来源:证监会罚单(何某某 / 唐汉博)+ 用户真决策(拉萨天团)

## 5 维度判别 hard-code

| 维度 | 真涨停 | 假涨停 |
|---|---|---|
| **1. 撤单率** | < 30% | > 70%(主力虚挂) |
| **2. 时点** | 9:30-9:35 早盘秒板 / 14:50-15:00 尾盘真打 | 9:25 集合竞价虚挂 / 盘中拉高 |
| **3. 量能** | > 历史 30d 均值 +50% | < 历史 30d 均值 60%(惜售失败) |
| **4. 封单结构** | 单笔 100w+ × 多 / 头部坚定 | 单笔 < 10w × 多 / 散单堆积 |
| **5. T+1 表现** | 高开 +3-5% / 强势 | 低开 -3-5% / 立即砸 |

## 真案例清单

### ✅ 核心
- [何某儒「封涨停」操纵案](case-he-xx-2024.md) · 证监会 2025-05 罚没 2.94 亿(联网核)· 「撤单率 80%+」手法描述待证
- [拉萨天团](case-lasa-2024.md) · 2026-06 ~ 09 PG:现身即出口读数(净买后 t1 起全负)
- [唐汉博操纵案](case-tang-hanbo.md) · 2017 两案罚没逾 12 亿 · 集合竞价虚挂 + 早盘急拉

### ⚠️ 数字纠正后用
- 暂无

### ❌ 不允许引用
- "腾茂科技 2025 +115% 出货"(❌ Agent 编造 · 删)

## 跟 Skill 联动

- limit-move-comprehensive / skill-21:涨停时点 + 封单结构 + 量能
- microstructure-comprehensive:撤单率监测(9:15-9:25)
- devil-bias-comprehensive:撤单率 >70% 时质询「这是真封板吗」;锚定偏见识别(锚定「涨停一定真」)。减仓要 `evidence_tag`,不在本库。

## 2026-09-05 核

- 5 维表第 5 行「T+1 表现:真涨停高开 +3-5% / 假涨停低开 −3-5%」PG 对照(`limit_list_daily × daily_quotes` 2024-01 ~ 2026-08):封成比 >10 的涨停次日 gap 中位 +10%(n=204),封成比 <0.5(n=38,735)+1.1%;开板 ≥4 次的涨停 T+1 跌停率 6.0% vs 开板 0 次 1.5%。撤单率(第 1 行)EOD 表无字段,只能盘中 `get_auction_cancel_rate` 现查,阈值 30% / 70% **待证**。
- 三个案例的数字已按证监会公告联网核(见各文件末「补」段);「腾茂科技」禁引不变。
- **消费方**:`limit-move-comprehensive`(skill-21 真涨停 vs 诱多 · skill-67 / skill-100 签名)· `microstructure-comprehensive`(撤单率)· `hot-money-comprehensive`(拉萨案例)。
