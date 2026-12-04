"""0274 · expand:W6 做T 卡收敛 —— `shadow_t_signals.regime` 列 + `shadow_t_regime_daily`(沪深 300 十点市场势 · D10 · DEC-249 · 2026-09-26)

## 为什么(PLAN-2026-09-25 §2.A W6 = 决策链 D10 · 数据层拍板 8(略))

`RESULT-2026-09-24-intraday-path-structure.md`:T1(弱势日早盘冲高 ≥1.5% ⇒ 10:02 卖 · 14:55 接回)+40.6bp t 7.6(n 2,892);
T2(中性日早盘急跌 ≥1.5% ⇒ 10:02 买 · 14:55 卖底仓)+27.1bp t 11.0(n 14,765);D 腿三档皆正。
`RESULT-2026-09-24-t-regime-index-choice.md`:闸用**沪深 300 一个指数**对全部板块最好(板块自适应更差)。
⇒ 现役影子做T 卡加「沪深 300 十点市场势」一维(±0.5% 三档 · 与 `entry_band.TONE_PCT` 同口径):
弱势日放行卖出侧(S 回合 + 新 T1)· 中性日放行接回侧(新 T2)· 强势日只放炸板腿 D;记分账加 `regime` 列。

## 本迁移(expand-only · 铁律 35)

1. `shadow_t_signals` 加 `regime text NULL`(信号落库那一刻的市场势 · 十点前 / 取不到 = NULL 如实)—— 现查无视图引用该表(铁律 33 不触发)。
2. 新表 `shadow_t_regime_daily`(一日一行 · PK trade_date):`hs300_pct_1000`(十点沪深 300 涨跌 · 百分点)· `regime`(strong / neutral / weak)· `captured_at`;
   由 `intraday_readings_job` 10:00 起首次 fire 时 `shadow_t.ensure_regime` 写(取不到当轮不写 · 下轮再试)。

Revision ID: 0274
Revises: 0273
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0274"
down_revision: str | Sequence[str] | None = "0273"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "shadow_t_signals",
        sa.Column(
            "regime",
            sa.Text(),
            nullable=True,
            comment="W6 · 信号落库那一刻的沪深 300 十点市场势(strong / neutral / weak · 十点前 / 取不到 = NULL)",
        ),
    )
    op.create_table(
        "shadow_t_regime_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column(
            "hs300_pct_1000", sa.Numeric(8, 3), nullable=True, comment="十点沪深 300 涨跌(百分点)"
        ),
        sa.Column(
            "regime",
            sa.Text(),
            nullable=False,
            comment="strong / neutral / weak(entry_band.tone_of · ±TONE_PCT)",
        ),
        sa.Column("captured_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", name="pk_shadow_t_regime_daily"),
    )
    op.execute(
        "COMMENT ON TABLE shadow_t_regime_daily IS "
        "'W6 D10 拍板 8 · 沪深 300 十点市场势(一日一行 · 10:00 起首次 fire 写 · 与 entry_band.TONE_PCT ±0.5 同口径)· "
        "弱势 ⇒ 放行 S 回合 + T1 · 中性 ⇒ 放行 T2 · 强势 ⇒ 只放炸板腿 D · 读方 = shadow_t.evaluate / review_shadow_t'"
    )


def downgrade() -> None:
    op.drop_table("shadow_t_regime_daily")
    op.drop_column("shadow_t_signals", "regime")
