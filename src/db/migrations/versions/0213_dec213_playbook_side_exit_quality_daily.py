"""0213 · DEC-213 expand(PLAN-2026-09-02 4.2 / 4.6 / 4.10):`playbook_outcomes.side` + 新表 `exit_quality_daily`

## 先说 4.2 里**没有**的那一半:`target_reached` 不需要 DB CHECK

DEC-213 §1.2 / PLAN 4.2 写「`EvidenceTagLiteral` 加 `target_reached`(DB CHECK + MCP Literal + spec 三处同批)」,
B 轮总控开工件写「查 `ck_decisions_evidence_tag` 现名」。**2026-09-03 现查:两库都没有这条约束,
`decisions` 上也没有 `evidence_tag` 列** —— `evidence_tag` 只在 `record_decision.py:5415` 落进 `update_log` jsonb
(`{"audit": "dec128_evidence_tag", "evidence_tag": …}`),枚举的唯一硬闸是 MCP `EvidenceTagLiteral`(:193)。
⇒ 第四值 `target_reached` **只有 MCP Literal(W4-A 4.2)+ spec(W4-B 4.12)两处**,本迁移**不动 `decisions`,
三视图不 DROP/CREATE**(铁律 33 不触发)。DEC-213 §1.2 的「DB CHECK」措辞由总控同批订正。

## 两处各加什么(纯 expand · 铁律 35)

### ① `playbook_outcomes.side text`(4.6 · 兑现 advisory 腿生命周期)

| 列 | 语义 | 谁写 · 谁读 |
|---|---|---|
| `side` | `'buy' / 'sell'` · NULL = 上线前的行(无 side 口径,读方按旧口径归类,不回填不猜) | **W4-A 4.6** 在 `close_trigger` 19:10 回填时按 `trigger_ledger.arm_side` 写;读方:周会 KPI「advisory fired→处置分布」按 side 分号(W4-B)· 卖出腿 tN 取反号或分桶 |

病灶(lane-L2 F-05):反事实台账给**信息腿**记「卖出滑点」—— 一张表里买卖两向的 t1/t3/t5 混在同一列,
方向反的 tN 拉平均值 ⇒ 周会 KPI 读不出腿型真实赔率。

### ② 新表 `exit_quality_daily`(4.10 · 常驻量尺 · DEC-213 §1.4)

一行 = **一个持仓周期在某个计算日的出场质量快照**:开仓中每日一行(`cycle_state='open'`),
清仓归档时再落一行终态(`cycle_state='closed'`)。周期键沿用 `holdings.cycle_seq` / `holding_cycles.cycle_seq`
(0115 ISSUE-G 归档口径),不另造周期 id。**写方 = W4-A 4.10 新 job `src/fetch/exit_quality.py`(16:10 · `payoff_ledger` 之后)**;
读方:证据包持仓段每仓一行「距 MFE −x% · 已回吐 y% · 距目标 z%」(W4-A)· 周会表⑥(W4-B)· SELF_CHECKS 一行(总控)。

| 列 | 含义(全部按 **前复权 `daily_quotes_qfq`** 算;`price_basis` 记口径) |
|---|---|
| `entry_vwap` / `exit_vwap` | 周期买入 / 卖出成交均价(`cost_basis_history`;open 行 `exit_vwap` NULL) |
| `mfe_high` / `mfe_close` / `mfe_on` | 持仓期最大有利幅度(%):按最高价 / 按收盘价(**两者并列** —— 极端一日插针的周期只看 high 会把回吐算大,DEC-213 §1.4「本判据无法区分」条)· 峰值日 |
| `mae` / `mae_on` | 最大不利幅度(%)· 谷值日 |
| `capture_ratio` | 已落袋 / 曾到过 = `(exit_vwap − entry_vwap) / (峰值价 − entry_vwap)`(open 行以现价代 exit) |
| `giveback_pct` | 距峰回吐(%)= `(峰 − 出场) / 峰`;基线 n=20 均 12.7 / sd 9.1 ⇒ 两样本 MDE ≈ 5.6pp,**≥20 个新周期再判**(铁律 42.1) |
| `days_mfe_to_exit` | 峰值日 → 出场日的交易日数 |
| `post_exit_t5 / t10 / t20` | 出场后 5 / 10 / 20 日该票涨幅(%)—— 「卖早了」的度量(closed 行 · 到期回填) |
| `realize_target` / `target_touched` / `target_touched_on` / `unrealized_at_target` | 单键锁定的兑现价(`decisions.target_prices.realize_target` · DEC-213 §1.2)· 是否触及 · 首触日 · 触及当日未兑现比例 |
| `origin` | `'system' / 'owner' / 'mixed'`(DEC-210 D-2 口径;D 轮之前允许 NULL) |
| `measurable` / `unmeasurable_reason` | `holdings.ledger_gap_n > 0` 的周期标 `measurable=false`(账本缺口 ⇒ 均价不可信),原因必填 |
| `price_basis` | 默认 `'qfq'`;因子缺时写 `'raw'` 并在 `meta` 记缺口(禁 COALESCE 回原价 · DEC-212 §1.6) |

**基线与「本判据无法区分」写进 job docstring**(DEC-213 §1.4),本迁移只落载体。

## 视图(铁律 33)

`pg_views.definition ~ 'playbook_outcomes\\b'` 零命中(生产 2026-09-03 现查)⇒ 配套 refresh 0 个 view;新表无视图。

## downgrade

drop 新表 + drop `side` 列与其 CHECK(回滚会丢 `side` 回填与 exit_quality 全部快照 —— 量尺可重算,不是账本)。

施工序列:PLAN-2026-09-02 4.2 / 4.6 / 4.10(总控迁移 · W4-A 代码)· 设计 DEC-213 §1.1 / §1.4 · 拍板 DEC-210 B-2 / B-3。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0213"
down_revision = "0212"
branch_labels = None
depends_on = None

_SIDES = ("buy", "sell")
_ORIGINS = ("system", "owner", "mixed")
_CYCLE_STATES = ("open", "closed")


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    # ── ① playbook_outcomes.side(DEC-213 §1.1 · PLAN 4.6)──
    op.execute("ALTER TABLE playbook_outcomes ADD COLUMN IF NOT EXISTS side text")
    op.execute(
        "ALTER TABLE playbook_outcomes ADD CONSTRAINT ck_playbook_outcomes_side "
        f"CHECK (side IS NULL OR side IN ({_lst(_SIDES)}))"
    )
    op.execute(
        "COMMENT ON COLUMN playbook_outcomes.side IS "
        "'腿方向 buy/sell(= trigger_ledger.arm_side · 19:10 回填时写)· NULL = 上线前无 side 口径的旧行,"
        "读方按旧口径归类不猜 · 卖出腿 tN 取反号或分桶 · DEC-213 §1.1 · PLAN 4.6 · 2026-09-03'"
    )

    # ── ② exit_quality_daily(DEC-213 §1.4 · PLAN 4.10)──
    op.create_table(
        "exit_quality_daily",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("as_of", sa.Date(), nullable=False, comment="计算日(16:10 job 的交易日)"),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column(
            "cycle_seq",
            sa.Integer(),
            nullable=False,
            comment="= holdings.cycle_seq(开仓中)/ holding_cycles.cycle_seq(已归档)· 0115 周期口径",
        ),
        sa.Column("cycle_state", sa.Text(), nullable=False, comment="open / closed"),
        sa.Column("opened_on", sa.Date(), nullable=True),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("entry_vwap", sa.Numeric(18, 4), nullable=True),
        sa.Column("exit_vwap", sa.Numeric(18, 4), nullable=True, comment="open 行 NULL"),
        sa.Column("mfe_high", sa.Numeric(8, 4), nullable=True, comment="最大有利幅度 % · 按最高价"),
        sa.Column(
            "mfe_close",
            sa.Numeric(8, 4),
            nullable=True,
            comment="最大有利幅度 % · 按收盘价(插针对照)",
        ),
        sa.Column("mfe_on", sa.Date(), nullable=True, comment="峰值日"),
        sa.Column("mae", sa.Numeric(8, 4), nullable=True, comment="最大不利幅度 %"),
        sa.Column("mae_on", sa.Date(), nullable=True),
        sa.Column("capture_ratio", sa.Numeric(8, 4), nullable=True, comment="已落袋 / 曾到过"),
        sa.Column("giveback_pct", sa.Numeric(8, 4), nullable=True, comment="距峰回吐 %"),
        sa.Column(
            "days_mfe_to_exit", sa.Integer(), nullable=True, comment="峰值日→出场日 交易日数"
        ),
        sa.Column("post_exit_t5", sa.Numeric(8, 4), nullable=True, comment="出场后 5 日涨幅 %"),
        sa.Column("post_exit_t10", sa.Numeric(8, 4), nullable=True),
        sa.Column("post_exit_t20", sa.Numeric(8, 4), nullable=True),
        sa.Column(
            "realize_target",
            sa.Numeric(18, 4),
            nullable=True,
            comment="单键锁定的兑现价 · DEC-213 §1.2",
        ),
        sa.Column("target_touched", sa.Boolean(), nullable=True),
        sa.Column("target_touched_on", sa.Date(), nullable=True),
        sa.Column(
            "unrealized_at_target",
            sa.Numeric(8, 4),
            nullable=True,
            comment="首触兑现价当日仍未兑现的比例",
        ),
        sa.Column(
            "origin", sa.Text(), nullable=True, comment="system / owner / mixed · DEC-210 D-2"
        ),
        sa.Column("measurable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "unmeasurable_reason",
            sa.Text(),
            nullable=True,
            comment="ledger_gap 等 · measurable=false 时必填",
        ),
        sa.Column("price_basis", sa.Text(), nullable=False, server_default="qfq"),
        sa.Column("meta", JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "account_id", "code", "cycle_seq", "as_of", name="uq_exit_quality_daily_cycle_day"
        ),
        sa.CheckConstraint(
            f"cycle_state IN ({_lst(_CYCLE_STATES)})", name="ck_exit_quality_daily_cycle_state"
        ),
        sa.CheckConstraint(
            f"origin IS NULL OR origin IN ({_lst(_ORIGINS)})", name="ck_exit_quality_daily_origin"
        ),
        sa.CheckConstraint(
            "measurable OR unmeasurable_reason IS NOT NULL",
            name="ck_exit_quality_daily_unmeasurable_reason",
        ),
        sa.CheckConstraint(
            "price_basis IN ('qfq', 'raw')", name="ck_exit_quality_daily_price_basis"
        ),
        comment=(
            "出场质量常驻量尺(DEC-213 §1.4 · PLAN 4.10)· 一行 = 一个持仓周期在某计算日的快照 · "
            "开仓中每日一行 + 清仓归档一行终态 · 价格按前复权 · 写方 src/fetch/exit_quality.py 16:10"
        ),
    )
    op.create_index("ix_exit_quality_daily_as_of", "exit_quality_daily", ["as_of"])
    op.create_index("ix_exit_quality_daily_code", "exit_quality_daily", ["code", "cycle_seq"])


def downgrade() -> None:
    op.drop_index("ix_exit_quality_daily_code", table_name="exit_quality_daily")
    op.drop_index("ix_exit_quality_daily_as_of", table_name="exit_quality_daily")
    op.drop_table("exit_quality_daily")
    op.execute("ALTER TABLE playbook_outcomes DROP CONSTRAINT IF EXISTS ck_playbook_outcomes_side")
    op.execute("ALTER TABLE playbook_outcomes DROP COLUMN IF EXISTS side")
