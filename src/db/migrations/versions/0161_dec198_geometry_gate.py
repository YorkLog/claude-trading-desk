"""0161 · DEC-198 几何闸落库列(2026-08-21 · PLAN-2026-08-20 晚 2)

## 加什么

- `shortlist_daily` +4:`rr` / `rr_basis` / `entry_ref` / `target_ref`
  (RR 三价里 target_ref 是方向地图/档案锚快照,不在本表其他列 ⇒ 不存就复算不回来;
   entry_ref=当日收盘;stop 可由 entry_ref × (1−stop_distance_pct/100) 复算 ⇒ 不建列)
- `decisions` +2:`rr_computed` / `rr_detail`
  (系统侧 RR 复算对账锚 —— 与 `ev_computed`/`ev_position_discount` 同范式:代码层填,
   LLM 不传;反向证据门自本批起读 `rr_computed` 判「达标却缩手」)

## 旧列处置(expand-only · 铁律 35)

`shortlist_daily.p/p_basis/odds_*/ev/ev_raw/ev_flip_on_realized_odds` 与
`decisions.ev_computed/ev_position_discount` **停写落 NULL,列保留** ——
历史行可读、读方零破坏;删列走 expand/contract 另批(须两端重启后)。

## 铁律 33(view-table parity)

`decisions` 有 3 个 view(view_stocks/futures/lh_decisions · `SELECT *` expand-on-create)
⇒ 本 migration **同批 DROP + CREATE 三 view**(0022 同款手法,漏了新列对读方不可见且不报错)。
`shortlist_daily` 无 view(0139 建表 · grep 无 view DDL)。

⚠️ 0161 · DEC-198 · 重大变更需用户当场拍板
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0161"
down_revision = "0160"
branch_labels = None
depends_on = None

# 与 0022/0093 同款:decisions 的三个 domain view(SELECT * · 加列必须 refresh)
_VIEWS = {
    "view_stocks_decisions": "SELECT * FROM decisions WHERE domain = 'stocks'",
    "view_futures_decisions": "SELECT * FROM decisions WHERE domain = 'commodity_futures'",
    "view_lh_decisions": "SELECT * FROM decisions WHERE domain = 'lh_pig'",
}


def upgrade() -> None:
    op.add_column(
        "shortlist_daily",
        sa.Column(
            "rr", sa.Numeric, nullable=True, comment="盈亏比 (目标−入场)/(入场−止损) · DEC-198"
        ),
    )
    op.add_column(
        "shortlist_daily",
        sa.Column(
            "rr_basis",
            sa.Text,
            nullable=True,
            comment="目标价溯源:direction_target/anchor_mid/target_reached/above_mid/none…",
        ),
    )
    op.add_column(
        "shortlist_daily",
        sa.Column("entry_ref", sa.Numeric, nullable=True, comment="入场参考价(当日收盘)"),
    )
    op.add_column(
        "shortlist_daily",
        sa.Column("target_ref", sa.Numeric, nullable=True, comment="目标价快照(方向地图/档案锚)"),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "rr_computed",
            sa.Numeric,
            nullable=True,
            comment="DEC-198 · 系统侧 RR 复算对账锚(代码层 _compute_rr_advisory 填 · LLM 不传)",
        ),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "rr_detail",
            sa.dialects.postgresql.JSONB,
            nullable=True,
            comment="RR 三价明细 {entry, stop, stop_basis, target, target_basis, rr_min, meets_line}",
        ),
    )
    # 铁律 33:decisions 三 view refresh(SELECT * expand-on-create · 不 refresh 新列对读方隐形)
    for name, body in _VIEWS.items():
        op.execute(f"DROP VIEW IF EXISTS {name}")
        op.execute(f"CREATE VIEW {name} AS {body}")


def downgrade() -> None:
    # 铁律 33 · 顺序关键:view(SELECT * 已 expand 含新列)依赖列 ⇒ 必须**先 DROP 三 view**
    # 再 drop 列,最后重建(否则 DependentObjectsStillExist · alembic round-trip 卡死)
    for name in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {name}")
    op.drop_column("decisions", "rr_detail")
    op.drop_column("decisions", "rr_computed")
    op.drop_column("shortlist_daily", "target_ref")
    op.drop_column("shortlist_daily", "entry_ref")
    op.drop_column("shortlist_daily", "rr_basis")
    op.drop_column("shortlist_daily", "rr")
    for name, body in _VIEWS.items():
        op.execute(f"CREATE VIEW {name} AS {body}")
