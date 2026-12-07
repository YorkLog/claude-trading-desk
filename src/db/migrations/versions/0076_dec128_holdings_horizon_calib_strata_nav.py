"""DEC-128 三轨 · holdings 轨道列(L1)+ model_calibration by_horizon(L3)+ strata 维 CHECK 扩 2(L6)+ nav_eod_snapshot 表(L7)

Revision ID: 0076
Revises: 0075
Create Date: 2026-06-12

⚠️ DEC-128 三轨期望值机器钦定(2026-06-12 · 用户拍板施工单 §9 + §10.1 本地侧配套 L1-L7)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-128-three-track-ev-machine-2026-06-12.md §4.4

## L1 · holdings.holding_horizon(最关键:没有它三轨退出铁律只存在于 prompt 里)

持仓本体带轨道标签 → position_risk_watch 分轨止损(t1 T+3 强制处置+硬止损 -3~4% /
swing 结构止损 / core 现行宽止损不动)。存量 3 持仓回填 'core'(PD1:亿道/双环/某股均按
北极星逻辑买入 · 用户授权预决)。新持仓由 record_decision dispatch 时从决策 holding_horizon 透传。
(⚠️ 实际回填结果 · DEC-128 后审计 P3-1 注 2026-06-12:三持仓已于当日 00:34 被用户真实
清仓 · 本 migration 稍后执行 · UPDATE WHERE closed_at IS NULL 命中 0 行 · 历史 closed 行
holding_horizon=NULL 为正确终态 · strata 真值源是 decisions 表不受影响。)
holdings 无 view(2026-06-12 PG 真核 pg_views 0 引用)· 铁律 33 N/A。

## L3 · model_calibration.by_horizon JSONB(分轨校准)

by_confidence(0031 DEC-088)之外加 by_horizon:三轨真实胜率/校准概率分轨聚合
(EV 闸门读"该轨校准概率"而非全体混合)。outcome_review 写入链同批代码接线。无 view N/A。

## L6 · decision_winrate_strata 维 CHECK 8→10(holding_horizon + regime)

第 9 维 holding_horizon(分轨胜率 = EV 闸门赔率真值来源 · matured≥40 替换 PD7 先验)·
第 10 维 regime(牛市校准在熊市误导 · G3 进攻对称性 4-6 周后评估的数据底座)。
表无 view(铁律 33 N/A · 0042 同款只改 CHECK)。

## L7 · nav_eod_snapshot 新表(净值自动化)

哲学 4 资金金额无关 → 存**相对净值指数**(基期 100 · nav_index_t = prev × (1 + Σ(size_i × ret_i))
· 杠杆>1 自动体现)+ 峰值回撤。支撑周日卡资金曲线 + DEC-071 auto-fallback「单周回撤 15%」机器判
(「净值跌破 N 万」绝对值判据系统无本金数 · 仍人工)。与 holdings_eod_snapshot(0068 · 仓位快照)
互补:那张存 positions 明细 · 本表存净值曲线时序。无 view N/A。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0076"
down_revision: str | Sequence[str] | None = "0075"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VALID_HORIZONS = ("core", "swing", "t1")

_STRATA_CHECK = "ck_winrate_strata_dim"
_STRATA_DIMS_10 = (
    "entry_stage",
    "link_role",
    "position_role",
    "confidence_bucket",
    "action_type",
    "direction_key",
    "candidate_source",
    "task_id",
    "holding_horizon",  # DEC-128 第 9 维 · 分轨胜率(EV 闸门赔率真值来源)
    "regime",  # DEC-128 第 10 维 · 市场状态分层(G3 数据底座)
)
_STRATA_DIMS_8 = _STRATA_DIMS_10[:-2]


def _strata_check_sql(values: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{v}'" for v in values)
    return (
        f"ALTER TABLE decision_winrate_strata ADD CONSTRAINT {_STRATA_CHECK} "
        f"CHECK (stratum_dim IN ({vals}))"
    )


def upgrade() -> None:
    # 1 · L1 holdings.holding_horizon + CHECK + 存量回填 core(PD1)
    op.add_column(
        "holdings",
        sa.Column("holding_horizon", sa.Text, nullable=True),
    )
    op.create_check_constraint(
        "ck_holdings_holding_horizon",
        "holdings",
        f"holding_horizon IS NULL OR holding_horizon IN {_VALID_HORIZONS}",
    )
    # PD1 预决(用户授权):存量 active 持仓全部回填 core(均按北极星逻辑买入)
    op.execute(
        "UPDATE holdings SET holding_horizon = 'core' WHERE closed_at IS NULL AND holding_horizon IS NULL"
    )

    # 2 · L3 model_calibration.by_horizon JSONB
    op.add_column(
        "model_calibration",
        sa.Column("by_horizon", postgresql.JSONB, nullable=True),
    )

    # 3 · L6 strata 维 CHECK 8→10(0042 同款 DROP+ADD · 新值 superset 历史行 0 破)
    op.execute(f"ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS {_STRATA_CHECK}")
    op.execute(_strata_check_sql(_STRATA_DIMS_10))

    # 4 · L7 nav_eod_snapshot 新表(相对净值指数 · 基期 100)
    op.create_table(
        "nav_eod_snapshot",
        sa.Column("snapshot_date", sa.Date, primary_key=True),
        sa.Column("nav_index", sa.Numeric(14, 6), nullable=False),  # 相对净值指数(基期 100)
        sa.Column("daily_return_pct", sa.Numeric(10, 4), nullable=True),  # 当日持仓加权收益 %
        sa.Column("peak_index", sa.Numeric(14, 6), nullable=False),  # 历史峰值
        sa.Column("drawdown_pct", sa.Numeric(10, 4), nullable=False),  # 距峰值回撤 %(≤0)
        sa.Column("gross_exposure", sa.Numeric(8, 4), nullable=True),  # Σ position_size(>1=杠杆)
        sa.Column("position_count", sa.Integer, nullable=True),
        sa.Column("positions", postgresql.JSONB, nullable=True),  # [{code, size, ret_pct, horizon}]
        sa.Column(
            "degraded", sa.Boolean, nullable=False, server_default=sa.text("false")
        ),  # 缺价诚实标
        sa.Column("computed_at", sa.TIMESTAMP, nullable=False, server_default=sa.text("now()")),
    )


def downgrade() -> None:
    op.drop_table("nav_eod_snapshot")

    op.execute(f"ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS {_STRATA_CHECK}")
    op.execute(
        "DELETE FROM decision_winrate_strata WHERE stratum_dim IN ('holding_horizon', 'regime')"
    )
    op.execute(_strata_check_sql(_STRATA_DIMS_8))

    op.drop_column("model_calibration", "by_horizon")

    op.drop_constraint("ck_holdings_holding_horizon", "holdings", type_="check")
    op.drop_column("holdings", "holding_horizon")
