"""0153 · `insider_trades_history` 股数列的**单位声明**写进列注释(ISSUE-0817M · 2026-08-17).

## 它治什么

阶段3 T2 检验时撞出来的:`insider_trades_history.change_shares` / `hold_after_shares`
的单位是**万股**,而 `holder_trade.change_vol` 是**股** —— 两者差 **1 万倍**,
却被 `early_footprint` UNION 进同一列 SUM,**没有任何东西会报错**。

**单位判定的两条独立佐证**(不是推测):

| 票 | 持有人 | `hold_after_shares` | 按股读占总股本 | 按**万股**读 |
|---|---|---|---|---|
| 601600 | 中国铝业集团有限公司及其一致行动人 | 583,369 | 0.0034% | **34.01%** |
| 601009 | 江苏交通控股有限公司 | 185,453 | 0.0015% | **15.0000%** ← 整数 |

第二条:`change_shares` 中位数 **56** vs `holder_trade.change_vol` 中位数 **563,900**
—— 正好 1 万倍,而两者描述的是同一类事件。

## 为什么写列注释而不是改数据

改存储要回填 146,475 行,且会让 `intel_jobs` 的 upsert 失去幂等
(下次抓来的原始值又是万股,与库里的股口径打架)。
⇒ **存供应商原始口径,把单位声明放在读得到的地方**:列注释(本迁移)+
MCP description(`query_intraday` / `shareholder`)+ 计算点归一化(`early_footprint`)。

🔑 这正是阶段0 契约九列 `unit` 那一列存在的理由:两张表都叫「股数」,
差 1 万倍,`TABLES.md` 结构上看不见(它答「谁读这张表」,不答「这个数是什么单位」),
全量 6,400 测试全绿。

## 顺带声明两列的「恒 NULL」

`change_amount` / `avg_price` **全表 146,475 行 100% NULL** ⇒
任何「Σ(减持) × 均价」的设计按字面写不出来(链A 原文就是这么写的)。
把这件事写进注释,免得下一个会话再发现一次。

⚠️ ISSUE-0817M 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

from alembic import op

revision = "0153"
down_revision = "0152"
branch_labels = None
depends_on = None

_UNIT = (
    "🔴 单位=**万股**(不是股 · ISSUE-0817M 2026-08-17 实证:601009 江苏交通控股按万股读"
    "=持股 15.0000% 整数)· 与 holder_trade.change_vol(股)差 1 万倍,**不许直接相加**"
)
#  ⚠️ 这里写单个 `%` 是对的,别「顺手」改成 `%%`:`op.execute` 不传参,
#     而 psycopg3 在 `params is None` 时**不解析占位符**(铁律 38⑥ 那条不变量)。
#     首版写了 `%%`,结果注释里真的落进两个百分号 —— 过度转义也是一种口径错。
_NULL = "🔴 全表 100% NULL(146,475 行 @2026-08-17)· 要金额用 change_shares×10000×当日收盘价"

_OLD = {
    "change_shares": "变动股数(正增负减)",
    "hold_after_shares": "变动后持股数",
    "change_amount": "变动金额",
    "avg_price": "成交均价",
}


def upgrade() -> None:
    for col, txt in (
        ("change_shares", f"变动股数(正增负减)· {_UNIT}"),
        ("hold_after_shares", f"变动后持股数 · {_UNIT}"),
        ("change_amount", f"变动金额 · {_NULL}"),
        ("avg_price", f"成交均价 · {_NULL}"),
    ):
        op.execute(f"COMMENT ON COLUMN insider_trades_history.{col} IS '{txt}'")


def downgrade() -> None:
    for col, txt in _OLD.items():
        op.execute(f"COMMENT ON COLUMN insider_trades_history.{col} IS '{txt}'")
