"""B-3 第 3 批 · actions UNIQUE 复合索引 + decisions / actions 查询索引

Revision ID: 0005
Revises: 0004
Create Date: 2026-04-27

主方案对应:
- 11C.5 Action 表自动归因机制(line 2201-2212)· LHB 90 天 backfill
- 11C.6 Skill 38 第 4 维度"承载力 + 资金验证"(line 2216-2228)
- 11C.6 Skill 59 第 3 维度"资金面"(line 2230-2235)
- DEC-046 D8.4 历史决策档案对照(decisions backfill 数据基础)
- DEC-013 MCP 工具 query_actions_by_scenario / get_trader_recent_actions(已实装 SQL)

设计取舍(防"凭感觉" · 防"提前抽象"):
- actions UNIQUE (trade_date, stock_code, seat_id) · 决策 3 钦定 · backfill ON CONFLICT 幂等键
  · 业务语义:同一天同一股同一席位最多 1 条记录(LHB 主表已合买入卖出净额)· 重跑 backfill 不重复
- idx_actions_attribution_type · 决策 9 三档归因 · 给 Skill 38 资金验证 + 月度反偷懒审计查 personal/system/unknown
- idx_decisions_decision_date_stock(decision_date, stock_code)· DEC-046 D8.4 给 query_decisions_history 用
  · 0001 已有 idx_decisions_stock_code + idx_decisions_decision_date 单列索引 · 但 D8.4 复合查询(stock + 时间窗)用复合索引快
- 红线 2 不加 FK to traders/decisions/actions 子表 · alembic 0005 仅索引层

⚠️ 决策 3 钦定(2026-04-27)· UNIQUE (trade_date, stock_code, seat_id) backfill 幂等
重大变更需用户当场拍板 · 不允许凭感觉删除
历史背景:Phase A.1 调研 SESSION_NEXT_STARTUP §1.1 钦定 90 天 LHB backfill · 重跑必须幂等
处理方式:
  - seed_actions_lhb_90d.py 用 ON CONFLICT (trade_date, stock_code, seat_id) DO NOTHING(默认)
  - --force-overwrite 用 DO UPDATE 覆盖 attribution_type / stage / theme
  - decisions 表不加 UNIQUE(同股同日多决策合理 · 实盘买卖切换)
详见 docs/PROGRESS_TRACKER.md b3-batch3 段 · docs/known_limitations.md L-B3-* 段

红线落实:
- 红线 9 · 不写时段判断 · backfill / refresh_tn_returns 24/7 可跑
- 红线 2 · 不加新表 · 仅索引(actions/decisions 0001 已建)
- 红线 7 · 无 anthropic / openai · 纯 SQL DDL
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # === actions UNIQUE 复合索引(决策 3 · backfill 幂等键)===
    # ON CONFLICT (trade_date, stock_code, seat_id) DO NOTHING/UPDATE
    # 0001 已有单列索引 idx_actions_trade_date / seat_id / stock_code / trader_id
    # 这里加 UNIQUE 复合 · 既是约束也是索引
    op.create_unique_constraint(
        "uq_actions_trade_date_stock_seat",
        "actions",
        ["trade_date", "stock_code", "seat_id"],
    )

    # === actions.attribution_type 索引(决策 9 三档归因查询)===
    # Skill 38 资金验证 + 月度反偷懒审计走 attribution_type='personal' 过滤
    # 当前 4 索引(trade_date/seat_id/stock_code/trader_id) · 新加 attribution_type
    op.create_index(
        "idx_actions_attribution_type",
        "actions",
        ["attribution_type"],
    )

    # === decisions(decision_date, stock_code)复合索引(DEC-046 D8.4 历史决策对照)===
    # 0001 已有单列 idx_decisions_stock_code + idx_decisions_decision_date
    # 复合索引给"近 N 天某股决策历史"高效查 · D8.4 强制走的查询模式
    op.create_index(
        "idx_decisions_decision_date_stock",
        "decisions",
        ["decision_date", "stock_code"],
    )


def downgrade() -> None:
    op.drop_index("idx_decisions_decision_date_stock", table_name="decisions")
    op.drop_index("idx_actions_attribution_type", table_name="actions")
    op.drop_constraint("uq_actions_trade_date_stock_seat", "actions", type_="unique")
