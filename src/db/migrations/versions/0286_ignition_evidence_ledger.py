"""0286 · DEC-227 点火榜三种证据 kind 的前向收益账 `ignition_evidence_ledger`(`pending_work #827` · 纯 expand · 铁律 35)

| 项 | 改什么 | 为什么 |
|---|---|---|
| `#827` | 新表 `ignition_evidence_ledger`(数据日 × 方向 × 研究面成员一行) | 点火榜三种拉升早段证据(资金z5d/60d · 60 日新高 · 吸筹N日 · DEC-227)只在 20:08 证据包内存里算、只印进 markdown ⇒ 「上榜票 T+5 / T+10 相对方向内其他票」连续 4 周无读口(周会 §4 ⑥b)。每晚把**研究面全部成员**(含无证据的同侪)落一行,16:05 `payoff_ledger` 回填 t1 / t5 / t10 / t20 ⇒ kind 票与同方向同晚无 kind 票可比 |

写方 `src/fetch/ignition_evidence_ledger.py`(20:17 · 证据包之后独立重算同一个 `direction_ignition_board` · 不挂渲染路径);
读方 MCP `query_evidence_kind_ledger`(ledger-read)。无 view ⇒ 铁律 33 不适用。

Revision ID: 0286
Revises: 0285
Create Date: 2026-10-07
"""

from __future__ import annotations

from alembic import op

revision = "0286"
down_revision = "0285"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ignition_evidence_ledger (
            trade_date      date        NOT NULL,
            direction_key   text        NOT NULL,
            code            text        NOT NULL,
            court_day       date,
            name            text,
            member_sources  text[]      NOT NULL DEFAULT '{}',
            kinds           text[]      NOT NULL DEFAULT '{}',
            flow_z          numeric,
            new_high        boolean     NOT NULL DEFAULT false,
            accum_days      integer,
            has_evidence    boolean     NOT NULL DEFAULT false,
            ignited         boolean     NOT NULL DEFAULT false,
            close           numeric,
            t1_ret          numeric,
            t5_ret          numeric,
            t10_ret         numeric,
            t20_ret         numeric,
            t1_alpha        numeric,
            t5_alpha        numeric,
            t10_alpha       numeric,
            t20_alpha       numeric,
            created_at      timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, direction_key, code)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_ignition_evidence_ledger_code "
        "ON ignition_evidence_ledger (code, trade_date)"
    )
    op.execute(
        "COMMENT ON TABLE ignition_evidence_ledger IS "
        "'DEC-227 点火榜证据 kind 前向收益账(#827 · 0286)· 数据日 × 方向 × 研究面成员(key_stocks ∪ 链图)一行 · "
        "has_evidence = 资金z / N日新高 / 吸筹 任一 · 无证据成员 = 同方向同侪基线 · tN 由 payoff_ledger 16:05 回填'"
    )
    op.execute(
        "COMMENT ON COLUMN ignition_evidence_ledger.trade_date IS "
        "'数据日(点火榜实际用的 latest_ignition_day · 收益基准 = 该日收盘)'"
    )
    op.execute(
        "COMMENT ON COLUMN ignition_evidence_ledger.kinds IS "
        "'当晚该票在方向内点火榜上的全部 kind 原串(含 涨停 / 放量突破 等点火 kind;无 kind 的同侪为空数组)'"
    )
    op.execute(
        "COMMENT ON COLUMN ignition_evidence_ledger.flow_z IS "
        "'资金z5d/60d 读数(≥ FLOW_Z_ON_BOARD 才上榜;研究面成员都有读数时照落,便于看阈值附近)'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ignition_evidence_ledger")
