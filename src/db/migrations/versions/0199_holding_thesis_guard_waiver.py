"""0199 · `holding_thesis` 加 `guard_waived_at` / `guard_waived_reason` —— 给处置②③一个机械终态

## 病:三条处置路里只有①能销行,②③ 裁完照报

`guard_breached_no_leg` 的卡面写着处置三选一:
① 重挂新保护位 ② 减仓 ③ 显式认定该仓当前不需保护(写明理由)。

而 2026-08-30 那轮治本只给了 ① 一条机械出口 —— 庭挂上活的下行卖出腿后
`NOT EXISTS` 命中、行消失。**②③ 没有任何机械凭据**:

- hard ratchet 的设计就是击穿后 `position_guard` 层**永远**不再武装
  ⇒ `guard.armed_value IS NULL` 恒真;
- ② 减仓若非清仓,`holdings` 行还在、`ratchet_floor` 还在 ⇒ 判据仍全中;
- ③ 认定不需保护只写进 `holding_thesis` 的文字里,**判据读不到**。

⇒ 庭裁了 ②③ 之后,这一行**每天照报,而且现在它会把 18:20 运维日报整卡拉 urgent**
(`#305` · 2026-08-30 接上的那一格)。这正是同一份 docstring 自己写下的那句
「**每天一张 urgent 卡说一件已经裁过的事**」——「假故障是训练人忽略告警最快的方式」。

## 为什么是显式凭据,不是复用已有的东西

施工时比过三条路,前两条都不成立:

1. **复用 `trigger_ledger` 挂一条 marker 腿** —— 那是把「**不**保护」的声明伪装成
   一条「保护腿」存进台账。下游读 `trigger_ledger` 的还有哨兵 / 执行卡渲染器 /
   券商条件单参数块,它们会读到一条假腿。**语义污染换来的省事,不值。**
2. **复用 `trade_plans.court_ruling`** —— `_superseded_plan_rows` 用的就是它,
   但那是**挂在预案上**的裁决章;`guard_breached_no_leg` 的对象是**仓位**,没有预案可挂。
3. ✅ **`holding_thesis` 加两列** —— 它本来就是 `(account_id, code)` 维、
   本来就是持仓法庭的落笔处(08-23/08-24 两次 kill 补位就写在这里)。

## 🔴 为什么必须带时间戳,而不是一个 bool

**豁免必须晚于击穿才算数。** 若只存 `guard_waived=true`,那么:
一次 2026-08-01 的豁免会把 2026-09-15 的**新一次击穿**一起消掉 ——
而那是一次全新的、从没被裁过的风险暴露。
⇒ 判据写成 `guard_waived_at >= guard.last_fired_at`(击穿时刻),
**新击穿自动让旧豁免失效**,庭必须重新裁一次。这是本迁移唯一不可省的设计。

⚠️ 同理 `guard_waived_reason` **不设默认值也不允许空串**:写口强制要求理由
(哲学层反偷懒 —— 「显式认定不需保护」若不写明理由,和「没人注意」在账上没有区别)。

Revision ID: 0199
Revises: 0198
"""

from __future__ import annotations

from alembic import op

revision = "0199"
down_revision = "0198"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE holding_thesis ADD COLUMN IF NOT EXISTS guard_waived_at timestamptz")
    op.execute("ALTER TABLE holding_thesis ADD COLUMN IF NOT EXISTS guard_waived_reason text")
    op.execute(
        "COMMENT ON COLUMN holding_thesis.guard_waived_at IS "
        "'持仓法庭显式裁定「本仓当前不需要机器保护腿」的时刻(处置②减仓 / ③认定不需保护)· "
        "🔴 判据比对 `>= trigger_ledger 里 position_guard 的 last_fired_at`(击穿时刻)—— "
        "**新一次击穿自动让旧豁免失效**,庭必须重新裁;只存 bool 会让一次旧豁免永久消音'"
    )
    op.execute(
        "COMMENT ON COLUMN holding_thesis.guard_waived_reason IS "
        "'豁免理由(写口强制非空)· 「显式认定不需保护」不写理由 = 与「没人注意」在账上无区别'"
    )
    # 判据按 (account_id, code) 反查,且只关心非空行 ⇒ 部分索引
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_holding_thesis_guard_waived "
        "ON holding_thesis (account_id, code, guard_waived_at) "
        "WHERE guard_waived_at IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_holding_thesis_guard_waived")
    op.execute("ALTER TABLE holding_thesis DROP COLUMN IF EXISTS guard_waived_reason")
    op.execute("ALTER TABLE holding_thesis DROP COLUMN IF EXISTS guard_waived_at")
