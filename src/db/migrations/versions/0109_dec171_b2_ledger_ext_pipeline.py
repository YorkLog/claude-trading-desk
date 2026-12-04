"""DEC-171 批2 ① · trigger_ledger 扩 6 列 + status/valid_window CHECK 扩枚举 + pipeline 列 + 刷 3 view

Revision ID: 0109
Revises: 0108
Create Date: 2026-08-02

⚠️ DEC-171 钦定(2026-08-01)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/redesign-2026-08/modules/design_C_trigger.md §1.1 + preflight_L §4.1/§5.1

## trigger_ledger 扩 6 列(design_C §1.1 · P0-1 合成案:ledger=盘中价格腿唯一宿主)

playbook_id(同预案多腿分组)/ leg(腿角色 CHECK 六值)/ template_id(竞价模板+版本,
可回放调参)/ overnight_risk(尾盘买入腿三键 JSONB,缺→B2 降级 advisory)/
last_check_at + last_check_result(扳机核对痕迹:放弃≠作废)。

## status CHECK 加 'vetoed'(哨兵白名单否决专用终态)

不复用 disarmed:反事实记账必须区分「哨兵否决」(要算否决质量)与「人工撤防」
(无反事实),前缀约定脆弱且不可索引(design_C §1.1)。

## valid_window CHECK 加 't+1_tail' —— ⚠️ 设计偏差记录

design_C 原文称「仅 Python 层 _arm_one 校验元组,无 DB migration」;但真库实查
(2026-08-02)存在 ck_trigger_ledger_valid_window CHECK(0091 建)——设计 agent
未真核到。**按真库修**:DROP+重建 CHECK 加 't+1_tail',否则尾盘腿武装直接
CheckViolation(铁律 16 教训:Agent 断言必须真测)。

## decisions.pipeline + trigger_ledger.pipeline(preflight §5.1 定型)

TEXT NOT NULL DEFAULT 'v1' + CHECK ('v1','v3') 两值(无 shadow 决议后 v3_shadow
全套已砍)。旧链零改动天然 'v1';新链写 'v3'。KPI 基线对比(43%→52%)与血缘审计
的隔离核心。PG11+ ADD COLUMN 带默认值 O(1) 不重写表。

## 配套 refresh 3 个 view(铁律 33 · 0107 同款范式 · preflight §7⑤)

decisions 挂 view_stocks/futures/lh_decisions(SELECT * 展开存储)· ADD COLUMN
不传播 → 同 migration DROP+CREATE 重展开。trigger_ledger 无挂 view(2026-08-02
pg_views 实查空,preflight §4.1 的 10 秒核完成)。

## 铁律 35:纯 expand;涉 MCP 代码(武装路径写新列)随下次 Cowork app 重启生效,
   在此之前 schema 领先 code = 新列全 NULL/'v1',零风险方向。
## DEC-164 shape 单代化:_mirror_item 增 playbook_id/leg/template_id 三键后,
   当晚全量 sync_mirror 重建一次(代码侧任务,部署单列明,不在本 migration)。

## 真测验证(post-upgrade · 双库)
```sql
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='ck_trigger_ledger_status';
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='ck_trigger_ledger_valid_window';
SELECT column_name FROM information_schema.columns WHERE table_name='decisions' AND column_name='pipeline';
SELECT count(*) FROM view_stocks_decisions WHERE pipeline='v1';  -- view 含新列且旧行全 v1
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0109"
down_revision = "0108"
branch_labels = None
depends_on = None


def _drop_decision_views() -> None:
    """⚠️ 铁律 33 对偶面(2026-08-02 修):view 以 SELECT * 在 CREATE 时展开列定义 →
    drop 被 view 依赖的列前必须先释放依赖,否则 PG 报 DependentObjectsStillExist
    (降级路径断裂 · 全量 pytest migration 往返测试 23 ERROR 的根因)。"""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")


def _recreate_decision_views() -> None:
    _drop_decision_views()
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def upgrade() -> None:
    # ── trigger_ledger 扩 6 列 ──────────────────────────────────────────
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "playbook_id",
            UUID(as_uuid=False),
            nullable=True,
            comment="同预案多腿共享(trade_plans.plan_id);NULL=旧式独立触发器",
        ),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column("leg", sa.Text, nullable=True, comment="腿角色(扳机路由+反事实分类)"),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "template_id",
            sa.Text,
            nullable=True,
            comment="竞价/尾盘条件模板标识+版本(如 auction_hot_money_v1)",
        ),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "overnight_risk",
            JSONB,
            nullable=True,
            comment="尾盘买入腿必填 {gap_stop_pct, event_flags[], expected_gap_p50}",
        ),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "last_check_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
            comment="扳机最近一次核对时刻(放弃≠作废,留当日核对痕迹)",
        ),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "last_check_result",
            sa.Text,
            nullable=True,
            comment="'pass' / 'fail:<机读原因码>'(每日扳机覆盖写)",
        ),
    )
    op.create_check_constraint(
        "ck_trigger_ledger_leg",
        "trigger_ledger",
        "leg IS NULL OR leg IN ('auction_entry','pullback_entry','tail_entry',"
        "'tail_exit','overnight_stop','intraday_stop')",
    )
    op.execute(
        "CREATE INDEX ix_trigger_ledger_playbook ON trigger_ledger (playbook_id) "
        "WHERE playbook_id IS NOT NULL"
    )

    # ── status CHECK 加 'vetoed' ────────────────────────────────────────
    op.drop_constraint("ck_trigger_ledger_status", "trigger_ledger", type_="check")
    op.create_check_constraint(
        "ck_trigger_ledger_status",
        "trigger_ledger",
        "status IN ('armed','fired','expired','disarmed','replaced','vetoed')",
    )

    # ── valid_window CHECK 加 't+1_tail'(真库有 CHECK,设计偏差按真库修)──
    op.drop_constraint("ck_trigger_ledger_valid_window", "trigger_ledger", type_="check")
    op.create_check_constraint(
        "ck_trigger_ledger_valid_window",
        "trigger_ledger",
        "valid_window IS NULL OR valid_window IN ('session','today','t+1_auction','t+1_tail')",
    )

    # ── pipeline 列(decisions + trigger_ledger)+ 刷 3 view(铁律 33)────
    op.add_column(
        "decisions",
        sa.Column(
            "pipeline",
            sa.Text,
            nullable=False,
            server_default=sa.text("'v1'"),
            comment="决策链代际:v1=旧链(default 零改动)/ v3=DEC-171 新链",
        ),
    )
    op.create_check_constraint("ck_decisions_pipeline", "decisions", "pipeline IN ('v1','v3')")
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "pipeline",
            sa.Text,
            nullable=False,
            server_default=sa.text("'v1'"),
            comment="同 decisions.pipeline(preflight §5.1)",
        ),
    )
    op.create_check_constraint(
        "ck_trigger_ledger_pipeline", "trigger_ledger", "pipeline IN ('v1','v3')"
    )
    _recreate_decision_views()


def downgrade() -> None:
    _drop_decision_views()  # 先释放 view 对 decisions.pipeline 的依赖(末尾重建)
    op.drop_constraint("ck_trigger_ledger_pipeline", "trigger_ledger", type_="check")
    op.drop_column("trigger_ledger", "pipeline")
    op.drop_constraint("ck_decisions_pipeline", "decisions", type_="check")
    op.drop_column("decisions", "pipeline")
    op.drop_constraint("ck_trigger_ledger_valid_window", "trigger_ledger", type_="check")
    op.create_check_constraint(
        "ck_trigger_ledger_valid_window",
        "trigger_ledger",
        "valid_window IS NULL OR valid_window IN ('session','today','t+1_auction')",
    )
    op.drop_constraint("ck_trigger_ledger_status", "trigger_ledger", type_="check")
    op.create_check_constraint(
        "ck_trigger_ledger_status",
        "trigger_ledger",
        "status IN ('armed','fired','expired','disarmed','replaced')",
    )
    op.execute("DROP INDEX IF EXISTS ix_trigger_ledger_playbook")
    op.drop_constraint("ck_trigger_ledger_leg", "trigger_ledger", type_="check")
    op.drop_column("trigger_ledger", "last_check_result")
    op.drop_column("trigger_ledger", "last_check_at")
    op.drop_column("trigger_ledger", "overnight_risk")
    op.drop_column("trigger_ledger", "template_id")
    op.drop_column("trigger_ledger", "leg")
    op.drop_column("trigger_ledger", "playbook_id")
    _recreate_decision_views()
