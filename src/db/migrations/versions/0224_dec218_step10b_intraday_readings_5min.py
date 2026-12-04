"""0224 · DEC-218 阶段 2 步 10b expand:新表 `intraday_readings_5min`(盘中 5 分钟读数 · 追加拍板 ⑧-3)

Revision ID: 0224
Revises: 0223
Create Date: 2026-09-05

## 治什么(DEC-218 §0.4 ⑧ · 2026-09-04 深夜拍板)

白天的新信息进不了卖出侧的规则:成交三腿全是价格线与日期,盘中只有「只核价格线」的 `trigger_scan`。
本表 = 三层修法的**数据面**:只对三类票(持仓 ∪ 当日 armed 预案票 ∪ 方向内当日点火票)每 5 分钟落一行读数,
供 ① 夜庭给卖出腿挂「读数腿」(`trigger_scan._SCAN_EVALUABLE_METRICS` 扩到本表列)· ② 10:25 / 13:55 就绪包
按三类票分页印最新行 · ③ am / pm 两槽 LLM 复核只读不算。写方唯一 = `intraday_readings_job`(0-LLM)。

列分组(⑧-3 表):
- 买盘旺衰:`vwap` / `vwap_rel`(价 vs 当日均价 %)/ `vwap_slope` / `new_high_cnt` / `up_min_share` / `up_min_share_slope`
- 大单:`big_net_5m` / `big_net_day`(亿)/ `buy_sell_ratio`
- 挂单:`ask_pressure` / `bid_support`(L2 配额闸后 · 缺则 NULL = 「未取」)
- 涨停结构:`seal_ratio` / `blowup_cnt` / `boards` / `first_seal_time`
- 方向:`dir_limit_cnt` / `dir_blowup_cnt`
- 市场:`mkt_limit_up_cnt` / `mkt_limit_down_cnt` / `mkt_blowup_rate` / `mkt_up_cnt` / `mkt_down_cnt`
- 位置:`position`(jsonb · days_since_arm / stop / target / sellable …)· `sources`(jsonb · 每组取到没有 · 「未取」不猜)

## 铁律 35:纯 expand · 新表 · 旧代码零感知。铁律 33:无视图引用。

## 真测验证

```sql
SELECT count(*) FROM information_schema.columns WHERE table_name='intraday_readings_5min';
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0224"
down_revision = "0223"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intraday_readings_5min",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("buckets", ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("price", sa.Numeric(), nullable=True),
        sa.Column("pct_change", sa.Numeric(), nullable=True),
        sa.Column("vwap", sa.Numeric(), nullable=True),
        sa.Column("vwap_rel", sa.Numeric(), nullable=True),
        sa.Column("vwap_slope", sa.Numeric(), nullable=True),
        sa.Column("new_high_cnt", sa.Integer(), nullable=True),
        sa.Column("up_min_share", sa.Numeric(), nullable=True),
        sa.Column("up_min_share_slope", sa.Numeric(), nullable=True),
        sa.Column("big_net_5m", sa.Numeric(), nullable=True),
        sa.Column("big_net_day", sa.Numeric(), nullable=True),
        sa.Column("buy_sell_ratio", sa.Numeric(), nullable=True),
        sa.Column("ask_pressure", sa.Numeric(), nullable=True),
        sa.Column("bid_support", sa.Numeric(), nullable=True),
        sa.Column("seal_ratio", sa.Numeric(), nullable=True),
        sa.Column("blowup_cnt", sa.Integer(), nullable=True),
        sa.Column("boards", sa.Integer(), nullable=True),
        sa.Column("first_seal_time", sa.Text(), nullable=True),
        sa.Column("dir_limit_cnt", sa.Integer(), nullable=True),
        sa.Column("dir_blowup_cnt", sa.Integer(), nullable=True),
        sa.Column("mkt_limit_up_cnt", sa.Integer(), nullable=True),
        sa.Column("mkt_limit_down_cnt", sa.Integer(), nullable=True),
        sa.Column("mkt_blowup_rate", sa.Numeric(), nullable=True),
        sa.Column("mkt_up_cnt", sa.Integer(), nullable=True),
        sa.Column("mkt_down_cnt", sa.Integer(), nullable=True),
        sa.Column("position", JSONB(), nullable=True),
        sa.Column("sources", JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("code", "ts", name="pk_intraday_readings_5min"),
    )
    op.create_index("ix_intraday_readings_5min_day", "intraday_readings_5min", ["trade_date", "ts"])


def downgrade() -> None:
    op.drop_index("ix_intraday_readings_5min_day", table_name="intraday_readings_5min")
    op.drop_table("intraday_readings_5min")
