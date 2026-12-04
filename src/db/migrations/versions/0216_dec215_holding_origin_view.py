"""0216 · DEC-215 expand(PLAN-2026-09-02 6.8):视图 `v_holding_origin` + `holding_cycles.origin` + origin 四值三份镜像

## 病灶(DEC-215 §1.4 · lane-L4 F-09 / Q-D)

一只持仓是**系统建议的**还是 **用户自己买的**,今天没有任何地方答得出来 ⇒ 证据包(略)把
26 个周期(**100%用户自主成交**)当系统赔率印。`record_execution` 全史只 4 次,**15/15 成交直接
`record_decision` 落库 `source=user_dialogue`** ⇒ 连「照系统裁决执行的」也会被判成自主。

## 🔴 三条现查订正(C 轮总控 2026-09-03 生产现查 · **与 DEC-215 §1.4 原文不符,以本迁移为准**)

### ① `parent_decision_id` **非空 ≠ system**(原口径会把自主仓判成系统仓 —— 方向正好反)

DEC-215 §1.4 写「`scheduled_task` 或 `parent_decision_id` 指向一条裁决 → system」。现查:该列**已被
「单日叠加」占用** —— `record_decision.py` 的规则是「单日叠加须指向当日前次买入」,于是 XXXXXX 的三笔
`add` 的 `parent` 指向的是**同一只票前一笔 `user_dialogue` 的成交行**,不是任何系统裁决。全库买入类
entry 里 `child=user_dialogue ∧ parent=user_dialogue` 有 **4 笔** ⇒ 按原文口径这 4 笔判 `system`,
**正是本 DEC 要治的那个病的反向**。

⇒ 本视图判据 = **parent 指向的那条 decision 自己是不是 `scheduled_task`**,而不是「parent 非空」。
(全库 325 条有 parent 的 decision 里 244 条 parent 指向 `scheduled_task` ⇒ 该列**确实也**承载
「照裁决执行」语义,只是**不唯一** —— 所以要看被指向者的 source,不能看指针是否存在。)

### ② 买入类判定**不许用 action 白名单**(现查:白名单此刻就在漏数据)

`cost_basis_history.action` 真实取值五种:`buy` 20 / `add` 10 / `seed` 4 / `trim` 4 /
**`execution:conditional_buy` 3**。仓库现有的 `exit_quality._BUY_ACTIONS = ("buy","add","add_50","add_100")`
经 `_history_action` 去前缀后得到 `conditional_buy`,**不在白名单里** ⇒ 那 3 笔真实买入(有股数、有
decision_id)被静默漏掉。这正是 `human_machine_divergence.py:73` 写给读者的那条警告的实例
(「逐个列举会在下次加枚举值时静默漏掉,而漏掉的表现是『分歧变少了』,看起来像好消息」)。

⇒ 本视图用**数值补集**:建仓类 = `qty_pct IS NULL OR qty_pct > 0`(卖出类 `qty_pct < 0` 是唯一被排除的)。
新增任何买入 action 词都不会漏。`seed`(无 `qty_pct` 无 `decision_id` · 2026-04-27 真实持仓 reset 四笔)
落进 `n_entries` 与 `unlinked_n` 但**不参与加权**(它给不出权重)。
⚠️ `_BUY_ACTIONS` 漏 `conditional_buy` 是 B 轮遗留的**独立缺陷**(影响 `exit_quality` 归档面
`entry_vwap`),已作为接口裁决交 W6-B,不在本迁移范围。

### ③ 「按股数加权」在全库不可用 ⇒ 每票自选口径 + `weight_basis` 列留痕

DEC-215 §1.4 写「按**股数加权**」。现查:活跃持仓 3 只的 13 笔建仓 entry **全部有 `quantity_shares`**
✅,但已平仓的 20 笔里 **8 笔缺**。股数与 `qty_pct` 单位不同,**不能混加**。⇒ 每个 (account_id, code)
内部:该票有权重的 entry 全有股数 ⇒ 按股数;否则整票回退 `qty_pct`。**口径落进第 8 列 `weight_basis`**
(DEC-215 列清单 7 列 + 本列;不留这一列则「这个 share 按什么算的」不可知 —— 铁律 36.1 第 3 类
「唯一一处写明的口径」)。

## 四桶怎么分(穷尽且互斥)

| 桶 | 判据 |
|---|---|
| `system` | 该 entry 的 decision `source='scheduled_task'` **或** 其 `parent_decision_id` 指向的 decision `source='scheduled_task'` |
| `owner` | 非 system ∧ `source` ∈ `HUMAN_SOURCES`(`human_machine_divergence.py:67` 四值 · **`artifact_recorder` 库里 0 行但不许从判据里删** —— 删了下次真出现时会静默归错桶) |
| `unlinked` | 无 `decision_id` / decision 查不到 / `source` **不在上面两个词表里**(未知新 source 落这里而不是被静默归进 owner) |
| `mixed` | `system_share ≥ 20%` ∧ `user_share ≥ 20%`(拍板 D-2) |

`system_share + user_share` 可以 < 1(差额 = unlinked 的权重),这是如实,不是 bug。

## origin 四值 = 三份镜像(0206 教训:少一处 = job 首跑即 ValueError)

DB CHECK(本迁移 · `holding_cycles.origin` + `exit_quality_daily.origin`)↔ Python
`src/db/holdings.HOLDING_ORIGINS` ↔ 写口。守卫 = `tests/integration/test_migration_0215_0216.py`
的**双向集合相等**断言(照 0038/0042 `STRATUM_DIMS` 同款;单向断言有盲区,2026-06-12 抓获过)。

🔴 **同批扩 `exit_quality_daily.origin` 的 CHECK 到四值**(0213 建时只有三值 `system/owner/mixed`):
W6-B 要把 `exit_quality.classify_origin` 与本视图**统一成一套口径**(它现在与本视图差三处:owner 集
只有 2 值漏掉 `project_dialogue`/`artifact_recorder` · 完全不看 parent · 不区分 unlinked),统一后
它会开始产出 `unlinked` —— CHECK 不同批扩,W6-B 一写就撞约束。

## 视图只含**在场**持仓

`WHERE h.closed_at IS NULL` ⇒ 验收判据「`count(*) FROM v_holding_origin` = 活跃持仓数」成立
(现查 = 3)。已平仓周期的来源走 `holding_cycles.origin` 快照(归档时由 `_archive_cycle_raw` 现场派生 · W6-B)。

## downgrade

drop 视图 + drop `holding_cycles.origin` + `exit_quality_daily.origin` CHECK 退回三值(⚠️ 若届时已有
`unlinked` 行,退回会失败 —— 那是正确行为,不是缺陷:先清理数据再降级)。

施工序列:PLAN-2026-09-02 6.8(总控迁移 · W6-B 读方与写口)· 设计 DEC-215 §1.4 · 拍板 DEC-210 D-2。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0216"
down_revision = "0215"
branch_labels = None
depends_on = None

#: origin 四值 · 三份镜像之一(↔ src/db/holdings.HOLDING_ORIGINS ↔ 本迁移两处 CHECK)
_ORIGINS = ("system", "owner", "mixed", "unlinked")

#: 人工来源词表 · 唯一真相 = src/db/human_machine_divergence.HUMAN_SOURCES:67
#: ⚠️ `artifact_recorder` 全库 0 行 —— 不许因此删掉(删了下次真出现时静默归错桶)
_HUMAN_SOURCES = ("user_dialogue", "live_trading", "project_dialogue", "artifact_recorder")

#: 系统裁决来源(`decisions.source` 真实分布:scheduled_task 1355 / user_dialogue 159 /
#: live_trading 7 / project_dialogue 3)
_SYSTEM_SOURCE = "scheduled_task"

#: mixed 门槛(拍板 D-2:两侧均 ≥20%)
_MIXED_FLOOR = "0.20"


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


_VIEW_SQL = f"""
CREATE VIEW v_holding_origin AS
WITH raw AS (
    -- jsonb 展开 · 只取在场持仓 · 类型不对的键一律取 NULL(不猜不报错)
    SELECT h.account_id,
           h.code,
           CASE WHEN jsonb_typeof(e -> 'qty_pct') = 'number'
                THEN (e ->> 'qty_pct')::numeric END          AS qty_pct,
           CASE WHEN jsonb_typeof(e -> 'quantity_shares') = 'number'
                THEN (e ->> 'quantity_shares')::numeric END  AS shares,
           CASE WHEN jsonb_typeof(e -> 'decision_id') = 'string'
                THEN (e ->> 'decision_id')::uuid END         AS decision_id
    FROM holdings h
    CROSS JOIN LATERAL jsonb_array_elements(h.cost_basis_history) AS e
    WHERE h.closed_at IS NULL
      AND jsonb_typeof(e) = 'object'
),
opens AS (
    -- 建仓类 = 「非卖出」的补集(qty_pct < 0 是唯一被排除的)· 见 docstring 订正 ②
    SELECT * FROM raw WHERE qty_pct IS NULL OR qty_pct > 0
),
basis AS (
    -- 每票的加权口径:有权重的 entry 全有股数 ⇒ 按股数;否则整票回退 qty_pct(单位一致 · 订正 ③)
    SELECT account_id, code,
           COALESCE(bool_and(shares IS NOT NULL) FILTER (WHERE qty_pct > 0), false) AS all_have_shares
    FROM opens GROUP BY 1, 2
),
tagged AS (
    SELECT o.account_id,
           o.code,
           b.all_have_shares,
           -- 权重:无 qty_pct 的建仓(seed)不参与加权,计数照进
           CASE WHEN o.qty_pct > 0
                THEN CASE WHEN b.all_have_shares THEN o.shares ELSE o.qty_pct END
                ELSE 0 END AS w,
           -- system:自身是系统裁决,**或** parent 指向的那条是系统裁决(订正 ①)
           (COALESCE(d.source = '{_SYSTEM_SOURCE}', false)
            OR COALESCE(p.source = '{_SYSTEM_SOURCE}', false)) AS is_system,
           COALESCE(d.source = ANY (ARRAY[{_lst(_HUMAN_SOURCES)}]), false) AS is_human
    FROM opens o
    LEFT JOIN basis b ON b.account_id = o.account_id AND b.code = o.code
    LEFT JOIN decisions d ON d.decision_id = o.decision_id
    LEFT JOIN decisions p ON p.decision_id = d.parent_decision_id
),
agg AS (
    SELECT account_id,
           code,
           CASE WHEN bool_and(all_have_shares) THEN 'shares' ELSE 'qty_pct' END AS weight_basis,
           count(*)                                                    AS n_entries,
           sum(w)                                                      AS w_total,
           sum(w) FILTER (WHERE is_system)                             AS w_system,
           sum(w) FILTER (WHERE NOT is_system AND is_human)            AS w_user,
           count(*) FILTER (WHERE NOT is_system AND NOT is_human)      AS unlinked_n
    FROM tagged GROUP BY 1, 2
),
shares AS (
    SELECT account_id, code, weight_basis, n_entries, unlinked_n,
           CASE WHEN w_total > 0 THEN round(COALESCE(w_system, 0) / w_total, 6) END AS system_share,
           CASE WHEN w_total > 0 THEN round(COALESCE(w_user, 0) / w_total, 6) END  AS user_share
    FROM agg
)
SELECT account_id,
       code,
       CASE
           WHEN system_share IS NULL THEN 'unlinked'
           WHEN system_share >= {_MIXED_FLOOR} AND user_share >= {_MIXED_FLOOR} THEN 'mixed'
           WHEN system_share > user_share THEN 'system'
           WHEN user_share > system_share THEN 'owner'
           ELSE 'unlinked'
       END::text AS origin,
       COALESCE(system_share, 0)::numeric AS system_share,
       COALESCE(user_share, 0)::numeric  AS user_share,
       n_entries::integer                 AS n_entries,
       unlinked_n::integer                AS unlinked_n,
       weight_basis::text                 AS weight_basis
FROM shares
"""


def upgrade() -> None:
    # ── ① 视图 v_holding_origin ──
    op.execute(_VIEW_SQL)
    op.execute(
        "COMMENT ON VIEW v_holding_origin IS "
        "'持仓来源标签(DEC-215 §1.4 · PLAN 6.8)· 只含在场持仓 · 从 holdings.cost_basis_history "
        "建仓类 entry 加权派生 · 🔴 kill / guard / 信封对 origin 盲,origin 只进归因面 · "
        "system 判据 = 自身或 parent 指向的 decision source=scheduled_task(不是 parent 非空)· 2026-09-03'"
    )

    # ── ② holding_cycles.origin(归档时现场派生快照 · 写口 W6-B `_archive_cycle_raw`)──
    op.add_column(
        "holding_cycles",
        sa.Column(
            "origin",
            sa.Text(),
            nullable=True,
            comment=(
                "该周期来源快照 system/owner/mixed/unlinked(归档时按 v_holding_origin 同口径现场派生)· "
                "NULL = 上线前归档的旧周期,读方按旧口径归类不猜、不回填 · DEC-215 §1.4 · 2026-09-03"
            ),
        ),
    )
    op.execute(
        "ALTER TABLE holding_cycles ADD CONSTRAINT ck_holding_cycles_origin "
        f"CHECK (origin IS NULL OR origin IN ({_lst(_ORIGINS)}))"
    )

    # ── ③ exit_quality_daily.origin CHECK 三值 → 四值(见 docstring:不扩 W6-B 统一口径后会撞约束)──
    op.execute(
        "ALTER TABLE exit_quality_daily DROP CONSTRAINT IF EXISTS ck_exit_quality_daily_origin"
    )
    op.execute(
        "ALTER TABLE exit_quality_daily ADD CONSTRAINT ck_exit_quality_daily_origin "
        f"CHECK (origin IS NULL OR origin IN ({_lst(_ORIGINS)}))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE exit_quality_daily DROP CONSTRAINT IF EXISTS ck_exit_quality_daily_origin"
    )
    op.execute(
        "ALTER TABLE exit_quality_daily ADD CONSTRAINT ck_exit_quality_daily_origin "
        "CHECK (origin IS NULL OR origin IN ('system', 'owner', 'mixed'))"
    )
    op.execute("ALTER TABLE holding_cycles DROP CONSTRAINT IF EXISTS ck_holding_cycles_origin")
    op.drop_column("holding_cycles", "origin")
    op.execute("DROP VIEW IF EXISTS v_holding_origin")
