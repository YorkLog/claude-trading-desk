"""0263 · expand:W1 估值本地复算三件(拍板 1 · DEC-241 · 2026-09-25)

## 为什么(PLAN-2026-09-25 §2.A W1 · 数据层拍板 1 · 2026-09-24)

估值历史回补每晚 21:10 用 iFinD 基础池逐码取 7 个时点指标,还剩 605 个交易日 ≈ 2,700 万点而基础池 500 万点 / 周
⇒ 未来 7~8 周每周贴顶;09-17 与 09-23 两次烧穿都发生在这条链上。而 pe_ttm / pb / ps_ttm / dv_ttm 全是**可复算量**:
分子 = 收盘 × 总股本(库里有),分母 = 财报(tushare 四表 · 2023Q1 起 · 零 iFinD 配额)与分红(`dividend_events` 全史)。

## 三件

1. `valuation_pit_fundamentals`(code, report_period)—— **时点财报底座**:该期可用日 `avail_date`(公告日;缺时退法定披露
   截止日 · `ann_basis` 记哪一种)+ TTM 归母净利 / TTM 营收 / MRQ 归母权益(万元)。全量重建(9 万行 · 秒级),每晚 19:25 随
   17:00 财报槽之后刷新。
2. `valuation_local_daily`(code, trade_date)—— **本地估值 + 依据**:四个估值 + 用了哪一期(`fs_period` / `fs_avail_date`)+
   分子分母原值。所有交易日都算(含 iFinD 日更日)⇒ 与 iFinD 行逐列对账的面就在这张表上,不另建对账表。
3. `sw_industry_daily.valuation_basis` / `index_valuation_daily.valuation_basis`(text · NULL)—— 聚合口径变更日期落在行上
   (铁律 46.2 ③ · `#180` 教训:改算法后历史复算会用新公式而行上看不出来):`pe_sum` = 旧 Σ市值 ÷ Σ(市值 ÷ PE)·
   `local_ttm_sum` = Σ市值 ÷ Σ TTM 净利(财报直算 · 不再依赖个股 PE 有无)。

expand-only(铁律 35):建两表 + 加两列;downgrade 收回。写方 = `src/fetch/valuation_local.py`。

Revision ID: 0263
Revises: 0262
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0263"
down_revision: str | Sequence[str] | None = "0262"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_T_PIT = "valuation_pit_fundamentals"
_T_LOCAL = "valuation_local_daily"


def upgrade() -> None:
    op.create_table(
        _T_PIT,
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column(
            "report_period",
            sa.Text(),
            nullable=False,
            comment="YYYYQn · 与 financial_statements 同",
        ),
        sa.Column(
            "avail_date",
            sa.Date(),
            nullable=False,
            comment="该期报表可用日 = 公告日 · 缺时法定截止日",
        ),
        sa.Column(
            "ann_basis",
            sa.Text(),
            nullable=False,
            comment="announced = financial_statements.announcement_date · deadline = 法定披露截止日(更保守)",
        ),
        sa.Column(
            "ttm_net_profit_wan",
            sa.Numeric(20, 2),
            nullable=True,
            comment="TTM 归母净利(万元 · 亏损为负)",
        ),
        sa.Column(
            "ttm_revenue_wan", sa.Numeric(20, 2), nullable=True, comment="TTM 营业总收入(万元)"
        ),
        sa.Column("equity_wan", sa.Numeric(20, 2), nullable=True, comment="MRQ 归母股东权益(万元)"),
        sa.Column("ytd_net_profit_wan", sa.Numeric(20, 2), nullable=True),
        sa.Column("fy_prev_net_profit_wan", sa.Numeric(20, 2), nullable=True),
        sa.Column("ytd_prev_net_profit_wan", sa.Numeric(20, 2), nullable=True),
        sa.Column("computed_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("code", "report_period", name="pk_valuation_pit_fundamentals"),
    )
    op.create_index("ix_valuation_pit_code_avail", _T_PIT, ["code", "avail_date"])
    op.execute(
        f"COMMENT ON TABLE {_T_PIT} IS "
        "'W1 拍板 1 · 时点财报底座:每(code, 期)一行 · avail_date = 公告日(缺时法定截止日 · ann_basis)· "
        "TTM = 上年 FY + 本年 YTD − 上年同期 YTD(最新期为年报时 = FY)· 上年任一缺 ⇒ NULL 不猜 · 全量重建'"
    )
    op.create_table(
        _T_LOCAL,
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("close", sa.Numeric(14, 4), nullable=True),
        sa.Column("mv_yi", sa.Numeric(16, 4), nullable=True, comment="总市值(亿)= 收盘 × 总股本"),
        sa.Column(
            "pe_ttm",
            sa.Numeric(14, 4),
            nullable=True,
            comment="总市值 ÷ TTM 归母净利 · 亏损为负 · TTM 缺 ⇒ NULL",
        ),
        sa.Column("pb", sa.Numeric(14, 4), nullable=True, comment="总市值 ÷ MRQ 归母权益"),
        sa.Column("ps_ttm", sa.Numeric(14, 4), nullable=True, comment="总市值 ÷ TTM 营业总收入"),
        sa.Column(
            "dv_ttm",
            sa.Numeric(10, 4),
            nullable=True,
            comment="近 12 月(按除权日 · 实施)每股税前现金分红 ÷ 收盘 × 100 · 无分红 ⇒ NULL",
        ),
        sa.Column("ttm_net_profit_wan", sa.Numeric(20, 2), nullable=True),
        sa.Column("ttm_revenue_wan", sa.Numeric(20, 2), nullable=True),
        sa.Column("equity_wan", sa.Numeric(20, 2), nullable=True),
        sa.Column("div12m_per_share", sa.Numeric(12, 6), nullable=True),
        sa.Column(
            "fs_period",
            sa.Text(),
            nullable=True,
            comment="用的哪一期(时点:avail_date ≤ trade_date 的最新期)",
        ),
        sa.Column("fs_avail_date", sa.Date(), nullable=True),
        sa.Column("ann_basis", sa.Text(), nullable=True),
        sa.Column("computed_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("code", "trade_date", name="pk_valuation_local_daily"),
    )
    op.create_index("ix_valuation_local_daily_date", _T_LOCAL, ["trade_date"])
    op.execute(
        f"COMMENT ON TABLE {_T_LOCAL} IS "
        "'W1 拍板 1 · 本地估值 + 依据(每 code 每交易日一行 · 含 iFinD 日更日 = 对账面)· "
        "写回 daily_basic_daily 只碰 source_vendor <> ifind 的行并标 local · 与 iFinD 行逐列对账 ≥98.8% 才开 apply(DEC-241)'"
    )
    op.add_column(
        "sw_industry_daily",
        sa.Column(
            "valuation_basis",
            sa.Text(),
            nullable=True,
            comment="pe_sum = Σ市值 ÷ Σ(市值 ÷ PE)(2026-09-25 前唯一口径)· local_ttm_sum = Σ市值 ÷ Σ TTM 净利(财报直算)",
        ),
    )
    op.add_column(
        "index_valuation_daily",
        sa.Column(
            "valuation_basis",
            sa.Text(),
            nullable=True,
            comment="pe_sum = Σ市值 ÷ Σ(市值 ÷ PE)(2026-09-25 前唯一口径)· local_ttm_sum = Σ市值 ÷ Σ TTM 净利(财报直算)",
        ),
    )


def downgrade() -> None:
    op.drop_column("index_valuation_daily", "valuation_basis")
    op.drop_column("sw_industry_daily", "valuation_basis")
    op.drop_index("ix_valuation_local_daily_date", table_name=_T_LOCAL)
    op.drop_table(_T_LOCAL)
    op.drop_index("ix_valuation_pit_code_avail", table_name=_T_PIT)
    op.drop_table(_T_PIT)
