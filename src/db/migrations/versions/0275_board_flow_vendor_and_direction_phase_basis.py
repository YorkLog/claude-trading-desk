"""0275 · expand:板块资金流行标写方(`source_vendor`)+ 方向级段位依据列(DEC-252 · 2026-09-27)

## 为什么

1. **板块资金流断供日有第二家成分求和可用**(DEC-252 §1):iFinD 基础池烧穿日(09-23 / 09-24)个股资金流当日行缺,
   板块层(`concept_flow_history` / `industry_flow_history`)整类无行 ⇒ 周日产业链正研、研判场、轮动雷达连续两天资金盲。
   同一天东财口径个股资金流(`capital_flow_dc_daily` · tushare `moneyflow_dc`)在库,按**同一份 iFinD 成员表**求和,
   与 iFinD 板块行对账(09-17 / 18 / 21 / 22 四日 · 概念 389 / 行业 347):Pearson 0.970~0.996 · Spearman 0.941~0.981 ·
   |iFinD| ≥ 5 亿的板块同号 97.9%~100% · top10 重合 7~10 / 10 · 量级中位比 0.94~1.18。
   ⇒ iFinD 当日行缺时写东财成分求和行,**行上标写方**;iFinD 行一到按原 upsert 覆盖并改回 `ifind`。
2. **方向级段位依据落库**(`#` ICR 09-27 执行偏差 5.1-2):spec 要求 `cycle_phase_basis`,而 `record_active_direction`
   没有这个参数 ⇒ 依据只能写进 `reasons`(整列覆盖 · 同夜多个子代理互相覆盖),段位改判也无从审计。

## 本迁移(expand-only · 铁律 35)

- `concept_flow_history.source_vendor` / `industry_flow_history.source_vendor` `text NOT NULL DEFAULT 'ifind'`
  (存量全部是 iFinD 成分求和:2026-09-17 切换夜与 09-21 回补已把 05-06 起整段按 iFinD 重算 · 现查 created_at 全部 ≥ 09-17)。
- `active_directions.cycle_phase_basis jsonb NULL`(list[str] · ≥2 条读数 · 由 `record_active_direction` 写)。
- 现查无视图引用这三张表(铁律 33 不触发)。

Revision ID: 0275
Revises: 0274
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0275"
down_revision: str | Sequence[str] | None = "0274"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VENDOR_COMMENT = (
    "DEC-252 · 行的写方:'ifind' = iFinD 成分股资金流求和(主源 · 19:30)/ "
    "'dc_sum' = iFinD 当日个股行缺时,东财口径个股资金流(capital_flow_dc_daily)按同一份 iFinD 成员求和(19:50 · "
    "iFinD 行回补后被覆盖改回 ifind)"
)


def upgrade() -> None:
    for table in ("concept_flow_history", "industry_flow_history"):
        op.add_column(
            table,
            sa.Column(
                "source_vendor",
                sa.Text(),
                nullable=False,
                server_default=sa.text("'ifind'"),
                comment=_VENDOR_COMMENT,
            ),
        )
    op.add_column(
        "active_directions",
        sa.Column(
            "cycle_phase_basis",
            sa.dialects.postgresql.JSONB(),
            nullable=True,
            comment="DEC-252 · 方向级 cycle_phase 的依据(list[str] · ≥2 条读数 · record_active_direction 写)",
        ),
    )


def downgrade() -> None:
    op.drop_column("active_directions", "cycle_phase_basis")
    for table in ("industry_flow_history", "concept_flow_history"):
        op.drop_column(table, "source_vendor")
