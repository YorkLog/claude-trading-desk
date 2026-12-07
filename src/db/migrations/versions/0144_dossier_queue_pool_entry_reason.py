"""传送带接线 · `dossier_queue.reason` 白名单加 `pool_entry`(2026-08-16 · 用户拍板)

## 真病:月度基线的供单方名单在冷启动那天被冻住了

`_BASELINE_DUE_SQL` 读 `coverage_universe`,而该表**唯一写入方是
`scripts/cold_start_seed_dossier.py`** —— 一个一次性脚本。真核 @2026-08-16:

    coverage_universe active = 32 只 · 全部 added_at=2026-08-02 · added_by='cold_start_manual'
    candidate_pool    active = 120 只
    ⇒ 89 只在池里、不在 universe 里 ⇒ **结构上永远产不出 monthly_baseline 工单**

于是队列 92% 是 `monthly_baseline`,却只服务那 32 只;而池内 **70 只无档案、只有 5 只排了队**。
`design_A §层4` 写着「周会裁定 Tier A 名单进出(zero-sum)」—— **那件事一次都没发生过**,
名单也就没有第二个写入方。

🔑 这不是「入池不会自动入队」那么泛 —— 是**供单方读的是一份冻结的名单**。

## 为什么加供单方,而不是往 coverage_universe 里灌 89 只

`coverage_universe` 是**带 Tier 语义的策展名单**(A_full / A_light / H · zero-sum 周会裁定),
把 89 只倒进去会毁掉 Tier 的含义,而 Tier 决定 `dossier_type_for` 出 full 还是 light。
候选池才是「值得研究」的真集合 ⇒ 它应当**作为第五个供单方**直接供单(前四:事件 / 月度基线 /
F0 命中 / 裁决庭点名),这是补一条本就该有的边,不是绕开谁。

## 优先级 350 的理由(判断题,如实标)

`monthly_baseline` 200 + staleness 封顶 100 = **300 上限** ⇒ 350 保证
「从没被研究过的池内票」永远排在「例行复检」之前;而 `event_price/event_flow` = 400 ⇒
350 让位给「已覆盖票身上正在发生的事」。⚠️ 与 F0 单源命中(300)的相对位置是**判断**,
不是实证 —— 登记进 `constant_registry` 等真实分布说话。

⚠️ 纯 CHECK 约束替换 · 无 view 依赖(`dossier_queue` 无 view · 已核 pg_views · 铁律 33 不适用)。
⚠️ DEC-171 批1 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

from alembic import op

revision = "0144"
down_revision = "0143"
branch_labels = None
depends_on = None

# 🔴 列全量而不是「在原表达式上拼一个」—— 原白名单是 migration 0104 里的字面量,
#    拼接式改法会让「当前允许哪些 reason」散在两个 migration 里,下一个人得翻两处才知道。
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
    "pool_entry",  # ⭐ 本次新增
)

_OLD_REASONS = tuple(r for r in _REASONS if r != "pool_entry")


def _rewrite(reasons: tuple[str, ...]) -> None:
    vals = ", ".join(f"'{r}'" for r in reasons)
    op.execute("ALTER TABLE dossier_queue DROP CONSTRAINT IF EXISTS ck_dq_reason")
    op.execute(f"ALTER TABLE dossier_queue ADD CONSTRAINT ck_dq_reason CHECK (reason IN ({vals}))")


def upgrade() -> None:
    _rewrite(_REASONS)


def downgrade() -> None:
    # 🔴 先把已写的 pool_entry 行改成 monthly_baseline,否则加回旧约束会直接失败。
    #    改而不是删:那些工单是真需求,reason 只是血缘标签 —— 降级不该丢掉待办。
    op.execute(
        "UPDATE dossier_queue SET reason='monthly_baseline' WHERE reason='pool_entry'"  # noqa: S608
    )
    _rewrite(_OLD_REASONS)
