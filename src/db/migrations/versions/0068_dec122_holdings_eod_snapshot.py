"""DEC-122 批5-8 · 新建 holdings_eod_snapshot 持仓 EOD 快照表(2026-06-10 ship)

Revision ID: 0068
Revises: 0067
Create Date: 2026-06-10

⚠️ DEC-122 批5-8 钦定(2026-06-10 · 用户拍板③"净值快照表 = 建")
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-122-*.md + docs/FULL-ISSUE-REPORT-2026-06-10.md D1

## 设计(纯数据 · 零告警零拦截 · 仅为 6/30 期中 + 7/24 期末评估提供数据底座)

- 系统资金规模无关(哲学4)· holdings 无股数/金额列(position_size = 账户比例)→
  快照不算绝对 NAV · 算【敞口加权收益指数】时序:
  - positions JSONB:每持仓 {code, position_size, cost_price, close, unrealized_pnl_pct}
  - gross_exposure:Σ position_size(>1 = 杠杆侧写 · DEC-071 2.0× 上限的数据可见化)
  - weighted_unrealized_pnl_pct:Σ(size×pnl%)/Σsize(持仓加权浮盈 · 评估期收益代理)
- 不做仓位闸 / 减仓对账 / auto-fallback 计算(用户钦定 2026-06-10:仓位是自己的操作 ·
  系统适当关注即可)· 本表只记录不行动
- 无 view(铁律 33 N/A)· EOD 22:50 cron 写(daily_quotes 15:30 close 已齐)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers
revision: str = "0068"
down_revision: str | Sequence[str] | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "holdings_eod_snapshot",
        sa.Column("snapshot_date", sa.Date, primary_key=True),
        sa.Column("position_count", sa.Integer, nullable=False),
        sa.Column("gross_exposure", sa.Numeric(8, 4), nullable=True),
        sa.Column("weighted_unrealized_pnl_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column("positions", JSONB, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("holdings_eod_snapshot")
