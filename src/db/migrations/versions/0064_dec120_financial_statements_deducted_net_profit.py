"""DEC-120 · financial_statements 加扣非净利润字段(Serenity 财报口径补全)

Revision ID: 0064
Revises: 0063
Create Date: 2026-06-07

✅ DEC-120 钦定(2026-06-07 · 用户当场拍板 · 接 DEC-116 卡点透镜 · Serenity 方法论增量补全)
   ⚠️ 重大变更需用户当场拍板 · 不允许凭感觉删除字段
   ⚠️ 详见 docs/decisions/DEC-120-serenity-chokepoint-lens-increment-2026-06-07.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案 + git blame

## 真改动

financial_statements 加 1 列:
- deducted_net_profit · 扣非净利润(万元)· 归母扣除非经常性损益后

背景(Serenity 财报口径战 · Agent 3 审计真缺口):financial_statements 原仅 net_profit(归母 ·
0014),无扣非 → 无法识别"利润靠政府补助/投资收益/公允价值变动撑"(扣非 << 归母 = 主业变现弱)。
DEC-117 §20 已用 tushare fina_indicator_vip 偏序补毛利率/ROE → 同源 profit_dedt 偏序补扣非。

## 单位

- tushare fina_indicator.profit_dedt 单位=元 · ÷10000 → 万元(对齐 net_profit 列 · yaml unit_conversions)

## 铁律 33(view 守护)

- financial_statements **无任何 view 引用**(grep `CREATE VIEW.*financial_statements|FROM financial_statements`
  → 0 命中 · 仅 decisions/candidate_pool 有 view)· 故 ADD COLUMN **无需 refresh view** · 铁律 33 N/A。

## 消费

- query_financial_statements MCP(加 select_cols)· industry_chain_research Phase 5 卡点真伪(扣非 vs 归母背离)
- 数据填充:tushare_supplement EOD 17:00 job(yaml financial_statements 段 profit_dedt)· 历史回填随下次 EOD
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "financial_statements",
        sa.Column(
            "deducted_net_profit",
            sa.Numeric(18, 2),
            comment="扣非净利润(万元)· 归母扣除非经常性损益 · DEC-120 · tushare profit_dedt ÷10000",
        ),
    )


def downgrade() -> None:
    # 严格逆操作 · 防回归铁律 11
    op.drop_column("financial_statements", "deducted_net_profit")
