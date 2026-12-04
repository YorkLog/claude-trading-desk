"""0219 · DEC-215 contract(PLAN-2026-09-02 6.7 第二段)—— drop `holdings.position_size`

## 这一步是整条 expand/contract 链的最后一段(铁律 35)

`0215` 是 expand:加同义列 `intent_pct` + 双写触发器,让「漏改一处写路径」从**静默丢数据**
降级成**无害**。本迁移是 contract:把旧列真正删掉,**让「读错列」在语法层报错**
—— 靠注释和 HANDOFF 表守这件事已经复发三次(`ops_digest` / `holdings_read` / 证据包敞口高估 8.54pp)。

**前置(三条,全部现查满足 2026-09-03)**:
① `h.position_size` / `holdings.position_size` **活 SQL 列引用 = 0**
   (`scripts/c_round_closeout_check.py` AST 口径 PASS · 墓碑注释与降级明标文案不算);
② **跨过一次全量重启** —— C 轮 `pm2 restart` **2026-09-03 12:28:37 +1000**
   (pid 8576→21412 · 启动自检 101 模块全注册 / 182 job / 0 异常);
③ **种子已修** —— `scripts/seed_constant_registry.py:146` 的 `SUM(h.position_size)` 已改 `intent_pct`
   (`02b4e6e1`),生产 `constant_registry.distribution_sql` 那一行也已 apply。
   🔴 **这一条不能省**:那条 SQL 存在**数据列里**,代码 grep 查不到;而 seed 脚本是
   `ON CONFLICT DO UPDATE SET distribution_sql=EXCLUDED...`(upsert 覆盖)⇒ 只改数据不改种子,
   任何人重跑一次 seed 就把旧列名灌回去,而 `constants_job` 的 except 会把
   `UndefinedColumn` 吞成 `no_probe`(语义 =「没测」)—— **静默失效,且失效的样子长得像「没测过」**。

## 🔴 四件事,顺序不可换;而两种漏法的**代价完全不对称**

| 漏掉 | 后果 | 会不会被发现 |
|---|---|---|
| `DROP TRIGGER` / `DROP FUNCTION` | 触发器引用已删列 ⇒ **每次 `holdings` 写都报错** | **当场崩,响得大声** |
| 🔴 `SET NOT NULL` | `intent_pct` 是 nullable,drop 旧列 = drop 掉**唯一那道 NOT NULL**;而 BEFORE INSERT 触发器同批被删后**再没有东西自动填它** ⇒ 漏改的写路径静默写出 `intent_pct IS NULL` 的持仓行 | **一路静默** |

🔑 **第二种正是 `0215` 加双写触发器要防的那件事,在 contract 这一刻换了个形态回来。**
写 `0215` 时把「静默丢数据」的风险想清楚了,却没想到 contract 会重新打开同一个洞
(2026-09-03 D 轮总控现查补上,已回写 D 轮开工件 · `0215` docstring · `DEC-215 §1.3`)。

## 视图依赖:结论不变,但**理由已经变了**(2026-09-03 现查订正)

`DEC-215 §1.3` 写着「`public` schema 共 8 个视图,**无一在 definition 里引用 `holdings`**
⇒ 铁律 33 触发条件不成立」。那句现查**当时没错,但它做在 `0216` 之前** ——
`0216` 建的 `v_holding_origin` 正是一个引用 `holdings` 的视图。

现查(`pg_depend` 列级依赖,不是 definition 文本匹配):
`v_holding_origin` 依赖 `holdings` 的 **4 列 = account_id / closed_at / code / cost_basis_history**,
**不含 `position_size`** ⇒ `DROP COLUMN` 不会被拒,不需要 `CASCADE`,不需要 refresh view。

⚠️ **结论碰巧不变,理由变了,而下一个人会用错的理由**:照「无视图引用 holdings」那句话去
drop `closed_at` / `cost_basis_history` 中任何一列,都会撞上 `v_holding_origin`。
⇒ 判据要看**列级依赖**(`pg_depend.refobjsubid > 0`),不看 definition 文本。

## 性质

纯 contract。回滚**不丢账本**:`downgrade` 从 `intent_pct` 原样回填 `position_size`
(expand 期间双写触发器保证两列恒同值,现查 `intent_pct IS DISTINCT FROM position_size` = **0 行**)。

施工序列:PLAN-2026-09-02 **6.7 第二段**(D 轮总控)· 设计 `DEC-215 §1.3` · 拍板 `DEC-210 D-1`。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0219"
down_revision = "0218"
branch_labels = None
depends_on = None

_SYNC_FN = "trg_holdings_sync_intent_pct"
_SYNC_TRIGGER = "trg_holdings_intent_pct_sync"

# 0215 加列时的原始注释(downgrade 重建 intent_pct 的 nullable 态时不动它,这里只留作对照)
_INTENT_COMMENT_HEAD = "下单**意图**占比 0-1.0"


def upgrade() -> None:
    # ── ⓪ 守卫:有 NULL 就停下,不要带着 NULL 进 NOT NULL(会当场抛,但抛得不清不楚)──
    #    用 DO 块显式 RAISE,让失败信息说清楚"是什么、该怎么办"。
    op.execute(
        """
        DO $$
        DECLARE n_null bigint;
        BEGIN
            SELECT count(*) INTO n_null FROM holdings WHERE intent_pct IS NULL;
            IF n_null > 0 THEN
                RAISE EXCEPTION
                  'DEC-215 contract 中止 —— holdings.intent_pct 有 % 行为 NULL。'
                  'expand 期的双写触发器本应保证它恒非空;出现 NULL 说明有写路径绕过了触发器。'
                  '先查那条写路径并回填,再跑本迁移。', n_null;
            END IF;
        END $$
        """
    )

    # ── ① 🔴 最易漏的一件:先把非空约束交接给 intent_pct,再删旧列 ──
    #    漏了它 ⇒ drop 掉唯一那道 NOT NULL,而触发器同批删后没有东西自动填 intent_pct。
    op.alter_column("holdings", "intent_pct", nullable=False)

    # ── ② / ③ 触发器与函数必须与 DROP COLUMN 同批走,否则它引用一个已删的列 ──
    op.execute(f"DROP TRIGGER IF EXISTS {_SYNC_TRIGGER} ON holdings")
    op.execute(f"DROP FUNCTION IF EXISTS {_SYNC_FN}()")

    # ── ④ 删旧列(v_holding_origin 不依赖它 · 现查 pg_depend 列级依赖已确认)──
    op.drop_column("holdings", "position_size")


def downgrade() -> None:
    # 对称回滚:加回 position_size → 从 intent_pct 回填 → 上 NOT NULL → 重建双写 → 放松 intent_pct
    op.add_column(
        "holdings",
        sa.Column(
            "position_size",
            sa.Numeric(8, 6),
            nullable=True,
            comment=(
                "已于 DEC-215 contract(0219)删除 —— 本列由 downgrade 重建,权威源是 intent_pct。"
                "语义 = 下单意图占比,不是当前真占比(真占比走 holdings.active_exposure)"
            ),
        ),
    )
    op.execute("UPDATE holdings SET position_size = intent_pct")
    op.alter_column("holdings", "position_size", nullable=False)

    # 重建 0215 的双写函数与触发器(与 0215 逐字同源)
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
        f"""
        CREATE TRIGGER {_SYNC_TRIGGER}
        BEFORE INSERT OR UPDATE ON holdings
        FOR EACH ROW EXECUTE FUNCTION {_SYNC_FN}()
        """
    )

    # 回到 expand 期形态:intent_pct 重新 nullable(由触发器保证同步)
    op.alter_column("holdings", "intent_pct", nullable=True)
