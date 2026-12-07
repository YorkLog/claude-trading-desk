"""0230 · `lhb_inst` / `lhb_list` 主键放宽 —— 龙虎榜每天结构性丢 19.7% 的行(`#482`)

## 病(2026-09-08 真调 · 不是推测)

`lhb_inst_pkey = (trade_date, code, exalter, side)` **装不下同票同侧的多个同名席位**
——「机构专用」是**通用名不是唯一席位**,一只票同一侧可以有好几个,它们互相 upsert,
只活下来一行。`lhb_list_pkey = (trade_date, code)` 同型:一只票可因**多个上榜原因**上榜。

五个交易日真调 tushare `top_inst`(源头,PG 就是它灌的):

| PK 候选 | vendor 3,610 行能装下 | 丢 |
|---|---|---|
| 旧 `(code, side, exalter)` | 2,825 | **785(21.7%)** |
| `+ reason` | 3,262 | 348(9.6%) |
| `+ net_buy` | 3,247 | 363(10.1%) |
| **`+ reason + net_buy`** | **3,610** | **0** ✅ |

单票实证 XXXXXX @2026-09-03:vendor 30 行、PG **7** 行;买入侧「机构专用」vendor 给
**3 个金额不同**的席位(8.397e7 / 7.032e7 / 6.637e7,**同一个上榜原因**),PG 留 1 个。
akshare 侧同样多行(`stock_lhb_stock_detail_em` XXXXXX 20260903 买入返 **15** 行)
⇒ **两个源都供,是 sink 的问题**,不是换源能解决的。

**后果**:`hot-money-comprehensive` 判「机构承接 vs 机构出货」、席位接力链、
`governance-risk` 的大宗×龙虎榜交叉,全部在一个**系统性少数倍**的机构席位面上做判断,
**而读数看起来完全正常**(读不到会报错,读到少了不会 · 铁律 43.1)。

## 为什么用 `net_buy` 而不是 `buy`

🔴 **第一版差点用一个新的静默失败换掉旧的**:自然键要区分同名席位,最直觉的是 `buy`/`sell`,
但 `buy` 在**卖出侧行是 NULL**(vendor 每日 115~145 行 · PG 存量 **11,561** 行),
而 PK 列不许 NULL、通用写入器 `tushare_supplement._upsert_rows` **跳过任何 PK 列为 NULL 的行**
⇒ 把 `buy` 放进 PK 会**静默丢掉那 115~145 行/日**。

`net_buy` 与 `reason` **全库零 NULL**(46,153 / 5,298 行逐条核过),且五日 vendor 数据里
这两列在 PK 位上**零 NULL、零碰撞** ⇒ **不需要任何口径变更**(不必把 NULL 改写成 0),
消费方语义一个字不动。

## 为什么写入器不用改代码

`_get_table_pk()` **每次都实时查 `pg_index`**(无缓存)⇒ PK 一改,`ON CONFLICT` 子句
自动跟着变;`reason` / `net_buy` 都已在 `config/tushare_field_mapping.yaml` 的 `field_map` 里。
⇒ 本 migration 是**纯 schema 变更,零代码改动**。

## 铁律 33 / 35

- **无 view 引用这两张表**(`pg_views.definition` 现查零命中)⇒ 不需要 refresh view。
- **不是 expand/contract 场景**:本 migration **不删任何列**,只把 PK 放宽 +
  给两个既有列补 `NOT NULL`(存量零 NULL ⇒ 不会失败)。旧代码在宽 PK 下**照常工作**
  (它写的列一个没少),因此不存在「schema 领先 code」的错位窗。

## 已丢的历史可以回补

tushare `top_list` / `top_inst` **按 trade_date 供历史** ⇒ 本表覆盖窗(2026-06-05 起)
可整段重拉。回补脚本 `scripts/archive/2026-09-17-dead-imports/2026_09_08_backfill_lhb_after_pk_widen.py`(09-08 已跑完 · `#486` · 2026-09-17 随 tushare_adapter 删除归档)。
"""

from __future__ import annotations

from alembic import op

revision = "0230"
down_revision = "0229"
branch_labels = None
depends_on = None

_INST_PK = "lhb_inst_pkey"
_LIST_PK = "lhb_list_pkey"


def upgrade() -> None:
    # ── lhb_inst ────────────────────────────────────────────────────────────
    # PK 列必须 NOT NULL。存量零 NULL(46,153 行逐条核过)⇒ 这两句不会失败;
    # 若将来某天真出现 NULL,**让它在这里失败**比静默丢行好。
    op.alter_column("lhb_inst", "reason", nullable=False)
    op.alter_column("lhb_inst", "net_buy", nullable=False)
    op.drop_constraint(_INST_PK, "lhb_inst", type_="primary")
    op.create_primary_key(
        _INST_PK,
        "lhb_inst",
        ["trade_date", "code", "exalter", "side", "reason", "net_buy"],
    )
    # ⚠️ 注释文本里**不许出现 ASCII 冒号与百分号**:SQLAlchemy 把 `:词` 解析成绑定参数、
    #    把 `%` 当占位符(本 migration 首跑就栽在这两个上 · 铁律 38③)。
    #    ⇒ 冒号一律用破折号,百分数一律写 `pct`(与 `pending_rulings` 同一条house 约定)。
    op.execute(
        "COMMENT ON TABLE lhb_inst IS "
        "'龙虎榜营业部席位明细(tushare top_inst · 单位元)。"
        "PK 含 reason + net_buy(0230 · #482)—— 同票同侧可有多个同名席位"
        "(「机构专用」是通用名不是唯一席位),旧 PK 每天结构性丢 19.7pct 的行。"
        "⚠️ 不要把 net_buy 从 PK 拿掉,也不要换成 buy —— buy 在卖出侧是 NULL,"
        "而通用写入器会跳过 PK 列为 NULL 的行。'"
    )

    # ── lhb_list ────────────────────────────────────────────────────────────
    # 同型、量级小:一只票可因**多个上榜原因**上榜(五日 vendor 182 行 → 旧 PK 装下 174)。
    op.alter_column("lhb_list", "reason", nullable=False)
    op.drop_constraint(_LIST_PK, "lhb_list", type_="primary")
    op.create_primary_key(_LIST_PK, "lhb_list", ["trade_date", "code", "reason"])
    op.execute(
        "COMMENT ON TABLE lhb_list IS "
        "'龙虎榜个股净额(tushare top_list · 单位元)。"
        "PK 含 reason(0230 · #482)—— 同一只票可因多个上榜原因各上一行。'"
    )


def downgrade() -> None:
    # 可逆:回到窄 PK 前必须先去重(宽 PK 下新增的行在窄 PK 下会撞键)。
    # 保留每组 net_buy 绝对值最大的那一行 —— 与旧行为「留下最后写入的一行」不同,
    # 但旧行为本身是随机的(取决于 vendor 返回顺序),这里至少是确定的。
    op.execute(
        """
        DELETE FROM lhb_inst a USING lhb_inst b
        WHERE a.trade_date = b.trade_date AND a.code = b.code
          AND a.exalter = b.exalter AND a.side = b.side
          AND (abs(a.net_buy), a.reason) < (abs(b.net_buy), b.reason)
        """
    )
    op.drop_constraint(_INST_PK, "lhb_inst", type_="primary")
    op.create_primary_key(_INST_PK, "lhb_inst", ["trade_date", "code", "exalter", "side"])
    op.alter_column("lhb_inst", "net_buy", nullable=True)
    op.alter_column("lhb_inst", "reason", nullable=True)

    op.execute(
        """
        DELETE FROM lhb_list a USING lhb_list b
        WHERE a.trade_date = b.trade_date AND a.code = b.code AND a.reason < b.reason
        """
    )
    op.drop_constraint(_LIST_PK, "lhb_list", type_="primary")
    op.create_primary_key(_LIST_PK, "lhb_list", ["trade_date", "code"])
    op.alter_column("lhb_list", "reason", nullable=True)
