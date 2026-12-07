"""0339 · expand:`line_auction_confirm_daily.source` 加一个值 `plan_order` —— 作战计划里买单写的归属线也进 09:26 线竞价确认表(R2 · #1215 · 2026-11-16)

## 病

09:26 线竞价确认表的名单只读作战计划 `lines[]` 里带簇号的线(`plan_line`)。11-13 研判场判「本夜无主攻」,`lines[]` 只有
「主攻线外 · 可转正」一组(没有簇号)⇒ 清单票 XXXXXX(#602)与可转正组的 #1417 / #917 一行都没有,这三条线只能等盘中两拍到数。

## 改什么

| 对象 | 改动 |
|---|---|
| `line_auction_confirm_daily.source` 的 CHECK | 加 `plan_order`(买单写的归属线 · 清单 / 梯队 / 主攻线外可转正组 · 只盯不授权)· 旧四个值照收 |

写方 `src/fetch/line_auction_confirm.py`(`collect_names` · `SOURCE_ORDER`)· 读方 `query_battle_plan.auction_confirm` · 作战面板 · 哨兵 HTML。
expand-only(铁律 35:只放宽约束、不删值、不改列)· 本表无 view · 幂等(先按名删约束再建)· downgrade 把 `plan_order` 行改回
`plan_line` 再收回约束(不删行)。

🔴 部署顺序:迁移先于新代码生效(新代码 09:25:40 写 `plan_order` 行 · 约束没放宽 ⇒ 整张表那一刻写不进 · 09:26:30 兜底也一样)。

Revision ID: 0339
Revises: 0338
Create Date: 2026-11-16
"""

from __future__ import annotations

from alembic import op

revision = "0339"
down_revision = "0338"
branch_labels = None
depends_on = None

_NEW = ("plan_line", "plan_order", "emergent", "catalyst", "auction_anomaly")
_OLD = ("plan_line", "emergent", "catalyst", "auction_anomaly")


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE line_auction_confirm_daily DROP CONSTRAINT IF EXISTS line_auction_confirm_daily_source_check"
    )
    op.execute(
        "ALTER TABLE line_auction_confirm_daily ADD CONSTRAINT line_auction_confirm_daily_source_check "
        f"CHECK (source IN ({_in(_NEW)}))"
    )
    op.execute(
        "COMMENT ON COLUMN line_auction_confirm_daily.source IS "
        "'名单来源(一条线多来源取最靠前的 · 全部进 sources)· plan_line 作战计划主攻线 lines[] · plan_order 买单写的归属线"
        "(清单 / 梯队 / 主攻线外可转正组 · 只盯不授权 · 迁移 0339 · R2)· emergent 冒头预案 · catalyst 哨兵隔夜催化 · "
        "auction_anomaly 名单外竞价涨停 ≥2 只的线'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE line_auction_confirm_daily SET source = 'plan_line' WHERE source = 'plan_order'"
    )
    op.execute(
        "ALTER TABLE line_auction_confirm_daily DROP CONSTRAINT IF EXISTS line_auction_confirm_daily_source_check"
    )
    op.execute(
        "ALTER TABLE line_auction_confirm_daily ADD CONSTRAINT line_auction_confirm_daily_source_check "
        f"CHECK (source IN ({_in(_OLD)}))"
    )
