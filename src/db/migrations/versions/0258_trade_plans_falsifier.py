"""0258 · expand:`trade_plans` 加 `falsifier` / `falsifier_check` 两列(DEC-235 · 2026-09-24 用户拍板 a+c)

## 治什么

本周 8 张 `theme_ignition` 下注单 7 张次晚被庭以「判断变了」撤回(存活 1~2 个交易日),而单上写的兑现窗是
3~8 个交易日;08-01 起该 basis 14 张的 t5 均 +1.62%(n5=6 · 只读方向)—— 撤掉的可能是赢家。
病根:下单夜写的证伪条件是可求值的,次晚庭却换了另一把尺(簇家数 / 方向级段位 / 龙头断板)= 每晚重裁。

## 两列

- `falsifier JSONB`:下单夜庭写死的**唯一**证伪条件(三选一 `kind` ∈ price / leader_break / cluster_count ·
  形状与校验单一真相 = `src/db/plan_falsifier.py::normalize_falsifier`)。买入侧 `theme_ignition` 单写口必填。
- `falsifier_check JSONB`:存活核最近一次求值(`{data_date, verdict, detail, checked_at}`)—— 周会命中率与
  `list_trade_plans` 读它;命中 ⇒ 存活核 `vetoed` + `veto_rule='survival_falsifier:<kind>'`。

expand-only(铁律 35):只加可空列;downgrade 只删这两列。

## 部署

① `alembic upgrade head`(生产库需 `$env:CHINA_INVEST_ALLOW_PROD_MIGRATION="1"`)→ ② `pm2 restart china-invest-scheduler`
→ ③ 用户完全重启 Cowork(`record_trade_plan` / `list_trade_plans` MCP 签名改了)。
① 未做:`record_trade_plan` 写 `falsifier` 列报 UndefinedColumn(不静默 · 庭当晚下注单整单失败)。

Revision ID: 0258
Revises: 0257
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0258"
down_revision: str | Sequence[str] | None = "0257"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE trade_plans ADD COLUMN IF NOT EXISTS falsifier JSONB NULL")
    op.execute("ALTER TABLE trade_plans ADD COLUMN IF NOT EXISTS falsifier_check JSONB NULL")
    op.execute(
        "COMMENT ON COLUMN trade_plans.falsifier IS "
        "'DEC-235 · 下单夜庭写死的唯一证伪条件(kind ∈ price/leader_break/cluster_count · "
        "src/db/plan_falsifier.py 单一真相)· 存活核每晚机械核 · 命中撤不命中保留'"
    )
    op.execute(
        "COMMENT ON COLUMN trade_plans.falsifier_check IS "
        "'DEC-235 · 存活核最近一次证伪求值 {data_date, verdict, detail, checked_at}'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE trade_plans DROP COLUMN IF EXISTS falsifier_check")
    op.execute("ALTER TABLE trade_plans DROP COLUMN IF EXISTS falsifier")
