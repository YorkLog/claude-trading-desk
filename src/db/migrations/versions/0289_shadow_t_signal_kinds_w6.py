"""0289 · `shadow_t_signals.signal_kind` CHECK 补进 W6 四个时点腿(纯 expand · 铁律 35)

W6(DEC-249 · 2026-09-26)在 `src/fetch/shadow_t.py` 加了 T1 / T2 两条时点腿的四种信号
`t1_sell` / `t1_rebuy` / `t2_buy` / `t2_sell`,同批迁移 0274 只加了 `regime` 列,**没放宽 0225 的
`ck_shadow_t_signals_kind`**(仍只认 event_blowup / sell_high / rebuy_low / breakout_no_t)。

09-28 ~ 09-30 没有一只持仓在十点档满足 T1 / T2 条件,直到 2026-10-08 10:00 第一次真触发:
插入被 CHECK 拒 ⇒ 同一连接事务中止 ⇒ 同轮 `intraday_readings_job` 的读数表 / 入场带 / 方向资金温度
落账连带失败、整轮 job_fail(T1 / T2 开腿窗到 10:10 ⇒ 10:00 / 10:05 / 10:10 三轮都会挂)。

本迁移 = DROP + ADD 同名 CHECK,集合 = 旧四值 ∪ W6 四值(与 `shadow_t.SIGNAL_KINDS` 相等 · 单测钉)。
已有行全部仍满足新约束;无 view 引用本表(铁律 33 不涉及)。

Revision ID: 0289
Revises: 0288
Create Date: 2026-10-08
"""

from __future__ import annotations

from alembic import op

revision = "0289"
down_revision = "0288"
branch_labels = None
depends_on = None

#: 与 `src.fetch.shadow_t.SIGNAL_KINDS` 逐值相等(`tests/unit/fetch/test_shadow_t_kind_check.py` 钉)
KINDS_0289: tuple[str, ...] = (
    "event_blowup",
    "sell_high",
    "rebuy_low",
    "breakout_no_t",
    "t1_sell",
    "t1_rebuy",
    "t2_buy",
    "t2_sell",
)
_KINDS_0225: tuple[str, ...] = KINDS_0289[:4]


def _check(kinds: tuple[str, ...]) -> str:
    return "signal_kind IN (" + ", ".join(f"'{k}'" for k in kinds) + ")"


def upgrade() -> None:
    op.drop_constraint("ck_shadow_t_signals_kind", "shadow_t_signals", type_="check")
    op.create_check_constraint("ck_shadow_t_signals_kind", "shadow_t_signals", _check(KINDS_0289))


def downgrade() -> None:
    op.drop_constraint("ck_shadow_t_signals_kind", "shadow_t_signals", type_="check")
    op.create_check_constraint("ck_shadow_t_signals_kind", "shadow_t_signals", _check(_KINDS_0225))
