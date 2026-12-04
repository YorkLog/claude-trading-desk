"""0287 · 主线簇昨停溢价「和全市场比 · 超出噪声才算」四列(DEC-272 · 量尺体检 #1 · 纯 expand · 铁律 35)

| 列 | 含义 |
|---|---|
| `premium_n` | 本簇昨停溢价的样本数(昨日簇内涨停 ∩ 今日有涨跌幅) |
| `market_premium` | 当日全市场昨停溢价(昨日全部涨停票今日涨跌幅等权均值 · %) |
| `market_premium_sd` | 同一批票今日涨跌幅的横截面标准差(%)—— 噪声尺 |
| `premium_negative_sig` | 簇溢价 − 全市场溢价 < −2 × sd / √n 且 n ≥ 5 ⇒ true(「昨停溢价转负」唯一的机械判定) |

为什么:9 月前 12 簇 19 次能核出 n 的 ebb / diverge 判定里 15 次 n ≤ 3、12 次 n = 1,按相对全市场 + 噪声检验 0/19 通过;
系统自己 09-29 的 120 日回测里「昨停溢价转负」命中簇 t5 +0.18%(CI [−1.13, +1.39])= 无信息,龙头断板 −2.54pp(CI 不含 0)。
写方 `market_mainline_daily`;读方 `direction_phase_leg_guard.cluster_distributing` · 证据包主线页 · 预裁行。无 view 引用本表 ⇒ 铁律 33 不适用。

Revision ID: 0287
Revises: 0286
Create Date: 2026-10-07
"""

from __future__ import annotations

from alembic import op

revision = "0287"
down_revision = "0286"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE market_mainline_daily "
        "ADD COLUMN IF NOT EXISTS premium_n integer, "
        "ADD COLUMN IF NOT EXISTS market_premium numeric, "
        "ADD COLUMN IF NOT EXISTS market_premium_sd numeric, "
        "ADD COLUMN IF NOT EXISTS premium_negative_sig boolean"
    )
    op.execute(
        "COMMENT ON COLUMN market_mainline_daily.premium_negative_sig IS "
        "'昨停溢价转负的机械判定(DEC-272)· 簇溢价 − 全市场溢价 < −2×sd/√n 且 n≥5 · 样本不足或不显著 = false · 算不出 = NULL'"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE market_mainline_daily DROP COLUMN IF EXISTS premium_negative_sig, "
        "DROP COLUMN IF EXISTS market_premium_sd, DROP COLUMN IF EXISTS market_premium, "
        "DROP COLUMN IF EXISTS premium_n"
    )
