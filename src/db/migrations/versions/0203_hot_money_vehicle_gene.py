"""0203 · `t1_gene_daily` 加游资载体四维 —— 「谁适合被游资拉板」的事实面

## 病:我们用一个覆盖率 6.5% 的透镜,去看一个覆盖率 100% 的机会面

排序键 RR 的目标锚来自**行业 forward PE × 共识 EPS**,而共识 EPS 的覆盖率
按市值严格单调:`<30亿 0.5%` → `>3000亿 51.1%`(现查 2026-08-31,全市场 5,547 只)。
⇒ F0 表 119 行里 **66 行缺 target 锚(55%)**,而缺 ATR20 的 **0 行**。
小市值票不是「数据缺」,是**我们只用了那个恰好缺它们的数据**。

而用户要的那类票(游资打板载体)的判据,数据是**全市场 100% 覆盖**的:
筹码 5,547/5,547 · 流通市值 5,547/5,547 · 涨停史 75,822 行 · 龙虎榜 1,807 票。
`<50亿` 那 2,323 只里 **半年内涨停过 1,001 只(43%)**,平均流通市值 **26 亿**
—— 一两个亿确实能封板。

## 为什么扩 `t1_gene_daily` 而不是新建表(铁律 36.3 复用不重造)

它**已经是全市场 5,551 票的基因表**,已含 mcap / turnover / chip_range /
winner_rate / holders_chg / theme_keys —— 五条画像里它已经覆盖了「筹码干净」
与「题材」的一半。本迁移只补它缺的那四维,**不新建表、不新建 job**。
🔴 本表的原则原样继承:**只放事实不算总分,分是判断归庭**(0162 docstring 原文)。

## 四列的口径(写进列注释,不是只写在这里)

- `circ_mv_yi` **流通**市值(亿)· 与既有 `mcap_yi`(总市值)并列 ——
  封板成本取决于流通盘不是总股本,两者对小票差异极大(实测 <50亿 档
  总市值均值 ~31 亿 vs 流通均值 **26 亿**,而 >500亿 档是 1443 亿)。
- `seal_cost_yi` **实测**封板成本(亿)= 近 20 个交易日该票涨停日的 `fd_amount` 中位数
  —— 游资**真金白银封进去多少**,不是估算。无涨停史 ⇒ NULL(**不猜**:
  「没被拉过板」与「拉板要花多少钱」是两件事,给估算值会让它们看起来一样)。
- `overhead_supply_pct` 上方套牢筹码占比(%)· 用 `chip_distribution_daily` 的
  cost_5/15/50/85/95 五分位对现价做**分段线性插值**取分位 ⇒ 上方占比 = 100 − 分位。
  越小 = 上方压力越轻。⚠️ 分位插值只在五个锚点间有效,现价越过 cost_95 ⇒ 0(无套牢),
  低于 cost_5 ⇒ 100(全套牢),这是端点不是外推。
- `hot_money_gene` jsonb 游资拉板基因(**全部为半年窗口内的客观记录,零判断**):
  `{limit_n, max_boards, first_seal_hhmm_median, open_times_median, lhb_n, hot_money_seats}`

## 🔴 三态诚实(数据缺位 C 折中分级)

四列**全部 nullable 且不给默认值**。`seal_cost_yi=NULL` 读作「本票半年内没被拉过板」,
不是「封板成本为 0」;`hot_money_gene` 无记录时写 `{}` 而非 NULL —— 前者是
「查过没有」,后者是「没查」,这两件事在本项目里已经被混淆过多次(三态铁规)。

DEC-208 · 2026-08-31用户拍板
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0203"
down_revision = "0202"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "t1_gene_daily",
        sa.Column(
            "circ_mv_yi",
            sa.Numeric(14, 2),
            nullable=True,
            comment="流通市值(亿)· 与 mcap_yi(总市值)并列 —— 封板成本取决于流通盘",
        ),
    )
    op.add_column(
        "t1_gene_daily",
        sa.Column(
            "seal_cost_yi",
            sa.Numeric(14, 3),
            nullable=True,
            comment=(
                "实测封板成本(亿)= 近 20 交易日涨停日 limit_list_daily.fd_amount 中位。"
                "NULL = 半年内没被拉过板(不是 0 · 不猜)"
            ),
        ),
    )
    op.add_column(
        "t1_gene_daily",
        sa.Column(
            "overhead_supply_pct",
            sa.Numeric(6, 2),
            nullable=True,
            comment=(
                "上方套牢筹码占比(%)= 100 − 现价在 chip cost_5/15/50/85/95 五分位插值上的分位。"
                "越小上方压力越轻。越过 cost_95 ⇒ 0;低于 cost_5 ⇒ 100(端点非外推)"
            ),
        ),
    )
    op.add_column(
        "t1_gene_daily",
        sa.Column(
            "hot_money_gene",
            sa.dialects.postgresql.JSONB,
            nullable=True,
            comment=(
                "游资拉板基因(半年窗 · 客观记录零判断):"
                "{limit_n, max_boards, first_seal_hhmm_median, open_times_median, "
                "lhb_n, hot_money_seats}。查过无记录 = {} · 没查 = NULL(三态)"
            ),
        ),
    )
    # 研判场每晚按 active 主线的同概念成员批量读这四列 ⇒ 走 (trade_date, code) 主键即可,
    # 不加新索引(表已有 PK,全表当日行 ~5,500 顺序扫比索引快)。


def downgrade() -> None:
    op.drop_column("t1_gene_daily", "hot_money_gene")
    op.drop_column("t1_gene_daily", "overhead_supply_pct")
    op.drop_column("t1_gene_daily", "seal_cost_yi")
    op.drop_column("t1_gene_daily", "circ_mv_yi")
