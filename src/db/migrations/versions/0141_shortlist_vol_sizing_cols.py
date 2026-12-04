"""0141 · shortlist_daily 加三列 —— 波动率定量的分母与实测赔率标记(DEC-193 P3 / DEC-192)

## 为什么必须加(不是「顺手存一下」)

**DEC-193 P3 之后,决定仓位的是 `stop_distance_pct`**(`仓位 = 单笔风险预算 ÷ 它`),
而它此前**只是 `build_shortlist` 里的一个局部变量** —— 卡面看不见、库里也没有。
⇒ 「这只票为什么是这个仓位」事后**答不出**。**看不见的分母 = 不可复算的结论。**

真跑当场吃过一次亏:我用 08-14 数据估算「空仓能配多少」,读出 14.3%
(= 退回凯利路径的数),因为脚本拿不到这个字段。数字看着不对才回头查口径。

## 三列

| 列 | 谁产 | 干什么 |
|---|---|---|
| `atr20_pct` | `analytics.volatility.atr_pct` | 该股日常波动 · **止损宽度与仓位的共同分母** |
| `stop_distance_pct` | k(分轨)× atr20 | **仓位的分母**;与预案落库的止损下限闸同一把尺子 |
| `ev_flip_on_realized_odds` | DEC-192 | 同一个 p 换实测赔率后 EV 会不会变号 |

## 铁律核对

- **铁律 33**(加列必须同批 refresh view):真核 `pg_views` —— **引用 `shortlist_daily` 的 view = 0 个**,
  故本 migration 不含 view 重建。(`shortlist_daily` 是 0139 新建表,尚无 view 消费方。)
- **铁律 35**(expand/contract):本次**纯 expand**(只加列、不删不改),
  运行中的旧代码不写这三列 ⇒ 不存在「schema 领先 code」的错位窗。
- 三列均**可空**:ATR 取不到时如实留空(降级看得见),不填默认值假装算过。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0141"
down_revision = "0140"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shortlist_daily",
        sa.Column(
            "atr20_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="ATR20(%)· 含跳空的真实波幅均值 · 止损宽度与仓位的共同分母(DEC-193)",
        ),
    )
    op.add_column(
        "shortlist_daily",
        sa.Column(
            "stop_distance_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="止损宽度(%)= k(t1 .5/swing 2/core 3)×ATR20 · **仓位的分母**(DEC-193 P3)",
        ),
    )
    op.add_column(
        "shortlist_daily",
        sa.Column(
            "ev_flip_on_realized_odds",
            sa.Boolean(),
            nullable=True,
            comment="同一个 p 换实测赔率后 EV 是否变号(DEC-192)· NULL=没算(core 或对照未跑成)",
        ),
    )


def downgrade() -> None:
    op.drop_column("shortlist_daily", "ev_flip_on_realized_odds")
    op.drop_column("shortlist_daily", "stop_distance_pct")
    op.drop_column("shortlist_daily", "atr20_pct")
