"""DEC-078 · holdings schema 4 gap 治本 · 加 direction + short_notional + 3 action enum(2026-05-23 ship)

Revision ID: 0023
Revises: 0022
Create Date: 2026-05-23

✅ DEC-078 钦定(用户 2026-05-23 周六拍板"全做了 周一前肯定能完成")
   ⚠️ 触发:5/22 broker reconcile 暴露 PG 跟真持仓 3 只全错 + 5/19 phantom 死结
   ⚠️ 4 Gap:partial reduce holdings 不动 · short 不支持 · WAC 聚合错 · phantom 无清除

## 本 migration 改动(纯 schema · 不动数据)

1. ALTER TYPE action_type_enum ADD VALUE × 3(短仓 + phantom 治本):
   - 'short_sell'    · 融券开空 · 对称 buy
   - 'cover_short'   · 平空(全部)· 对称 sell · 不是 cover_long
   - 'phantom_purge' · 清 cost_basis_history phantom entry + WAC 重算 · audit log 必识别

   注:'cover_partial'(LLM action)走 PG reduce_30/reduce_50/clear · 跟 trim 减仓机制相同 · 不需新 enum

2. ALTER TABLE holdings ADD COLUMN:
   - direction VARCHAR(5) NOT NULL DEFAULT 'long' CHECK ('long','short')
   - short_notional NUMERIC(15,2) · direction='short' 时填 broker 融券负债 · long 时 NULL

3. 不动 PK · 同股 long+short 由 LLM business rule 拦(broker 也不允许同股双向)
   · short_sell 前 long 必须已平 cover_short / sell(record_decision dispatch 拦)

## 兼容性

- 当前 3 条 active holdings(中芯 long 0.20 + 沪电 long 0.19 + 华工 long 0.031)
  · ADD COLUMN 'direction' 带 DEFAULT 'long' · PG 16 真核 batch fill · 3 行 = 'long' ✅
- short_notional NULL allowed · 3 旧行留 NULL ✅
- action_type_enum 加值不影响既有行 · 0 风险

## PG 真核兼容性 verify(2026-05-23 真测)

- PG version: 16.13 ✅
- views referencing holdings: 0 ✅(无 view refresh 风险 · 跟 0022 case 不同)
- 当前 action_type_enum: ('buy','sell','reduce_30','reduce_50','residual','clear','hold','switch')
- PG 12+ ALTER TYPE ENUM ADD VALUE IF NOT EXISTS 支持事务内 ✅(本 migration 用 IF NOT EXISTS 防重跑)

## 真测验证(post-upgrade)

```sql
-- 1. enum 加成功
SELECT unnest(enum_range(NULL::action_type_enum));
-- 期望 11 个值 · 含 short_sell / cover_short / phantom_purge

-- 2. direction 列加成功 + 3 行回填 'long'
SELECT code, direction, short_notional FROM holdings WHERE closed_at IS NULL;

-- 3. CHECK 约束生效
INSERT INTO holdings (code, cost_price, position_size, direction)
VALUES ('TEST01', 1.0, 0.01, 'invalid'); -- 应 reject
```

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-078 + 读决策档案
防回归铁律 33(2026-05-22 钦定):ADD COLUMN 到带 view 的表必须 refresh view · 本 migration verify 0 view 引用 holdings · 不适用
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · ALTER TYPE action_type_enum ADD VALUE × 3
    # ────────────────────────────────────────────────────────────
    # PG 12+ 允许事务内 ADD VALUE · 但同事务不能用此 enum 值 · 本 migration 不在同事务用 · 安全
    op.execute("ALTER TYPE action_type_enum ADD VALUE IF NOT EXISTS 'short_sell'")
    op.execute("ALTER TYPE action_type_enum ADD VALUE IF NOT EXISTS 'cover_short'")
    op.execute("ALTER TYPE action_type_enum ADD VALUE IF NOT EXISTS 'phantom_purge'")

    # ────────────────────────────────────────────────────────────
    # 2 · holdings ADD COLUMN direction + short_notional
    # ────────────────────────────────────────────────────────────
    op.add_column(
        "holdings",
        sa.Column(
            "direction",
            sa.String(5),
            nullable=False,
            server_default="long",
            comment="DEC-078(2026-05-23)· long / short · broker 不允许同股双向 · LLM business rule 拦",
        ),
    )
    # CHECK 约束 · 防 LLM 误传值
    op.execute(
        "ALTER TABLE holdings ADD CONSTRAINT holdings_direction_check "
        "CHECK (direction IN ('long','short'))"
    )

    op.add_column(
        "holdings",
        sa.Column(
            "short_notional",
            sa.Numeric(15, 2),
            nullable=True,
            comment="DEC-078(2026-05-23)· 融券负债 notional · direction='short' 时填 broker 实际负债 · long 时 NULL",
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 3 · 回填 既有 holdings · DEFAULT 'long' 已生效 · 显式 UPDATE 防漏
    # ────────────────────────────────────────────────────────────
    # 当前 3 条 active(2026-05-23 真测)· DEFAULT 已自动填 · 显式 UPDATE 是 safety net
    op.execute("UPDATE holdings SET direction = 'long' WHERE direction IS NULL OR direction = ''")


def downgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 反向 · 注意:PG ENUM 不允许 DROP VALUE · 3 新 enum 值无害留下(不会用到)
    # ────────────────────────────────────────────────────────────
    op.drop_column("holdings", "short_notional")
    op.execute("ALTER TABLE holdings DROP CONSTRAINT IF EXISTS holdings_direction_check")
    op.drop_column("holdings", "direction")
    # action_type_enum short_sell/cover_short/phantom_purge 留下 · PG 限制 · 无害
