"""DEC-171 批2 ① · trade_plans / playbook_outcomes / event_inbox 三张新表

Revision ID: 0108
Revises: 0107
Create Date: 2026-08-02

⚠️ DEC-171 钦定(2026-08-01)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/redesign-2026-08/PROPOSAL.md §4.1 P0-1(载体合成案)+ design_B §6 + design_C §4.2

## trade_plans(P0-1 合成案:聚合头)

- 预案 = 裁决(decisions)+ 腿的聚合头;**盘中价格腿唯一宿主 = trigger_ledger**
  (legs JSONB 里此类腿只存 trigger_id 引用不复制参数);竞价/尾盘腿(不走
  trigger_scan)参数直接住 legs。同一参数禁止双写(P0-1 原则)。
- status 枚举增补两值(相对 design_B §6 原稿):
  * 'provisional' —— R1 §5 矛盾 #7 裁定(PROPOSAL §4.1 全盘采纳)+ 决议 5:轻量
    档案 provisional 小仓 ≤3%;22:20 加急批(2026-08-02 用户拍板加)产档后
    次晨哨兵机械核 dossier done + bet_eligible → armed。
  * 'unchecked' —— R1 §1.5:扳机根本没跑(故障日)的腿区别于 expired(条件未满
    足),否则反事实把系统故障算成条件不成立,污染调参数据。批2 清单 ③ 钦定。
- origin 增补 'user_adhoc'(design_B 原稿四值;ad-hoc 对话产预案的合法入口,
  与 armer 白名单 user_adhoc 对齐)。
- UNIQUE(trade_date, account_id, code, side) 同标同向禁重复(治 XXXXXX 25 条卖出
  令);**ON CONFLICT 行为 R1 §3 行2 钦定(代码层实现,src/db/trade_plans.py)**:
  现存 status='born' → 覆盖更新;已非 born(哨兵/扳机动过)→ 拒绝并告警。
- applied_rules JSONB(design_E §2.2:规则命中记录,rule_registry 归因用)。
- pipeline 列不加:新表天然全 v3(preflight §5.1 两值语义只对旧表)。

## playbook_outcomes(design_C §4.2 · 唯一逐腿反事实真相 · R1 矛盾 #3 裁定)

相对 design_C 原稿两处修正(P0-1 合成案的 schema 层延伸):
- trigger_id 改 NULLABLE:竞价/尾盘腿住 trade_plans.legs 无 ledger 行 → 以
  (plan_id, leg) 定位;CHECK 两头不同时空。
- 幂等键拆两条 partial unique:UNIQUE(trigger_id) WHERE NOT NULL(ledger 腿)
  + UNIQUE(plan_id, leg) WHERE trigger_id IS NULL(plan 腿)。
- outcome 枚举加 'unchecked'(与 trade_plans 终态对齐,basis_kind='none')。

## event_inbox(PROPOSAL §4.2 P0-4 · 盘中机械事件哨兵写 · 22 小时盲区修复)

写方 = event_sentinel 本地 job(盘中 5 分钟 0-LLM);读方 = endgame_plan 14:00
强制消化 + daily_council 段0 读当日未消化行(preflight §1.2 表 event_inbox 行补案:
14:00 后事件落当晚研究会)。同日同类型同标的同方向只记一次(表达式 unique,防
5 分钟轮重复写)。

## 铁律 33:三张全新表,无挂 view,N/A。铁律 35:纯 expand,旧链零感知。

## 真测验证(post-upgrade · 双库)
```sql
SELECT count(*) FROM trade_plans; SELECT count(*) FROM playbook_outcomes;
SELECT count(*) FROM event_inbox;
SELECT conname FROM pg_constraint WHERE conrelid='trade_plans'::regclass;
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0108"
down_revision = "0107"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── trade_plans 聚合头 ──────────────────────────────────────────────
    op.create_table(
        "trade_plans",
        sa.Column(
            "plan_id",
            UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("trade_date", sa.Date, nullable=False, comment="预案执行日(T+1)"),
        sa.Column("account_id", sa.Text, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("side", sa.Text, nullable=False),
        sa.Column("origin", sa.Text, nullable=False),
        sa.Column(
            "source_decision_id",
            UUID(as_uuid=False),
            nullable=False,
            comment="裁决血缘(软引用,decisions 可 void)",
        ),
        sa.Column("thesis", sa.Text, nullable=False),
        sa.Column("track", sa.Text, nullable=True),
        sa.Column(
            "target_position_pct",
            sa.Numeric(6, 5),
            nullable=True,
            comment="0-1 幂等目标权重(DEC-163 目标权重制)",
        ),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'born'")),
        sa.Column("veto_rule", sa.Text, nullable=True, comment="overnight_* / 相位降档"),
        sa.Column(
            "legs",
            JSONB,
            nullable=False,
            comment=(
                "[{leg, trigger_id(盘中腿引用 ledger 不复制参数), price_band, "
                "trigger_price, vol_ratio_min, auction_template, mechanical_checks, "
                "position_split_pct, stop_price, valid_window}] · P0-1 禁双写"
            ),
        ),
        sa.Column(
            "applied_rules",
            JSONB,
            nullable=True,
            comment="本预案命中的规则 id 列表(design_E §2.2 归因)",
        ),
        sa.Column(
            "expiry",
            sa.Date,
            nullable=False,
            comment="auction/close 腿=trade_date 当日;sweet 腿=+5 交易日",
        ),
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
        sa.CheckConstraint(
            "side IN ('buy','add','sell','reduce')",
            name="ck_trade_plans_side",
        ),
        sa.CheckConstraint(
            "origin IN ('position_court','opportunity_court','endgame_plan',"
            "'sentinel_fallback','user_adhoc')",
            name="ck_trade_plans_origin",
        ),
        sa.CheckConstraint(
            "status IN ('provisional','born','armed','triggered','executed',"
            "'partial','expired','vetoed','unchecked')",
            name="ck_trade_plans_status",
        ),
        sa.CheckConstraint(
            "track IS NULL OR track IN ('core','swing','t1')",
            name="ck_trade_plans_track",
        ),
        sa.UniqueConstraint(
            "trade_date",
            "account_id",
            "code",
            "side",
            name="uq_trade_plans_date_account_code_side",
        ),
    )
    op.create_index("ix_trade_plans_date_status", "trade_plans", ["trade_date", "status"])
    op.create_index("ix_trade_plans_code", "trade_plans", ["code"])

    # ── playbook_outcomes 逐腿反事实(R1 矛盾 #3:唯一真相)────────────────
    op.create_table(
        "playbook_outcomes",
        sa.Column("outcome_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "trigger_id",
            sa.BigInteger,
            sa.ForeignKey("trigger_ledger.trigger_id", name="fk_playbook_outcomes_trigger"),
            nullable=True,
            comment="ledger 腿;竞价/尾盘腿(住 trade_plans.legs)为 NULL",
        ),
        sa.Column("plan_id", UUID(as_uuid=False), nullable=True),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("leg", sa.Text, nullable=True),
        sa.Column("template_id", sa.Text, nullable=True, comment="按模板聚合调参的分组键"),
        sa.Column("track", sa.Text, nullable=True),
        sa.Column("outcome", sa.Text, nullable=False),
        sa.Column("basis_price", sa.Numeric(18, 4), nullable=True),
        sa.Column("basis_kind", sa.Text, nullable=False),
        sa.Column("basis_date", sa.Date, nullable=False, comment="tN 回填的 T 日"),
        sa.Column("t1_ret", sa.Numeric(8, 4), nullable=True),
        sa.Column("t3_ret", sa.Numeric(8, 4), nullable=True),
        sa.Column("t5_ret", sa.Numeric(8, 4), nullable=True),
        sa.Column("near_miss", sa.Boolean, nullable=True, comment="expired 专用"),
        sa.Column(
            "min_gap_pct",
            sa.Numeric(8, 4),
            nullable=True,
            comment="expired:窗内价格距触发价最小差",
        ),
        sa.Column(
            "source_decision_id",
            UUID(as_uuid=False),
            nullable=True,
            comment="回链 decisions(源竞赛结算 JOIN 键)",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("backfilled_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('executed','not_executed','vetoed','expired','disarmed','unchecked')",
            name="ck_playbook_outcomes_outcome",
        ),
        sa.CheckConstraint(
            "basis_kind IN ('fired_price_slip','open_sim','exec_price','none')",
            name="ck_playbook_outcomes_basis_kind",
        ),
        sa.CheckConstraint(
            "trigger_id IS NOT NULL OR plan_id IS NOT NULL",
            name="ck_playbook_outcomes_locator",
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_playbook_outcomes_trigger ON playbook_outcomes (trigger_id) "
        "WHERE trigger_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_playbook_outcomes_plan_leg ON playbook_outcomes (plan_id, leg) "
        "WHERE trigger_id IS NULL"
    )
    op.create_index("ix_playbook_outcomes_basis_date", "playbook_outcomes", ["basis_date"])

    # ── event_inbox 盘中机械事件哨兵收件箱(P0-4)──────────────────────────
    op.create_table(
        "event_inbox",
        sa.Column("event_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column(
            "detected_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("event_type", sa.Text, nullable=False),
        sa.Column("code", sa.Text, nullable=True, comment="个股类事件"),
        sa.Column("sector", sa.Text, nullable=True, comment="板块类事件"),
        sa.Column(
            "direction",
            sa.Text,
            nullable=False,
            server_default=sa.text("''"),
            comment="up/down/''(去重维:同日同类型同标的同方向只记一次)",
        ),
        sa.Column("payload", JSONB, nullable=False, comment="事实包(涨幅/分位/关键词命中)"),
        sa.Column(
            "card_sent",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="C 类信息卡是否已推",
        ),
        sa.Column(
            "consumed_by",
            sa.Text,
            nullable=True,
            comment="endgame_plan / daily_council / NULL=未消化",
        ),
        sa.Column("consumed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "event_type IN ('position_move','plan_move','sector_spike','cls_urgent')",
            name="ck_event_inbox_type",
        ),
        sa.CheckConstraint(
            "code IS NOT NULL OR sector IS NOT NULL OR event_type = 'cls_urgent'",
            name="ck_event_inbox_subject",
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_event_inbox_dedupe ON event_inbox "
        "(trade_date, event_type, COALESCE(code,''), COALESCE(sector,''), direction)"
    )
    op.create_index("ix_event_inbox_date_consumed", "event_inbox", ["trade_date", "consumed_by"])


def downgrade() -> None:
    op.drop_table("event_inbox")
    op.drop_table("playbook_outcomes")
    op.drop_table("trade_plans")
