"""0217 · DEC-215 加固:`v_holding_origin` 的「建仓类」判据从**纯符号**升级为**三步**

## 为什么(W6-B 在写 Python 镜像时被自己的用例当场抓到 · 2026-09-03)

`0216` 判建仓类用的是纯符号 `qty_pct IS NULL OR qty_pct > 0`。它挡不住一条形态:
**`action='trim'` 而 `qty_pct` 误写成正数**的畸形流水 —— 纯符号会把一笔减仓判成建仓。

这不是假想:`PLAN N` 记着同一族的真实事故 —— **XXXXXX 被算成真实持仓的 N 倍、
`cash` 一分不动、没有任何东西报错**。账本类判据错的方向永远是"静默地算多",
而不是"报错"。⇒ 换个入口就会复发。

## 🔴 这不违反 `0216` 那条「不用 action 白名单」的原则(方向相反,可以共存)

`0216` docstring 写死「建仓类用数值补集,不用 action 白名单」,理由是白名单会静默漏掉
新词(实例:`execution:conditional_buy` N 笔被 `exit_quality._BUY_ACTIONS` 漏掉)。**本迁移
不动那一条**:

- **买入侧仍不用白名单** —— 仍靠符号**纳入**,将来新增任何买入词照样不会被漏;
- **卖出侧用词表只做排除** —— 不做纳入。

两者方向相反:**白名单决定"谁算数"(漏了就少算),黑名单决定"谁不算数"(漏了退回符号判)**。
所以加了卖出词表之后,新买入词的路径**一个字都没变**。

⚠️ 下一轮若有人拿 `0216` 那条原则来撤本次加固,请读完本段再动。

## 判据三步(顺序有意义 · 与 Python 镜像 `holdings.is_opening_entry` 同一套)

| 步 | 判据 | 为什么在这个位置 |
|---|---|---|
| ① | 归一后的 `action` ∈ 卖出词表 ⇒ **卖出** | **符号说什么都不听** —— 这一步就是为了挡住"trim 带正号"那条畸形流水 |
| ② | entry 带 `realized_pnl` ⇒ **卖出** | `record_decision.py:8138` 的 reduce 在 `cur_pos is None` 时把 `qty_pct` 写成 `None`,**只有这一条兜得住**(生产真会出现的形态) |
| ③ | 都不是 ⇒ **符号说了算** | `qty_pct > 0` 建仓;连 `qty_pct` 都没有(`seed`)也算建仓类,进 `n_entries` / `unlinked_n` 但不参与加权 |

**词要先过 `_history_action` 同款归一**(去 `execution:` 前缀)—— 账本里真有
`execution:conditional_buy` 这种写法,不归一则 `execution:clear` 匹配不上 `clear`。
SQL 侧用 `split_part(e->>'action', ':', -1)`。

## 卖出词表 = 派生,不是新抄的一份

Python 侧单一真相 `src/db/holdings._LEDGER_SELL_ACTIONS`:

```python
(SELL_SIDE_ACTION_SET | {"trim", "cover_short", "cover_partial"}) - {"short_sell"}
```

`SELL_SIDE_ACTION_SET` 来自 `src/db/action_semantics`(DEC-146 跨管线方向语义单一真相)。
当前展开 8 词:`clear · cover_partial · cover_short · reduce_30 · reduce_50 · residual · sell · trim`。

**两处差异各有理由(别"对齐"回去)**:

- 🔴 **减 `short_sell`**:在 `decisions.action_type` 语义里它是卖侧,但在**账本**里它**开仓**
  (`_upsert_raw` + 正 `qty_pct`)。两边问的不是同一个问题 —— 账本问「这笔让持仓变大还是变小」,
  `action_semantics` 问「判对时价格该涨还是该跌」。
- **加 `trim` / `cover_short` / `cover_partial`**:这三个只作为 `cost_basis_history.action` 出现,
  从不作为 `decisions.action_type`,所以中心那份里没有它们。

## 对齐守卫

`tests/integration/test_dec215_origin_readers.py::test_python_mirror_agrees_with_the_view`
(W6-B 落 · 同一批数据同时跑视图与 Python 镜像,六字段逐字相等)+ 本迁移配套的
`test_migration_0217_sell_action_guard.py`(畸形行反向用例)。

## 生产影响 = 0 行(加固不是修数)

现查:`cost_basis_history` 里 N 笔 `trim` **全部负号** ⇒ 本迁移**不改变任何一只票当前的 origin**。
它挡的是**将来**那条路径。三只在场持仓改前改后均 `owner` / `weight_basis=shares`。

## downgrade

回到 `0216` 的纯符号判据(会重新打开那个洞,仅供回滚用)。

施工序列:PLAN-2026-09-02 6.8 加固(总控迁移 · W6-B 现查提出)· 设计 DEC-215 §1.4。
"""

from __future__ import annotations

from alembic import op

revision = "0217"
down_revision = "0216"
branch_labels = None
depends_on = None

#: 账本层卖出词表 · 与 `src/db/holdings._LEDGER_SELL_ACTIONS` 同一套(见 docstring「两处差异」)
_LEDGER_SELL_ACTIONS = (
    "clear",
    "cover_partial",
    "cover_short",
    "reduce_30",
    "reduce_50",
    "residual",
    "sell",
    "trim",
)

_HUMAN_SOURCES = ("user_dialogue", "live_trading", "project_dialogue", "artifact_recorder")
_SYSTEM_SOURCE = "scheduled_task"
_MIXED_FLOOR = "0.20"


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _view_sql(*, sell_guard: bool) -> str:
    """`sell_guard=True` = 0217 三步判据;False = 0216 纯符号(downgrade 用)。"""
    if sell_guard:
        opens_where = f"""
    -- ① action 在卖出词表 ⇒ 卖出(符号说什么都不听 · 挡「trim 带正号」畸形流水)
    WHERE act_norm <> ALL (ARRAY[{_lst(_LEDGER_SELL_ACTIONS)}])
    -- ② 带 realized_pnl ⇒ 卖出(reduce 在 cur_pos IS NULL 时 qty_pct 写 None,只有这条兜得住)
      AND NOT has_realized_pnl
    -- ③ 都不是 ⇒ 符号说了算(seed 无 qty_pct 也算建仓类,进计数不进加权)
      AND (qty_pct IS NULL OR qty_pct > 0)"""
    else:
        opens_where = "    WHERE qty_pct IS NULL OR qty_pct > 0"

    return f"""
CREATE OR REPLACE VIEW v_holding_origin AS
WITH raw AS (
    SELECT h.account_id,
           h.code,
           CASE WHEN jsonb_typeof(e -> 'qty_pct') = 'number'
                THEN (e ->> 'qty_pct')::numeric END          AS qty_pct,
           CASE WHEN jsonb_typeof(e -> 'quantity_shares') = 'number'
                THEN (e ->> 'quantity_shares')::numeric END  AS shares,
           CASE WHEN jsonb_typeof(e -> 'decision_id') = 'string'
                THEN (e ->> 'decision_id')::uuid END         AS decision_id,
           -- 归一:去 `execution:` 前缀(与 holdings._history_action 同款),否则
           -- `execution:clear` 匹配不上 `clear`
           lower(btrim(split_part(COALESCE(e ->> 'action', ''), ':', -1))) AS act_norm,
           (e ? 'realized_pnl' AND jsonb_typeof(e -> 'realized_pnl') <> 'null') AS has_realized_pnl
    FROM holdings h
    CROSS JOIN LATERAL jsonb_array_elements(h.cost_basis_history) AS e
    WHERE h.closed_at IS NULL
      AND jsonb_typeof(e) = 'object'
),
opens AS (
    SELECT * FROM raw
{opens_where}
),
basis AS (
    SELECT account_id, code,
           COALESCE(bool_and(shares IS NOT NULL) FILTER (WHERE qty_pct > 0), false) AS all_have_shares
    FROM opens GROUP BY 1, 2
),
tagged AS (
    SELECT o.account_id,
           o.code,
           b.all_have_shares,
           CASE WHEN o.qty_pct > 0
                THEN CASE WHEN b.all_have_shares THEN o.shares ELSE o.qty_pct END
                ELSE 0 END AS w,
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
           count(*)                                               AS n_entries,
           sum(w)                                                 AS w_total,
           sum(w) FILTER (WHERE is_system)                        AS w_system,
           sum(w) FILTER (WHERE NOT is_system AND is_human)        AS w_user,
           count(*) FILTER (WHERE NOT is_system AND NOT is_human)  AS unlinked_n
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
    op.execute(_view_sql(sell_guard=True))
    op.execute(
        "COMMENT ON VIEW v_holding_origin IS "
        "'持仓来源标签(DEC-215 §1.4 · PLAN 6.8 · 判据加固 0217)· 只含在场持仓 · "
        "建仓类判据三步:① action ∈ 账本卖出词表 ⇒ 卖出(符号不听)② 带 realized_pnl ⇒ 卖出 "
        "③ 否则符号说了算 · 词表 = holdings._LEDGER_SELL_ACTIONS(派生自 action_semantics,"
        "减 short_sell[账本里它开仓] 加 trim/cover_short/cover_partial[只在账本出现])· "
        "🔴 kill / guard / 信封对 origin 盲,origin 只进归因面 · 2026-09-03'"
    )


def downgrade() -> None:
    op.execute(_view_sql(sell_guard=False))
