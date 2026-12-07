"""DEC-114 · drop northbound_flow_total_daily(北向总量 daily 死表物理删)(2026-06-04 ship)

Revision ID: 0045
Revises: 0044
Create Date: 2026-06-04

⚠️ DEC-114 钦定(2026-06-04 · 用户拍板物理删北向死表)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-114-drop-northbound-flow-total-daily-2026-06-04.md

## 为什么 drop(接 DEC-113 §3.1 "物理删表开小 DEC")

北向数据源 2024-08-19 监管政策永久中断 · 死透(几乎全 null)。DEC-113 阶段1(批6 U2.1)已彻底删
`query_northbound_flow_total` MCP 工具(LLM 无任何北向入口 · 治"干扰判断")· 表当时留 380 行真历史
待此 DEC 物理删(阶段1 不一次砍太多 · 分离风险)。

## 三证(C0 死表纪律)
- 0 reader:MCP 工具 DEC-113 已删 · `grep northbound_flow_total_daily src/` = 0 活引用(仅 0014 建表迁移 + 墓碑注释)
- 0 writer:fetch 层 0 引用(北向 fetch 死)
- 380 行死北向数据(几乎全 null · 2024-08-19 后无更新)
- 无 view 依赖(铁律33 N/A · downgrade 重建空表 schema 可逆 · 数据不恢复 = 死源)

## 双库 apply
   CHINA_INVEST_DB_NAME=china_invest      uv run alembic upgrade head
   CHINA_INVEST_DB_NAME=china_invest_test uv run alembic upgrade head

## 真测验证(post-upgrade)
```sql
SELECT to_regclass('public.northbound_flow_total_daily');  -- 应 NULL(表不存在)
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 死北向表物理删(DEC-114 · 0 reader/0 writer/死源 · 详 docstring 三证)
    op.drop_table("northbound_flow_total_daily")


def downgrade() -> None:
    # 可逆重建空表 schema(C0:downgrade 留 schema · 数据不恢复 = 死北向源)· 同 0014 原始定义
    op.create_table(
        "northbound_flow_total_daily",
        sa.Column("snapshot_date", sa.Date, primary_key=True),
        sa.Column("total_net_flow_yi", sa.Numeric(12, 4), comment="北向总净流入(亿元)"),
        sa.Column("sh_net_flow_yi", sa.Numeric(12, 4), comment="沪股通净流入(亿元)"),
        sa.Column("sz_net_flow_yi", sa.Numeric(12, 4), comment="深股通净流入(亿元)"),
        sa.Column("total_holding_value_yi", sa.Numeric(14, 4), comment="总持仓市值(亿元)"),
        sa.Column(
            "daily_top10_holdings",
            postgresql.JSONB,
            comment="当日前 10 重仓个股 [{code, name, value_yi, change_yi}]",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment="DEC-069 · 北向总量 daily(DEC-114 已 drop · 此为 downgrade 重建 schema)",
    )
