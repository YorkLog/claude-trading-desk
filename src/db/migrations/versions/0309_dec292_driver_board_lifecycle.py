"""0309 · 主驱动板块双轴生命周期日表 `driver_board_lifecycle_daily`(DEC-292 · 2026-10-16 · 纯 expand · 铁律 35)

## 为什么有这张表

DEC-289 W5 把双轴生命周期(情绪轴 × 趋势轴)算在**研究分组**(方向图 77 个环节)上,而要用到「这一组在不在退潮」
的决策全在**交易分组**上:推翻协议的门槛「主驱动板块 / 缝合主线不在退潮」(DEC-289 P6)· 持仓法庭「主驱动板块
退潮 / 下行 / 沉寂 且票破关键位 ⇒ 必出终态」(设计稿 §11 S3)。本表 = 同一套纯函数(`analytics.segment_lifecycle`)
算在**每个可当主驱动的同花顺板块**上(概念 + 行业 · 剔 pool / financial_state 属性类 · 有日线),
票 → 主驱动板块走 `stock_main_driver_daily`,板块 → 状态走本表。

## 口径(一行 = 一个同花顺板块 × 一个交易日)

- 成员 = `ths_concept_member` 当前快照(无时点版本 · 回补有幸存者偏差)。
- 两轴与显示态闭集与 `direction_segment_lifecycle_daily` 同词(0308 · 守卫测试钉)。
- `weak` = 已确认态里 趋势下行 ∨ 情绪退潮 ∨ 显示态沉寂(`segment_lifecycle.board_weak` 单一真相)。
- `wide` = 成员数 > `main_driver.DRIVER_SYNONYM_MAX_MEMBERS`(宽概念 · 读者当背景看 · 与主驱动近义集同一条线)。

部署:代码先上而本迁移未跑 ⇒ 20:03 job 返 `error`(表不存在)走软失败、读方印「板块态没读成」;迁移先跑而代码未上 ⇒ 表空。
本表为新表,无 view 依赖(铁律 33 不涉)。⚠️ 注释里只用「· 」/ 全角冒号(SQLAlchemy text() 把 ASCII 冒号当 bind 参数)· 不用单引号与百分号。

Revision ID: 0309
Revises: 0308
Create Date: 2026-10-16
"""

from __future__ import annotations

from alembic import op

revision = "0309"
down_revision = "0308"
branch_labels = None
depends_on = None

#: 闭集(与 0308 `SEGMENT_EMOTION_STATES` / `SEGMENT_TREND_STATES` 同词 · `analytics.segment_lifecycle` 守卫钉)
BOARD_EMOTION_STATES = ("quiet", "ice", "repair", "ferment", "climax", "ebb")
BOARD_TREND_STATES = ("up", "flat", "down")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


#: 建表 DDL 单一出处(测试读它在测试库建表)
DDL_CREATE = f"""
CREATE TABLE IF NOT EXISTS driver_board_lifecycle_daily (
    trade_date       date        NOT NULL,
    board_code       text        NOT NULL,
    board_name       text        NOT NULL,
    board_kind       text        NOT NULL,
    member_n         integer     NOT NULL DEFAULT 0,
    wide             boolean     NOT NULL DEFAULT false,
    emotion_state    text        NOT NULL,
    trend_state      text        NOT NULL,
    display_state    text        NOT NULL,
    state_pending    text,
    weak             boolean     NOT NULL DEFAULT false,
    emotion_readings jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    trend_readings   jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    flow_readings    jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    pct_5d           numeric(8,3),
    flow_5d_yi       numeric(14,4),
    inputs_presence  jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    computed_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (trade_date, board_code),
    CONSTRAINT ck_board_lc_kind CHECK (board_kind IN ('concept', 'industry')),
    CONSTRAINT ck_board_lc_emotion CHECK (emotion_state IN {_in(BOARD_EMOTION_STATES)}),
    CONSTRAINT ck_board_lc_trend CHECK (trend_state IN {_in(BOARD_TREND_STATES)})
)
"""

DDL_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_board_lc_code_date "
    "ON driver_board_lifecycle_daily (board_code, trade_date DESC)"
)

_COMMENTS: tuple[str, ...] = (
    "COMMENT ON TABLE driver_board_lifecycle_daily IS 'DEC-292 · 主驱动板块双轴生命周期(情绪轴 × 趋势轴 · 5 到 20 日尺度 · 两日确认翻转)· "
    "一行一个同花顺板块一个交易日 · 判据与环节谱同一套纯函数 analytics.segment_lifecycle · 只出读数 · "
    "读方 = 证据包主驱动行 · 快审 · 推翻协议留痕 · 持仓法庭必办项 driver_weak_break · 写方 src/fetch/driver_board_lifecycle_job.py 交易日 20 点 03 分'",
    "COMMENT ON COLUMN driver_board_lifecycle_daily.weak IS '已确认态里 趋势下行 或 情绪退潮 或 显示态沉寂 · 单一真相 segment_lifecycle.board_weak'",
    "COMMENT ON COLUMN driver_board_lifecycle_daily.wide IS '成员数大于 main_driver.DRIVER_SYNONYM_MAX_MEMBERS ⇒ 宽概念 · 状态只当背景读'",
    "COMMENT ON COLUMN driver_board_lifecycle_daily.state_pending IS '翻转待确认(emotion 或 trend 加冒号加新态 · 逗号分隔)· 空 = 无待确认'",
)


def upgrade() -> None:
    op.execute(DDL_CREATE)
    op.execute(DDL_INDEX)
    for stmt in _COMMENTS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS driver_board_lifecycle_daily")
