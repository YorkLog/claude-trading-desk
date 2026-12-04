"""0210 · kill 腿幂等键第 5 维:`ck_trigger_ledger_leg` 放行 `kill_<n>`(pending_work #326 · PLAN 2.5 补遗 · 纯 expand)

## 病(W1-B 1.8 现查 · 2026-09-02 · `pending_work #326`)

`uq_trigger_ledger_armed_identity` = `(code, armed_by, trigger_type, arm_side, COALESCE(leg,'')) WHERE status='armed'`。
`kill_materialize` 产的腿 **leg 恒 NULL、arm_side 恒 sell** ⇒ 同一只票两条同向 kill 条款(如两条「跌破」)撞同一把钥匙,
后写的原地覆写先写的:**台账只剩一条而 thesis 里有两条**。现查三只持仓无一命中(XXXXXX below×1 / XXXXXX below+above /
XXXXXX above×1)= 潜伏态;W1-B 已做诚实降级(`_detect_key_collisions` 每轮点名 + `kill_key_collision_failed` 软失败)。

## 治法:把条款序号编进 `leg`,不动索引

两条路:① 改唯一索引加一维 —— `_arm_one` 的 `ON CONFLICT (...)` 目标必须**同一时刻**跟着改,否则 PG 报
「no unique or exclusion constraint matching」⇒ 不是纯 expand,迁移与代码部署要原子(铁律 35 的错位窗);
② **只放宽 CHECK**:`leg` 本就是幂等键第 5 维(0156 起 `COALESCE(leg,'')`),让 kill 腿的第二条起写 `kill_2` / `kill_3`
⇒ 键自然分开,索引 / 读方一个字不动。选 ②。
🔴 **订正(W2-B 现查 · 2026-09-02)**:本 docstring 首版写「`_arm_one` 透传已存在」—— `_arm_one` 有 `leg` 形参,
但 `arm_from_jsonb`(kill 腿走的入口)**没有**把 `trig['leg']` 透传给它;W2-B 补了那一行(纯 additive,
配「没那一格会红」的守卫)。另:`replace_for_armer` 退役判据按 `type|side` 不看 leg ⇒ thesis 撤掉第二条条款后
`kill_2` 会成幽灵腿,W2-B 在 `kill_materialize._retire_stale_kill_legs` 加 armer 自扫(不动 NULL 行)。

读方核过(2026-09-02 grep `src/`):没有任何读方拿「leg IS NULL」当 kill 腿判别(kill 腿靠 `armed_by='kill_materialize'`);
`close_trigger._TAIL_WINDOW_LEG_KINDS` / auction 已知键都是白名单成员检查,`kill_n` 天然落在外面 = 与 NULL 同一处理。

## 口径(W2-B 在 `kill_materialize.plan_kill_legs` 落地)

- 同 `(code, trigger_type, arm_side)` 的**第一条**条款 `leg` 仍留 NULL —— 现役 #1616/#1617/#1618 的幂等身份不变,
  1.8 的关账判据「kill armed 腿 id 连续 5 日不变」不被本迁移打破;
- 第二条起按 thesis `kill_conditions` 顺序写 `kill_2` / `kill_3` …(正则 `^kill_[1-9][0-9]*$`,`kill_1` 留给将来若要统一编号);
- `_detect_key_collisions` 改成只报「编号后仍撞」的情况。

## 性质

纯 expand(铁律 35):只放宽 CHECK,既有行不动。downgrade 把 `kill_*` 行的 `leg` 清回 NULL 后再收 CHECK ——
**若同票同向有 ≥2 条 armed kill 腿,清回 NULL 会撞唯一索引当场炸**,那是准确信号:回滚前先处置多余的腿,不许静默合并。
`trigger_ledger` 无视图引用(2026-09-02 现查 `pg_views` 零命中)。

施工序列:PLAN-2026-09-02 2.5 补遗(总控 · `pending_work #326`)· 代码侧归 W2-B(`kill_materialize.py` 在其文件集)。
"""

from __future__ import annotations

from alembic import op

revision = "0210"
down_revision = "0209"
branch_labels = None
depends_on = None

_CK = "ck_trigger_ledger_leg"

# 生产 2026-09-02 现查 `pg_get_constraintdef('ck_trigger_ledger_leg')` 的十值(0156 之后的形态)
_LEG_KINDS = (
    "auction_entry",
    "pullback_entry",
    "tail_entry",
    "tail_exit",
    "overnight_stop",
    "intraday_stop",
    "conditional_exit",
    "strength_exit",
    "breakout_entry",
    "sweet",
)
_KILL_LEG_RE = r"^kill_[1-9][0-9]*$"


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute(f"ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(
        f"ALTER TABLE trigger_ledger ADD CONSTRAINT {_CK} "
        f"CHECK (leg IS NULL OR leg IN ({_lst(_LEG_KINDS)}) OR leg ~ '{_KILL_LEG_RE}')"
    )
    op.execute(
        "COMMENT ON COLUMN trigger_ledger.leg IS "
        "'plan 腿型(十值枚举)· kill 腿:第一条条款 NULL、第二条起 kill_2/kill_3(幂等键第 5 维 · "
        "同票同向多条 kill 条款不再撞键 · pending_work #326 · 0210 · 2026-09-02)'"
    )


def downgrade() -> None:
    # 清回 NULL 若撞 uq_trigger_ledger_armed_identity 就让它炸(回滚前先处置多余的 kill 腿,不许静默合并)
    op.execute("UPDATE trigger_ledger SET leg = NULL WHERE leg ~ '^kill_'")
    op.execute(f"ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(
        f"ALTER TABLE trigger_ledger ADD CONSTRAINT {_CK} "
        f"CHECK (leg IS NULL OR leg IN ({_lst(_LEG_KINDS)}))"
    )
    op.execute("COMMENT ON COLUMN trigger_ledger.leg IS NULL")
