"""0337 · expand:`financial_statements` 加资本开支列 `capex`(台账 #1127 ·用户2026-11-08 系统维护会拍板(略))

## 为什么

FCF 直接法 = 经营现金流 − 资本开支。`ocf` 自 DEC-117 §20 起由 tushare `cashflow_vip.n_cashflow_act` 灌库,
而资本开支一直没有列 ⇒ 估值技能簇 FCF 深度节只能去 `get_financial_statement(cashflow)` 现抓细项再手算
(MAP-DATA「员工人数 / capex」行 · 2026-10-30 / 11-01 现查:tushare `cashflow` XXXXXX 2026-06-30
`c_pay_acq_const_fiolta` = N 元;`free_cashflow` 为 nan ⇒ 必须 ocf − capex 自算)。

## 口径(写死在列注释 · 与 `ocf` 同表同行同口径)

- 源字段 = tushare `cashflow_vip.c_pay_acq_const_fiolta`(购建固定资产、无形资产和其他长期资产支付的现金)· 写方同一次请求带回
  (`config/tushare_field_mapping.yaml::financial_statements_cashflow`)。
- **单位万元**(元 ÷ 10000)—— 本表绝对值列全部万元(0014 schema · DEC-117 §20 第 4 条);台账原文写「元」,
  但 `ocf` 是万元,`fcf = ocf − capex` 两边必须同单位 ⇒ 跟表走万元。
- **报告期年初至今累计**(与 `ocf` 同一张现金流量表同一行 · `report_type` 默认 1 = 合并报表累计;Q2 = 上半年 · Q4 = 全年),不是单季。
- 现金流出取正数(源值即正);源缺 / 空 ⇒ NULL(不当 0)。

## view 依赖(铁律 33)

现查生产 `pg_depend` / `pg_rewrite` @2026-11-12:无任何 view 引用 `financial_statements` ⇒ 不涉 view 重建。

expand-only(铁律 35):新列全 NULL 可加;写方 / 读口(`query_financial_statements` 读不到列时退回旧列集)同批改;
downgrade 收回该列。历史回填由 `scripts/backfill_financial_capex.py` 补(只补 capex · 幂等 · 先 `--dry-run`)。

Revision ID: 0337
Revises: 0336
Create Date: 2026-11-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0337"
down_revision: str | Sequence[str] | None = "0336"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: 列注释(单位词「万元」与 `config/data_dictionary.yaml` 同一个词 · `test_w8_data_dictionary` 核)
_CAPEX_COMMENT = (
    "资本开支(万元)· 购建固定资产、无形资产和其他长期资产支付的现金 · "
    "tushare cashflow_vip.c_pay_acq_const_fiolta ÷10000 · 报告期年初至今累计(与 ocf 同表同行同口径 · 非单季)· "
    "源缺 / 空 = NULL(不当 0)· 台账 #1127"
)


def upgrade() -> None:
    op.add_column(
        "financial_statements",
        sa.Column("capex", sa.Numeric(18, 2), nullable=True, comment=_CAPEX_COMMENT),
    )


def downgrade() -> None:
    op.drop_column("financial_statements", "capex")
