"""DEC-074 · holdings 表加 last_buy_date(2026-05-20 ship · 用户钦定 · T+1 enforce)

Revision ID: 0019
Revises: 0018
Create Date: 2026-05-20

✅ DEC-074 钦定(2026-05-20 · 用户拍板 · cron timing rebalance + T+1 enforce)
   ⚠️ holdings 表加 last_buy_date DATE NULL 列 · 每次 buy/add upsert 时填 today_cn()
   ⚠️ record_decision sell action 加 T+1 check · 当日买入禁卖

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案

## 为什么需要 last_buy_date(背景)

A 股 T+1 规则:当日买入的股份不允许当日卖出 · 必须次日(T+1)才能卖。

holdings 表既有字段:
- `first_added_at` TIMESTAMP NOT NULL DEFAULT now() · 首次加入(永不变 · upsert ON CONFLICT 不动)
- `last_updated_at` TIMESTAMP · 任何 update 都刷新(包括 5min 行情同步 · 不是"last buy")

要做 T+1 check 必须知道"最近一次买入是哪天" · 既有字段都不够:
- `first_added_at` 加仓时不变 · 漏拦"昨天首次买、今天加仓、今天又想全卖"
- `last_updated_at` 含行情同步刷新 · 不是真"last buy date"

→ 新加 `last_buy_date DATE NULL` · 仅在 buy/add upsert 时填 today_cn() · 行情同步不动

## 兼容性

- 字段 NULL allowed · 旧持仓(包括已 closed_at 历史持仓)留 NULL · 不强制回填
- 当前 active holdings(2026-05-20 钦定 N=0 · DEC-071 reset 后)· 回填 SQL 跑 0 行 · 安全
- 后续 record_decision MCP 走 _upsert_raw 自动填 last_buy_date · 0 改动调用方

## T+1 check 实装(record_decision.py)

```
elif action == "sell":
    existing = holdings.get(code)
    if existing and existing.get("last_buy_date") == today_cn():
        raise MCPServerError(t1_violation · 当日买入禁卖)
    holdings._close_raw(conn, code)
```

详见 docs/decisions/DEC-074-cron-timing-rebalance-and-t1-enforce-2026-05-20.md
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 加 last_buy_date DATE NULL · 旧持仓 NULL · 新 buy/add 时填 today_cn()
    op.add_column(
        "holdings",
        sa.Column(
            "last_buy_date",
            sa.Date,
            nullable=True,
            comment="DEC-074 NEW(2026-05-20)· 最近一次买入日期(UTC+8 北京)· T+1 check 用",
        ),
    )

    # 回填:对当前 active holdings (closed_at IS NULL) · last_buy_date = first_added_at::date
    # 当前 0 持仓(DEC-071 reset · 2026-05-18)· 此 SQL 跑 0 行 · 安全
    op.execute(
        """
        UPDATE holdings
        SET last_buy_date = first_added_at::date
        WHERE closed_at IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("holdings", "last_buy_date")
