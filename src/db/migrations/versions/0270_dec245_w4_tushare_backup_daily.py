"""0270 · W4 四项事实类 tushare 日更备源核对账 `tushare_backup_daily` + `block_trade_history.source_vendor`(DEC-245 §6 · 拍板 6 · 2026-09-26)

## 病(PLAN-2026-09-25 §2.A W4 · 交接件段三)

09-24 对账:收盘行情 5,555 码 100% 一致 · 大宗 43 码 100% · 同花顺板块日 K 736 板块 100% · 全 A 宇宙 5,567 vs 5,569 差两只当日新上市
—— 四项都是事实类,tushare 零配额、15:00 ~ 17:00 到;而 iFinD 那一侧 09-18 曾因基础池烧穿「宇宙先于收盘行抛 −4301」整日 0 行。
拍板 6:**换写方 = tushare 作日更备源核对 + 补缺,iFinD 主源不动**(不换主源 · DEC-230 单写方原则不改)。

## 本迁移(expand-only · 铁律 35)

1. 新表 `tushare_backup_daily`(一日一项一行 · PK (trade_date, item)):写方 `src/fetch/tushare_backup.py` 17:20 / 20:20;
   读方 18:20 运维日报「W4 备源核对」段 —— 验收尺能为假:`missing_in_ifind` / `filled_rows` / `mismatch_rows` 每日印数,
   `tushare_rows` NULL = 备源没到(与 0 分开印)。
2. `block_trade_history` 加 `source_vendor text NOT NULL DEFAULT 'ifind'`:大宗逐笔此前无来源列(iFinD 写方整日替换),
   备源补缺行要标 tushare(只在 iFinD 整日无行时补;iFinD 20:00 复核成功会整日替换,备源行自然退)。
   现查(2026-09-26):无视图引用 `block_trade_history`(铁律 33 不触发)。

Revision ID: 0270
Revises: 0269
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0270"
down_revision: str | Sequence[str] | None = "0269"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tushare_backup_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column(
            "item",
            sa.Text(),
            nullable=False,
            comment="daily_quotes / block_trade_history / ths_concept_daily / a_share_universe",
        ),
        sa.Column(
            "ifind_rows",
            sa.Integer(),
            nullable=True,
            comment="iFinD 当日行数(宇宙 = 码数 · 取不到 NULL)",
        ),
        sa.Column(
            "tushare_rows",
            sa.Integer(),
            nullable=True,
            comment="tushare 当日行数 · NULL = 备源没到(与 0 分开)",
        ),
        sa.Column(
            "compared_rows", sa.Integer(), nullable=True, comment="两边都有、逐列比过的行 / 码数"
        ),
        sa.Column(
            "mismatch_rows", sa.Integer(), nullable=True, comment="比过的行里不一致的(容差外)"
        ),
        sa.Column(
            "missing_in_ifind",
            sa.Integer(),
            nullable=True,
            comment="tushare 有而 iFinD 缺的行 / 码数",
        ),
        sa.Column(
            "filled_rows",
            sa.Integer(),
            nullable=True,
            comment="本次按认证列补进主表的行数(行标 tushare · 0 也印)",
        ),
        sa.Column("note", sa.Text(), nullable=True, comment="失败原因 / 跳过原因(NULL = 正常跑完)"),
        sa.Column(
            "sample",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="不一致 / 缺行样本(≤10)",
        ),
        sa.Column(
            "run_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("trade_date", "item", name="pk_tushare_backup_daily"),
        comment="DEC-245 W4 · tushare 日更备源核对 + 补缺账(iFinD 主源不动)· 18:20 日报读",
    )
    op.add_column(
        "block_trade_history",
        sa.Column(
            "source_vendor",
            sa.Text(),
            nullable=False,
            server_default="ifind",
            comment="ifind(单写方整日替换)/ tushare(DEC-245 W4 · 只在 iFinD 整日无行时补)",
        ),
    )


def downgrade() -> None:
    op.drop_column("block_trade_history", "source_vendor")
    op.drop_table("tushare_backup_daily")
