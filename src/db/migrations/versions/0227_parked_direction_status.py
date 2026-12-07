"""0227 · expand:`active_directions.status` CHECK 加 'parked'(#424 排序截断 · 用户 2026-09-08 拍板)

## 为什么

`pending_work #424`:`active_directions`「总数 ≤10」是一道**准入闸** —— spec 原文
「超了先退一条才能立一条」。而腾槽只有**硬退役**一条路(逻辑证伪 / `time_stop_date` 到期 /
`ebb_tail` 连 10 快照日),那答的是「**这条死了没有**」,不是「**这条离启动多远**」。
⇒ 一条**还没死、但离启动很远**的方向会合法占着槽,把一条**刚点火的强发现**挤出去
(2026-09-06 实证:禽链 z N = 全 387 概念第一,靠「刚好有 6 条该退」的偶然才立上)。

🔴 **用户 2026-09-08 拍板的设计意图**:「≤10 的意图是让系统**分析完所有方向之后**,
选出最强的、最可能近期启动的 —— 不是为了限制能研究多少条。」
⇒ 闸的性质要从**准入**翻成**排序截断**:立项不再需要先退一条,周日正研收尾按
「这条方向现在能供出的最强票有多强 / 离点火多近」重排全部方向,**前 10 留 `active`,
第 11 名起降级 `parked`**。

## `parked` ≠ `retired`(本 migration 的全部意义)

| | 语义 | 谁写 | thesis / 链图 / 四价 | 下周 |
|---|---|---|---|---|
| `retired` | **论点死了**(逻辑证伪 / time_stop 到期 / ebb_tail 连 10 天) | 硬判据 + 研判场去留 | 不再维护 | 要复活须重新立论 |
| `parked` | **这周排不进前 10**(论点没死,只是排在后面) | 周日正研排序截断 | **全保留** | **直接排回来即可** |

两者共用一个状态 = 「排不进前 10」与「论点死了」在库里长得一模一样 ⇒ 下一个人
会拿一条活着的论点当死的读(本仓同型病:`funnel_weekly_metrics` 矛盾率恒 0 被读成
「辩论没有矛盾」;`nt=0` 被读成「国家队没买」)。**这就是为什么要第三个状态而不是复用 retired。**

## 改什么(expand · 铁律 35 · 只放宽 CHECK · 不动列 · 不动 view · 不动索引)

`ck_active_directions_status`:IN ('active', 'retired') → IN ('active', 'parked', 'retired')。

🔑 **读侧零改动是刻意的**:全仓读方一律写 `status = 'active'`(现查 7 处:
`active_directions._SQL_*` / `direction_ignition` / `direction_snapshot` /
`event_sentinel` / `evidence_pack_render`),**没有任何一处写 `<> 'retired'`**
⇒ 加一个第三态,点火榜 / 候选面 / 事件哨兵 / 证据包**自动排除 `parked`**,不需要改它们。
(`query_active_directions(include_retired=True)` 会连 `parked` 一起返 —— 那一档的语义
本就是「全部,含非 active」,周日正研排序时正需要看见被 park 的那些。)

`retired_at` 也不用改:写口是 `CASE WHEN status = 'retired' THEN NOW() ELSE NULL`
⇒ `parked` 落 NULL,与「没退役」一致。

`idx_active_directions_status` 部分索引条件是 `status = 'active'`,`parked` 行不进索引 —— 正确。

## 部署顺序(铁律 35 ②)

① `alembic upgrade head`(生产库)→ ② Cowork 重启(`record_active_direction` 的
`STATUS_VALUES` 加 'parked' 才生效)。① 未做时写 'parked' 会被 DB CHECK 拒,
Python 层 `STATUS_VALUES` 校验会先抛清晰 ValueError,不会写出半条。
"""

from __future__ import annotations

from alembic import op

revision = "0227"
down_revision = "0226"
branch_labels = None
depends_on = None

_OLD = "status IN ('active', 'retired')"
_NEW = "status IN ('active', 'parked', 'retired')"


def upgrade() -> None:
    op.drop_constraint("ck_active_directions_status", "active_directions", type_="check")
    op.create_check_constraint("ck_active_directions_status", "active_directions", _NEW)


def downgrade() -> None:
    # 可逆:先把 parked 行退回 active 再收窄(否则 CHECK 建不起来)。
    # 🔴 **回 active 而不是 retired** —— parked 的语义是「论点没死,只是排不进前 10」,
    #    降级时并没有任何硬判据说它该退役;回滚把它判死会造出一批假退役。
    #    代价是回滚后可能短暂超编 >10,那是排序截断制下本来就允许的状态(下个周日结算)。
    op.execute("UPDATE active_directions SET status = 'active' WHERE status = 'parked'")
    op.drop_constraint("ck_active_directions_status", "active_directions", type_="check")
    op.create_check_constraint("ck_active_directions_status", "active_directions", _OLD)
