"""0317 · expand:新表 `line_leader_ruling`(研判场裁「这条线的市场风向标是谁」)+ `mechanical_precheck_daily.scope` 放 `line_premise`(DEC-311 · 2026-10-28)

## 病

10-28 机器人线 09:31 ~ 10:30 被冻:R3 判断板用的龙头是机器按「板高 → 首封」选的 603528(一字 4 板),而研判场 10-27 夜终稿写着
「钱从高位一字板 603028 / 603528 迁向换手板 000678 与首板电机票」—— 判断层看对了,机器字段改不了。龙头身份是判断,不该由机器单定。

## 表

`line_leader_ruling`:一条线一个数据日一行(`(trade_date, cluster_key, source_task)` 唯一 · 再裁 = 覆盖)。
- `leader_code` = 裁定的龙头(必须是当天归这条线的涨停票 · 板数在线内最高一档 · 写口核)· `machine_leader_code` = 裁时机器选的那只(留痕)
- `segments` = 研判场点名的主导环节 [{name, codes[]}](庭交作战计划时机器核梯队覆盖 · 可空)
- `evidence` ≥1 条带来源标 · `falsifier` ≥6 字
写方 = MCP `record_line_leader`(研判场市场主线席 · 夜里 · 盘中不许改底线输入 DEC-283 K3);
读方 = `direction_phase_leg_guard.line_leaders`(R3 夜判 + 次日快核同一个函数)· `battle_plan` 梯队覆盖核 · 前提复盘。

`mechanical_precheck_daily.scope` 新增 `line_premise`(收盘后前提复盘 `line_premise_review` 写 · 庭必答队列读)。
`battle_plan_daily.premise_answers`(jsonb · 默认 `[]`)= 庭对当晚被推翻的线前提逐条的回答 [{item_key, answer, why}]
(写口 `record_battle_plan` 核「每条 hit 都答了」· 必答队列 `line_premise_unanswered` 按它判已办)。

expand-only(铁律 35)。

Revision ID: 0317
Revises: 0316
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0317"
down_revision: str | Sequence[str] | None = "0316"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "line_leader_ruling"
_SCOPES_OLD = ("sentinel_am", "kill_evening", "verdict_falsifier", "sellside_abandon")
_SCOPES_NEW = (*_SCOPES_OLD, "line_premise")


def _scope_check(scopes: tuple[str, ...]) -> str:
    return "scope IN (" + ",".join(f"'{s}'" for s in scopes) + ")"


def _scope_constraint_names() -> list[str]:
    """表上现有的 scope CHECK 约束名(正常只有 0283 的 `ck_mprecheck_scope` 一条)."""
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT conname FROM pg_constraint WHERE conrelid = 'mechanical_precheck_daily'::regclass "
            "AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%scope%'"
        )
    ).fetchall()
    return [str(r[0]) for r in rows]


def _set_scope(scopes: tuple[str, ...]) -> None:
    """🔴 约束名照 0283 `_set_scope` 用 `ck_mprecheck_scope` —— 0283 / 0282 的 downgrade 按这个名字 drop,改名会打断降级链."""
    for name in _scope_constraint_names():
        op.drop_constraint(name, "mechanical_precheck_daily", type_="check")
    op.create_check_constraint(
        "ck_mprecheck_scope", "mechanical_precheck_daily", _scope_check(scopes)
    )


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trade_date", sa.Date(), nullable=False, comment="裁的是哪个数据日的线龙头"),
        sa.Column("cluster_key", sa.Text(), nullable=False),
        sa.Column("cluster_id", sa.BigInteger(), nullable=True),
        sa.Column("cluster_name", sa.Text(), nullable=True),
        sa.Column("leader_code", sa.Text(), nullable=False, comment="裁定龙头(当天归本线的涨停票)"),
        sa.Column("machine_leader_code", sa.Text(), nullable=True, comment="裁时机器选的龙头"),
        sa.Column(
            "segments",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="研判场点名的主导环节 [{name, codes[]}]",
        ),
        sa.Column("evidence", sa.dialects.postgresql.JSONB(), nullable=False),
        sa.Column("falsifier", sa.Text(), nullable=False),
        sa.Column("source_task", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint(
            "trade_date", "cluster_key", "source_task", name="uq_line_leader_ruling"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(evidence) = 'array' AND jsonb_array_length(evidence) >= 1",
            name="ck_llr_evidence_nonempty",
        ),
        sa.CheckConstraint("jsonb_typeof(segments) = 'array'", name="ck_llr_segments_array"),
        sa.CheckConstraint("length(falsifier) >= 6", name="ck_llr_falsifier"),
    )
    op.create_index("ix_line_leader_ruling_date", _TABLE, ["trade_date"])
    op.execute(
        f"COMMENT ON TABLE {_TABLE} IS "
        "'DEC-311 · 研判场裁「这条线的市场风向标是谁」· 一条线一个数据日一行 · R3 判断板读它(没裁 = 机器归属龙头)· "
        "写方 MCP record_line_leader · 读方 direction_phase_leg_guard.line_leaders / battle_plan 梯队覆盖核 / line_premise_review'"
    )
    op.add_column(
        "battle_plan_daily",
        sa.Column(
            "premise_answers",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="DEC-311 ④ 庭对被推翻的线前提逐条的回答 [{item_key, answer: hold|revise|drop, why}]",
        ),
    )
    _set_scope(_SCOPES_NEW)


def downgrade() -> None:
    op.drop_column("battle_plan_daily", "premise_answers")
    op.execute("DELETE FROM mechanical_precheck_daily WHERE scope = 'line_premise'")
    _set_scope(_SCOPES_OLD)
    op.drop_index("ix_line_leader_ruling_date", table_name=_TABLE)
    op.drop_table(_TABLE)
