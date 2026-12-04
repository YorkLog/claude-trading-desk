"""P2 1b 置信度校准 · model_calibration 加 by_confidence JSONB(2026-05-30 · DEC-088)

Revision ID: 0031
Revises: 0030
Create Date: 2026-05-30

⚠️ DEC-088 钦定(2026-05-30)· post-V8 胜率优化 P2 子项 1b
   重大变更需用户当场拍板 · 不允许凭感觉删除
   详见 docs/decisions/DEC-088-winrate-p2-1b-confidence-calibration-2026-05-30.md

## 为什么加 by_confidence(而非用现有 confidence_calibration Numeric 单值)
   1b 目标 = "系统说置信度 7 → 历史实际只对 55% → 自动校正"是**映射**(confidence 1-10 → 校准概率)·
   现有 `confidence_calibration` 是 Numeric(5,2) 单标量(0013 钦定)· 装不下映射 · 保留现状(可后续填 ECE)。
   新 `by_confidence` JSONB 存 beta calibration 拟合的逐档映射:
     {"7": {"calibrated_prob": 0.55, "raw_winrate": 0.50, "count": 12}, ...}
   消费方(evening_recommendation / skill-82 / query_calibration MCP)读此列做置信度校正。

## 铁律 33(view-table parity)不适用
   model_calibration 无任何 view 引用(grep "VIEW.*model_calibration|FROM model_calibration" → 0 view ·
   query_calibration MCP 直接 SELECT 表 · 非 view)· 故无需配套 refresh view。

## 真测验证(post-upgrade)
```sql
SELECT column_name, data_type FROM information_schema.columns
WHERE table_name = 'model_calibration' AND column_name = 'by_confidence';
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_calibration",
        sa.Column(
            "by_confidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment=(
                "beta calibration 逐档映射 · {置信度1-10: {calibrated_prob, raw_winrate, count}} · "
                "样本不足/不收敛 NULL 降级 · DEC-088 P2-1b"
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column("model_calibration", "by_confidence")
