"""0127 · `disclosure_date` 财报预约披露日历(治证据包 seg6「未来事件」的方向盲)

## 治的是什么(DEC-178 · 2026-08-12)

证据包 seg6 段名叫「**事件日历(未来14天)**」,但 `earnings_due` 的三个源
(`earnings_forecast` / `earnings_express` / `financial_statements`)**全部是已公告事件** ——
它们回答「过去 7 天谁出了财报」,回答不了「**未来谁要出财报**」。

⇒ 下注前看不到「这票后天出半年报」。**财报前重仓是明确风险**,而系统对它是盲的。

## 为什么是现在

2026-08-12 真调 `pro.disclosure_date(end_date='20260630')`:

    5,553 行 · 其中 **5,295 行 actual_date 为空(= 尚未披露)**
    pre_date 范围 20260716 ~ 20260831

**半年报披露高峰就在未来 19 天内。** 这条不接,8 月下旬每天都有票在没有预警的情况下出财报。

## 字段口径(⚠️ 别搞混三个日期)

| 列 | 含义 |
|---|---|
| `end_date` | **报告期**(20260630 = 半年报)· 不是查询日期,传错会返 0 行 |
| `pre_date` | **预约**披露日 —— 这才是「未来事件」的来源 |
| `actual_date` | **实际**披露日 · 为空 = 还没披露 |
| `ann_date` | 预约公告日 |

⚠️ tushare `ts_code` 带后缀(`002998.SZ`),本表 `code` 存**6 位裸码**,
与证据包 / `daily_quotes` 同构(同 `consensus_report_rc` 的处理)。

## 谁写 / 谁读 / 怎么用

- 写 = `src/fetch/disclosure_date.py`(每日 18:10 · 低频源,报告期切换时才大变)
- 读 = `evidence_pack` seg6 `earnings_due`(未来 14 天窗)
- 用 = 下注前知道「T+N 出财报」⇒ 财报前的仓位与止损由裁决庭自行裁量
       (**只进信息面,不做机械闸** —— 是否回避财报是判断不是规则)

铁律 33 N/A(新表无 view)· 铁律 35:纯 expand(新建表 · 零存量影响)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0127"
down_revision = "0126"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "disclosure_date",
        sa.Column("code", sa.String(16), nullable=False, comment="6 位裸码(已剥 tushare 后缀)"),
        sa.Column("end_date", sa.Date(), nullable=False, comment="报告期(20260630=半年报)"),
        sa.Column("pre_date", sa.Date(), nullable=True, comment="预约披露日 · 未来事件来源"),
        sa.Column("actual_date", sa.Date(), nullable=True, comment="实际披露日 · 空=尚未披露"),
        sa.Column("ann_date", sa.Date(), nullable=True, comment="预约公告日"),
        sa.Column(
            "source_vendor", sa.String(24), nullable=True, comment="来源(tushare disclosure_date)"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "end_date", name="pk_disclosure_date"),
        comment="财报预约披露日历 · 证据包 seg6「未来 14 天」的唯一未来事件源(DEC-178)",
    )
    # seg6 按「未来窗内 pre_date」查 ⇒ 该列建索引(全市场 5.5k 行/报告期,查 200 只票)
    op.create_index("ix_disclosure_date_pre", "disclosure_date", ["pre_date"])


def downgrade() -> None:
    op.drop_index("ix_disclosure_date_pre", table_name="disclosure_date")
    op.drop_table("disclosure_date")
