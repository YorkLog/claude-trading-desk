"""0187 · B4 镜像表收口:删 6 张孤儿 + 给「表名说谎」那张落 COMMENT(2026-08-30)

用户 2026-08-30 拍板:(略)。
本迁移执行 **D 组删除** 与 **C 组处置**;B 组见下方订正,E 组不动。

## D 组 · 删 6 张(逐张现查过,不是照单批量)

删前已 dump 到 `var/backup/b4_dropped_mirrors_20260830/*.csv`
(铁律 46.2②:「能不能从 git 补回来取决于运气的不算设计」)。

| 表 | 行 | 最后 | 判据 |
|---|---:|---|---|
| `ifind_block_trade_history` | 3,131 | 2026-06-08 | `block_trade_ts` `retired:true`;DEC-152 已判「孤儿镜像 · FOR-C 坐实 0 消费方」;主表 11,945 日更 |
| `ifind_insider_trades_history` | 1,479 | 2026-06-08 | 主表 146,658 且日更 |
| `ifind_share_pledge_history` | 524 | 2026-06-01 | 主表 2,011,955(镜像是它的 0.026%) |
| `ifind_southbound_flow_daily` | 11 | 2026-06-08 | 主表 2,702 日更 |
| `ifind_block_trade_daily_summary` | 10 | 2026-06-05 | 主表 4,629 日更 |
| `ifind_etf_fund_daily` | 93,895 | 2026-08-28 | 🔴 **本次新判入 D 组** —— 见下 |

**六张的 writer/reader 现查全零**:仅两处残留是**注释**
(`intel_jobs:5438` 与 `ifind_supplement:816` 各提到表名一次,不是代码路径)。

## 🔴 `ifind_etf_fund_daily` 为什么从 B 组改判 D 组(拦下一次会毁数据的执行)

B4 清单把它归 B 组「合并 · 主源 iFinD」,依据是「93,895 vs 108,002,两边日更」
—— **只数行数没看内容**,与该清单订正横幅里 A 组那场事故(把 106 行真数据覆盖成 NULL)
**是同一个错**。现查按内容填充率:

- 镜像 `ifind_etf_fund_daily`:93,895 行 · **5 个内容列全部 0%**(纯空壳)· 零读方
- 主表 `etf_fund_daily`:108,002 行 · `unit_nav` 97.2% / `fund_name` 100%(06:30 sina backfill)

⇒ 照 B 组裁定执行 = **用 93,895 行空的覆盖 108,002 行真的**。
且订正横幅那句「B/C/D/E 组其余 16 张全部有真内容」**对这一张不成立**。
它 2026-08-30 已改 `target_table: etf_fund_daily` 直写主表 ⇒ 此后零 writer 零 reader = D 组。

⚠️ **B 组另三张本迁移不动**:逐列填充率显示它们需要「**逐列**定主源」而非「整表定主源」
(`ifind_small_cap_ranking_daily` 9 个内容列里 4 列全空、主表只有 1 列全空;
`ifind_industry_flow_history` 10 列里 3 列全空)—— 那是新的口径判断,归拍板面。

## C 组 · `ifind_concept_flow_history`:落 COMMENT,**不改名也不改源**(偏离拍板的理由)

问题属实:23,040 行**全部 tushare**,一行 iFinD 都没有,而表名叫 `ifind_*`。
但查清两件事之后,「改名」与「改源」都比现状更差:

1. **`ifind_` 是通用镜像约定,不是供应商声明**:`query_intraday` 的 fallback 走
   `src_table = f"ifind_{table}"` —— **一处代码、全族适用**。改这一张的名字 = 让约定出现例外,
   而例外正是下一个人踩坑的地方。
2. **代码本来就是诚实的**:同一段 fallback 显式写着 `AND source_vendor = 'tushare'`
   —— 它**知道**镜像里是 tushare 数据,并据此选源。真正被误导的只有**人读 schema 时**。
3. **改源被能力挡着**:`ifind_field_mapping.yaml` 记「concept_flow_history 维持退役
   (tushare `moneyflow_cnt_ths` 已是镜像主源 · DEC-117 · **iFinD 无直接报表**)」。

⇒ 按比例处置:**在会被误导的那个点上把真相写死**(PG COMMENT,`\\d+` 与任何 schema 浏览
都会看到)+ 在约定处加注。这不是「不做」,是把 3 分钟的改名换成一句永远在场的说明。
🔴 **如果用户仍要改名,那是一个跨全族的重命名工程**(约定 + 所有 fallback 路径 + 守卫),
不该混在本迁移里。

Revision ID: 0187
Revises: 0186
"""

from __future__ import annotations

from alembic import op

revision = "0187"
down_revision = "0186"
branch_labels = None
depends_on = None

_DROP = (
    "ifind_block_trade_history",
    "ifind_insider_trades_history",
    "ifind_share_pledge_history",
    "ifind_southbound_flow_daily",
    "ifind_block_trade_daily_summary",
    "ifind_etf_fund_daily",
)

_C_COMMENT = (
    "⚠️ 表名里的 `ifind_` 是**镜像表命名约定**(query_intraday fallback 走 "
    'f"ifind_{table}"),**不是供应商声明**。本表 23,040 行现查 **全部 source_vendor='
    "'tushare'**,一行 iFinD 数据都没有 —— 写它的是 tushare_field_mapping.yaml;"
    "iFinD 侧无概念资金流报表(DEC-117)。读方(query_concept_flow 的 fallback 路径)"
    "已显式按 source_vendor='tushare' 选源,行为正确;本注释是给**人读 schema** 时看的。"
    "2026-08-30 B4 C 组裁定:不改名(改名会让全族镜像约定出现例外)、不改源(iFinD 无此报表)。"
)


def upgrade() -> None:
    for t in _DROP:
        op.execute(f"DROP TABLE IF EXISTS {t}")
    # 🔴 用 PG **dollar quoting** 而不是 Python `repr` —— 首跑就是栽在这:
    #   注释里同时含单引号与双引号 ⇒ `repr()` 选单引号包裹并把内部单引号转成 `'`,
    #   而 PG 在 `standard_conforming_strings` 下**不认反斜杠转义**(它要 `''`)。
    #   dollar quoting 对内容零转义要求,是这类长中文注释的正解。
    op.execute(f"COMMENT ON TABLE ifind_concept_flow_history IS $cmt${_C_COMMENT}$cmt$")


def downgrade() -> None:
    """重建 6 张镜像的 **schema**(不恢复数据)· 数据在 dump 的 csv 里。

    🔴 **我第一版写的是「不重建表」,那是错的,而且当场断了 downgrade 链** ——
    理由写的是「重建一张空表比没有更坏:它会让『表在』看起来像『数据在』」。
    那个判断对**生产意图**是对的,但 `downgrade` 是 **upgrade 的 schema 逆运算**,
    不是「回到某个理想状态」:更早的 migration(**0046** · 给 18 张镜像加 `source_vendor`)
    的 downgrade 会 `ALTER TABLE ifind_*` —— 表不在,整条降级链在 0046 处炸,
    而 `test_migration_0013_integration` 正是靠降到 0012 来跑的
    ⇒ **21 个测试直接 error**(首跑实测)。

    ⇒ **把两件事分开**:schema 由本函数恢复(契约);「空表会误导」那个担心写进表注释,
    并指向 csv —— 它是**运维提示**,不该靠断链来表达。

    重建方式与 0018 建它们时同构(`LIKE <主表> INCLUDING ALL` + `ifind_pulled_at`)。
    ⚠️ `ifind_etf_fund_daily` 的主表 `etf_fund_daily` 在 0184/0185 之后多了三列,
    `LIKE` 会把它们一起带上 —— 无害(镜像本来就该跟主表同构),且降到 0185 之前时
    那三列会被 0185/0184 各自的 downgrade 处理掉。
    """
    for t in _DROP:
        main = t.removeprefix("ifind_")
        op.execute(f"CREATE TABLE IF NOT EXISTS {t} (LIKE {main} INCLUDING ALL)")
        op.execute(
            f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS "
            "ifind_pulled_at TIMESTAMPTZ NOT NULL DEFAULT NOW()"
        )
        op.execute(
            # 🔴 **冒号后面不许紧跟文字**:`op.execute` 走 SQLAlchemy,`:标识符` 会被当成
            #   **绑定参数**(中文也算标识符字符)⇒ 首跑实测 `:任何据本表行数…` 被解析成
            #   `%(任何据本表行数…)s`,报 `A value is required for bind parameter`。
            #   这与铁律 38③(注释里裸 `%` 被 psycopg 当占位符)是**同族不同机制**的第二种,
            #   写长中文 SQL 注释时两个都要躲。⇒ 冒号后加空格,或改用破折号。
            f"COMMENT ON TABLE {t} IS $cmt$⚠️ 2026-08-30 由 0187 downgrade 重建的**空壳** —— "
            f"只有 schema 没有数据。原数据(删除时的快照)在 "
            f"var/backup/b4_dropped_mirrors_20260830/{t}.csv 。"
            f"🔴 「表在」不等于「数据在」—— 任何据本表行数做的判断都会错。$cmt$"
        )
    op.execute("COMMENT ON TABLE ifind_concept_flow_history IS NULL")
