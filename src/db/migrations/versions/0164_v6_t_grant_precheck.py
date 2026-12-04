"""0164 · v6 白天链机械化数据底座(2026-08-27 · v6-construction 组T · AUDIT-2026-08-27 §4)

## 加什么

1. `t_grant_daily` 新表(做T 授权令落 PG · T2-④):
   - 消灭 seg1.md 文本边:此前 T_GRANT 只活在
     `var/cowork_outputs/daily_council-<date>-seg1.md` 的文本行里,唯一消费方
     (旧 intraday_t_plan LLM)靠读文件解析 —— 铁律 43.1 高危三特征全命中
     (跨载体 / 无机器面 / 读到旧的不报错)。
   - **读方语义机械治 ISSUE-0824A**(周日加开庭产新授权,周一按「上一交易日」
     取会拿到已作废的周五批):读方取「grant_date 最大的一批」且要求
     `grant_date ≥ previous_trading_day(today)`,否则判 stale = 无有效授权
     (fail-closed:不做T 是正常状态,不是失败)。
   - 生产方 = 裁决庭(daily_council 段1 S6),写口走 MCP 薄封装
     (C 组挂 record_t_grant,函数本表配套 `src/db/t_grant.py`)。

2. `mechanical_precheck_daily` 新表(机械预核统一载体 · T1-② + T2-③):
   - scope='sentinel_am':06:05 哨兵机械预核(停牌/超阈跳空/kill 隔夜比对/
     美股降档预判/公告存在性)——四类白名单中可机械核的部分 + 美股读数;
     哨兵 LLM 只补公告语义与叙事增量,机械三类不重判。
   - scope='kill_evening':20:10 持仓 kill 机械预核(红旗门的持仓侧对偶)——
     价格/资金/公告存在性类逐条比对昨日 EOD 真数,供裁决庭直读;
     逻辑证伪类如实标 llm_required(留给 LLM 的:公告语义/逻辑证伪/复合条件裁定)。
   - **三态+1 铁规**(AUDIT §2 同源):hit/clear/no_data/llm_required;
     no_data 折叠成 clear = RM2 自我复刻,禁止。
   - 市场级行(美股降档)code 用哨兵位 '_MARKET_'(不与任何真码冲突)。

## 铁律 33(view-table parity)

两张新表,零 view 依赖,无需 refresh。

## 铁律 35

纯 expand(新表 ×2),零 drop。部署 = migration → pm2 重启(写方在 scheduler
新 job:t_plan_job / kill_precheck / sentinel_precheck)→ Cowork 重启
(T_GRANT 写口在 MCP 层,随 C 组批一起重启)。

⚠️ 0164 · v6 拍板 2026-08-27(00-PLAN §0 · 03-PROMPT-T 任务 1/3/4)· INTERFACES §2 [T] 登记为契约
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0164"
down_revision = "0163"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "t_grant_daily",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("grant_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("mode", sa.Text, nullable=False),
        sa.Column("max_pct", sa.Numeric, nullable=True),
        sa.Column("cash_available_yuan", sa.Numeric, nullable=True),
        sa.Column("deny_reason", sa.Text, nullable=True),
        sa.Column("source_session", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("mode IN ('zheng_t','dao_t','none')", name="ck_t_grant_mode"),
        # none 必带理由(spec S6 契约:deny_reason 说明为什么不授权)
        sa.CheckConstraint(
            "mode <> 'none' OR deny_reason IS NOT NULL",
            name="ck_t_grant_none_needs_reason",
        ),
        sa.UniqueConstraint("grant_date", "code", name="uq_t_grant_date_code"),
    )
    op.create_index("ix_t_grant_daily_date", "t_grant_daily", ["grant_date"])

    op.create_table(
        "mechanical_precheck_daily",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("check_kind", sa.Text, nullable=False),
        sa.Column("item_key", sa.Text, nullable=False, server_default="-"),
        sa.Column("verdict", sa.Text, nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("scope IN ('sentinel_am','kill_evening')", name="ck_mprecheck_scope"),
        sa.CheckConstraint(
            "verdict IN ('hit','clear','no_data','llm_required')",
            name="ck_mprecheck_verdict",
        ),
        sa.UniqueConstraint(
            "trade_date",
            "scope",
            "code",
            "check_kind",
            "item_key",
            name="uq_mprecheck_identity",
        ),
    )
    op.create_index("ix_mprecheck_date_scope", "mechanical_precheck_daily", ["trade_date", "scope"])


def downgrade() -> None:
    op.drop_index("ix_mprecheck_date_scope", table_name="mechanical_precheck_daily")
    op.drop_table("mechanical_precheck_daily")
    op.drop_index("ix_t_grant_daily_date", table_name="t_grant_daily")
    op.drop_table("t_grant_daily")
