"""DEC-176 §6 · `intraday_bars_daily` 日内 K 线归档(做T 校准的唯一可能前提)

Revision ID: 0124
Revises: 0123
Create Date: 2026-08-11

⚠️ DEC-176 钦定(2026-08-11 · 用户当场拍板)· 重大变更需当场拍板
   施工权威 = docs/decisions/DEC-176-t-direction-reversal-2026-08-11.md §6

## 为什么必须现在建(有时间价值 · 晚一天少一天)

做T 的期望值有一半住在**日内路径顺序**里(最高价与最低价谁先出现)。
`daily_quotes` 求不出这一半 ⇒ 2026-08-11 的实证只能给出「收盘平仓」这个**下界**:
倒T 悲观界 −30bp / 乐观界 +190bp,**225bp 的灰区比任何信号都大**。

而🔴 **原 docstring「过去两年不可回补」= 错(2026-08-11 当日订正)**:那测的是**免费源**
(`get_stock_intraday` → AKShare/东财 ≈ 只服务 1~3 个月),而系统有**正式版付费 tushare**:
真测 `pro.stk_mins(freq='1min')` 取到 2025-03-14 **241 行**(17 个月前)⇒ 历史可回补。
本表仍然该有 —— 它是**日常增量的免配额通道**(tushare 限 1 次/分钟,不适合日常供血);
历史回补是另一件事,走一次性 backfill。

## 范围(刻意小)

只存**可执行面**:active holdings + 有 armed 台账腿的 code(约 3~20 只)。
1min × 240 根 ≈ 2,400~5,000 行/天。
⚠️ 扩到全部同类票(约 1,500 只 / 36 万行/天)是**另一个决定**(2026-08-11 未选),
不要顺手放大范围 —— 那需要单独评估反爬与存储。

## 安全性

纯新建表,零存量影响;无 view 依赖 ⇒ 不触发铁律 33 的 refresh view 义务。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0124"
down_revision = "0123"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intraday_bars_daily",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column(
            "granularity",
            sa.Text(),
            nullable=False,
            comment="1min/5min/15min/30min/60min · 实际取到的粒度(降级会如实记)",
        ),
        sa.Column("bar_time", sa.Time(), nullable=False, comment="该 K 线的收盘时刻(北京)"),
        sa.Column("open", sa.Numeric(14, 4), nullable=False),
        sa.Column("high", sa.Numeric(14, 4), nullable=False),
        sa.Column("low", sa.Numeric(14, 4), nullable=False),
        sa.Column("close", sa.Numeric(14, 4), nullable=False),
        sa.Column("volume", sa.BigInteger(), nullable=True),
        sa.Column("amount", sa.Numeric(20, 2), nullable=True),
        sa.Column("source", sa.Text(), nullable=True, comment="em/sina/mootdx · 降级留痕"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint(
            "code", "trade_date", "granularity", "bar_time", name="pk_intraday_bars_daily"
        ),
        comment="DEC-176 §6 · 日内 K 线归档 · 做T 路径顺序校准数据源(日常免配额增量;历史回补走 tushare stk_mins)",
    )
    # 研究侧最常用的切法:按日取全票(横截面)· 按票取长序列(时序)
    op.create_index(
        "idx_intraday_bars_date_gran",
        "intraday_bars_daily",
        ["trade_date", "granularity"],
    )


def downgrade() -> None:
    op.drop_index("idx_intraday_bars_date_gran", table_name="intraday_bars_daily")
    op.drop_table("intraday_bars_daily")
