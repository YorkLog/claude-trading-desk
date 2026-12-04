"""0201 · `shortlist_daily` 加 `solo_size` / `solo_binding` —— 建议侧的那个数必须自己有一列

## 病:「该买多大」和「今天装得下多大」共用同一列,于是后者永久覆盖了前者

`size_hint` 一列同时承担两个语义:先是「风险预算 ÷ 止损宽度」(候选自己的答案),
再被 `track_cap` / `headroom` / `concentration` / 同带分摊逐层改写成
「今天这一档还剩多少」(组合的答案)。**落库落的是改写之后的值。**

⇒ `record_decision` 的 0139 下偏闸拿它当对照锚,对照的其实是**组合会计结果**;
而 `daily_council` spec `:193` 又要求庭抄这一列 ⇒ **建议侧被组合会计打了折,
而且这个折扣在账面上看不见**(它长得就像「系统给的建议」)。

**实证(AUDIT-2026-08-31 A-03/A-04)**:2026-08-30 F0 42 只可算 RR 的票里,
**27 只主档 RR 过线却被分摊挤成 0.0%**,而庭把它们并进了「`rr_gate` 拒收 37 只」名单
—— 那条通道免五件套、免反向证据门 ⇒ 27 只票零推理零留痕。
000938 就在里面:中档 RR 2.48 ≥ swing 线 2.0,依据列真值 `band_cap_shared`。

## 本列 = 治本原则的落库形态

> 建议侧只回答「值不值得买、该买多大」,永不打折;组合与时间只回答「今天能不能装下」。
> 两个答案必须并排出现。

- `solo_size`    只被**候选自身属性**夹过:几何闸(rr_gate)+ 风险预算 × 折价 + 单笔上限
- `size_hint`    语义**不变**(仍是组合夹取 + 同带分摊后的值),但降为**组合注记**
- `solo_binding` 三选一:`rr_gate` / `risk_budget` / `single_cap`

🔴 **为什么不改 `size_hint` 的语义而是加一列**:`size_hint` 已有历史行与两个读方
(`fetch_size_hint` → 0139 闸 · 证据包卡面),改语义会让**历史行与新行含义不同而长得一样**
—— 那是本轮审计一直在治的病(同一个数被两个部件读成两个意思)。expand-only。

🔴 **`bands` JSONB 里也有** —— `compute_window_bands` 每一档都带 `solo_size`。
本列是**窗口上限那一档**的扁平读数,与 `rr` / `size_hint` 等扁平列同规矩;
按庭填的窗口取值一律走 `bands`,不读扁平列(`fetch_size_hint` 已如此)。

Revision ID: 0201
Revises: 0200
"""

from __future__ import annotations

from alembic import op

revision = "0201"
down_revision = "0200"
branch_labels = None
depends_on = None

_BINDINGS = ("rr_gate", "risk_budget", "single_cap")


def upgrade() -> None:
    op.execute("ALTER TABLE shortlist_daily ADD COLUMN IF NOT EXISTS solo_size numeric(8, 6)")
    op.execute("ALTER TABLE shortlist_daily ADD COLUMN IF NOT EXISTS solo_binding text")
    op.execute("ALTER TABLE shortlist_daily DROP CONSTRAINT IF EXISTS ck_shortlist_solo_binding")
    op.execute(
        "ALTER TABLE shortlist_daily ADD CONSTRAINT ck_shortlist_solo_binding "
        f"CHECK (solo_binding IS NULL OR solo_binding IN {_BINDINGS!r})"
    )
    op.execute(
        "COMMENT ON COLUMN shortlist_daily.solo_size IS "
        "'⭐ 独立仓位(AUDIT-2026-08-31 A-06)= 这一笔该买多大 · 只被候选自身属性夹过"
        "(几何闸 rr_gate / 风险预算×折价 / 单笔上限)· **不含任何组合侧夹取** · "
        "裁决庭的 target_position_pct 抄的就是它 · NULL = 本列上线前的旧行或算不出'"
    )
    op.execute(
        "COMMENT ON COLUMN shortlist_daily.solo_binding IS "
        "'夹住 solo_size 的那一条:rr_gate(该档 RR 不达线 = 候选侧结论)/ "
        "risk_budget(没被夹)/ single_cap(单笔上限)· 三选一,不会有别的'"
    )
    op.execute(
        "COMMENT ON COLUMN shortlist_daily.size_hint IS "
        "'今日可装下(组合注记)= solo_size 再被 track_cap / headroom / concentration / "
        "band_cap_shared 夹一次 · 🔴 它 = 0 是**组合记账事实不是候选质量结论**,"
        "与 solo_size=0(rr_gate)处置完全相反 —— 前者腾仓位/换窗口/走换仓议案,后者是真的不该买'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE shortlist_daily DROP CONSTRAINT IF EXISTS ck_shortlist_solo_binding")
    op.execute("ALTER TABLE shortlist_daily DROP COLUMN IF EXISTS solo_binding")
    op.execute("ALTER TABLE shortlist_daily DROP COLUMN IF EXISTS solo_size")
