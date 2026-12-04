"""期指基差日表 `index_futures_basis_daily`(`pending_work#192` 三条真欠账的第 ②③ 条)

## 为什么现在才建(前提刚刚才成立)

`#192` 登记的三条欠账里,前两条 2026-08-18 已解决:
① 期货腿一直在库(`futures_daily_archive` 主连 383 交易日);
② 现货腿 2026-08-18 回补齐(`benchmark_quotes`:000300 5,973 天 / 000016 5,495 /
   000905 5,252 / 000852 2,879)—— 真因是这四个指数**从来没进过 `BENCHMARK_INDICES` 注册表**。

剩下的第 ③ 条就是本迁移 + 配套 job。

## 🔴 为什么原始腿不写进本表,而是写进 `futures_daily_archive`

本表存的是**派生量**(basis / basis_pct / 年化贴水率),而逐合约日线是**原始行情** ——
`futures_daily_archive` 的 PK 正好是 `(symbol, trade_date)`,`IF2609` 这种合约码天然放得下。
分两层的好处很具体:换了年化口径(365 vs 252)只需重算本表,**不必重新拉 84 次网络**。

## 口径写死在列注释里(照抄前先读 `src/analytics/index_futures_basis.py` 模块头)

- `contract` = **近月合约**(到期日 ≥ 当日的最早那个),**不是主力合约**
  —— 主力在换月前后跳到下季,那正是 2026-08-17 实测里「换月假跳与真实贴水剧变分不开」的来源
- `annualized_pct` 在**到期日当天为 NULL**(days_to_expiry=0 ⇒ 分母 0 ⇒ 该量无定义)
  ⚠️ 读方不许把这个 NULL 当「缺数」补插值

Revision ID: 0157
Revises: 0156
Create Date: 2026-08-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0157"
down_revision = "0156"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "index_futures_basis_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("variety", sa.Text(), nullable=False, comment="IF/IH/IC/IM"),
        sa.Column(
            "contract",
            sa.Text(),
            nullable=False,
            comment="近月合约码(如 IF2609)· **不是主力合约** —— 主力换月会造假跳",
        ),
        sa.Column(
            "expiry_date", sa.Date(), nullable=False, comment="交割月第三个周五 · 遇非交易日顺延"
        ),
        sa.Column("days_to_expiry", sa.SmallInteger(), nullable=False, comment="日历天(非交易日)"),
        sa.Column(
            "spot_code", sa.Text(), nullable=False, comment="现货指数 code(benchmark_quotes)"
        ),
        sa.Column("spot_close", sa.Numeric(), nullable=False),
        sa.Column("futures_close", sa.Numeric(), nullable=False),
        sa.Column(
            "basis", sa.Numeric(), nullable=False, comment="期货 − 现货 · **负 = 贴水**(A 股常态)"
        ),
        sa.Column("basis_pct", sa.Numeric(), nullable=False, comment="basis / 现货 × 100"),
        sa.Column(
            "annualized_pct",
            sa.Numeric(),
            nullable=True,
            comment="basis_pct × 365 / days_to_expiry · **到期日当天为 NULL(该量无定义,不是缺数)**",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("trade_date", "variety"),
        comment="股指期货近月基差日表(DEC 无 · pending_work#192)· 口径见 src/analytics/index_futures_basis.py",
    )
    op.create_index(
        "ix_index_futures_basis_variety_date",
        "index_futures_basis_daily",
        ["variety", "trade_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_index_futures_basis_variety_date", table_name="index_futures_basis_daily")
    op.drop_table("index_futures_basis_daily")
