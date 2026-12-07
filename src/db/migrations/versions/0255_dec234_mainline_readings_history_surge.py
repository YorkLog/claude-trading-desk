"""0255 · expand:`market_mainline_daily` 加三列 —— 簇档案 / 成员读数 / 簇内未涨停强候选(DEC-234 · 2026-09-19 用户拍板)

## 为什么

DEC-233 首跑核(2026-09-19 · `docs/audits/HANDOFF-2026-09-19-three-concerns-facts-and-options.md` F2 / F5 / F6):
市场主线表每簇只有板面读数(家数 / 炸板 / 最高板 / 龙头 / 第几天 / 昨停溢价),**没有一列是筹码、资金、席位或新闻**;
四类数据全市场都在(筹码 5,553 只 · 主力 5,206 只 · 龙虎榜 · 快讯),却只对包宇宙里的票渲染成深页 ⇒
研判场市场主线席第一版是「板面读数席」,与炒股软件的涨停筛无异。本迁移把「同一张桌」建出来:

- `member_readings` jsonb:top 簇的龙头 + 首板 / 二板 / 高位卡位票逐只 —— 获利盘 / 筹码宽 / 户数Δ / 主力 5 日 /
  龙虎榜首棒席位类型 / 近 3 日快讯·公告·研报条数(A2 · 0-LLM 端到桌上,席位与庭不再各自去翻)。
- `cluster_history` jsonb:近 30 个交易日逐日 簇内涨停家数 / 当日龙头 / 板数(B1 · 簇档案 —— 研判场「激活」一簇
  只需读档案 + 答六格 + 写 kill,不再从零跑首研满血规格)。
- `surge_codes` jsonb:簇成员里当日 ≥+5% ∧ 未涨停 ∧ 站上 MA20 ∧ 收在振幅上半的票(A3 · 第五点火源
  `IGNITION_SOURCES.mainline_member_surge` 的数据面 —— 没涨停的强候选从此有「距点火」可求值)。

## 改什么(expand · 铁律 35 · 只加列 · 默认 '[]' · 不动任何旧列 / view)

写方 = `src/fetch/market_mainline_daily.py`(16:20 / 20:02 同函数幂等重写);读方 = 证据包「市场主线页」·
`query_intraday(task_id='market_mainline_daily')` · `src/db/ignition.py`(surge 日)· `chip_persona` 第四层 ·
F0 第十源「市场主线」· `direction_ignition` 当日点火集合。列未建时各读方按 `information_schema` 探列后退回旧形态并留痕。

## 部署顺序

① `alembic upgrade head` → ② `pm2 restart china-invest-scheduler`。① 未做时 job 报 UndefinedColumn 不静默。
"""

from __future__ import annotations

from alembic import op

revision = "0255"
down_revision = "0254"
branch_labels = None
depends_on = None

_ADD = """
ALTER TABLE market_mainline_daily
    ADD COLUMN member_readings jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN cluster_history jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN surge_codes     jsonb NOT NULL DEFAULT '[]'::jsonb
"""

_COMMENTS = (
    "COMMENT ON COLUMN market_mainline_daily.member_readings IS "
    "'DEC-234 A2:top 簇龙头 + 卡位票逐只读数 [{code,name,role,boards,winner_rate,chip_width_pct,holders_chg_pct,"
    "main5_yi,main5_asof,lhb_first_buyer,lhb_dept_type,news3d,ann3d,rr3d}] · 0-LLM 备料 · 只摆读数不给结论'",
    "COMMENT ON COLUMN market_mainline_daily.cluster_history IS "
    "'DEC-234 B1:近 30 交易日逐日 [{d,n_up,leader,boards}](只留 n_up≥1 的日子)· 簇档案 · 研判场激活一簇只读它不跑首研'",
    "COMMENT ON COLUMN market_mainline_daily.surge_codes IS "
    "'DEC-234 A3:簇成员里当日 ≥+5% ∧ 未涨停 ∧ 收盘 > MA20 ∧ 收在振幅上半 [{code,name,pct,close_pos}] · "
    "第五点火源 mainline_member_surge 的数据面(命中日 = 点火日)'",
)


def upgrade() -> None:
    op.execute(_ADD)
    for stmt in _COMMENTS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute(
        "ALTER TABLE market_mainline_daily "
        "DROP COLUMN IF EXISTS surge_codes, "
        "DROP COLUMN IF EXISTS cluster_history, "
        "DROP COLUMN IF EXISTS member_readings"
    )
