"""0160 · `alert_history` 加 `priority` 列(2026-08-21 · PLAN-2026-08-20 §2.A 渲染语义解耦配套)

## 为什么需要这一列

§2.A 把卡面语义解耦成两个正交维度:**颜色只由 urgency 决定**(事件紧迫性),
**priority 只管标题前缀标签**(🔴[持仓]/🟡[候选] · 注意力优先级)。
而 `alert_history` 此前只存 `urgency` 一列 —— 解耦后若台账仍只有一维,
`ops_digest.read_alerts` 的读数与卡面会**相反**(卡面按新语义渲染、台账按旧语义聚合),
下一轮审计会从台账得出反向结论(R3 测绘的「priority 覆盖 urgency」正是从卡面反推的)。

expand-only:可空 TEXT,不回填存量(存量行的 priority 已不可考,NULL = 如实「未记录」)。
写入方 `alerts._write_alert_history_row` 同批开始落 `payload.priority`。

## 铁律 33(view-table parity)不适用

`alert_history` 无任何 view 引用(grep "alert_history" src/db/migrations 无 view DDL 命中)。

⚠️ 0160 · PLAN-2026-08-20 §2.A · 重大变更需用户当场拍板
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0160"
down_revision = "0159"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "alert_history",
        sa.Column(
            "priority",
            sa.Text,
            nullable=True,
            comment=(
                "CardPayload.priority(urgent=持仓/high=候选/normal)· §2.A 语义解耦后与 "
                "urgency 正交:urgency 管颜色 · priority 管标题前缀 · NULL=0160 前的存量行"
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column("alert_history", "priority")
