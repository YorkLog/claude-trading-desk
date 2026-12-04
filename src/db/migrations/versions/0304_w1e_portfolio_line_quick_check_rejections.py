"""0304 · 作战计划加 `portfolio_line` 列 + 快核拒绝留痕表 `desk_quick_check_rejections`(DEC-287 W1-E E.4 / E.5 · 纯 expand · 铁律 35)

## E.4 · `battle_plan_daily.portfolio_line text`(可空)

庭段 A 第 0 格「账户回撤格」那一行原文(L-8 · `PORTFOLIO_LINE: 从高点跌 x% · 总仓 y% · 建议降不降 / 减哪只 / 为什么`)此前只住终稿,
今日作战面「要你先定的事」靠 `headline.parse_portfolio_line` 从 md 里捞。现在 `record_battle_plan(portfolio_line=…)` 直接落列(≥10 字 · 可空),
`query_battle_plan` 返,作战面**优先读这一列**、没有再退回终稿。铁律 33:`battle_plan_daily` 无 view 依赖(2026-10-14 现查 pg_depend 空)。

## E.5 · `desk_quick_check_rejections`

被快核拒的 **AI 买入指令**此前不落任何表(`desk_directives` 只落放行的)⇒ `constant_registry` 里 `quick_check.SYSTEM_NEW_CAP` 的探针写着「暂无」,
「gear_cap 拒绝占比」这类复核读数结构上算不出(W1-A 回执 A.11 ③ · 核对单 W0 定)。一行 = 一次买入侧拒收:`reasons` = 快核 `fails`
(`[{key, msg}]`)· `facts` = 快核 `facts`(system_pct / user_pct / system_cap_pct / limit_band / notes)· `pct` = 指令的目标增量权重(可空)。
写方唯一 `record_decision._desk_quick_check`(买入侧拒时**用独立 autocommit 连接**落一行再抛 —— 主事务随 ValueError 回滚,savepoint 留不住;
落失败只 warning 不影响拒收)· 读口 `query_battle_plan.rejections`(当日)· 探针 SQL 在 `scripts/seed_constant_registry.py` 回填。

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ 留痕 INSERT 失败只 warning、拒收照旧,`portfolio_line` 写列失败会让 `record_battle_plan` 报
UndefinedColumn(铁律 35 原子部署:迁移 → pm2 → 桌面重启);迁移先跑而代码未上 ⇒ 列空、表空。

⚠️ alembic `op.execute` 走 SQLAlchemy `text()`:注释文本里 ASCII 冒号后紧跟字(`:从高点跌`)会被当 bind 参数 —— 注释里只用「· 」/ 全角冒号;
   百分号单写 `%` 即可(SQLAlchemy 自己给 psycopg 转义 · 0303 同款)。

Revision ID: 0304
Revises: 0303
Create Date: 2026-10-14
"""

from __future__ import annotations

from alembic import op

revision = "0304"
down_revision = "0303"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE battle_plan_daily ADD COLUMN IF NOT EXISTS portfolio_line text")
    op.execute(
        "COMMENT ON COLUMN battle_plan_daily.portfolio_line IS "
        "'庭段 A 第 0 格账户回撤格原文(DEC-287 L-8 · W1-E E.4)· 从高点跌 x% · 总仓 y% · 建议降不降 / 减哪只 / 为什么 · "
        "record_battle_plan(portfolio_line) 落 ≥10 字 · 可空 ⇒ 作战面退回终稿 PORTFOLIO_LINE 行'"
    )
    op.execute(
        """
        CREATE TABLE desk_quick_check_rejections (
            id          bigserial PRIMARY KEY,
            trade_date  date NOT NULL,
            task_id     text NOT NULL,
            code        text NOT NULL,
            action      text NOT NULL,
            pct         numeric,
            reasons     jsonb NOT NULL DEFAULT '[]'::jsonb,
            facts       jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_desk_quick_check_rejections_date ON desk_quick_check_rejections (trade_date, created_at)"
    )
    op.execute(
        "COMMENT ON TABLE desk_quick_check_rejections IS 'DEC-287 W1-E E.5 · 快核拒绝留痕 · 被本地 0-LLM 快核拒掉的 AI 买入指令一次一行 · "
        "写方唯一 record_decision._desk_quick_check(独立 autocommit 连接 · 落失败只 warning)· 读口 query_battle_plan.rejections(当日)· "
        "探针 constant_registry quick_check.SYSTEM_NEW_CAP · 周会 / 日报念「哪条底线拦得最多」'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_quick_check_rejections.reasons IS '快核 fails 原样 [{key ∈ quick_check.FLOOR_KEYS, msg}]'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_quick_check_rejections.facts IS '快核 facts 原样(system_pct / user_pct / system_cap_pct / limit_band / notes)'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_quick_check_rejections.pct IS '指令的目标增量权重(quantity_pct 或 target_position_pct · 小数 · 可空)'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS desk_quick_check_rejections")
    op.execute("ALTER TABLE battle_plan_daily DROP COLUMN IF EXISTS portfolio_line")
