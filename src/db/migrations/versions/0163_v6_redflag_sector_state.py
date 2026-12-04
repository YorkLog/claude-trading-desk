"""0163 · v6 感知层数据底座(2026-08-27 · v6-construction 组A · AUDIT-2026-08-27 §2)

## 加什么

1. `redflag_daily` 新表(机械红旗门 · 全市场每日 · 0-LLM):
   - **三态铁规**(AUDIT §2):每旗 pass/flag/no_data + as_of + report_period;
     no_data 折叠成 pass = RM2 自我复刻。hard 项 no_data=不可下注,
     advisory 项 no_data=上卡如实标缺维。
   - 第四态 `uncomputable` 仅 rr_geometry 用:缺三价(无 armed/proposed 预案)
     是「此旗无输入」,不是「数据源缺位」——若并进 no_data,hard 语义会把
     全市场无预案票全部判为不可下注(荒谬);独立态防止折叠。
   - `severity` 是**行级**列:同一 flag_id 因分档在不同票上不同
     (商誉 50-100 档降档通道命中 → advisory;质押 30-50 → advisory)。
     闸门 18(C 组)读 severity 列判 block,不维护 flag_id→severity 硬表。
   - `swing_gate` severity:资金确认腿按拍板 #7 移出排雷门单列 swing 资格腿,
     产数照产但绝不进买入 block 集(错杀证据:近 20 日主力净额为负占 68%)。
   - 排序禁读旗扣分(DEC-198 排序只读 RR;advisory 禁进 F0 排序)。

2. `sector_state_daily` 新表(轮动雷达 · 90 行业+387 概念每日四态):
   - 四态 inflow/outflow/quiet/ignite + 连续天数 + 翻转标记(翻转推卡);
   - `data_time_point` partial-day 守卫(08-26 晚间链整批缺位实测);
   - 阈值不写死在代码——入 constant_registry,预注册定标(铁律 42 · 实验②)。

3. `financial_statements` 加 3 列(五项数据前置之一 · tushare 有源):
   inventory(存货)/ contract_liabilities(合同负债)/ capital_reserve(资本公积)
   —— OCF 三角旗的扩张豁免判据(营收+30 个百分点 ∧ 存货合同负债同增)与
   送转能力核(0820-② 前置)需要。

## 铁律 33(view-table parity)

financial_statements 现查 pg_views 零 view 依赖(2026-08-27 实测);两张新表无 view。
无需 refresh。

## 铁律 35

纯 expand(新表 ×2 + 加列 ×3),零 drop。部署 = migration → pm2 重启(写方在
scheduler 新 job)→ Cowork 重启(闸门 18 读方在 MCP 层,C 组批一起重启)。

⚠️ 0163 · v6 拍板 2026-08-27(00-PLAN §0 #5 红旗分层/#7 资金腿/#10 雷达)· AUDIT §2 为实现规格
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0163"
down_revision = "0162"
branch_labels = None
depends_on = None

# flag_id 枚举 · INTERFACES §2 契约(C 组闸门 18 对着这份写;改动必须同步 INTERFACES)
REDFLAG_IDS = (
    "st_delist",  # hard① ST/*ST/退市整理
    "audit_opinion",  # hard② 财务类立案未结案/审计否定/无法表示意见
    "pledge",  # hard③ >50 或平仓公告;30-50 advisory
    "goodwill",  # hard④ ≥净资产/资不抵债;50-100 降档通道;30-50 advisory
    "rr_geometry",  # hard⑤ 复算矛盾/止损<波动率地板;缺三价=uncomputable
    "deduct_valuation",  # B advisory 剔非估值翻转+一次性损益占比
    "ocf_triangle",  # B advisory OCF/归母背离+存货合同负债三角(金融/项目制/扩张豁免)
    "holder_reduction",  # B advisory 减持(源钉 holder_trade)
    "unlock",  # C advisory 解禁(换源完成前整列 no_data)
    "chips",  # B informational 筹码峰/融资/户数只出数不判
    "consensus_gap",  # C advisory 共识-预告脱节(覆盖 ~355 只,覆盖外 no_data)
    "segment",  # B/C advisory 分部三腿出数归庭(增收不增利绝不可 hard)
    "direction_context",  # informational 方向资格+相位+t20 基率(方向外绝不可当雷)
    "swing_fund_leg",  # swing_gate 资金确认腿(拍板 #7 移出排雷门)
)


def upgrade() -> None:
    op.create_table(
        "redflag_daily",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("flag_id", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=True),
        sa.Column("report_period", sa.Text(), nullable=True),
        sa.Column("data_as_of", sa.Date(), nullable=True),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("as_of", "code", "flag_id", name="uq_redflag_daily_key"),
        sa.CheckConstraint(
            "state IN ('pass','flag','no_data','uncomputable')",
            name="ck_redflag_state",
        ),
        sa.CheckConstraint(
            "severity IN ('hard','advisory','informational','swing_gate')",
            name="ck_redflag_severity",
        ),
        sa.CheckConstraint(
            "flag_id IN " + repr(REDFLAG_IDS),
            name="ck_redflag_flag_id",
        ),
        sa.CheckConstraint(
            "state != 'uncomputable' OR flag_id = 'rr_geometry'",
            name="ck_redflag_uncomputable_only_rr",
        ),
    )
    # 闸门 18 主查询:某票当日 hard 旗
    op.create_index("ix_redflag_daily_code_asof", "redflag_daily", ["code", "as_of"])
    # 覆盖面板 per-flag 统计 + 全市场筛查
    op.create_index(
        "ix_redflag_daily_asof_flag_state",
        "redflag_daily",
        ["as_of", "flag_id", "state"],
    )

    op.create_table(
        "sector_state_daily",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("sector_type", sa.Text(), nullable=False),
        sa.Column("sector_code", sa.Text(), nullable=False),
        sa.Column("sector_name", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("streak_days", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("flipped", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("prev_state", sa.Text(), nullable=True),
        sa.Column("metrics", postgresql.JSONB(), nullable=True),
        sa.Column("data_time_point", sa.Text(), nullable=False, server_default="eod"),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("trade_date", "sector_type", "sector_code", name="uq_sector_state_key"),
        sa.CheckConstraint("sector_type IN ('industry','concept')", name="ck_sector_state_type"),
        sa.CheckConstraint(
            "state IN ('inflow','outflow','quiet','ignite')", name="ck_sector_state_state"
        ),
        sa.CheckConstraint(
            "data_time_point IN ('eod','partial')", name="ck_sector_state_timepoint"
        ),
        sa.CheckConstraint(
            "(flipped AND prev_state IS NOT NULL) OR (NOT flipped)",
            name="ck_sector_state_flip_shape",
        ),
    )
    op.create_index(
        "ix_sector_state_daily_date_flip",
        "sector_state_daily",
        ["trade_date", "flipped"],
    )

    op.add_column("financial_statements", sa.Column("inventory", sa.Numeric(), nullable=True))
    op.add_column(
        "financial_statements",
        sa.Column("contract_liabilities", sa.Numeric(), nullable=True),
    )
    op.add_column(
        "financial_statements",
        sa.Column("capital_reserve", sa.Numeric(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("financial_statements", "capital_reserve")
    op.drop_column("financial_statements", "contract_liabilities")
    op.drop_column("financial_statements", "inventory")
    op.drop_index("ix_sector_state_daily_date_flip", table_name="sector_state_daily")
    op.drop_table("sector_state_daily")
    op.drop_index("ix_redflag_daily_asof_flag_state", table_name="redflag_daily")
    op.drop_index("ix_redflag_daily_code_asof", table_name="redflag_daily")
    op.drop_table("redflag_daily")
