"""DEC-173 批4 E 组 · 预案终态的数据层落点(08-06 ISSUE-A / ISS-A / ISS-I 同族)

Revision ID: 0117
Revises: 0116
Create Date: 2026-08-08

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §13 E 组

## 定位(按 §9.0(a) 更正后的口径 · 别再框错)

治的是「**数据层无落点 / 状态不同步**」,**不是**「决议没人办」——
影子仓与实仓是两条独立的账,「判了我没卖」不是系统失败。

## 真核到的硬事实(2026-08-08 · 生产库逐行数,不是估)

1. `trade_plans` 近 30 天 26 张 · **2 张卡在 `triggered`**:
   `0a18fe28` XXXXXX reduce(08-05 起)· `640b4a7a` XXXXXX reduce(08-07 起)· 悬空率 N
2. **卡住的真原因不是没人办,是没有任何工具能给它终态**:
   `_TRANSITIONS` 里 `triggered` 的出口只有 `executed`(actor=record_execution/eod_sweep)
   与 `expired`(actor=eod_sweep,且**要等 expiry 到期**——XXXXXX 那张要等到 08-11)。
   `review_trade_plan` 的 veto 只收 provisional/born/armed。**裁决庭手上没有笔。**
3. 由此派生 ISS-A(哨兵盯已清仓票)——⚠️ **台账归因不成立**:
   哨兵白名单不是存下来的名单,是每轮实时查
   `holdings(closed_at IS NULL) ∪ trade_plans(status∈provisional/born/armed/triggered ∧ expiry≥today)`,
   持仓那一半**本来就是同步的**。真因在 plan 那一半:XXXXXX 那张 triggered 的减仓预案
   没终态 → 该票永远留在监控集里(08-07 14:05 事件 738 即此)。**修 E1 即修 E4。**
4. ISS-I(XXXXXX conditional_buy 无终态):两条载体腿今日已全部机械终态
   (#1291 disarmed / #1313 fired→disposed),缺的是**人裁章**。
   `trigger_ledger.court_ruling`(0115)已有位置但**近 14 天 218 腿零写入** —— 有账无闸。

## 本 migration 加什么

`trade_plans` 三列(纯 expand · 无 view 需 refresh · 铁律 33 已核:
`pg_views` 中引用 trade_plans 的视图 = 0 个):

- `triggered_at`:扳机把预案推进 `triggered` 的时刻。**没有它就无法回答「卡了几天」**
  —— 现状只能拿 `updated_at` 近似,而 updated_at 被任何一次 legs 回写覆盖。
- `court_ruling` / `court_ruling_at`:与 `trigger_ledger` 0115 同形的**人裁章**,
  与机械终态(status)**正交并存**:status 记「机器把它归到哪一档」,
  court_ruling 记「人为什么这么裁」。二选一 = 又一次把两码事挤进一个字段。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0117"
down_revision = "0116"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("trade_plans", sa.Column("triggered_at", sa.DateTime(timezone=True)))
    op.add_column("trade_plans", sa.Column("court_ruling", sa.Text))
    op.add_column("trade_plans", sa.Column("court_ruling_at", sa.DateTime(timezone=True)))
    op.execute(
        "COMMENT ON COLUMN trade_plans.triggered_at IS "
        "'DEC-173 批4 · 扳机推进到 triggered 的时刻(悬空天数的唯一可信基准)。"
        "⚠️ 禁用 updated_at 代替 —— 它被 legs 回写/锚价平移覆盖'"
    )
    op.execute(
        "COMMENT ON COLUMN trade_plans.court_ruling IS "
        "'DEC-173 批4 · 裁决庭人裁章(为什么这么终态)· 与 status 正交并存,不覆盖机械终态。"
        "同 trigger_ledger.court_ruling(0115)形制'"
    )
    # 存量回填:已 triggered 的行没有真时刻可考,用 updated_at 兜底并在注释里说清这是**近似**。
    # 不写 now():那会把「卡了 3 天」谎报成「刚刚才 triggered」,比留空更坏。
    op.execute(
        "UPDATE trade_plans SET triggered_at = updated_at "
        "WHERE status = 'triggered' AND triggered_at IS NULL"
    )


def downgrade() -> None:
    op.drop_column("trade_plans", "court_ruling_at")
    op.drop_column("trade_plans", "court_ruling")
    op.drop_column("trade_plans", "triggered_at")
