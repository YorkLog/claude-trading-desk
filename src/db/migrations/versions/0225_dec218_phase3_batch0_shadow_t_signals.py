"""0225 · DEC-218 阶段 3 第 0 批 expand:读数表加结构位 / 量能 / 突破禁做列 + 新表 `shadow_t_signals`(追加拍板 ⑩)

Revision ID: 0225
Revises: 0224
Create Date: 2026-09-05

## 治什么(DEC-218 §0.4 ⑩ · 2026-09-05 用户拍板(略))

做T 换代步① 评估:形态腿 A / B 判死,唯一稳健为正 = 事件腿 D「龙头炸板 ⇒ 当日兑现」。
裁定:事件腿 + 执行优化,只对**真实持仓票**;影子期**正常推信息卡**、**两本账**记分
(机器账 = 信号 · 假设成交 = 卡后 2 分钟价 · 对照持有到收盘;人账 = `record_execution` 真实成交)。

### 读数表 `intraday_readings_5min` 加列(⑩-5 结构位进读数 + 突破禁做)
- 结构位六列:`lvl_prev_high`(前高 · 前 20 交易日最高)/ `lvl_yday_high`(昨高)/ `lvl_day_high`(日内高)/
  `lvl_open`(开盘)/ `lvl_prev_close`(昨收)/ `lvl_prev_low`(前低 · 前 20 交易日最低);VWAP 已有列
- 量能两列:`amt_30m`(近 30 分钟成交额)/ `amt_prev_30m`(前 30 分钟成交额)
- `breakout_no_t`(bool · 突破压力位 ∧ 近 30 分钟成交额 ≥ 前 30 分钟 × 1.5 ∧ 上涨占比在升 ⇒ 不推卖出卡改推「突破中 · 勿做T」)
- `blowup_cnt` 列已有(0224)· 本批起由 5 分钟 bar 现算(触及涨停价后收盘跌破 × 0.995),不再恒 NULL

### 新表 `shadow_t_signals`(影子账 · 写方唯一 `intraday_readings_job` → `shadow_t.run_shadow`)
- `signal_kind` 四值:`event_blowup`(D 事件腿)/ `sell_high`(卖出卡)/ `rebuy_low`(接回卡)/ `breakout_no_t`(勿做T 提示)
- `round_no`:当日回合号(卖出卡 → 接回卡 = 一回合 · 一天多回合 · 上一回合未接回不推第二张卖出卡)
- `trigger_px` 触发价 · `hypo_fill_px` 假设成交价(卡后 2 分钟 · 1 分钟线现取 · `hypo_fill_rule` 记口径)· `close_1455` 当日 14:55 价
- `readings` jsonb = 触发那一行读数原文(印在卡上 · 回看引用)· `card_sent_at` / `card_alert_key` 推卡留痕 · `paired_signal_id` 接回卡指回卖出卡
- 唯一键 `(code, trade_date, signal_kind, round_no)` ⇒ 回合去重在库层成立(同一回合不会推第二张同类卡)

`shadow_virtual_orders` 已随 D9 冻结(§4.6 · 停写停读),不复用。

## 铁律 35:纯 expand · 加列全部 nullable · 新表 · 旧代码零感知。铁律 33:无视图引用。

## 真测验证

```sql
SELECT count(*) FROM information_schema.columns WHERE table_name='intraday_readings_5min';  -- 31 → 40
SELECT count(*) FROM information_schema.columns WHERE table_name='shadow_t_signals';
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0225"
down_revision = "0224"
branch_labels = None
depends_on = None

_NEW_NUMERIC_COLS = (
    "lvl_prev_high",
    "lvl_yday_high",
    "lvl_day_high",
    "lvl_open",
    "lvl_prev_close",
    "lvl_prev_low",
    "amt_30m",
    "amt_prev_30m",
)


def upgrade() -> None:
    for col in _NEW_NUMERIC_COLS:
        op.add_column("intraday_readings_5min", sa.Column(col, sa.Numeric(), nullable=True))
    op.add_column("intraday_readings_5min", sa.Column("breakout_no_t", sa.Boolean(), nullable=True))
    op.create_table(
        "shadow_t_signals",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("signal_kind", sa.Text(), nullable=False),
        sa.Column("round_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shadow_id", sa.Text(), nullable=False),
        sa.Column("trigger_px", sa.Numeric(), nullable=True),
        sa.Column("hypo_fill_px", sa.Numeric(), nullable=True),
        sa.Column("hypo_fill_rule", sa.Text(), nullable=True),
        sa.Column("hypo_fill_ts", sa.DateTime(timezone=True), nullable=True),
        sa.Column("close_1455", sa.Numeric(), nullable=True),
        sa.Column("paired_signal_id", sa.BigInteger(), nullable=True),
        sa.Column("readings", JSONB(), nullable=True),
        sa.Column("card_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("card_alert_key", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "signal_kind IN ('event_blowup','sell_high','rebuy_low','breakout_no_t')",
            name="ck_shadow_t_signals_kind",
        ),
        sa.UniqueConstraint(
            "code", "trade_date", "signal_kind", "round_no", name="uq_shadow_t_signals_round"
        ),
    )
    op.create_index("ix_shadow_t_signals_day", "shadow_t_signals", ["trade_date", "code"])


def downgrade() -> None:
    op.drop_index("ix_shadow_t_signals_day", table_name="shadow_t_signals")
    op.drop_table("shadow_t_signals")
    op.drop_column("intraday_readings_5min", "breakout_no_t")
    for col in reversed(_NEW_NUMERIC_COLS):
        op.drop_column("intraday_readings_5min", col)
