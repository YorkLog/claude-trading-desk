"""0272 · expand:W5 筹码解封两表 `chip_cost_tushare_daily` / `chip_dist_tushare_daily`(数据层拍板 7 · DEC-247 · 2026-09-26)

## 为什么(PLAN-2026-09-25 §2.A W5 · 拍板 7(略))

DEC-230 §N(2026-09-17)停了 tushare `cyq_chips` 每价位明细(与 iFinD 筹码模型不是同一个量 · XXXXXX @09-16 获利盘 N vs N)。
拍板 7 把它**解封为独立量**(不是同口径备源):`cyq_perf` 分位成本(5 / 15 / 50 / 85 / 95 · 加权均价 · 获利盘 · 2018 起)全市场日更,
`cyq_chips` 每价位明细只存观察面(持仓 ∪ 候选 ∪ 在途腿 ∪ 覆盖宇宙 · 2026-09-26 现查 ≈ 300 只 · 每票每日 ≈ 184 价位行)。
09-24 对账(RESEARCH-2026-09-24 §3.7):获利盘相关 0.923 · 中位差 2.8 个百分点 · |差| 中位 6.6 ⇒ 卡面标「tushare 筹码模型」,与 iFinD 获利盘**不同句出现**。

## 两表(独立于 iFinD `chip_distribution_daily` · 那张不动)

| 表 | 写方(yaml) | 读方(首版 · 只印) |
|---|---|---|
| `chip_cost_tushare_daily`(PK 日 · 码 · 列名与 tushare `cyq_perf` 同名) | `chip_cost_tushare_daily` · evening(文档「每天 18~19 点更新」)· 分页 6000 | 做T 卡 `shadow_t.pressure_levels` 加「筹码 85% / 95%」两位 · 证据包筹码段单独一句(5/50/95 分位 · 宽 = (95−5)÷50 · 获利盘)· `record_decision` 兑现腿锚 advisory(不改 `realize_target`)· 18:20 日报校准行 + 与 iFinD 获利盘相关 / 中位差 |
| `chip_dist_tushare_daily`(PK 日 · 码 · 价位) | `chip_dist_tushare_daily` · evening · `by_code_list` 观察面 | 首版无卡面读方(压力位上方密度的取数面 · 研究对话 / 复算脚本直读)|

expand-only(铁律 35);downgrade drop 两表。

Revision ID: 0272
Revises: 0271
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0272"
down_revision: str | Sequence[str] | None = "0271"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chip_cost_tushare_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("his_low", sa.Numeric(14, 4), nullable=True, comment="历史最低(元)"),
        sa.Column("his_high", sa.Numeric(14, 4), nullable=True, comment="历史最高(元)"),
        sa.Column("cost_5pct", sa.Numeric(14, 4), nullable=True, comment="5 分位成本(元)"),
        sa.Column("cost_15pct", sa.Numeric(14, 4), nullable=True),
        sa.Column("cost_50pct", sa.Numeric(14, 4), nullable=True, comment="50 分位成本(元)"),
        sa.Column("cost_85pct", sa.Numeric(14, 4), nullable=True),
        sa.Column("cost_95pct", sa.Numeric(14, 4), nullable=True, comment="95 分位成本(元)"),
        sa.Column("weight_avg", sa.Numeric(14, 4), nullable=True, comment="加权平均成本(元)"),
        sa.Column("winner_rate", sa.Numeric(8, 3), nullable=True, comment="获利盘 %(tushare 模型)"),
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="tushare"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", "code", name="pk_chip_cost_tushare_daily"),
    )
    op.execute(
        "COMMENT ON TABLE chip_cost_tushare_daily IS "
        "'W5 拍板 7 · tushare cyq_perf 筹码分位成本与获利盘(2018 起 · 全市场日更 · 独立量)· 与 iFinD chip_distribution_daily 是两套模型 · "
        "卡面标「tushare 筹码模型」不与 iFinD 获利盘同句 · 读方 = 做T 压力位 85/95 · 证据包筹码段 · 兑现腿锚 advisory · 日报校准'"
    )
    op.create_table(
        "chip_dist_tushare_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("price", sa.Numeric(14, 4), nullable=False, comment="价位(元)"),
        sa.Column(
            "percent", sa.Numeric(8, 4), nullable=True, comment="该价位筹码占比 %(全价位求和 = 100)"
        ),
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="tushare"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", "code", "price", name="pk_chip_dist_tushare_daily"),
    )
    op.create_index(
        "ix_chip_dist_tushare_code_date", "chip_dist_tushare_daily", ["code", "trade_date"]
    )
    op.execute(
        "COMMENT ON TABLE chip_dist_tushare_daily IS "
        "'W5 拍板 7 · tushare cyq_chips 每价位筹码明细 · **只存观察面**(持仓 ∪ 候选 ∪ 在途腿 ∪ 覆盖宇宙 · tushare_dimensions.observation_ts_codes)· "
        "首版无卡面读方(压力位上方密度的取数面)· 09-17 停的「明细配 iFinD 获利盘」工具形态不恢复'"
    )


def downgrade() -> None:
    op.drop_table("chip_dist_tushare_daily")
    op.drop_table("chip_cost_tushare_daily")
