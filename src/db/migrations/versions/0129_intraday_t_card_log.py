"""0129 · `intraday_t_card_log` 做T 参考卡逐票落库(2026-08-15 · 卡 + F2 影子账合一)

## 为什么是一张表而不是两张

阶段 0 方案里「做T 参考卡」与「F2 倒T 影子记账常设」是两项(14h + 3h),
但它们算的是**同一批盘中量**:个股 vs 宽基 vs 行业对照物的相对强弱 + 大盘资金三态。
分两张表 = 同一段计算写两遍 + 两份可能漂的口径。⇒ 卡算完当场落库,落的那一行就是影子账。

## 🔴 本表的语义边界(DEC-171 疫苗不破)

本表**不是决策档案**。卡不武装任何腿、不产 `trade_plans`、不改任何目标权重 ——
它只把「已有事实 + DEC-176 已发表的档位表」映射成一行给人看的参考。
真正的做T 武装仍然只在 07:00 `intraday_t_plan`(战术层 · 授权来自 20:30 裁决庭 T_GRANT)。

⇒ 所以本表允许记「没有授权令的票」的参考行(用户 2026-08-15:「正T倒T 都推卡给建议,
执行不执行是我自己的事情」),这不构成自选标的 —— 因为它不下单。

## 为什么必须**全量**落库(含「不建议做」的票)

只落建议做的那些 ⇒ 样本全是正例 ⇒ 事后任何胜率统计都是选择性偏差。
「推卡给建议」与「回测胜率统计」是两件事(用户拍板),而后者要能跑,
前提就是前者**如实记下每一只票每一时点的全部输入与结论**,包括 `advice_side='none'`。

## EOD 回填 = 反事实(DEC-176 §4 第六项度量)

`eod_*` 与 `hypo_*` 列由 15:35 回填 job 写:当日高/低/收 + 「若按本行建议做了会怎样」。
没有反事实就没有「做T 到底赚没赚」的答案(DEC-176 §4 白纸黑字)。

⚠️ 0129 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0129"
down_revision = "0128"
branch_labels = None
depends_on = None

_SLOTS = ("1030", "1330")
_MKT = ("overdrawn", "sustained", "weak", "neutral", "unavailable")
_Z5 = ("sector_wide", "middle", "lone_drop", "unknown")
_INTRA = ("sync", "lone_drop", "lone_rise", "flat", "unknown")
_SIDE = ("zheng_t", "dao_t", "none")
_GRADE = ("executable", "advisory", "info_only")


def upgrade() -> None:
    def _in(vals: tuple[str, ...]) -> str:
        return ", ".join(f"'{v}'" for v in vals)

    op.create_table(
        "intraday_t_card_log",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("slot", sa.Text, nullable=False, comment="1030 / 1330 两个推送时点"),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("pushed_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        # ── 大盘轴(F4 口径 · 全票同值 · 冗余存以便单行自解释)──
        sa.Column("mkt_state", sa.Text, nullable=False, comment="overdrawn/sustained/weak/neutral"),
        sa.Column("mkt_l", sa.Numeric(10, 4), comment="归一化水平 L(F4 口径)"),
        sa.Column("mkt_s", sa.Numeric(10, 4), comment="归一化斜率 S(F4 口径)"),
        sa.Column("mkt_nf_yi", sa.Numeric(14, 2), comment="截至本时点签名净流入(亿元 · 原始)"),
        sa.Column("mkt_base_yi", sa.Numeric(14, 2), comment="20 日 |L_raw| 均值(归一化分母)"),
        sa.Column("mkt_t3", sa.Numeric(10, 4), comment="1330 槽:下午净流入增量进度(T3 早期读数)"),
        sa.Column("mkt_note", sa.Text),
        # ── 个股 5 日轴(资格 · DEC-176 口径)──
        sa.Column("ret5_pct", sa.Numeric(10, 4)),
        sa.Column("bench_ret5_pct", sa.Numeric(10, 4)),
        sa.Column("rel_ret5_pct", sa.Numeric(10, 4)),
        sa.Column("bench_level", sa.Text, comment="L3/L2/none/wide(降级用宽基)"),
        sa.Column("bench_group", sa.Text),
        sa.Column("peers_n", sa.Integer),
        sa.Column("turnover_rate_prev", sa.Numeric(10, 4)),
        sa.Column("atr20_pct", sa.Numeric(10, 4)),
        sa.Column("z1_grade", sa.Text, comment="ret5 档:none/g25/g50/g75/g100"),
        sa.Column("z5_state", sa.Text, comment="sector_wide/middle/lone_drop/unknown"),
        sa.Column("prev_close", sa.Numeric(14, 4)),
        sa.Column("price", sa.Numeric(14, 4)),
        sa.Column("ret_intraday_pct", sa.Numeric(10, 4)),
        sa.Column("bench_ret_intraday_pct", sa.Numeric(10, 4)),
        sa.Column("wide_ret_intraday_pct", sa.Numeric(10, 4), comment="所属板块宽基指数日内"),
        sa.Column("rel_intraday_pct", sa.Numeric(10, 4), comment="个股 − 行业对照物"),
        sa.Column("rel_intraday_atr", sa.Numeric(10, 4), comment="rel 以 ATR20 为单位(可比)"),
        sa.Column("intraday_state", sa.Text),
        # ── 建议(不是下单)──
        sa.Column("advice_side", sa.Text, nullable=False),
        sa.Column("advice_grade", sa.Text, nullable=False),
        sa.Column("ref_price", sa.Numeric(14, 4), comment="参考价(正T 买入线 / 倒T 卖出参考)"),
        sa.Column("size_pct", sa.Numeric(10, 4), comment="建议份额(占组合权重 %)"),
        sa.Column("size_basis", sa.Text, comment="dec176_slice / kelly / min_of_both / none"),
        sa.Column("size_inputs", sa.JSON, comment="全部入参 · 事后可复算(DEC-181)"),
        sa.Column("reasons", sa.ARRAY(sa.Text)),
        # ── 与授权层的关系(有/无授权令都记)──
        sa.Column("has_armed_leg", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("grant_mode", sa.Text, comment="当日 intraday_t 腿的 side(有腿才有值)"),
        sa.Column("plan_id", sa.BigInteger),
        # ── EOD 回填 · 反事实(DEC-176 §4 第六项度量)──
        sa.Column("eod_close", sa.Numeric(14, 4)),
        sa.Column("day_high", sa.Numeric(14, 4)),
        sa.Column("day_low", sa.Numeric(14, 4)),
        sa.Column("hypo_pnl_bp", sa.Numeric(12, 2), comment="若按本行建议做了的日内往返(bp)"),
        sa.Column("hypo_note", sa.Text),
        sa.Column("filled_at", sa.TIMESTAMP(timezone=True)),
        sa.UniqueConstraint("trade_date", "slot", "code", name="uq_itcl_date_slot_code"),
        sa.CheckConstraint(f"slot IN ({_in(_SLOTS)})", name="ck_itcl_slot"),
        sa.CheckConstraint(f"mkt_state IN ({_in(_MKT)})", name="ck_itcl_mkt"),
        sa.CheckConstraint(f"z5_state IN ({_in(_Z5)})", name="ck_itcl_z5"),
        sa.CheckConstraint(f"intraday_state IN ({_in(_INTRA)})", name="ck_itcl_intra"),
        sa.CheckConstraint(f"advice_side IN ({_in(_SIDE)})", name="ck_itcl_side"),
        sa.CheckConstraint(f"advice_grade IN ({_in(_GRADE)})", name="ck_itcl_grade"),
        comment=(
            "做T 参考卡逐票落库(0129 · 2026-08-15)· 卡日志 + F2 影子账合一 · "
            "**不是决策档案**:卡不武装腿不下单 · 全量落库(含 advice_side='none')防选择性偏差 · "
            "eod_* / hypo_* 由 15:35 回填 job 写(DEC-176 §4 反事实)"
        ),
    )
    op.create_index("ix_itcl_date_slot", "intraday_t_card_log", ["trade_date", "slot"])
    op.create_index("ix_itcl_code_date", "intraday_t_card_log", ["code", "trade_date"])
    op.create_index(
        "ix_itcl_unfilled",
        "intraday_t_card_log",
        ["trade_date"],
        postgresql_where=sa.text("filled_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_itcl_unfilled", table_name="intraday_t_card_log")
    op.drop_index("ix_itcl_code_date", table_name="intraday_t_card_log")
    op.drop_index("ix_itcl_date_slot", table_name="intraday_t_card_log")
    op.drop_table("intraday_t_card_log")
