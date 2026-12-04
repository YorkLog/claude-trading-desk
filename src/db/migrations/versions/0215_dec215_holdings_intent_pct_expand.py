"""0215 · DEC-215 expand(PLAN-2026-09-02 6.7 第一段):`holdings.intent_pct` 同义列 + 双写触发器

## 这是两段的**第一段** —— 只 expand,不 drop

铁律 35 expand/contract。`position_size` 的 `DROP COLUMN` 归**下一次全量重启之后**的单独一个
migration(0216 之后,C 轮末尾或 D 轮),前提是三条同时成立:① `grep "position_size" src/` 只剩
视图/迁移(PLAN 6.7 验收)· ② 双写触发器上线后跨过一次全量重启 · ③ W6-A 的 `active_exposure`
一处收口已合并且 12 处 raw 列读方全部切完。

🔴 **不许在同一个 migration 里既加又删**(2026-06-15 事故 A 就是这么丢了 15h40m 的写)。

## 为什么改名(病灶 · DEC-215 §1.3 · lane-L4 F-08 / Q-C)

`position_size` 是**意图值**(下单时想要的占比),真占比只在 `list_active()` 里读时派生、**从不回写列**。
于是「raw 列到处被当占比读」复发**三次**(ops_digest / holdings_read / 证据包 —— 证据包那次敞口
高估 8.54pp),kill 条款「收盘仓位 >14%」对着一个永不随行情变的数。靠注释和 `HANDOFF_SEMANTICS`
表守了三轮没守住 ⇒ **改名让「读错列」在语法层报错**,这是 DEC-215 §3 明确否掉「只靠注释」之后的选择。

## 视图:铁律 33 **不触发**(现查订正)

PLAN 6.7 与 DEC-215 §1.3 的措辞是「`holdings.intent_pct` 同义列 **+ 视图**」,C 轮总控 2026-09-03
生产现查:`public` schema 共 **8 个视图,无一在 definition 里引用 `holdings`**(`LIKE '%holdings%'`
与 `~ '\\mholdings\\M'` 两种写法都是零命中),`pg_matviews` 为空。⇒ 加列**不需要** DROP + CREATE
任何视图(铁律 33 的触发条件不成立),那句「+ 视图」在现实里没有对应物。**本迁移不建任何兼容视图**
——建一个只为兼容而存在的视图会成为第 13 个 raw 列读方入口,与本步「让读错列报错」的目的正相反。
DEC-215 §1.3 / PLAN 6.7 的措辞由总控同批订正(施工订正回写)。

## 为什么加双写触发器(**这是本迁移里唯一有争议的决定**)

expand 与 contract 之间要跨**一次全量重启 + 四张工单并行改写路径**(`holdings.py` 写路径 4 处,
PLAN 6.7 载体行)。没有触发器时,期间任何**漏改的写路径**都会写 `position_size` 而让 `intent_pct`
停在旧值 —— 而它的表现是:一路静默,直到 contract drop 掉 `position_size` 那一刻,**那些写就真的
丢了**。这正是 2026-06-15 事故 A 的形态。触发器把「漏改一处写路径」从**静默丢数据**降级成**无害**。

对称同步(两侧任一写都同步到另一侧,不互相打架):

- `INSERT`:`intent_pct` 为空 ⇒ 取 `position_size`(旧写路径);非空 ⇒ 反向写回 `position_size`。
- `UPDATE`:`intent_pct` 变了 ⇒ `position_size := intent_pct`(**新**写路径优先);
  否则 `position_size` 变了 ⇒ `intent_pct := position_size`(旧写路径)。

⚠️ **contract 那一段必须做四件事,顺序不可换**(2026-09-06 D 轮总控现查补第 1 件 —— C 轮交接时只写了后三件):

```sql
SELECT count(*) FROM holdings WHERE intent_pct IS NULL;  -- 0. 必须 = 0,否则停下
ALTER TABLE holdings ALTER COLUMN intent_pct SET NOT NULL;   -- 1. 🔴 最易漏
DROP TRIGGER trg_holdings_intent_pct_sync ON holdings;       -- 2.
DROP FUNCTION trg_holdings_sync_intent_pct();                -- 3.
ALTER TABLE holdings DROP COLUMN position_size;               -- 4.
```

- 漏 2/3 ⇒ 触发器引用已删列 ⇒ 每次 `holdings` 写都崩(**响得大声,当场知道**)。
- 🔴 漏 1 ⇒ **一路静默**:本列是 nullable(`position_size` 才是 NOT NULL 权威副本),
  drop 旧列 = drop 掉唯一那道 NOT NULL,而触发器同批删后**再没有东西自动填本列**
  ⇒ 漏改的写路径会静默写出 `intent_pct IS NULL` 的持仓行。**这正是本迁移加触发器要防的那件事,
  在 contract 那一刻换个形态回来。**

写进 `HANDOFF_SEMANTICS` 与 D 轮开工件(总控)。

## downgrade

drop 触发器 + 函数 + 列。回滚不丢账本(`position_size` 全程是权威副本)。

施工序列:PLAN-2026-09-02 6.7(总控迁移 · W6-A 读方与写路径)· 设计 DEC-215 §1.3 · 拍板 DEC-210 D-1。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0215"
down_revision = "0214"
branch_labels = None
depends_on = None

_SYNC_FN = "trg_holdings_sync_intent_pct"
_SYNC_TRIGGER = "trg_holdings_intent_pct_sync"


def upgrade() -> None:
    # ── ① 同义列(nullable · expand 期间 position_size 仍是 NOT NULL 权威副本)──
    op.add_column(
        "holdings",
        sa.Column(
            "intent_pct",
            sa.Numeric(8, 6),
            nullable=True,
            comment=(
                "下单**意图**占比 0-1.0(= 原 position_size 改名 · DEC-215 §1.3 · PLAN 6.7)· "
                "🔴 这不是当前真占比 —— 真占比只由 list_active() / holdings.active_exposure() "
                "按市值派生,本列永不随行情变 · 读它当占比已复发三次(ops_digest / holdings_read / "
                "证据包敞口高估 8.54pp)· 2026-09-03"
            ),
        ),
    )

    # ── ② 回填(全表 · 含已平仓行,便于 holding_cycles 归档面口径一致)──
    op.execute("UPDATE holdings SET intent_pct = position_size WHERE intent_pct IS NULL")

    # ── ③ 双写触发器(见 docstring「为什么加双写触发器」)──
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {_SYNC_FN}() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.intent_pct IS NULL THEN
                    NEW.intent_pct := NEW.position_size;
                ELSE
                    NEW.position_size := NEW.intent_pct;
                END IF;
            ELSE
                IF NEW.intent_pct IS DISTINCT FROM OLD.intent_pct THEN
                    NEW.position_size := NEW.intent_pct;
                ELSIF NEW.position_size IS DISTINCT FROM OLD.position_size THEN
                    NEW.intent_pct := NEW.position_size;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        f"COMMENT ON FUNCTION {_SYNC_FN}() IS "
        "'DEC-215 6.7 expand 期间 position_size ↔ intent_pct 对称双写 · "
        "contract(drop position_size)那一段必须同批 DROP TRIGGER + DROP FUNCTION,"
        "否则触发器引用已删列、每次 holdings 写都会崩 · 2026-09-03'"
    )
    op.execute(
        f"""
        CREATE TRIGGER {_SYNC_TRIGGER}
        BEFORE INSERT OR UPDATE ON holdings
        FOR EACH ROW EXECUTE FUNCTION {_SYNC_FN}()
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TRIGGER IF EXISTS {_SYNC_TRIGGER} ON holdings")
    op.execute(f"DROP FUNCTION IF EXISTS {_SYNC_FN}()")
    op.drop_column("holdings", "intent_pct")
