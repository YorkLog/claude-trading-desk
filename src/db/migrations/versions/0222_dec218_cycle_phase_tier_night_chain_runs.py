"""0222 · DEC-218 阶段 2 expand:`cycle_phase` 两列 · `active_directions.tier` / `retire_review_due` · `night_chain_runs` 新表

Revision ID: 0222
Revises: 0221
Create Date: 2026-09-04

## 治什么(DEC-218 D0 / D8 / D4 · 2026-09-04 用户拍板)

- **D0 决策立场 = 主力周期段**:`decisions.cycle_phase` 与 `active_directions.cycle_phase`,四值 CHECK
  (`accumulate` 吸筹 / `early_markup` 拉升早段 / `distribute` 派发 / `unknown` 判不出),**可空** ——
  阶段 2~3 期间旧链照跑(DEC-218 §5「不许半新半旧跑一晚」),写口(`record_decision` 必填 + 一致性闸:
  买入类 ∧ ≠ early_markup ⇒ 拒收)在代码侧同阶段落地;历史行 NULL 不触发 CHECK。
- **D8 方向两层**:`active_directions.tier`(`main` 明日主攻 ≤3 / `watch` 观察 · CHECK · 可空)+
  `retire_review_due`(DATE · 可空:`ebb_tail` 连续 10 td 或 `time_stop_date` 到期 ⇒ 当晚必出去留判断)。
- **D4 六看门收一**:`night_chain_runs` 新表 = `night_chain_status`(08:50)的账本;`cowork_task_runs`
  随 §4.6 冻结 90 天后 DROP(`pending_work#375` · 2026-12-04)。
  唯一键 `(court_day, task, slot_no)`:问的是「庭日 D 的第 n 个槽跑成了没」——
  `court_day` 用 `src.core.time_utils.court_day()` 口径(北京 <18:00 归昨天),**不是** checkpoint 当日、
  也不是机器本地日(0221 决定 1 那段血泪注释守的同一件事)。
  `verdict` **刻意不上 CHECK**(同 0221 决定 2:形态还在长,发现新死法不该变成一次迁移),值域由
  `src/fetch/night_chain_status.py` 的 Python 常量管;读方须容未知值。
- **D5「`holding_horizon` CHECK 放开 NULL」**:现查(2026-09-04)两表 CHECK 已是
  `IS NULL OR IN ('core','swing','t1')`、列本就可空 ⇒ 本迁移**不动**;「新行写 NULL」是代码侧
  (`record_decision` 停派生 · `_sync_holding_horizon` 删)的事。

## 铁律 33:`decisions` ADD COLUMN ⇒ 同迁移 DROP + CREATE 3 个 `SELECT *` 视图
   (`view_stocks_decisions` / `view_futures_decisions` / `view_lh_decisions` · 照 0074 模板)。
   `v_holding_origin`(0216 / 0217)是**显式列**定义、不含 `decisions.*`,ADD COLUMN 不影响它 ⇒ 不动
   (重抄 99 行 DDL 只会引入漂移;`test_decisions_view_table_parity` 也只核那三个)。
## 铁律 35:纯 expand,不 drop 任何列;contract 见 `pending_work#375`。旧代码零感知(全部可空,无默认值改变)。

## 真测验证

```sql
SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
 WHERE conname IN ('ck_decisions_cycle_phase','ck_active_directions_cycle_phase','ck_active_directions_tier');
SELECT column_name FROM information_schema.columns WHERE table_name='view_stocks_decisions' AND column_name='cycle_phase';
SELECT count(*) FROM night_chain_runs;
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0222"
down_revision = "0221"
branch_labels = None
depends_on = None

_CYCLE_PHASES = "('accumulate', 'early_markup', 'distribute', 'unknown')"
_TIERS = "('main', 'watch')"
_DECISION_VIEWS = ("view_stocks_decisions", "view_futures_decisions", "view_lh_decisions")


def _recreate_decision_views() -> None:
    """铁律 33 · DROP + CREATE 3 个 SELECT * 视图重新展开列(照 0074 / 0022 模板)."""
    for v in _DECISION_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {v}")
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def upgrade() -> None:
    # 1 · D0 · decisions.cycle_phase
    op.add_column(
        "decisions",
        sa.Column(
            "cycle_phase",
            sa.Text,
            nullable=True,
            comment=(
                "DEC-218 D0 主力周期段 · accumulate / early_markup / distribute / unknown · "
                "买入类必须 = early_markup(record_decision 一致性闸)· 0-LLM 可读的结构化列"
            ),
        ),
    )
    op.create_check_constraint(
        "ck_decisions_cycle_phase",
        "decisions",
        f"cycle_phase IS NULL OR cycle_phase IN {_CYCLE_PHASES}",
    )

    # 2 · D0 + D8 · active_directions 三列
    op.add_column(
        "active_directions",
        sa.Column(
            "cycle_phase",
            sa.Text,
            nullable=True,
            comment="DEC-218 D0 方向级主力周期段 · distribute 的方向不得列为主攻(D8)",
        ),
    )
    op.create_check_constraint(
        "ck_active_directions_cycle_phase",
        "active_directions",
        f"cycle_phase IS NULL OR cycle_phase IN {_CYCLE_PHASES}",
    )
    op.add_column(
        "active_directions",
        sa.Column(
            "tier",
            sa.Text,
            nullable=True,
            comment="DEC-218 D8 · main = 明日主攻(每晚 ≤3)/ watch = 观察方向(照常维护四价不上桌)",
        ),
    )
    op.create_check_constraint(
        "ck_active_directions_tier",
        "active_directions",
        f"tier IS NULL OR tier IN {_TIERS}",
    )
    op.add_column(
        "active_directions",
        sa.Column(
            "retire_review_due",
            sa.Date,
            nullable=True,
            comment=(
                "DEC-218 D8 退役硬判据到期日:lifecycle_stage='ebb_tail' 连续 10 个交易日 或 "
                "time_stop_date 到期 ⇒ 当晚研判场必出去留判断,不许「维持」带过"
            ),
        ),
    )

    # 3 · D4 · night_chain_runs
    op.create_table(
        "night_chain_runs",
        sa.Column("run_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "court_day",
            sa.Date,
            nullable=False,
            comment="庭日 · src.core.time_utils.court_day() 口径(北京 <18:00 归昨天)· 不是 checkpoint 当日",
        ),
        sa.Column("task", sa.Text, nullable=False, comment="Cowork 任务名(Layer2 name)"),
        sa.Column(
            "slot_no",
            sa.SmallInteger,
            nullable=False,
            comment="第几个时槽(1 起 · 同一条 cron 的小时列表顺序)· 0 = 手动补跑",
        ),
        sa.Column(
            "slot_expected_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
            comment="该槽 cron 期望 fire 时刻(北京)· 由 Layer2 cron + UTC+11 换算",
        ),
        sa.Column(
            "fired_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
            comment="真 fire 时刻 · NULL = 缺席",
        ),
        sa.Column(
            "verdict",
            sa.Text,
            nullable=False,
            comment=(
                "值域见 src/fetch/night_chain_status.py 常量 · **刻意不上 CHECK**(形态还在长)· 读方须容未知值 · "
                "形态:done / bailed_* (开场三问任一为退) / running / dead / absent"
            ),
        ),
        sa.Column(
            "bail_reason",
            sa.Text,
            nullable=True,
            comment="「一行退」原文(上游未 DONE / ckpt 已 DONE / 心跳未超时)",
        ),
        sa.Column(
            "heartbeat_last",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
            comment="ckpt 最后一行 HEARTBEAT ts",
        ),
        sa.Column(
            "final_path",
            sa.Text,
            nullable=True,
            comment="终稿路径(<任务>-<庭日>-final.md)· NULL = 未收工",
        ),
        sa.Column("session_id", sa.Text, nullable=True, comment="可空:缺席那一类没有 session"),
        sa.Column(
            "cause",
            sa.Text,
            nullable=True,
            comment="机械归因(quota / session_limit / api_529 / …)· 限额死因串解析",
        ),
        sa.Column("detail", JSONB, nullable=True),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
        comment="夜链每任务每槽的死活账本(DEC-218 D4 · night_chain_status 唯一写方 · 接替 cowork_task_runs)",
    )
    op.create_unique_constraint(
        "uq_night_chain_runs_day_task_slot", "night_chain_runs", ["court_day", "task", "slot_no"]
    )
    op.create_index("ix_night_chain_runs_day", "night_chain_runs", ["court_day"])

    # 4 · 铁律 33
    _recreate_decision_views()


def downgrade() -> None:
    for v in _DECISION_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {v}")
    op.drop_index("ix_night_chain_runs_day", table_name="night_chain_runs")
    op.drop_constraint("uq_night_chain_runs_day_task_slot", "night_chain_runs", type_="unique")
    op.drop_table("night_chain_runs")
    op.drop_column("active_directions", "retire_review_due")
    op.drop_constraint("ck_active_directions_tier", "active_directions", type_="check")
    op.drop_column("active_directions", "tier")
    op.drop_constraint("ck_active_directions_cycle_phase", "active_directions", type_="check")
    op.drop_column("active_directions", "cycle_phase")
    op.drop_constraint("ck_decisions_cycle_phase", "decisions", type_="check")
    op.drop_column("decisions", "cycle_phase")
    _recreate_decision_views()
