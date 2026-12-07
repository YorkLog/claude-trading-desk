"""常量遥测 · `status` 加 `track1_only` —— 把「测了不算数」从「没测」里分出来(2026-08-16)

## 真病:观测机制自己得了它要治的那个病

`constants_job.judge()` 第一行就是「轨2 无观测 → `no_probe`」—— **轨1 的结果一次都没被读**。
真核 @2026-08-16:27 条在册里 **20 条轨1 已经算出观测**(`observed_json` 非空),
却因为轨2 没埋点(全仓 `const_probe` 调用点只有 3 处)一律显示 `no_probe`。

而 `no_probe` 的语义是「**没测**」⇒ 读的人得到的结论是「27 个判断常量没有一个被验证过」,
真相是「20 个测了,但状态机不认」。

🔑 这正是 `DESIGN-2026-08-17` 点名的那族病(**系统如实记下了「这个数不可信」,
而没有任何环节因此改变行为**)—— 而这一次得病的是**用来诊断这族病的那套机制本身**。

## 三档必须分开,合并任何两档都会丢掉「下一步该做什么」

| status | 含义 | 下一步 |
|---|---|---|
| `no_probe` | 两轨都没有 | 去写 `distribution_sql` |
| `track1_only` | 轨1 有观测、轨2 没埋点 | 去埋 `const_probe` |
| `unknown` | 轨2 埋了但样本不足(n<20) | **等**样本攒够 |

⚠️ 尤其不能把 `track1_only` 并进 `unknown`:那一档说的是「探针跑了但样本不足」,
与「轨1 有数、轨2 没埋点」是两回事;混成一档就再也分不清该去补样本还是该去埋探针。

## 同批:轨1 可以单独定论的那一类

`kind=limit/quota/window` 且轨1 算的是窗口内实测最大值时,`MAX(观测) > 上限` 是**算术**——
数据里确实存在超过上限的个体,那就一定被截过,再多探针也不改变结论。
这类直接判 `saturated`,不再等轨2。真核两条:
`daily_basic.SERIES_MAX_ROWS=180` vs MAX **240**;`event_sentinel.PER_SOURCE_QUOTA=60` vs MAX **109**。

⚠️ 纯 CHECK 约束替换 · 无 view 依赖(已核 pg_views)· 不改任何常量的**值**
(用户 2026-08-16:「权重和阈值的修复一定要对现在最新的系统设计有帮助再修复,
有负反馈或者不一致的要慎重决定」⇒ 本批只动**观测面**,一个数值都不动)。
"""

from __future__ import annotations

from alembic import op

revision = "0148"
down_revision = "0147"
branch_labels = None
depends_on = None

_STATUSES = (
    "ok",
    "saturated",
    "never_hit",
    "always_hit",
    "drifted",
    "unknown",
    "no_probe",
    "track1_only",  # ⭐ 本次新增
)
_OLD = tuple(s for s in _STATUSES if s != "track1_only")


def _rewrite(vals: tuple[str, ...]) -> None:
    joined = ", ".join(f"'{v}'" for v in vals)
    op.execute("ALTER TABLE constant_registry DROP CONSTRAINT IF EXISTS ck_creg_status")
    op.execute(
        f"ALTER TABLE constant_registry ADD CONSTRAINT ck_creg_status CHECK (status IN ({joined}))"
    )


def upgrade() -> None:
    _rewrite(_STATUSES)


def downgrade() -> None:
    # track1_only 退回 no_probe:那是它在旧语义下的归属(轨2 确实没观测)
    op.execute("UPDATE constant_registry SET status='no_probe' WHERE status='track1_only'")
    _rewrite(_OLD)
