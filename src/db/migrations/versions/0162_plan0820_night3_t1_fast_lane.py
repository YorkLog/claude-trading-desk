"""0162 · 晚 3 t1 快道数据层(2026-08-21 · PLAN-2026-08-20 §4.1/§4.5 · DEC-199)

## 加什么

1. `t1_gene_daily` 新表(全市场 t1 基因表 · 夜间 0-LLM 灌):
   **只放事实不算总分 —— 分是判断,归庭**(PLAN §4.1 原文)。
   negative_flags 三态语义:true=确认命中 / false=查过未命中 / null=**无数据源**
   (major_violation 全市场无数据表 · 恒 null 诚实缺位,不许写 false 冒充「查过没有」)。

2. `t1_qualifier_daily` 新表(点火票资格单 · 盘中随事件哨兵物化 + 15:35 终版):
   ignition_kind 四值:ladder(高标晋级)/ limit_wave(涨停潮成员)/
   catalyst_direct(财联社 high-tier 有码催化直入)/ theme_news(经 theme_keys 反查的
   同题材成员)。同一票可多源点火 ⇒ UNIQUE(trade_date, code, ignition_kind) 多行并存,
   读方按 code DISTINCT。`qualified = negative_pass AND gene 行存在`(PLAN「数据齐全」
   = 基因事实可查;seal_ratio 等判断素材缺不挡资格 —— 那是判断输入,归庭)。

3. `sentiment_phase_daily` 盘中相位粗估 rt 槽(PLAN §4.5):
   - slot CHECK 扩:+ 'rt1000' / 'rt1330'
   - phase DROP NOT NULL(rt 行 phase=NULL —— **三档不冒充五相**,盘中没有五相判定
     就不写五相词;ck_sentiment_phase_enum 对 NULL 天然放行,枚举不扩)
   - 新列 `rt_coarse`(hot/normal/ice 三档粗估 · 只喂 t1 面)
   - 新 CHECK `ck_sentiment_phase_slot_shape`:intraday/verified 槽 phase 必非 NULL
     (钉死既有五相语义不被放宽);rt 槽 rt_coarse 必非 NULL。
   - 🔴 既有五相读方(get/query_* 三函数 + query_sentiment_phase MCP)同批加
     `slot IN ('intraday','verified')` 过滤 —— 它们按 computed_at 排序,不过滤会在盘中
     读到 rt 行拿 NULL phase(src/db/sentiment_phase.py 同批改)。

## 铁律 33(view-table parity)

三张表现查均无 view 依赖(grep versions/ 无 `FROM sentiment_phase_daily`/新表 view DDL;
0096 docstring 明写 sentiment_phase_daily 0 view)。无需 refresh。

## 铁律 35

纯 expand(新表 ×2 + 加列 + 放宽 NOT NULL + CHECK 替换),零 drop 列。
部署 = migration → pm2 重启(写方在 scheduler)→ Cowork 重启(闸门 18 t1 分流在 MCP 层)。

⚠️ 0162 · DEC-199 · 重大变更依 PLAN-2026-08-20(用户拍板施工图)执行
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0162"
down_revision = "0161"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. t1_gene_daily 全市场基因表 ──────────────────────────────
    op.create_table(
        "t1_gene_daily",
        sa.Column("code", sa.Text, nullable=False, comment="6 位股票代码"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="基因快照日(EOD 数据齐后灌)"),
        sa.Column("name", sa.Text, nullable=True, comment="stocks.name 快照(17:30 refresh 后取)"),
        sa.Column(
            "mcap_yi", sa.Numeric, nullable=True, comment="总市值亿(daily_basic_daily.total_mv_yi)"
        ),
        sa.Column(
            "turnover_rate", sa.Numeric, nullable=True, comment="换手率 %(daily_basic_daily)"
        ),
        sa.Column(
            "chip_range_pct",
            sa.Numeric,
            nullable=True,
            comment="筹码 90% 成本区间宽 / 中位成本 = (cost_95pct-cost_5pct)/cost_50pct(chip_distribution_daily · 越小越集中)",
        ),
        sa.Column(
            "winner_rate", sa.Numeric, nullable=True, comment="获利盘 %(chip_distribution_daily)"
        ),
        sa.Column(
            "holders_chg_pct",
            sa.Numeric,
            nullable=True,
            comment="股东户数最近两期增减 %(shareholders_history 两期自连 · 负=集中=正向)",
        ),
        sa.Column(
            "negative_flags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="{is_st, delist_risk, pledge_high(质押≥50%), major_violation} · true=命中 false=查过未命中 null=无数据源",
        ),
        sa.Column(
            "theme_keys",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="题材归属 list[str] = kpl_concept_cons_daily 概念(T+1 发布取最新可用日)∪ active_directions.key_stocks 反查(direction:<key> 前缀)",
        ),
        sa.Column(
            "gene_note", sa.Text, nullable=True, comment="口径/缺位说明(D8.5 缺位分级 · 如实标)"
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("trade_date", "code", name="t1_gene_daily_pkey"),
        comment=(
            "DEC-199 · t1 全市场基因表(晚间 0-LLM 灌 · 只放事实不算总分[分是判断归庭]· "
            "消费方:t1_qualifier 合成 / F0 点火席 / endgame·council t1 判读)"
        ),
    )
    # theme_news 反查走 theme_keys @> jsonb ⇒ GIN(trade_date 等值条件由 PK 前缀覆盖)
    op.create_index(
        "idx_t1_gene_theme_keys",
        "t1_gene_daily",
        ["theme_keys"],
        postgresql_using="gin",
    )

    # ── 2. t1_qualifier_daily 点火票资格单 ─────────────────────────
    op.create_table(
        "t1_qualifier_daily",
        sa.Column(
            "trade_date", sa.Date, nullable=False, comment="点火日(=资格有效日 · 闸门18 t1 查当日)"
        ),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column(
            "ignition_kind",
            sa.Text,
            nullable=False,
            comment="点火源:ladder 高标晋级 / limit_wave 涨停潮成员 / catalyst_direct 有码催化直入 / theme_news 题材反查成员",
        ),
        sa.Column("name", sa.Text, nullable=True),
        sa.Column("boards", sa.Integer, nullable=True, comment="连板数(价格侧点火才有)"),
        sa.Column(
            "first_limit_time",
            sa.Text,
            nullable=True,
            comment="首次封板时间(4.3c ② 上午封板优先判读输入)",
        ),
        sa.Column(
            "seal_ratio",
            sa.Numeric,
            nullable=True,
            comment="封单/成交比(4.3c ③ 强封警惕逆向选择 · 采集缺位如实 NULL)",
        ),
        sa.Column(
            "theme_key",
            sa.Text,
            nullable=True,
            comment="theme_news 时记题材名 / catalyst_direct 记触发码",
        ),
        sa.Column(
            "catalyst_keywords",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="新闻侧命中关键词(catalyst feed)",
        ),
        sa.Column(
            "gene_date",
            sa.Date,
            nullable=True,
            comment="引用的 t1_gene_daily 行日期(盘中=T-1 · 15:35 终版尽量同日)",
        ),
        sa.Column(
            "phase_rt",
            sa.Text,
            nullable=True,
            comment="合成时最新盘中相位粗估 hot/normal/ice(rt 槽 · 无则 NULL)",
        ),
        sa.Column(
            "negative_pass",
            sa.Boolean,
            nullable=False,
            comment="负面清单干净(gene.negative_flags 无 true 命中)",
        ),
        sa.Column(
            "qualified",
            sa.Boolean,
            nullable=False,
            comment="= negative_pass AND gene 行存在(闸门18 t1 资格判据)",
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "trade_date", "code", "ignition_kind", name="uq_t1_qualifier_day_code_kind"
        ),
        sa.CheckConstraint(
            "ignition_kind IN ('ladder','limit_wave','catalyst_direct','theme_news')",
            name="ck_t1_qualifier_kind",
        ),
        sa.CheckConstraint(
            "phase_rt IS NULL OR phase_rt IN ('hot','normal','ice')",
            name="ck_t1_qualifier_phase_rt",
        ),
        comment=(
            "DEC-199 · t1 点火票资格单(事件哨兵每 5min 增量物化[盘中即可读 · 治 PLAN 失败模式#7]"
            "+ 15:35 终版补灌 · 闸门18 t1 买入查当日 qualified · 同票多源=多行)"
        ),
    )
    op.create_index(
        "idx_t1_qualifier_day_qualified", "t1_qualifier_daily", ["trade_date", "qualified"]
    )

    # ── 3. sentiment_phase_daily rt 槽(三档粗估不冒充五相)──────────
    op.add_column(
        "sentiment_phase_daily",
        sa.Column(
            "rt_coarse",
            sa.Text,
            nullable=True,
            comment="盘中三档粗估 hot/normal/ice(rt1000/rt1330 槽专用 · 只喂 t1 面 · 五相消费方勿读)",
        ),
    )
    op.alter_column("sentiment_phase_daily", "phase", nullable=True)
    op.drop_constraint("ck_sentiment_phase_slot", "sentiment_phase_daily", type_="check")
    op.create_check_constraint(
        "ck_sentiment_phase_slot",
        "sentiment_phase_daily",
        "slot IN ('intraday', 'verified', 'rt1000', 'rt1330')",
    )
    op.create_check_constraint(
        "ck_sentiment_phase_rt_coarse",
        "sentiment_phase_daily",
        "rt_coarse IS NULL OR rt_coarse IN ('hot','normal','ice')",
    )
    # 槽形状钉死:五相槽 phase 必非 NULL(放宽 nullable 只为 rt 槽);rt 槽 rt_coarse 必非 NULL
    op.create_check_constraint(
        "ck_sentiment_phase_slot_shape",
        "sentiment_phase_daily",
        "(slot IN ('intraday','verified') AND phase IS NOT NULL) "
        "OR (slot IN ('rt1000','rt1330') AND rt_coarse IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_sentiment_phase_slot_shape", "sentiment_phase_daily", type_="check")
    op.drop_constraint("ck_sentiment_phase_rt_coarse", "sentiment_phase_daily", type_="check")
    op.drop_constraint("ck_sentiment_phase_slot", "sentiment_phase_daily", type_="check")
    # 先清 rt 行再重建旧 CHECK / NOT NULL —— 顺序反了两者都会被存量 rt 行炸掉
    op.execute("DELETE FROM sentiment_phase_daily WHERE slot NOT IN ('intraday','verified')")
    op.create_check_constraint(
        "ck_sentiment_phase_slot",
        "sentiment_phase_daily",
        "slot IN ('intraday', 'verified')",
    )
    op.alter_column("sentiment_phase_daily", "phase", nullable=False)
    op.drop_column("sentiment_phase_daily", "rt_coarse")
    op.drop_table("t1_qualifier_daily")
    op.drop_table("t1_gene_daily")
