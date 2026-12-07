"""DEC-170 W2 · decisions 加 3 列(U5 冷却门 2 列 + U3 折价明细 1 列)+ refresh 3 view(铁律33/35)

Revision ID: 0102
Revises: 0101
Create Date: 2026-07-25

⚠️ DEC-170 钦定(2026-07-25 · 用户拍板 U3/U5 + Step 4 设计稿四问全过)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-170-ashare-adaptation-diagnosis-u1-u5-2026-07-25.md + docs/DEC-170-W2-design-2026-07-25.md

## 三列语义

- `incremental_evidence` TEXT:U5 冷却门(闸门 17)· 同标的当日第 2+ 次买入侧必填的增量证据
  (较前次新增了什么事实 · LLM 直传)· 治账本实锤的单日叠加(富创 7 次 / 某股 4 次 / 永太 3 次)。
- `same_day_seq` SMALLINT:该 code 当日(北京日界)第几次买入侧决策(代码层闸 17 填 · LLM 不传)·
  ≥3 = 硬警告标 · 周报按 same_day_seq>=3 派生计数。
- `ev_position_discount` JSONB:U3 进场赔率诚实化折价明细(代码层 _compute_ev_advisory 填)·
  {factor, ma5_dev, consec_limit_ups, pct5d_pctile, fund_leg1, ev_raw, odds_win, odds_loss} ·
  ev_computed 自本列非 NULL 起 = 折价后 EV(真实可下注口径);本列 NULL 的历史行 = 旧语义(未折价)·
  天然分界不回填不篡改。反向证据门改读本列 ev_raw(达标语义 = 赔率本身为正 · 设计稿 §1.4)。

## 铁律 33 + 铁律 35 配套

decisions 3 view(SELECT * 展开存储)· ADD COLUMN 不传播 → 同 migration DROP+CREATE 3 view
(照抄 0086/0081 模板 · CI test_decisions_view_table_parity 守护)。**expand-only**(纯加列无 drop ·
老代码不写新列只留 NULL)· 铁律35 三步原子部署:migration → pm2 重启 scheduler → 用户重启 Cowork app。

## 真核现状(2026-07-25 动手前)

- alembic head = 0101 · decisions 无此 3 列 · 3 view parity 干净
- 消费者核:query_decisions 走 view(refresh 覆盖)· winrate_strata/calibration producer 不读新列 ·
  飞书 pusher 不读新列 · 加列对全部下游透明(设计稿 §4.3 影响面表)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers
revision: str = "0102"
down_revision: str | Sequence[str] | None = "0101"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _recreate_views() -> None:
    """DROP + CREATE 3 view 重新展开 *(照抄 0086/0081 模板 · 铁律33)."""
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


def upgrade() -> None:
    """ADD 3 COLUMN(全 nullable · 无 CHECK 无 index · expand-only)· 然后 refresh 3 view(铁律33)."""
    op.add_column("decisions", sa.Column("incremental_evidence", sa.Text, nullable=True))
    op.add_column("decisions", sa.Column("same_day_seq", sa.SmallInteger, nullable=True))
    op.add_column("decisions", sa.Column("ev_position_discount", JSONB, nullable=True))
    _recreate_views()


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view · drop 3 column · 重建 view(可逆 · 铁律35 真测 downgrade)."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.drop_column("decisions", "ev_position_discount")
    op.drop_column("decisions", "same_day_seq")
    op.drop_column("decisions", "incremental_evidence")
    _recreate_views()
