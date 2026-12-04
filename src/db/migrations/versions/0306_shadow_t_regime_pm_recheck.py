"""shadow_t_regime_daily 加午后复判三列(pending_work #919 · 2026-10-14)

10-13 实证:影子做T 市场势只在 10:00 定一次(沪深 300 N ⇒ weak),13:20 沪深 300 已 N,
下午的做T 方向提示仍按弱势日给(弱势日「冲高先卖」与中性日「急跌先买」方向相反)。
⇒ 13:20(`shadow_t.REGIME_RECHECK_T`)再取一次沪深 300 复判;翻转 ⇒ 午后按新势、推一张更正卡。

纯 expand(只加可空列 · 铁律 35):旧代码不读不写这三列,迁移先上不会让运行中的旧进程出错。
本表无视图引用(铁律 33 不涉)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0306"
down_revision = "0305"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shadow_t_regime_daily",
        sa.Column(
            "hs300_pct_pm",
            sa.Numeric(8, 3),
            nullable=True,
            comment="午后复判时点(shadow_t.REGIME_RECHECK_T · 13 点 20)沪深 300 涨跌(百分点)· #919",
        ),
    )
    op.add_column(
        "shadow_t_regime_daily",
        sa.Column(
            "regime_pm",
            sa.Text(),
            nullable=True,
            comment="午后复判市场势(strong / neutral / weak · 与十点同一把尺 entry_band.tone_of)· 有值 ⇒ 午后以它为准 · #919",
        ),
    )
    op.add_column(
        "shadow_t_regime_daily",
        sa.Column(
            "captured_pm_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
            comment="午后复判写入时刻 · #919",
        ),
    )


def downgrade() -> None:
    op.drop_column("shadow_t_regime_daily", "captured_pm_at")
    op.drop_column("shadow_t_regime_daily", "regime_pm")
    op.drop_column("shadow_t_regime_daily", "hs300_pct_pm")
