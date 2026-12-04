"""0333 · expand:`research_call_ledger` 加「次日开盘入场」对照列(台账 #1136 ③ · `#1075` ③ 遗留 · 2026-11-11)

## 病

本账入场 = 判断日收盘(研判场庭日 = 当晚收盘)。现查 @11-02 近 14 日:主攻线篮子 76 只里 61 只、庭买入 37 只里 29 只入场日收在
涨停价(11-08 周会:主攻篮子封死 87/107 · 线席 50/52)⇒ 按收盘**买不到**,T+1 读数偏高;周会只能念「看对」,不能念「买得到」。
`#1075` ③ 先加了「入场日收盘封死 n / m 只」那一句(只读只印),对照列一直没加。

## 列(全部可空 · 写方 = `src/fetch/research_call_ledger.settle_open` · 19 ~ 22 点每小时那一班 · 与收盘尺同一把行情)

| 列 | 意思 |
|---|---|
| `ret_t1_open` / `bench_t1_open` | 入场日后第 1 个完整交易日**开盘**进 → 当日收盘(篮子等权 / 对照同口径)|
| `ret_tw_open` / `bench_tw_open` | 同一开盘进 → 第 w 个完整交易日收盘(与收盘尺 T+w **同一个终点**,差 = 隔夜跳空 + 开盘价)|
| `open_unbuyable_n` | 篮子里次日**开盘即在涨停价**(≥ 涨停价 − 0.001 · `stk_limit_daily`)⇒ 买不进、不计收益的只数(对照同样剔除)|
| `open_settled_on` | T+w 开盘腿结到哪一天(NULL = 还没结 · 结算 job 只扫它为空的行)|

复权 = `价 × adj_factor`(与收盘尺同)。只是量尺,不改任何权重(DEC-226)。

## 部署

🔴 **依赖 0331**(P5a 在建的迁移 · 本迁移 `down_revision = "0331"`;集成分支合入 P5a 之前本分支 alembic 链断,别单独迁)。
代码先上而本迁移未跑 ⇒ `settle_open` 现查列缺 ⇒ 跳过并 warning、记分卡不印开盘对照(不报错);迁移先跑而代码未上 ⇒ 新列空。
本表无 view 依赖(0310 docstring 已核 · 铁律 33 不涉)· expand-only(铁律 35)· downgrade 删六列。
⚠️ 注释里不用 ASCII 冒号 / 单引号 / 百分号(同 0310)。

Revision ID: 0333
Revises: 0331
Create Date: 2026-11-11
"""

from __future__ import annotations

from alembic import op

revision = "0333"
down_revision = "0331"
branch_labels = None
depends_on = None

#: 新列(名 · 类型 · 注释)· 写方 `research_call_ledger.OPEN_COLUMNS` 与此同一份(测试钉相等)
OPEN_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("ret_t1_open", "numeric(10,4)", "次日开盘进到当日收盘 · 篮子等权 · 开盘即涨停的不计"),
    ("bench_t1_open", "numeric(10,4)", "对照同口径 · 次日开盘进到当日收盘"),
    ("ret_tw_open", "numeric(10,4)", "次日开盘进到第 w 个交易日收盘 · 与收盘尺 T+w 同一终点"),
    ("bench_tw_open", "numeric(10,4)", "对照同口径 · 次日开盘进到第 w 个交易日收盘"),
    ("open_unbuyable_n", "integer", "篮子里次日开盘即在涨停价买不进的只数"),
    ("open_settled_on", "date", "开盘腿 T+w 结到哪一天 · 空 = 未结"),
)


def upgrade() -> None:
    for name, typ, comment in OPEN_COLUMNS:
        op.execute(f"ALTER TABLE research_call_ledger ADD COLUMN IF NOT EXISTS {name} {typ}")
        op.execute(f"COMMENT ON COLUMN research_call_ledger.{name} IS '{comment}'")


def downgrade() -> None:
    for name, _typ, _comment in reversed(OPEN_COLUMNS):
        op.execute(f"ALTER TABLE research_call_ledger DROP COLUMN IF EXISTS {name}")
