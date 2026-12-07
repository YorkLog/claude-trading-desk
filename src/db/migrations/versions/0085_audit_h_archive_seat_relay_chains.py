"""审计 H 组 · 归档退役 seat_relay_chains 表(游资接力链改靠 hot_money_detail)

Revision ID: 0085
Revises: 0084
Create Date: 2026-06-17

⚠️ 全系统审计 H 组钦定(2026-06-17 · 用户拍板"理顺半残接力链:归档")· 重大变更需用户当场拍板
详见 docs/FULL_SYSTEM_AUDIT_2026-06-17_REPORT.md 附录 + docs/proposals/AUDIT_FIX_EXECUTION_PLAN_2026-06-17.md H 组
   + .claude/rules/development.md 铁律 33(view)/ 铁律 35(expand/contract)

## 为什么(审计附录 · seat_relay_chains 半残)

seat_relay_chains 517 行 **全 chain_depth=1**(单跳 · 从未形成真多级接力链)· 建在营业部级
`actions.seat_id`(指向 seats 营业部席位 · 非游资名)· 真游资名(章盟主/苏南帮等)在 tushare
`hot_money_list`(110)/`hot_money_detail`(1773 · hm_name 每日 live)。按原样接 = 把"认不出
游资是谁、没真链条"的残数据摆给 LLM。用户拍板:游资接力判读改靠 hot_money_detail 每日
hm_name 序列(LLM 推理 · query_hot_money_detail)· seat_relay_chains + compute job 归档退役。

## 铁律35 expand/contract(本 = contract 段)

DROP 前坐实"已无运行中代码写/读 seat_relay_chains":
- writer = job_compute_seat_relay_chains_eod(本批已从 intel_jobs.py 删除 · 同批 commit)·
  scheduler 重启后无 job 写。
- reader = 0 live(全仓 grep:仅 backups/skills_global 的 [PG:seat_relay_chains] 伪语法 ·
  非 runtime · H 组同批改为 query_hot_money_detail)· 无 MCP query 工具。
- 部署序:① 删 job 代码 commit → pm2 重启 scheduler(停写 live)→ ② 再 alembic upgrade 0085(本步)。

## 铁律33(view)+ FK 安全

seat_relay_chains:**0 view 依赖 · 0 inbound FK**(2026-06-17 真库 pg_depend probe 实证)·
无 view 需 refresh · drop 无级联破坏。⚠️ **traders/seats 保留不动**(54/142 行营业部数据 ·
有 china_market_traders MCP + lhb_writer live readers + actions 外键 · 审计"0行空壳"经实库
证伪 · 用户拍板保留)。

## 0 MCP reader → 无需 Cowork app 重启(仅 scheduler 重启)

downgrade 完整重建 0006+0007 schema(16+4 列 + 5 索引 + 2 check · 空表 · 数据已归档不还原)。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0085"
down_revision: str | Sequence[str] | None = "0084"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """contract · DROP seat_relay_chains(级联删其索引/约束 · 0 view 0 FK 安全)。"""
    op.drop_table("seat_relay_chains")


def downgrade() -> None:
    """还原 · 重建 seat_relay_chains 全 schema(= 0006 create + 0007 +4列/+2索引/+1check · 空表)。"""
    op.create_table(
        "seat_relay_chains",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("stock_code", sa.String(10), nullable=False),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("seat_in", sa.String(200), nullable=False),
        sa.Column("seat_out", sa.String(200), nullable=False),
        sa.Column("amount_in", sa.BigInteger, nullable=True),
        sa.Column("amount_out", sa.BigInteger, nullable=True),
        sa.Column("net_amount", sa.BigInteger, nullable=True),
        sa.Column("relay_type", sa.String(20), nullable=True),
        sa.Column(
            "confidence",
            sa.Numeric(3, 2),
            sa.CheckConstraint(
                "confidence IS NULL OR confidence BETWEEN 0 AND 1",
                name="ck_seat_relay_confidence",
            ),
            nullable=True,
        ),
        sa.Column("chain_depth", sa.Integer, nullable=True),
        sa.Column("chain_position", sa.Integer, nullable=True),
        sa.Column("prev_seat_id", sa.String(200), nullable=True),
        sa.Column("next_seat_id", sa.String(200), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # 0007 新增 4 列
        sa.Column("days_gap", sa.Integer, nullable=True),
        sa.Column("decay_weight", sa.Numeric(8, 4), nullable=True),
        sa.Column("board_day_seq", sa.Integer, nullable=True),
        sa.Column("dupe_signature", sa.Numeric(8, 4), nullable=True),
    )
    # 0006 三索引
    op.create_index(
        "idx_relay_chains_stock_date", "seat_relay_chains", ["stock_code", "trade_date"]
    )
    op.create_index("idx_relay_chains_seat_in", "seat_relay_chains", ["seat_in"])
    op.create_index("idx_relay_chains_relay_type", "seat_relay_chains", ["relay_type"])
    # 0007 两索引
    op.create_index(
        "ix_seat_relay_prev_next", "seat_relay_chains", ["prev_seat_id", "next_seat_id"]
    )
    op.create_index(
        "ix_seat_relay_created_brin", "seat_relay_chains", ["created_at"], postgresql_using="brin"
    )
    # 0007 check
    op.create_check_constraint(
        "ck_seat_relay_decay_weight_range",
        "seat_relay_chains",
        "decay_weight IS NULL OR (decay_weight >= 0 AND decay_weight <= 1)",
    )
