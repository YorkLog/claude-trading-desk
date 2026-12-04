"""血缘拆分 · `dossier_queue.reason` 加 `f0_shortlist`(2026-08-16)

## 怎么发现的:0144 刚接上的轨1 探针当场报出来的

给 `dossier_jobs.POOL_ENTRY_PRIORITY` 写 `distribution_sql` 时顺手取了队列里 baseline 单的
优先级值域,读数是 `baseline_max_prio=400 / baseline_min_prio=300` ——
而 `baseline_priority()` 的上限是 `200 + STALE_BONUS_CAP(100) = 300`。**400 不可能来自它。**

真核 @2026-08-16:22 张 `monthly_baseline` 单里 **6 张优先级 400**。
根因:批3 B3-11 的 F0 供单方走 `f0_baseline_priority()`(200 + 100×min(源数,3) = 300/400/500),
却把结果喂进 `add_baseline_intent()` —— 那个函数当时把 `reason` **写死成 `monthly_baseline`**。

⇒ `reason='monthly_baseline'` 实际上是**三个供单方共用的标签**:真月度基线 + F0 共振命中
(+ 本轮新增的池入队,已在 0144 分出去)。

## 为什么这不只是「标签不好看」

`DESIGN-2026-08-17` §1.2 的核心论断是「**队列 92% 被最低价值的 `monthly_baseline` 占着**」,
整条覆盖瓶颈的诊断建立在它上面。而那 6 张 400 的单是**多源共振命中**(= `event_price` 同档),
是「裁决庭今晚最可能想看」的那批 —— **不是低价值例行体检**。
标签把血缘混成一个,于是队列构成被读错,而读错的那个结论已经驱动了一轮方案设计。

🔑 与 0144 同一族病:**看得见的数字背后是谁,得靠标签说清楚;标签一混,统计就骗人。**

⚠️ 纯 CHECK 约束替换 · 无 view 依赖(已核 pg_views · 铁律 33 不适用)。
"""

from __future__ import annotations

from alembic import op

revision = "0145"
down_revision = "0144"
branch_labels = None
depends_on = None

_REASONS = (
    "pre_bet_gate",
    "holding_event",
    "holding_cycle",
    "event_earnings",
    "event_announcement",
    "event_price",
    "event_flow",
    "event_thesis_boundary",
    "event_pledge",
    "monthly_baseline",
    "direction_map_precover",
    "upgrade_to_full",
    "manual",
    "pool_entry",
    "f0_shortlist",  # ⭐ 本次新增
)

_OLD_REASONS = tuple(r for r in _REASONS if r != "f0_shortlist")


def _rewrite(reasons: tuple[str, ...]) -> None:
    vals = ", ".join(f"'{r}'" for r in reasons)
    op.execute("ALTER TABLE dossier_queue DROP CONSTRAINT IF EXISTS ck_dq_reason")
    op.execute(f"ALTER TABLE dossier_queue ADD CONSTRAINT ck_dq_reason CHECK (reason IN ({vals}))")


def upgrade() -> None:
    _rewrite(_REASONS)
    # 🔴 历史行**不回填**:存量单的 reason 已经无法区分「真基线」与「F0 命中」——
    #    优先级 400 的那 6 张可以反推,300 的 16 张两种来源都可能(f0 单源 = 300,
    #    基线超期封顶 = 300)。**猜着回填等于制造一份看起来精确的假血缘。**
    #    新单从此分开标;存量那批随消化自然退场。


def downgrade() -> None:
    op.execute(
        "UPDATE dossier_queue SET reason='monthly_baseline' WHERE reason='f0_shortlist'"  # noqa: S608
    )
    _rewrite(_OLD_REASONS)
