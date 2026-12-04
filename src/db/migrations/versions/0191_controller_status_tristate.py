"""0191 · DEC-204 · `actual_controller_snapshot` 加 `controller_status` 三态

## 病:「无实际控制人」和「没取到」在库里长得一模一样

A 股有一批公司**真的没有实际控制人**(平安银行 000001 / 万科A 000002 / 中兴 000063 /
南玻A 000012 / 中国宝安 000009 …)。iFinD `ths_actual_controller_stock` 对它们
**真调成功且明确返空** —— 而 `ifind_supplement._upsert_rows` 的「全空内容行不写」
守卫(2026-08-30 建 · 它本身是对的:写空行会**删除** 05-18 那行的股东事实)
把这些行整个丢掉 ⇒ 它们**在最新批次里没有行**。

现查 @2026-08-30:红旗门宇宙 5,570 只里 **367 只**没有 08-30 的实控人行,其中
**353 只**从来没有过任何行。⇒ 对红旗门和裁决庭而言,
「这家公司没有实际控制人」与「这家公司的实控人我们没取到」**完全无法区分**。

🔑 而在 A 股,**无实际控制人是一个双向的真信号**,不是数据缺位:
控制权争夺 / 举牌与重组预期(正面)· 治理真空、无人对长期负责(负面)。
表达成「没有数据」= 这个信号对全系统**不可见**。

## 三态

| 值 | 含义 | 怎么得到 |
|---|---|---|
| `known` | 有实际控制人 | `name` 非空 |
| `none` | **真·无实际控制人** | 供应商真调成功且明确返空(`controller_verified_at` 记核验时刻)|
| `unknown` | 没取到 / 从没查过 | 其余(**默认**,包括 NULL)|

## 🔴 为什么 `none` 不新写一行,而是标在该 code 现有的最新行上

新写一行 `snapshot_date=今天` 且内容全空,会在
`ORDER BY snapshot_date DESC LIMIT 1` 的读方眼里**盖掉旧行的股东事实**
(`top1_holder_name` / `top5_concentration_pct` 是**另一族事实**,不是实控人)——
那正是 0190 前那条守卫要防的「不是没增加信息,是删除了信息」。
⇒ `none` 走 **UPDATE 现有最新行**,并另记 `controller_verified_at`:
读方同时看得到「这行的股东数据采于 05-18」与「无实控人这件事核验于 08-30」。
从来没有行的 code 才 INSERT 一行(此时没有可盖的东西)。

Revision ID: 0191
Revises: 0190
"""

from __future__ import annotations

from alembic import op

revision = "0191"
down_revision = "0190"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE actual_controller_snapshot
          ADD COLUMN IF NOT EXISTS controller_status text
            CHECK (controller_status IN ('known', 'none', 'unknown')),
          ADD COLUMN IF NOT EXISTS controller_verified_at timestamptz
        """
    )
    # 存量按现有内容自动定档:有名字 = known · 其余 = unknown(**不猜 none**——
    # `none` 必须有「供应商真调成功且返空」的证据,推不出来就如实标 unknown)
    op.execute(
        """
        UPDATE actual_controller_snapshot
           SET controller_status = CASE
                 WHEN coalesce(name, '') <> '' THEN 'known'
                 ELSE 'unknown'
               END
         WHERE controller_status IS NULL
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_acs_controller_status "
        "ON actual_controller_snapshot (controller_status)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_acs_controller_status")
    op.execute(
        "ALTER TABLE actual_controller_snapshot "
        "DROP COLUMN IF EXISTS controller_status, "
        "DROP COLUMN IF EXISTS controller_verified_at"
    )
