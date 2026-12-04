"""0155 · `intraday_bars_daily` 加 `instrument_kind`(PLAN §2.5 裁定一 · 2026-08-17).

## 它治什么:**用字符串形状推断类型**

全库靠 `position('.' in code) > 0`(与它的反面 `code !~ '[.]'`)判「指数 / 个股」。
灌 ETF 之前这只是不方便;灌了之后变成**静默错数据**,而且 **两种存法都有现役消费方会当场吃错**:

| ETF 存法 | 谁吃错 | 吃成什么 |
|---|---|---|
| 带后缀 `510300.SH` | `scripts/seed_handoff_registry.py`(`verify` + `distribution_check` 两条 SQL) | ETF 被算进「8 个指数」的新鲜度与点位分布 |
| 裸码 `510300`     | `src/fetch/benchmark_map_build.py::_SQL_UNIVERSE`(`code !~ '[.]'`) | **ETF 直接被当成个股进基准图谱** |

🔴 **现查订正**:PLAN §2.5 / `pending_work #186` 列的三个消费方里
**`t_card._pg_baseline` 与 `intraday_bars_backfill.index_staleness` 两个是错的** ——
前者 `WHERE code = %(idx)s`(常量 `000300.SH`),后者 `code = ANY(INDEX_CODES)`(显式白名单),
**都不看码形,ETF 打不中它们**。第三个真实的是 `scripts/audit_intraday_bars_integrity.py`:
它全表扫无过滤且 LEFT JOIN `daily_quotes`,而 ETF 在 `daily_quotes` 里 **0 行**(现查)
⇒ 灌了 ETF 之后它会每次报一批「日线缺失」的假红。
⇒ 结论不变、理由换掉:不是「三处会吃错」,是「**两种存法都有现役消费方会吃错**」。

## 口径:码域与类型分开

- **码域**(`code`):带后缀 = 指数 · 裸 6 位 = 个股 ∪ ETF —— 由本迁移的 CHECK **结构性钉死**
- **类型**(`instrument_kind`):`index` / `etf` / `stock`

🔑 码形能做的只有码域那一刀;**把裸码域再切成 ETF 与个股只能靠显式名单**
(`src/fetch/instrument_kind.py::ETF_CODES`)。这就是这一列的全部价值,也是它的边界。

## 为什么 CHECK 而不是「不一致就告警」

裁定一原文写「两者不一致 ⇒ 告警,不是静默选一个」。**CHECK 比告警强**:
告警是事后发现一条脏数据已经进库了,CHECK 让它**根本进不来**。
铁律 38⑥「豁免让守卫变弱,不变量让守卫变具体」—— 这里能写出不变量,就不写守卫。

## 为什么不重写 1,467 万行

PG 11+ 起 `ADD COLUMN ... NOT NULL DEFAULT <常量>` **不重写表**(缺失值走 `attmissingval`)。
本表 3,109 MB / 库 7,087 MB ⇒ 全表 UPDATE 会临时把库撑到 ~10 GB。
⇒ 默认 `'stock'` 秒加,只 UPDATE 带后缀那 **433,800** 行(8 个指数)为 `'index'`。

## 铁律 33 核查

`pg_views` 现查:**依赖 `intraday_bars` 的 view = 0 个** ⇒ 无 view 需 refresh。
(🔴 这是查出来的不是断言的 —— 上一轮 0154 就栽在「我断言无依赖 view」而真有 `v_dossier_current`。)

⚠️ PLAN §2.5 裁定一配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

from alembic import op

revision = "0155"
down_revision = "0154"
branch_labels = None
depends_on = None

#: 枚举的唯一真相是下面 CHECK 里那三个字面量 —— 这里**刻意不再复制一份常量**
#: (铁律 40.3 #1:能引用就不要复制,复制的数字必然漂)。
#: 与 `src/fetch/instrument_kind.py::KINDS` 的一致性由单测
#: `test_kinds_are_the_three_the_db_check_allows` 直接读本文件正文来守。


def upgrade() -> None:
    # ① 秒加(PG 11+ 常量默认不重写表)· NOT NULL 一并给,避免后续再扫一遍
    op.execute(
        "ALTER TABLE intraday_bars_daily ADD COLUMN instrument_kind text NOT NULL DEFAULT 'stock'"
    )
    op.execute(
        "COMMENT ON COLUMN intraday_bars_daily.instrument_kind IS "
        "'index/etf/stock · 类型的唯一真相(码形只能切码域,切不出 ETF vs 个股)· "
        "口径见 src/fetch/instrument_kind.py · 0155'"
    )
    # ② 回填:只动带后缀的 8 个指数(433,800 行)· 裸码维持默认 'stock'
    op.execute(
        "UPDATE intraday_bars_daily SET instrument_kind = 'index' WHERE position('.' in code) > 0"
    )
    # ③ 码域不变量:带后缀 ⟺ index(双向)⇒ etf 与 stock 必须是裸码。
    #    NOT VALID 先挂上(只拿短锁),再单独 VALIDATE(只拿 SHARE UPDATE EXCLUSIVE,不挡读写)。
    op.execute(
        "ALTER TABLE intraday_bars_daily ADD CONSTRAINT ck_ibd_kind_code_domain CHECK ("
        "  instrument_kind IN ('index', 'etf', 'stock')"
        "  AND (position('.' in code) > 0) = (instrument_kind = 'index')"
        ") NOT VALID"
    )
    op.execute("ALTER TABLE intraday_bars_daily VALIDATE CONSTRAINT ck_ibd_kind_code_domain")


def downgrade() -> None:
    op.execute("ALTER TABLE intraday_bars_daily DROP CONSTRAINT IF EXISTS ck_ibd_kind_code_domain")
    op.execute("ALTER TABLE intraday_bars_daily DROP COLUMN IF EXISTS instrument_kind")
