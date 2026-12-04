"""0336 · expand:`desk_directives.fill_status` 加第五个值 `voided`(成交已冲正)+ 指令账视图 first_fill_at 不认被冲正的成交(2026-11-11)

## 病(B1 合入后评审 · 落在台账 #1133 / #1126 的冲正路径上)

0331 起作战台指令有成交状态(`resting / filled / expired_unfilled / withdrawn`)。`void_execution` 冲正一笔**指令自身的成交**后
不回写这几列 ⇒ 指令账(`query_battle_plan`)· 面板 · 段 C · 自评 · 运维日报里那张指令仍显示「已成交」;
`v_desk_directive_ledger.first_fill_at` 也照认那条被冲正的 `dec128_execution`(它只看 `actually_executed`,冲正不清这一列)。

## 为什么是新值 `voided` 而不是 `withdrawn`

`withdrawn` = **执行官撤回一张没成交的单**(`desk_act.withdraw_directive` · 自评「撤回指令」组按它记「撤得对不对」· 段 C 复盘「发得对 · 撤得对」)——
那是一条判断。冲正是**记账更正**:这笔成交录错了(股数 / 价)、或根本没成交(录错票),常常紧跟同一决策重报。并进 `withdrawn`
会把记账更正算成执行官的撤单判断(污染撤回组的记分),也让「重报后回到 filled」读起来像「撤回又成交」。⇒ 单列一个终态。
`voided` 不在在途集合(`desk_fill.INFLIGHT_STATUSES` = NULL / resting)⇒ 挂单扫 / 15:00 过期 / 当日未成交汇总都不再碰它;
同一决策重报(`record_execution` → `execution_book.mark_directive_filled`)照旧把它写回 `filled`,`fill_detail` 里的冲正留痕保留。

## 改什么

| 对象 | 改动 |
|---|---|
| `ck_desk_directives_fill_status` | 值集 = 0331 的四个 + `voided`(只放宽 · 超集)|
| `v_desk_directive_ledger` | `first_fill_at` 的指令自身成交那一支加 `x->>'voided_at' IS NULL`(被冲正的执行条目不算成交)· 列序 / 类型不变 · DROP + CREATE(铁律 33)|

写方 `src/db/desk_fill.mark_fill_voided`(`void_execution` 同事务调 · 列 / 值缺 ⇒ 保存点回滚、退回 `withdrawn` 并在 `fill_detail` 标 `voided`)。
expand-only(铁律 35)· downgrade:先把 `voided` 行改回 `withdrawn`(值集收窄前)再还原 0331 的 CHECK 与视图。

Revision ID: 0336
Revises: 0333
Create Date: 2026-11-11
"""

from __future__ import annotations

from alembic import op

revision = "0336"
down_revision = "0333"
branch_labels = None
depends_on = None

#: 0331 的值集(downgrade 还原)
_FILL_STATUSES_OLD = ("resting", "filled", "expired_unfilled", "withdrawn")
#: 与 `src/db/desk_fill.FILL_STATUSES` 同一份(测试钉相等)
_FILL_STATUSES = (*_FILL_STATUSES_OLD, "voided")


def _in(vals: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in vals) + ")"


def _view_sql(*, skip_voided: bool) -> str:
    voided = " AND x->>'voided_at' IS NULL" if skip_voided else ""
    return f"""
CREATE VIEW v_desk_directive_ledger AS
SELECT dd.decision_id, dd.trade_date, dd.task_id, dd.code, dd.action, dd.playbook_ref,
       dd.parent_decision_id, dd.arrival_id, dd.offlist, dd.quick_check, dd.card_sent_at,
       dd.user_response, dd.responded_at, dd.response_note,
       dd.basis_kind, dd.basis_readings, dd.user_ack, dd.timing_only, dd.response_scope,
       d.target_position_pct, d.reasons, d.created_at AS decided_at,
       LEAST(
         (SELECT min(f.created_at) FROM decisions f
           WHERE f.stock_code = dd.code AND f.decision_class = 'execution'
             AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at
             AND f.created_at::date = dd.trade_date),
         (SELECT min(COALESCE(x->>'executed_at', x->>'recorded_at')::timestamptz)
            FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) x
           WHERE d.actually_executed IS TRUE AND x->>'audit' = 'dec128_execution'
             AND COALESCE(x->>'executed_at', x->>'recorded_at') IS NOT NULL{voided})
       ) AS first_fill_at,
       dd.initiative_kind, dd.price_trace, dd.rotation_of,
       dd.fill_status, dd.filled_at, dd.fill_price, dd.fill_source, dd.fill_detail
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""


def _check(vals: tuple[str, ...]) -> None:
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_fill_status"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_fill_status "
        f"CHECK (fill_status IS NULL OR fill_status IN {_in(vals)})"
    )


def upgrade() -> None:
    _check(_FILL_STATUSES)
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_view_sql(skip_voided=True))
    op.execute(
        "COMMENT ON COLUMN desk_directives.fill_status IS "
        "'DEC-332 · 执行官直接成交期指令成交状态 · resting 挂单中 / filled 已成交 / expired_unfilled 当日 15 点后未成交 / "
        "withdrawn 执行官撤回 / voided 成交已冲正(void_execution · 记账更正 · 同一决策重报后回到 filled)· NULL = 0331 前的旧指令'"
    )


def downgrade() -> None:
    op.execute("UPDATE desk_directives SET fill_status = 'withdrawn' WHERE fill_status = 'voided'")
    _check(_FILL_STATUSES_OLD)
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_view_sql(skip_voided=False))
