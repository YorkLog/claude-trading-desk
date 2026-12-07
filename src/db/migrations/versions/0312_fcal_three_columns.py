"""0312 · 前瞻校准表三栏 —— `forward_calibration_daily` 加右尾列 `tail_pct` + 窗口闭集加近 60 日与同市况三档(2026-10-20 · 纯 expand · 铁律 35)

## 为什么

设计稿 `docs/audits/DESIGN-2026-10-20-selection-bias-and-momentum.md` M2(用户 10-20(略)·
15:3x 同意今晚跑本迁移):历史读数一律三栏 × 三样 —— **全期 · 最近 20~60 交易日 · 与当前市况同档** × **均值 · 中位 · 右尾**。
原表只有全期 / 近 20 日两窗、只有均值 / 中位 / 胜率,短线收益右偏(多数小亏、少数大赚)而右尾看不见;
不分市况的全期均值把强市与弱市的样本搅在一起。

## 改了什么

- 新列 `tail_pct`(numeric 6,2 · 可空):组内超额 > 10% 的样本占比(%)· 旧行为空
- `ck_fcal_window` 闭集 `full / recent20` ⇒ 加 `recent60`(最近 60 个已到期信号日)与 `regime_strong / regime_range / regime_weak`
  (信号日的「前 20 个交易日全市场等权累计涨跌」在样本期三分位里落哪档 · 每次重算只写与 calc 日同档的那一档)

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ 写 recent60 / regime_* 行被 CHECK 拒、tail_pct 列不存在 ⇒ 该维写失败(job 软失败可见);
迁移先跑而代码未上 ⇒ 新窗无人写、tail_pct 为空(读方照旧两栏)。无 view 依赖(铁律 33 不涉)。
⚠️ SQL 里不用 ASCII 冒号与百分号(SQLAlchemy text() 绑定参数 · psycopg 占位符)。

Revision ID: 0312
Revises: 0311
Create Date: 2026-10-20
"""

from __future__ import annotations

from alembic import op

revision = "0312"
down_revision = "0311"
branch_labels = None
depends_on = None

_NEW_WINDOWS = ("full", "recent20", "recent60", "regime_strong", "regime_range", "regime_weak")
_OLD_WINDOWS = ("full", "recent20")


def _check(windows: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{w}'" for w in windows)
    return f"ALTER TABLE forward_calibration_daily ADD CONSTRAINT ck_fcal_window CHECK (window_kind IN ({vals}))"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE forward_calibration_daily ADD COLUMN IF NOT EXISTS tail_pct numeric(6,2)"
    )
    op.execute(
        "COMMENT ON COLUMN forward_calibration_daily.tail_pct IS "
        "'组内超额大于 10％ 的样本占比(单位 ％)· 短线收益右偏 · 与均值 / 中位并排读 · 0312 前的行为空'"
    )
    op.execute("ALTER TABLE forward_calibration_daily DROP CONSTRAINT IF EXISTS ck_fcal_window")
    op.execute(_check(_NEW_WINDOWS))


def downgrade() -> None:
    op.execute(
        "DELETE FROM forward_calibration_daily WHERE window_kind NOT IN ('full', 'recent20')"
    )
    op.execute("ALTER TABLE forward_calibration_daily DROP CONSTRAINT IF EXISTS ck_fcal_window")
    op.execute(_check(_OLD_WINDOWS))
    op.execute("ALTER TABLE forward_calibration_daily DROP COLUMN IF EXISTS tail_pct")
