"""0151 · `dossier_queue.reason` 白名单加两个:`event_anchor_stale` / `rotation_refresh`(2026-08-17).

两个新 reason 各自对应本轮的一条治本,**都不是新供单方,是把已有事实接上供单**:

## ① `event_anchor_stale`(R6-2 · 优先级 400 = 与 `event_price` 同档)

`coverage_dossier.anchor_stale_flag` 是**闸门 18 第③条判据**,而真核 @2026-08-17:
**5 个读方、0 个写方、全库 53/53 恒 `false`** ⇒ 那道闸从上线起没拦过任何东西。
本轮给它三条真判据(`src/analytics/anchor_staleness.py`)后首跑 **0 → 9 只 stale**。

🔴 **只堵不疏是半个修复**:`anchor_stale=True` 会让 `bet_ready` 挡掉下注,
而档案龄可能只有 3 天、按 `refresh_due_days` 要等到第 12 天才排队
⇒ 中间那段它**既不能下注、也没人在救**。
⇒ 锚失效同时是「不能用」和「该重做」——**两件事必须由同一个事实触发**,故入队。

## ② `rotation_refresh`(R3 末级 · 治 P17「产能空闲无兜底」)

队列薄于一夜产能时提前刷。🔴 **刷的是「射程内最该刷的」,不是交接件写的「最老的那一份」**
——「刷最老的」= 把 round-robin 制度化,让「平均库龄」变成被优化的目标,
而那个数把「2% 就能触发进场的票」和「离进场还有一个月的票」平均在一起,**不指导任何动作**。

## 🔴 施工当场踩到的坑(留证 · 这条注释比本 migration 本身更值钱)

首版把「列全量」的清单从 **0144** 抄了过来,而 `f0_shortlist` 是 **0145** 加的
⇒ 本 migration 一 `_rewrite` 就**把 0145 的成果抹掉了**,生产白名单从 17 项掉到 16 项。
后果不是报错,是 **F0 供单方今晚会在入队时抛 `CheckViolation` 并炸掉整轮事件扫描**
(那一轮的全部工单一张都进不去)。

⇒ 「列全量不拼接」这条做法本身是对的(0144 的理由仍然成立),
但它有一个**没写出来的前提:必须从上一个改过它的 migration 抄,不是从任意一个**。
🔴 **改本文件时先跑**:
    SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='ck_dq_reason';
**拿生产真值当基线**,不要从任何一份 migration 源码里抄 —— 源码答不了「现在实际是什么」。
(是 20:15 全流程试算把它抓出来的,不是 review。)

⚠️ **纯 CHECK 白名单扩容** —— 无数据迁移、无 view、不动任何现有行。
⚠️ 重大变更需用户当场拍板 · 详见
   docs/audits/DESIGN-2026-08-17-FINAL-research-chain-remediation.md R3/R6
"""

from __future__ import annotations

from alembic import op

revision = "0151"
down_revision = "0150"
branch_labels = None
depends_on = None

# 🔴 列全量而不是「在原表达式上拼一个」(沿用 0144 的做法)——
#    拼接式改法会让「当前允许哪些 reason」散在多个 migration 里,下一个人得翻好几处才知道。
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
    "event_anchor_stale",  # ⭐ 本次新增(R6-2)
    "monthly_baseline",
    "f0_shortlist",  # ⚠️ 0145 加的 —— 首版本 migration 从 0144 抄清单,把它抹掉了(见下方警示)
    "rotation_refresh",  # ⭐ 本次新增(R3 末级)
    "direction_map_precover",
    "upgrade_to_full",
    "manual",
    "pool_entry",
)
#: 回滚目标 = 0151 之前的真实状态(**含 0145 的 `f0_shortlist`**)
_OLD_REASONS = tuple(r for r in _REASONS if r not in ("event_anchor_stale", "rotation_refresh"))


def _rewrite(reasons: tuple[str, ...]) -> None:
    vals = ", ".join(f"'{r}'" for r in reasons)
    op.execute("ALTER TABLE dossier_queue DROP CONSTRAINT IF EXISTS ck_dq_reason")
    op.execute(f"ALTER TABLE dossier_queue ADD CONSTRAINT ck_dq_reason CHECK (reason IN ({vals}))")


def upgrade() -> None:
    _rewrite(_REASONS)


def downgrade() -> None:
    # 回滚前先把新 reason 的行改成最接近的旧值,否则 CHECK 会因存量行失败
    op.execute("UPDATE dossier_queue SET reason='event_price' WHERE reason='event_anchor_stale'")
    op.execute("UPDATE dossier_queue SET reason='monthly_baseline' WHERE reason='rotation_refresh'")
    _rewrite(_OLD_REASONS)
