"""DEC-128 三轨 · decisions 加 holding_horizon 轨道列 + action_type_enum 加 conditional_buy + refresh 3 view(铁律33)

Revision ID: 0074
Revises: 0073
Create Date: 2026-06-12

⚠️ DEC-128 三轨期望值机器钦定(2026-06-12 · 用户拍板施工单 §9)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-128-three-track-ev-machine-2026-06-12.md + docs/proposals/DEC-128-PLAN-three-track-ev-machine.md §4.2

## 为什么加 holding_horizon(三轨退出铁律隔离的 schema 底座)

三轨输出(core 核心埋伏 / swing 龙头波段 / t1 短线弹性)各有独立入场/退出/信封纪律 ·
退出铁律互相隔离(core 动态估值退出 / swing 结构失效 / t1 T+1 纪律)· 没有轨道标签:
- winrate_strata 无法按轨分层算胜率(t1 的 -3% 止损会污染 core 的"近期超额校准标尺")
- position_risk_watch 无法分轨止损(t1 -3~4% 硬止损 vs core 宽止损用一把尺子)
- 闸门 15(轨道信封)无落点。
nullable:历史行 + hold/observe 类决策可 NULL · buy 侧必填由闸门 15(record_decision)管。

## action_type_enum 加 conditional_buy(N4 学习闭环数据纯度)

真根因(2026-06-12 亲核):pydantic ActionLiteral 已含 conditional_buy(DEC-085)但
_map_action_to_pg 折叠成 'buy'(污染买侧胜率统计:条件未触发的建议被当确定买入计胜率)·
且 tool description 漏列 → LLM 用 wait_catalyst 代理落 'hold'(hold 层掺水)。
治本:PG enum 加独立值 'conditional_buy' · 映射改 1:1 · winrate 方向语义归买侧(代码层同批)。
⚠️ PG enum ADD VALUE 不可逆(PG 无 DROP VALUE)· downgrade 把行改写回 'buy' 并留 enum 值(标准做法)。

## 铁律 33 配套(照 0041 模板)

decisions 3 view(view_stocks/futures/lh_decisions = SELECT * 展开)· ADD COLUMN 必须同
migration DROP+CREATE 重展开 · CI test_decisions_view_table_parity.py 守护。

## 真核现状(2026-06-12 动手前 PG 真核)

- alembic head = 0073(双库)· decisions 无 holding_horizon · action_type_enum 11 值无 conditional_buy
- 3 view parity 干净 · 历史行 holding_horizon 全 NULL 不触发 CHECK
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0074"
down_revision: str | Sequence[str] | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# DEC-128 三轨钦定 · 与 record_decision.HoldingHorizonLiteral + HARD_RULES §18 对齐
_VALID_HORIZONS = ("core", "swing", "t1")


def upgrade() -> None:
    """ADD COLUMN holding_horizon + CHECK + 部分 index + enum ADD VALUE + DROP/CREATE 3 view(铁律33)."""
    # 1 · ADD COLUMN holding_horizon TEXT NULL(nullable · 历史行/hold 类 NULL · buy 侧闸门 15 管必填)
    op.add_column(
        "decisions",
        sa.Column("holding_horizon", sa.Text, nullable=True),
    )
    op.create_check_constraint(
        "ck_decisions_holding_horizon",
        "decisions",
        f"holding_horizon IS NULL OR holding_horizon IN {_VALID_HORIZONS}",
    )
    # 部分索引(只索引非 NULL · 同 0041 direction_key 款)
    op.create_index(
        "idx_decisions_holding_horizon",
        "decisions",
        ["holding_horizon"],
        postgresql_where=sa.text("holding_horizon IS NOT NULL"),
    )

    # 2 · action_type_enum 加 conditional_buy(N4 · PG12+ 支持事务内 ADD VALUE · 本事务不使用新值)
    op.execute("ALTER TYPE action_type_enum ADD VALUE IF NOT EXISTS 'conditional_buy'")

    # 3 · 铁律33 · DROP + CREATE 3 view 重新展开 *(照 0041 模板 · 自动 include holding_horizon)
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view · drop CHECK/index/column · conditional_buy 行改写回 buy(enum 值保留 · PG 不支持 DROP VALUE)· 重建 view."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    op.drop_index("idx_decisions_holding_horizon", table_name="decisions")
    op.drop_constraint("ck_decisions_holding_horizon", "decisions", type_="check")
    op.drop_column("decisions", "holding_horizon")

    # conditional_buy 行改写回 buy(回到 0073 映射语义)· enum 值物理保留(PG 限制 · 无消费安全)
    op.execute("UPDATE decisions SET action_type = 'buy' WHERE action_type = 'conditional_buy'")

    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
