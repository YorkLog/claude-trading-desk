"""0284 · DEC-264 批 7 · 卡面与对账的 schema 面(纯 expand · 铁律 35)

| 项 | 改什么 | 为什么 |
|---|---|---|
| G2 ① 机会对账第二人群 | `opportunity_audit_daily` + `population text NOT NULL DEFAULT 'top_movers'`,主键 (trade_date, code) → (trade_date, code, population) | 第二人群 = 研究票 ∪ 候选面票 · 10 日 ≥ +10% ∧ 零腿(拍板 C-7);同一只票可同时是 top mover 与研究票,两行各算各的人群 |
| G3 盘中公告流 | `event_inbox` 类型闭集 + `announcement` | 事件哨兵补一路交易所盘中公告(iFinD `report_query` · 午间 / 盘中披露),盯词命中进箱、其余只印(A-5) |

Revision ID: 0284
Revises: 0283
Create Date: 2026-10-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0284"
down_revision = "0283"
branch_labels = None
depends_on = None

_EVENT_TYPES_OLD = (
    "position_move",
    "plan_move",
    "sector_spike",
    "cls_urgent",
    "policy_urgent",
    "realize_deadline",
    "plan_review",
    "bull_catalyst",
)
_EVENT_TYPES_NEW = (*_EVENT_TYPES_OLD, "announcement")

#: 机会对账人群闭集(`opportunity_audit_job.POPULATIONS` 镜像 · 单测钉)
POPULATIONS = ("top_movers", "research_face")


def _lst(vals: tuple[str, ...]) -> str:
    return ",".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.add_column(
        "opportunity_audit_daily",
        sa.Column(
            "population",
            sa.Text(),
            nullable=False,
            server_default="top_movers",
            comment="DEC-264 G2 · 人群 top_movers(10 日涨幅榜 · 原唯一人群)/ research_face(研究票 ∪ 候选面票 · 10 日 ≥ +10% · 零腿才算漏)",
        ),
    )
    op.execute(
        "ALTER TABLE opportunity_audit_daily DROP CONSTRAINT IF EXISTS pk_opportunity_audit_daily"
    )
    op.create_primary_key(
        "pk_opportunity_audit_daily",
        "opportunity_audit_daily",
        ["trade_date", "code", "population"],
    )
    op.create_check_constraint(
        "ck_opp_audit_population", "opportunity_audit_daily", f"population IN ({_lst(POPULATIONS)})"
    )
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_NEW)}))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM event_inbox WHERE event_type = 'announcement'")
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_OLD)}))"
    )
    op.execute("DELETE FROM opportunity_audit_daily WHERE population <> 'top_movers'")
    op.drop_constraint("ck_opp_audit_population", "opportunity_audit_daily", type_="check")
    op.execute(
        "ALTER TABLE opportunity_audit_daily DROP CONSTRAINT IF EXISTS pk_opportunity_audit_daily"
    )
    op.create_primary_key(
        "pk_opportunity_audit_daily", "opportunity_audit_daily", ["trade_date", "code"]
    )
    op.drop_column("opportunity_audit_daily", "population")
