"""DEC-065 · decisions.stock_code 改 nullable 真核支持期货代码(2026-05-13 真核 P0 治本)

Revision ID: 0011
Revises: 0010
Create Date: 2026-05-13

✅ 触发(2026-05-13 真核审计第 2 轮深追后发现):
   - 真核 cross-cutting bug:商品期货 / 生猪期货 task 真核调 record_decision MCP
     必 fail · stock_code Field 真核 6 位纯数字 + PG NOT NULL + FK→stocks · 期货代码全 reject
   - 真核根因:0001 schema 早期只考虑 A 股 · DEC-065 加 domain 3 enum 时漏改 stock_code
   - 真核 by design:商品期货.md L60 SQL `WHERE source_chain->>'symbol' = '<期货代码>'` ·
     暗示期货代码走 source_chain JSONB · 但 stock_code NOT NULL 不允许期货 task 传 NULL
   - 真核测试漏域:36 项 pytest 全跑 stocks fixture · 期货 case 0 测试 · ship 后真核会 fail

✅ 真核改动(本 migration):
   - decisions.stock_code: NOT NULL → NULL(allow NULL for 期货 task)
   - FK fk_decisions_stocks 真核保留(MATCH SIMPLE 默认 NULL 不查 FK 真核 OK)
   - PostgreSQL 18 nullable FK 真核完美支持(联网 verify 2026-05-13)

✅ 真核配套(本 session 一并 ship):
   - record_decision MCP pydantic DecisionInput.stock_code: str → str | None
   - record_decision MCP 加 symbol Optional 字段(期货代码 · max_length=20)
   - record_decision MCP _build_source_chain 加 symbol → JSONB(对齐商品期货.md by design)
   - record_intraday_analysis MCP stock_codes validator 真核放宽(支持 stocks 6 位 + 期货格式)
   - tests 加期货 fixture(LH2511 / IF2509 等)+ ~10 项期货测试

防回归铁律 11:本 migration 改 NOT NULL → NULL · 真核 stocks task INSERT 仍要求 stock_code 必填
(由 record_decision MCP pydantic model_validator 强制 · domain="stocks" → stock_code 必填)·
PG 层 NULL allow 仅给 commodity_futures / lh_pig domain 用。

衔接:
- master_plan_v2 第 18.5 节 PG schema(真权威源 · 同步更新)
- master_plan_v2 第 18.2.2 record_decision MCP pydantic(同步加 symbol 字段)
- 商品期货.md L60 SQL by design(symbol 走 source_chain JSONB)
- DEC-065 系统重设计真核 cross-cutting bug 完整闭环

真核回滚:downgrade 真核 NULL → NOT NULL(若真生产已有 NULL 行 · downgrade 真核 fail ·
故 production 真核回滚需用户当场拍板 + 数据迁移)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """真核 alter decisions.stock_code: NOT NULL → NULL.

    真核 PostgreSQL nullable FK MATCH SIMPLE 默认行为:
    - stock_code IS NULL → FK 不强制(行不需要 stocks 表匹配)
    - stock_code IS NOT NULL → FK 强制(必须存在于 stocks.code · 跟 stocks task 真核一致)

    真核业务规则强制:
    - record_decision MCP 真核 pydantic model_validator 真核 enforce:
        domain='stocks' → stock_code 必填(走 stocks 表 + FK)
        domain in ('commodity_futures','lh_pig') → stock_code 应空 + symbol 走 source_chain JSONB
    """
    op.alter_column(
        "decisions",
        "stock_code",
        nullable=True,
        existing_type=sa.Text(),
        existing_nullable=False,
    )


def downgrade() -> None:
    """真核回滚 NULL → NOT NULL.

    ⚠️ 真核回滚警告:若真生产已有 stock_code IS NULL 的行(commodity_futures/lh_pig domain) ·
    downgrade 真核 fail(违反 NOT NULL 约束)· 必须先 DELETE 或 UPDATE 期货 row · 然后才能 downgrade。
    """
    op.alter_column(
        "decisions",
        "stock_code",
        nullable=False,
        existing_type=sa.Text(),
        existing_nullable=True,
    )
