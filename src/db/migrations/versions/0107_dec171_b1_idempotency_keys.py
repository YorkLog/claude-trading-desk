"""DEC-171 批1 ⑧ · decisions/reflections 幂等键(可空列 + partial unique)+ 刷 decisions 3 view

Revision ID: 0107
Revises: 0106
Create Date: 2026-08-01

⚠️ DEC-171 钦定(2026-08-01)· preflight_L §5.2 定死实现形态:
   可空列 idempotency_key + partial unique WHERE NOT NULL——旧链不传 → NULL 永不冲突
   (PG 唯一索引 NULL 不参与),新链必传(批2 spec+闸门层 enforce),冲突返回已存在 id
   (MCP 代码层实现)。否决全表五列复合唯一约束(旧链同任务同日同票合法重复是现实数据)。
   reflections 同法(R1 §3 行10 · 相同 nullable+partial 形态,零旧链风险)。

## 配套 refresh 3 个 view(铁律 33 · 0102 同款范式)
   decisions 挂 view_stocks/futures/lh_decisions(SELECT * 展开存储)· ADD COLUMN 不传播
   → 同 migration DROP+CREATE 重展开。reflections 无挂 view(2026-08-01 pg_views 实查)。

## 铁律 35:expand-only;MCP 代码写此列的变更随下次 Cowork app 重启生效(周末 runbook),
   在此之前 schema 领先 code 方向 = 多一列 NULL,零风险。

## 真测验证(post-upgrade · 双库)
```sql
SELECT indexname FROM pg_indexes WHERE tablename='decisions' AND indexname='ux_decisions_idem_key';
SELECT column_name FROM information_schema.columns WHERE table_name='reflections' AND column_name='idempotency_key';
SELECT count(*) FROM view_stocks_decisions LIMIT 1;  -- view 活着且含新列
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0107"
down_revision = "0106"
branch_labels = None
depends_on = None


def _drop_decision_views() -> None:
    """⚠️ 铁律 33 对偶面(2026-08-02 修):drop 被 view 依赖的列前必须先释放依赖,
    否则 PG 报 DependentObjectsStillExist(降级路径断裂)。"""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")


def _recreate_decision_views() -> None:
    _drop_decision_views()
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def upgrade() -> None:
    op.add_column(
        "decisions",
        sa.Column(
            "idempotency_key",
            sa.Text,
            nullable=True,
            comment="接力重跑防复读(DEC-171 · 新链必传 旧链 NULL;冲突 MCP 返已存在 id)",
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX ux_decisions_idem_key ON decisions (idempotency_key) "
        "WHERE idempotency_key IS NOT NULL"
    )
    _recreate_decision_views()

    op.add_column(
        "reflections",
        sa.Column(
            "idempotency_key",
            sa.Text,
            nullable=True,
            comment="反思重跑防复读(DEC-171 · 同 decisions 形态)",
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX ux_reflections_idem_key ON reflections (idempotency_key) "
        "WHERE idempotency_key IS NOT NULL"
    )


def downgrade() -> None:
    _drop_decision_views()  # 先释放 view 对 decisions.idempotency_key 的依赖(末尾重建)
    op.execute("DROP INDEX IF EXISTS ux_reflections_idem_key")
    op.drop_column("reflections", "idempotency_key")
    op.execute("DROP INDEX IF EXISTS ux_decisions_idem_key")
    op.drop_column("decisions", "idempotency_key")
    _recreate_decision_views()
