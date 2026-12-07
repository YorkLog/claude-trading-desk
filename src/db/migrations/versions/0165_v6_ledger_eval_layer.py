"""v6 账本评价层(组B · 2026-08-27)· 机会捕获对账 + 全谱账本 + 影子多策略纪元 + scout 台账 + 相位回填 slot

⚠️ v6 切换批钦定(2026-08-27 用户拍板 · 00-PLAN §0)· 重大变更需用户当场拍板
   施工权威 = docs/audits/v6-construction/04-PROMPT-B-账本评价层.md + INTERFACES.md §2 [B] 段

五件套(全部 expand-only · 零 drop 列 · 铁律 35 安全):
1. `opportunity_audit_daily` —— 每日机会捕获对账(RM3 治法:度量「今天市场最大机会抓没抓到」,
   不再只度量系统自己的行为)。top movers 口径见 src/fetch/opportunity_audit_job.py 模块头。
2. `mainline_member_ledger` + `shortlist_daily` 加 6 列 —— 全谱账本:主线成员与 F0 名单逐日
   tN 回填,**含未下注票**(踏空/veto 反事实的全谱底座)。
3. `shadow_strategy_epochs` + `shadow_virtual_orders` —— 影子多策略纪元:策略纪元注册表
   (prereg_doc 必填 = 阈值预注册铁律 42/44 的载体钩子)+ 虚拟单表(**结构上不经 decisions
   ⇒ 不污染校准链**)。`shadow_positions.epoch` 的 CHECK 枚举改 FK → 注册表
   (新纪元从此零 migration,治「加纪元要改 DDL」的载体病)。
4. `mainline_scout_ledger` —— `_R6_LEDGER.md` 迁 PG scout 前置态(T2-⑪:md 台账 = 零机器面
   必漏载体,铁律 43.2「换载体,不是加纪律」)。
5. `sentiment_phase_daily` slot CHECK 扩 'backfill' —— 相位史回填 200+ 交易日的写入通道;
   现役读函数 `_PHASE_SLOT_FILTER` 只认 intraday/verified ⇒ 决策面结构上读不到回填行
   (校准链是温度计非油门 · DEC-198)。

铁律 33 核:五张目标表均无依赖 view(2026-08-27 grep migration 全量核)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0165"
down_revision = "0164"
branch_labels = None
depends_on = None

_MISS_CATEGORIES = (
    "radar_blind",
    "court_rejected",
    "gate_blocked",
    "execution_missed",
    "radar_flip_no_bet",
)


def upgrade() -> None:
    # ── 1 · 每日机会捕获对账 ────────────────────────────────────────────
    op.create_table(
        "opportunity_audit_daily",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("pct_chg", sa.Numeric(8, 2), nullable=True),
        sa.Column("amount_yi", sa.Numeric(12, 2), nullable=True),
        sa.Column("rank_liq", sa.Integer(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("miss_category", sa.Text(), nullable=True),
        sa.Column("detail", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("computed_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", "code", name="pk_opportunity_audit_daily"),
        sa.CheckConstraint("status IN ('hit','miss')", name="ck_opp_audit_status"),
        sa.CheckConstraint(
            "miss_category IS NULL OR miss_category IN "
            "('radar_blind','court_rejected','gate_blocked','execution_missed',"
            "'radar_flip_no_bet')",
            name="ck_opp_audit_miss_category",
        ),
        # hit 行不许带归因;miss 行必须带归因(缺归因 = 对账没做完,不许静默落)
        sa.CheckConstraint(
            "(status = 'hit' AND miss_category IS NULL) OR "
            "(status = 'miss' AND miss_category IS NOT NULL)",
            name="ck_opp_audit_shape",
        ),
    )
    op.create_index("ix_opp_audit_miss", "opportunity_audit_daily", ["trade_date", "status"])

    # ── 2 · 全谱账本:主线成员逐日 + shortlist tN 列 ─────────────────────
    op.create_table(
        "mainline_member_ledger",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("direction_key", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("link_role", sa.Text(), nullable=True),
        sa.Column("is_bet", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("is_holding", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("close", sa.Numeric(12, 3), nullable=True),
        sa.Column("t1_ret", sa.Numeric(8, 4), nullable=True),
        sa.Column("t5_ret", sa.Numeric(8, 4), nullable=True),
        sa.Column("t20_ret", sa.Numeric(8, 4), nullable=True),
        sa.Column("t1_alpha", sa.Numeric(8, 4), nullable=True),
        sa.Column("t5_alpha", sa.Numeric(8, 4), nullable=True),
        sa.Column("t20_alpha", sa.Numeric(8, 4), nullable=True),
        sa.Column("snapshot", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint(
            "trade_date", "direction_key", "code", name="pk_mainline_member_ledger"
        ),
    )
    # tN 回填扫描走 (回填列 IS NULL + trade_date) · 部分索引省扫描面
    op.create_index(
        "ix_mml_t20_pending",
        "mainline_member_ledger",
        ["trade_date"],
        postgresql_where=sa.text("t20_ret IS NULL"),
    )

    for col in ("t1_ret", "t5_ret", "t20_ret", "t1_alpha", "t5_alpha", "t20_alpha"):
        op.add_column("shortlist_daily", sa.Column(col, sa.Numeric(8, 4), nullable=True))

    # ── 3 · 影子多策略纪元 ──────────────────────────────────────────────
    op.create_table(
        "shadow_strategy_epochs",
        sa.Column("epoch_key", sa.Text(), primary_key=True),
        sa.Column("description", sa.Text(), nullable=True),
        # 策略纪元(status='active' 且非内建)必须有预注册文档 —— 阈值预注册的载体钩子
        sa.Column("prereg_doc", sa.Text(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="draft"),
        sa.Column("entry_config", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('draft','active','sealed')", name="ck_shadow_epoch_status"),
    )
    # 种子:两个内建纪元(shadow_r4 已封存只读 · shadow_plan 现役)· FK 前必须先有行
    op.execute(
        "INSERT INTO shadow_strategy_epochs (epoch_key, description, start_date, status) "
        "VALUES "
        "('shadow_r4', '旧纪元:机械跟随 r4_final 下注单(DEC-163)· 2026-08-03 封存只读', "
        " DATE '2026-07-14', 'sealed'), "
        "('shadow_plan', '现役纪元:机械跟随 daily_council/endgame_plan 下注单(DEC-171 批2)', "
        " DATE '2026-08-03', 'active')"
    )
    op.drop_constraint("ck_shadow_positions_epoch", "shadow_positions", type_="check")
    op.create_foreign_key(
        "fk_shadow_positions_epoch",
        "shadow_positions",
        "shadow_strategy_epochs",
        ["epoch"],
        ["epoch_key"],
    )
    # 策略纪元虚拟单的触价与血缘(decisions 源纪元恒 NULL · 悲观成交规则读 virtual_trigger_price)
    op.add_column(
        "shadow_positions",
        sa.Column("virtual_trigger_price", sa.Numeric(12, 3), nullable=True),
    )
    op.add_column("shadow_positions", sa.Column("virtual_order_id", sa.Integer(), nullable=True))

    op.create_table(
        "shadow_virtual_orders",
        sa.Column("order_id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("epoch", sa.Text(), nullable=False),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_weight", sa.Numeric(8, 4), nullable=False),
        sa.Column("trigger_price", sa.Numeric(12, 3), nullable=True),
        sa.Column("stop_price", sa.Numeric(12, 3), nullable=True),
        sa.Column("holding_horizon", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(
            ["epoch"], ["shadow_strategy_epochs.epoch_key"], name="fk_svo_epoch"
        ),
        sa.UniqueConstraint("epoch", "order_date", "code", name="uq_svo_epoch_date_code"),
        sa.CheckConstraint("action IN ('buy','conditional_buy')", name="ck_svo_action"),
    )

    # ── 4 · _R6_LEDGER 迁 PG(scout 前置态)────────────────────────────
    op.create_table(
        "mainline_scout_ledger",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("concept_key", sa.Text(), nullable=False),
        sa.Column("eval_date", sa.Date(), nullable=False),
        sa.Column("source_task", sa.Text(), nullable=True),
        sa.Column("streak_evals", sa.Integer(), server_default=sa.text("1")),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("verdict_reason", sa.Text(), nullable=True),
        sa.Column("metrics", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint("concept_key", "eval_date", name="uq_scout_concept_date"),
        sa.CheckConstraint("verdict IN ('promote','exclude','watch')", name="ck_scout_verdict"),
    )

    # ── 5 · sentiment_phase_daily slot 扩 'backfill' ───────────────────
    op.drop_constraint("ck_sentiment_phase_slot", "sentiment_phase_daily", type_="check")
    op.create_check_constraint(
        "ck_sentiment_phase_slot",
        "sentiment_phase_daily",
        "slot IN ('intraday','verified','rt1000','rt1330','backfill')",
    )
    op.drop_constraint("ck_sentiment_phase_slot_shape", "sentiment_phase_daily", type_="check")
    op.create_check_constraint(
        "ck_sentiment_phase_slot_shape",
        "sentiment_phase_daily",
        "((slot IN ('intraday','verified','backfill')) AND phase IS NOT NULL) OR "
        "((slot IN ('rt1000','rt1330')) AND rt_coarse IS NOT NULL)",
    )


def downgrade() -> None:
    # 恢复旧 CHECK 前必须先清 backfill 行 —— create_check_constraint 会校验现存行,
    # 642 行 slot='backfill'(回填链产物)会让 downgrade 原地炸;它们是 0165 引入的
    # 写入通道产物,回 0164 前状态删除如实。
    op.execute("DELETE FROM sentiment_phase_daily WHERE slot = 'backfill'")
    op.drop_constraint("ck_sentiment_phase_slot_shape", "sentiment_phase_daily", type_="check")
    op.create_check_constraint(
        "ck_sentiment_phase_slot_shape",
        "sentiment_phase_daily",
        "((slot IN ('intraday','verified')) AND phase IS NOT NULL) OR "
        "((slot IN ('rt1000','rt1330')) AND rt_coarse IS NOT NULL)",
    )
    op.drop_constraint("ck_sentiment_phase_slot", "sentiment_phase_daily", type_="check")
    op.create_check_constraint(
        "ck_sentiment_phase_slot",
        "sentiment_phase_daily",
        "slot IN ('intraday','verified','rt1000','rt1330')",
    )
    op.drop_table("mainline_scout_ledger")
    op.drop_table("shadow_virtual_orders")
    # 🔴 IF EXISTS 防御(2026-08-27 施工事故如实记):本文件的 upgrade 存在过两个版本 ——
    # A 组抢跑 upgrade 时初版尚无 virtual 两列(施工中后补的 Edit),生产/测试两库当时
    # 都以初版升到 0165,后靠手动 ALTER 补齐。⇒ 任何以初版升上来的库,downgrade 用
    # 终版文件 drop 不存在列会炸(C 组全量测试实抓:21 error)。IF EXISTS 是对
    # 「同一 revision 两个 upgrade 版本已成事实」的如实容忍,不是掩盖漂移。
    op.execute("ALTER TABLE shadow_positions DROP COLUMN IF EXISTS virtual_order_id")
    op.execute("ALTER TABLE shadow_positions DROP COLUMN IF EXISTS virtual_trigger_price")
    op.drop_constraint("fk_shadow_positions_epoch", "shadow_positions", type_="foreignkey")
    op.create_check_constraint(
        "ck_shadow_positions_epoch",
        "shadow_positions",
        "epoch IN ('shadow_r4','shadow_plan')",
    )
    op.drop_table("shadow_strategy_epochs")
    for col in ("t1_ret", "t5_ret", "t20_ret", "t1_alpha", "t5_alpha", "t20_alpha"):
        op.drop_column("shortlist_daily", col)
    op.drop_index("ix_mml_t20_pending", table_name="mainline_member_ledger")
    op.drop_table("mainline_member_ledger")
    op.drop_index("ix_opp_audit_miss", table_name="opportunity_audit_daily")
    op.drop_table("opportunity_audit_daily")
