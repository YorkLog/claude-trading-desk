"""DEC-163 批 1 · decisions 加 decision_class/target_position_pct/disconfirming_evidence + 刷 3 view(铁律33)

Revision ID: 0094
Revises: 0093
Create Date: 2026-07-12

⚠️ DEC-163 钦定(2026-07-12 · 用户四题拍板)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §5 批 1(度量卫生)

## 为什么(根因 · 主档 §1)

1. **decision_class**:校准/胜率 producer 现靠 source='scheduled_task' 过滤(挡对话污染),
   但同源内"分析判断 vs 成交事实回报"混算(eod_log 执行行 confidence=10 硬标进校准噪声)。
   三分类:candidate_verdict(漏斗对非持仓)/ portfolio_action(对持仓)/ execution(直报成交
   · eod_log 借道 user_dialogue 的行归此类)。execution 行豁免五件套(哲学 2 修订 2026-07-12
   用户拍板:成交事实不编造信心与证伪 · 分析判断永不豁免)。
2. **target_position_pct**:下注单目标权重制(DEC-159 qty_pct 扩展不推翻:qty_pct=本次动作
   增量 · target=目标总权重[决策层权威]· position_after 退役为派生展示)。0-1 小数,DB CHECK
   兜底 100x 错位(audit B6 历史事故型)。
3. **disconfirming_evidence**:反向证据门落库(DEC-134 只有口号零字段;Q2c 钦定 EV 进闸:
   ev>0 且 observe 必传 · supersede DEC-144 M3 · 闸逻辑批 2 上,列先行积累)。

## 改动(expand-only · 铁律 35 两段式第一段 · 照 0092 模板)

1. decisions 加 3 列(全 NULL 旧数据兼容):
   - decision_class TEXT + CHECK 枚举三值(消费方 SQL 过滤轴依赖 · 脏值边界拒绝)
   - target_position_pct NUMERIC + CHECK 0-1(100x 错位 DB 兜底)
   - disconfirming_evidence TEXT
2. **铁律 33:DROP+CREATE 3 view**(view_stocks/futures/lh_decisions · SELECT * 展开)。
3. `_DECISIONS_INSERT_COLUMNS` 同步:**需同步**(3 新列进 INSERT · record_decision.py 同批改
   · parity 测试守护)。

## 真核现状(动手前 · 2026-07-12)

双库 head=0093 · decisions 80 列(无本 3 列)· 976 行 · 3 view 为 0092 版(SELECT * 展开)。
本 migration = 本系统事故高发型(动 decisions+3 view)· 单独窗 apply + pm2 重启 + app 重启
(铁律 35 原子部署三步)· parity 测试守护。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0094"
down_revision: str | Sequence[str] | None = "0093"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _recreate_views() -> None:
    """DROP + CREATE 3 view 重新展开 *(照抄 0092/0086 模板 · 铁律33)."""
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
    """ADD 3 列(nullable · decision_class/target CHECK 兜底)· refresh 3 view."""
    op.add_column(
        "decisions",
        sa.Column("decision_class", sa.Text, nullable=True),
    )
    op.add_column(
        "decisions",
        sa.Column("target_position_pct", sa.Numeric, nullable=True),
    )
    op.add_column(
        "decisions",
        sa.Column("disconfirming_evidence", sa.Text, nullable=True),
    )
    # 枚举 CHECK:消费方(校准/胜率 6 处 SQL)按 decision_class 过滤 · 脏值边界拒绝(NULL=旧数据)
    op.create_check_constraint(
        "ck_decisions_decision_class",
        "decisions",
        "decision_class IS NULL OR decision_class IN "
        "('candidate_verdict', 'portfolio_action', 'execution')",
    )
    # 0-1 小数 CHECK:100x 错位 DB 兜底(pydantic ge/le 是第一道 · audit B6 历史事故型)
    op.create_check_constraint(
        "ck_decisions_target_position_pct",
        "decisions",
        "target_position_pct IS NULL OR (target_position_pct >= 0 AND target_position_pct <= 1)",
    )
    _recreate_views()


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view · drop 约束+3 列 · 重建 view(可逆 · 铁律35)."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.drop_constraint("ck_decisions_target_position_pct", "decisions", type_="check")
    op.drop_constraint("ck_decisions_decision_class", "decisions", type_="check")
    op.drop_column("decisions", "disconfirming_evidence")
    op.drop_column("decisions", "target_position_pct")
    op.drop_column("decisions", "decision_class")
    _recreate_views()
