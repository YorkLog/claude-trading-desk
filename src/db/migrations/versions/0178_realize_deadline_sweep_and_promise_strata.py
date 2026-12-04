"""0178 · 时间止损推送方 + 兑现承诺命中率的两个载体(DEC-203 · #276 ②③④)· **expand-only**

## 它治什么

DEC-203 给每一笔买入加了「兑现窗口 + 兑现依据」,但**到期那一刻什么都不会发生** ——
`realize_deadline` 落了库、没有任何东西读它。那正是 DEC-119 §100 那条线的同型病:
**承诺写下来了,兑现它的载体没建**(那条线躺了 82 天)。

## 三件

### ① `event_inbox.event_type` 加 `realize_deadline`(时间止损的推送口)

到期由 **0-LLM 的 `plan_sweep`** 机械发现 → 写 `event_inbox` → 裁决庭当晚**必须逐条裁定**
(`daily_council` 已有「`query_event_inbox()` 当日未消化行逐条裁定 + `consume_event_inbox`」的硬职责)。
🔴 **机械层只推不卖** —— `theme_ignition` 到期的处置(dispose)与其余三类的重审(recourt)
**都是裁决**,归段1 持仓法庭。`event_inbox` 的 `consumed_by/consumed_at` 天然给出
「推了没有 / 被谁消化了」的对账面,这正是「登记不做 = 必漏」的反面(铁律 43.2:换载体不是加纪律)。

### ② `decision_winrate_strata` 加 `realize_basis` 维 + `promise` 窗

- **新维 `realize_basis`**:DEC-203 §3.5「三轨标签保留、历史分层不作废,**新增 basis 分层并行积累**」。
- **新窗 `promise`**:兑现承诺命中率**不是 tN 窗** —— 它问的是
  「**你承诺的窗口内,价格到没到你写下的目标**」,窗长逐笔不同(T=3 与 T=60 各按各的算)。
  🔴 固定 t20 窗**测不了**这件事,这正是 DEC-119 §100 承诺了 82 天没接上的原因:
  **没有自报窗口,就没有可被证伪的承诺。**

### ③ 做T 隔离(`decisions.t_isolated`)

做T 单挂在母单上,但**母单的 `realize_window_td` / `realize_basis` 一个字不改**,
做T 盈亏单独记账、**不进母单的兑现命中率统计**。
🔴 不隔离的后果很具体:做飞了会被记成「承诺 20 天,3 天就平了」——
把新加的周度校准**污染掉,而且不可观测**(账面上看是「我们兑现得很快」)。

⚠️ **纯 expand**(铁律 35):只加列 / 只放宽 CHECK,既有行一个字不动 ⇒ 回滚安全。
⚠️ `decisions` 带 3 个 view ⇒ ADD COLUMN 后必须 DROP+CREATE 重建(铁律 33)。
🔴 `domain` 值照生产真值抄不照视图名猜(`commodity_futures` 不是 `futures` · 0176 教训)。
🔴 **`COMMENT ON` 的文案里不许出现 `:后跟字母`** —— SQLAlchemy 会把 `:true` 当绑定参数,
   `alembic upgrade` 当场炸 `A value is required for bind parameter`。
   本文件首跑就栽在这里(与铁律 38③「SQL 里禁裸 `%`」同型:**字面量里的元字符**)。
"""

from __future__ import annotations

from alembic import op

revision = "0178"
down_revision = "0177"
branch_labels = None
depends_on = None

_EVENT_TYPES_OLD = ("position_move", "plan_move", "sector_spike", "cls_urgent", "policy_urgent")
_EVENT_TYPES_NEW = (*_EVENT_TYPES_OLD, "realize_deadline")

_STRATA_DIMS_OLD = (
    "entry_stage",
    "link_role",
    "position_role",
    "confidence_bucket",
    "action_type",
    "direction_key",
    "candidate_source",
    "task_id",
    "holding_horizon",
    "regime",
)
_STRATA_DIMS_NEW = (*_STRATA_DIMS_OLD, "realize_basis")
_TN_OLD = ("t1", "t5", "t20")
_TN_NEW = (*_TN_OLD, "promise")

_VIEWS = {
    "view_stocks_decisions": "stocks",
    "view_futures_decisions": "commodity_futures",
    "view_lh_decisions": "lh_pig",
}


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    # ① event_inbox 放行 realize_deadline
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_NEW)}))"
    )
    # ② winrate_strata 放行 realize_basis 维 + promise 窗
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_NEW)}))"
    )
    op.execute("ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_tn")
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_tn "
        f"CHECK (tn_field IN ({_lst(_TN_NEW)}))"
    )
    # ③ 做T 隔离标记 + 母单指针
    op.execute("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS t_isolated boolean")
    op.execute("ALTER TABLE decisions ADD COLUMN IF NOT EXISTS t_parent_decision_id text")
    op.execute(
        "COMMENT ON COLUMN decisions.t_isolated IS "
        "'做T 隔离(DEC-203 #276④)· 值为 true 时本条是做T 腿 ⇒ 盈亏单独记账、"
        "**不进母单兑现命中率统计**、**不改母单 realize_window_td/realize_basis**。"
        "不隔离会把「做飞了 3 天平掉」记成「承诺 20 天提前兑现」,污染周度校准且不可观测。'"
    )
    op.execute(
        "COMMENT ON COLUMN decisions.t_parent_decision_id IS "
        "'做T 腿指向的母单 decision_id(t_isolated=true 时必填)· 母单的承诺一个字不改'"
    )
    op.execute(
        "ALTER TABLE decisions ADD CONSTRAINT ck_decisions_t_isolated_parent "
        "CHECK (t_isolated IS NOT TRUE OR t_parent_decision_id IS NOT NULL)"
    )
    # 铁律 33 · decisions 的三个 view 必须随 ADD COLUMN 一起 DROP+CREATE
    for view, domain in _VIEWS.items():
        op.execute(f"DROP VIEW IF EXISTS {view}")
        op.execute(f"CREATE VIEW {view} AS SELECT * FROM decisions WHERE domain = '{domain}'")


def downgrade() -> None:
    # 🔴 顺序不可换:view 依赖这些列 ⇒ 先 DROP VIEW,再 DROP COLUMN,最后重建(0176 教训)
    for view in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view}")
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_t_isolated_parent")
    op.execute("ALTER TABLE decisions DROP COLUMN IF EXISTS t_isolated")
    op.execute("ALTER TABLE decisions DROP COLUMN IF EXISTS t_parent_decision_id")
    for view, domain in _VIEWS.items():
        op.execute(f"CREATE VIEW {view} AS SELECT * FROM decisions WHERE domain = '{domain}'")
    # 回滚放宽的 CHECK 前先清掉新值行(否则 ADD CONSTRAINT 当场炸)
    op.execute("DELETE FROM event_inbox WHERE event_type = 'realize_deadline'")
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_OLD)}))"
    )
    op.execute(
        "DELETE FROM decision_winrate_strata "
        "WHERE stratum_dim = 'realize_basis' OR tn_field = 'promise'"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_OLD)}))"
    )
    op.execute("ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_tn")
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_tn "
        f"CHECK (tn_field IN ({_lst(_TN_OLD)}))"
    )
