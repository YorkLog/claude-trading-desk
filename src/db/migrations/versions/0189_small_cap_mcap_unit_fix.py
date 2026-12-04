"""0189 · `ifind_small_cap_ranking_daily.market_cap_yi` 历史单位转正(元 → 亿元)

## 病

列名叫 `market_cap_yi`(亿元),而 `ths_market_value_stock` 返的是**元** ——
差 **1e8**。实测中位 **6,309,433,843**:一只 63 亿的票被记成 63 亿「亿元」。

配置侧已于 2026-08-30 加 `unit_conversions: {market_cap_yi: 1e-8}`(DEC-076 P9 现成设施),
**新写的行从此是亿元**;本迁移把**历史 339,807 行**转正,否则同一列两种单位共存 ——
那比全错更坏(任何按它排序/筛选的读方都会得到一个看起来正常、实际错乱的结果)。

## 判据为什么用 `> 1e6` 而不是「全表乘」

**必须幂等**:今天(2026-08-30)那批已经是亿元了,全表乘会把它们再除一次。
两种单位的值域**不重叠**,可以干净分开:
- 亿元档:实测 max **41,332**(4.13 万亿 ÷ 1e8)
- 元档:实测 min **24,060,780**
⇒ `> 1e6` 落在中间的空隙里,且重跑本迁移不会二次转换(转完的值 < 1e6)。

🔴 **这条判据本身要留在注释里** —— 下一个人看到「为什么不是全表乘」时,
答案得在现场,而不是靠他重新推一遍(铁律 36.1 禁删清单第 3 类:唯一一处写明的口径)。

Revision ID: 0189
Revises: 0188
"""

from __future__ import annotations

from alembic import op

revision = "0189"
down_revision = "0188"
branch_labels = None
depends_on = None

#: 两种单位值域之间的空隙 —— 亿元档 max 41,332 · 元档 min 24,060,780
_UNIT_SPLIT = 1e6


def upgrade() -> None:
    op.execute(
        f"UPDATE ifind_small_cap_ranking_daily SET market_cap_yi = market_cap_yi / 100000000"
        f" WHERE market_cap_yi > {_UNIT_SPLIT:.0f}"
    )
    op.execute(
        "COMMENT ON COLUMN ifind_small_cap_ranking_daily.market_cap_yi IS "
        "$c$总市值 · 单位**亿元**。⚠️ 上游 ths_market_value_stock 返的是**元**,"
        "由 ifind_field_mapping.yaml 的 unit_conversions 在写入时 x1e-8 转换;"
        "2026-08-30 之前的历史行由 0189 一次性转正(判据 >1e6,两种单位值域不重叠)。$c$"
    )
    # 主表那张 code 格式非标准,顺手把结论写死在 schema 上(别再查一遍)
    op.execute(
        "COMMENT ON TABLE small_cap_ranking_daily IS "
        "$c$⚠️ 本表 `code` 用 **交易所前缀格式**(sh600030 / bj920000),"
        "与全系统标准(6 位纯数字:stocks / daily_quotes / holdings / redflag_daily / "
        "shortlist_daily)**不一致** —— 实测与 stocks 的 JOIN 命中 **0 / 204,607**。"
        "⇒ 本表数据结构上是孤岛。2026-08-30 起读方改走 ifind_small_cap_ranking_daily"
        "(code 100 pct 可 JOIN · turnover/mcap/pe/pb 齐全 · 日期范围更长)。"
        "🔴 别把两张表合并:code 格式不同 + market_cap_yi 单位不同(本表亿元 / 镜像原始为元),"
        "合并必毁数据 —— 与 2026-08-30 拦下的 etf_fund_daily 是同一个形。$c$"
    )


def downgrade() -> None:
    op.execute(
        f"UPDATE ifind_small_cap_ranking_daily SET market_cap_yi = market_cap_yi * 100000000"
        f" WHERE market_cap_yi <= {_UNIT_SPLIT:.0f}"
    )
    op.execute("COMMENT ON COLUMN ifind_small_cap_ranking_daily.market_cap_yi IS NULL")
    op.execute("COMMENT ON TABLE small_cap_ranking_daily IS NULL")
