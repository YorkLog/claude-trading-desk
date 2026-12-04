"""DEC-112 批5.5 · active_directions 加 parallel_sectors JSONB 列(U4.2(b) · D-2 并列板块层机器可读)(2026-06-03 ship)

Revision ID: 0043
Revises: 0042
Create Date: 2026-06-03

⚠️ DEC-112 批5.5 钦定(2026-06-03 · U4.2(b) · 拍板 D-2 大主线动态三层模型 Layer2)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-112-u4-funnel-architecture-redefine-three-stage-2026-06-03.md §6

## 为什么加(D-2 大主线动态三层模型 · DEC-112 §2 U4.2)

active_directions 三层数据落点:
- Layer1 大主线 = direction_key / direction_name / status(已有 · 动态 active/retired)
- Layer3 个股 = key_stocks [{code,name,link_role}](已有 · 0035 + 1d link_role)
- **Layer2 并列板块 = parallel_sectors(本列新增)**:rotation_status(已涨/正涨/待涨)+
  lead_lag_rank(板块间领先滞后顺序)+ peer_sectors(同主线并列板块)+ 预判下一轮动板块

批5 spec 走 chain.md + HTML 路由(人/Agent G Read)· 本列 = **机器可读结构化落点**:
industry_chain_research(周末)写 · 周中 r4_consensus Agent G(阶段2 产业链 lead-lag 维)+
日漏斗(r4_early_scan/evening Phase 0.55/0.65)读 → 吃信息扩散时间差埋伏待涨板块(北极星 edge)。

## 铁律 33(view-table parity)不适用

active_directions **无任何 view 引用**(grep `CREATE.*VIEW.*active_directions|FROM active_directions`
仅 0035/本 migration 命中 · 0035 注释已声明无 view)· 加列无需配套 refresh view。

## Schema(JSONB 自由结构 · 无 enum CHECK · 无双层对齐)

parallel_sectors JSONB NULL · 例(举例非写死 · LLM 直接消费结构):
[{"sector":"光模块","rotation_status":"待涨","lead_lag_rank":2,"peer_sectors":["CPO","PCB"]}]
nullable 向后兼容(已有行无此值 · 跟 valuation_anchor/key_stocks/reasons 一致无索引 · YAGNI)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "0043"
down_revision: str | Sequence[str] | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """ADD COLUMN parallel_sectors JSONB NULL(无 view 铁律33 N/A · 镜像 0035 其他 JSONB 列无索引)."""
    op.add_column(
        "active_directions",
        sa.Column(
            "parallel_sectors",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment=(
                "D-2 Layer2 并列板块 [{sector,rotation_status,lead_lag_rank,peer_sectors}]"
                "(已涨/正涨/待涨 + lead-lag 轮动 · industry_chain_research 写 · Agent G/日漏斗读)"
            ),
        ),
    )


def downgrade() -> None:
    """逆操作 · DROP COLUMN."""
    op.drop_column("active_directions", "parallel_sectors")
