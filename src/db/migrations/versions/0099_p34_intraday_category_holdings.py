"""2026-07-19 修复批3 · ck_intraday_category CHECK 扩 'holdings'(P3-4 前置 · DEC-166)

Revision ID: 0099
Revises: 0098
Create Date: 2026-07-19

⚠️ 背景(P3-4 · FULL-ISSUE-REPORT-2026-07-19):record_intraday_analysis 的 category
   写读不一致('holdings' 被 pydantic 拒)。批3 已补 pydantic 枚举,但施工亲核发现
   0010 的 DB CHECK 也不含 'holdings'——只改枚举不扩 CHECK 会把「干净的 validation
   拒收」恶化成 PG CheckViolation。本 migration = 批3 app 重启的硬前置(施工回报#1)。

## 铁律 33 不适用:改 CHECK 非加列 · view 列定义不受影响。
## 铁律 35:纯 expand(放宽约束 · 旧值全兼容 · 无 contract 段)。
"""

from __future__ import annotations

from alembic import op

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None

_OLD = (
    "category IN ('auction','open','theme','capital_flow','limit_up',"
    "'anomaly','lhb','endgame','news','research','overseas','summary')"
)
_NEW = (
    "category IN ('auction','open','theme','capital_flow','limit_up',"
    "'anomaly','lhb','endgame','news','research','overseas','summary','holdings')"
)


def upgrade() -> None:
    op.execute("ALTER TABLE intraday_analysis DROP CONSTRAINT IF EXISTS ck_intraday_category")
    op.execute(f"ALTER TABLE intraday_analysis ADD CONSTRAINT ck_intraday_category CHECK ({_NEW})")


def downgrade() -> None:
    op.execute("ALTER TABLE intraday_analysis DROP CONSTRAINT IF EXISTS ck_intraday_category")
    op.execute(f"ALTER TABLE intraday_analysis ADD CONSTRAINT ck_intraday_category CHECK ({_OLD})")
