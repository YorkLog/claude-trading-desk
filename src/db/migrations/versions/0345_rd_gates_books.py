"""0345 · expand:三本账落指令账 · 结构止损口径 · 写口闸拒单留痕表 · 入场类别闭集加六类(整体修复包 A · DEC-341 · 2026-11-26)

## 加了什么

| 对象 | 改动 | 写方 · 读方 |
|---|---|---|
| `desk_directives.book` | 执行官写的哪本账 `trend` 顺势 · `contra` 逆向 · `event` 事件(CHECK)· NULL = 本迁移前的旧指令 / 卖出 | 写 `desk_act.record_directive` · 读 机会账与记分(按账分组)|
| `desk_directives.book_effective` | 机器核过引用之后真正按哪本账过闸(引用核不过 ⇒ `trend`)| 写同上 · 读 快核在途口径 `desk_floors._pending_buys`(挂单成交前重核按它)· 记分 |
| `desk_directives.book_basis` | 他引的依据原样 `{kind, reading? , ref?, evidence?}`(jsonb)+ 机器核对结论住 `price_trace.book` | 写同上 |
| `desk_directives.stop_basis` | 结构止损的口径 `hold_15m`(跌破后 15 分钟没收回 · 缺省)· `close`(收盘在其下)(CHECK · 结构止损不按盘中一碰认)· 只对买入 | 写同上 · 读 成交钩子挂结构止损腿(包 C)|
| `v_desk_directive_ledger` | 末尾加上面四列(铁律 33:给带视图的表加列同迁移刷视图 · 其余列序 / 类型不变 · DROP + CREATE)| — |
| `desk_gate_rejections`(新表)| 作战台两场的指令在快核之前被写口闸拒掉的一行留痕:时刻 · 交易日 · 任务 · 票 · 方向 · 闸的键 · 回执原文 · 依据类 · 是否用户坚持 · 入参摘要 | 写 `src/db/desk_rejections.record_gate_rejection`(独立 autocommit 连接)· 读 `desk_rejections.rejections_of` → `query_battle_plan().rejections` |
| `opportunity_ledger_daily.entry_class` CHECK | 放宽到 21 类(+ `breakout_pullback` · `panic_index_etf` · `panic_resilient_core` · `oversold_reversal` · `seesaw_other_side` · `line_control`)· 与 `opportunity_ledger.ENTRY_CLASSES` 同一份(用例钉)| — |

expand-only(铁律 35:只加列、只建表、只放宽约束)· 幂等(`IF NOT EXISTS`)· downgrade 只删本迁移加的列与表、收回 CHECK(收回前把新六类的行置空)。

🔴 部署顺序:迁移先于新代码生效;旧代码不读新列 / 新表,先迁移不影响它。

Revision ID: 0345
Revises: 0344
Create Date: 2026-11-26
"""

from __future__ import annotations

from alembic import op

revision = "0345"
down_revision = "0344"
branch_labels = None
depends_on = None

#: 三本账(与 `src/core/book_basis.BOOKS` 同一份 · 用例钉)
_BOOKS = ("trend", "contra", "event")
#: 结构止损口径(与 `src/db/desk_act.STOP_BASES` 同一份 · 用例钉)
_STOP_BASES = ("hold_15m", "close")
#: 0341 的十五类(downgrade 还原)
_ENTRY_CLASSES_OLD = (
    "leader_dip",
    "first_board_pullback",
    "weak_to_strong",
    "tail_confirm",
    "reseal",
    "absorb",
    "breakout_midway",
    "launch_second",
    "leader_second_wave",
    "core_trend",
    "catch_up",
    "ice_repair_first",
    "event_first_day",
    "line_basket_etf",
    "first_seal",
)
#: 本迁移加的六类(W0-SPEC §4.0「新入场类别」)
_ENTRY_CLASSES_ADD = (
    "breakout_pullback",
    "panic_index_etf",
    "panic_resilient_core",
    "oversold_reversal",
    "seesaw_other_side",
    "line_control",
)
_ENTRY_CLASSES_NEW = (*_ENTRY_CLASSES_OLD, *_ENTRY_CLASSES_ADD)


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _view_sql(*, with_books: bool) -> str:
    """指令账视图(0336 那一版 + 可选的末尾四列)."""
    tail = ", dd.book, dd.book_effective, dd.book_basis, dd.stop_basis" if with_books else ""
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
             AND COALESCE(x->>'executed_at', x->>'recorded_at') IS NOT NULL AND x->>'voided_at' IS NULL)
       ) AS first_fill_at,
       dd.initiative_kind, dd.price_trace, dd.rotation_of,
       dd.fill_status, dd.filled_at, dd.fill_price, dd.fill_source, dd.fill_detail{tail}
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""


def _entry_check(vals: tuple[str, ...]) -> None:
    op.execute(
        "ALTER TABLE opportunity_ledger_daily DROP CONSTRAINT IF EXISTS opportunity_ledger_daily_entry_class_check"
    )
    op.execute(
        "ALTER TABLE opportunity_ledger_daily ADD CONSTRAINT opportunity_ledger_daily_entry_class_check "
        f"CHECK (entry_class IS NULL OR entry_class IN ({_in(vals)}))"
    )


def upgrade() -> None:
    # ── 指令账四列 ──
    op.execute("ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS book text")
    op.execute("ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS book_effective text")
    op.execute("ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS book_basis jsonb")
    op.execute("ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS stop_basis text")
    for col, vals in (("book", _BOOKS), ("book_effective", _BOOKS), ("stop_basis", _STOP_BASES)):
        op.execute(
            f"ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_{col}"
        )
        op.execute(
            f"ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_{col} "
            f"CHECK ({col} IS NULL OR {col} IN ({_in(vals)}))"
        )
    op.execute(
        "COMMENT ON COLUMN desk_directives.book IS "
        "'DEC-341 · 执行官写的哪本账:trend 顺势 / contra 逆向 / event 事件(basis_readings.book · 用户坚持没写 = trend)· NULL = 0345 前的旧指令或卖出'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_directives.book_effective IS "
        "'DEC-341 · 机器核过 book_basis 之后按哪本账过闸:核过 = book · 核不过 = trend(回执写明「引用没核过 ⇒ 按顺势账过闸」)· 快核在途口径与挂单成交前重核读它'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_directives.book_basis IS "
        "'DEC-341 · 逆向 / 事件账的依据原样:逆向 {kind: panic_grid | drawdown, reading: {key, v, as_of}} · 事件 {kind: hard_fact | catalyst | research_leg | user_hint | line_control, ref, evidence?};核对结论在 price_trace.book'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_directives.stop_basis IS "
        "'DEC-341 · 结构止损(stop_loss_trigger)的口径:hold_15m 跌破后 15 分钟没收回(缺省)/ close 收盘在其下(不收盘中一碰 · 一碰就走的是机器挂的灾难止损)· 只对买入 · 成交钩子挂结构止损腿时读'"
    )
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_view_sql(with_books=True))

    # ── 写口闸拒单留痕表 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS desk_gate_rejections (
            id            bigserial   PRIMARY KEY,
            created_at    timestamptz NOT NULL DEFAULT now(),
            trade_date    date        NOT NULL,
            task_id       text        NOT NULL,
            code          text,
            action        text,
            side          text        CHECK (side IS NULL OR side IN ('buy', 'sell')),
            gate_key      text        NOT NULL,
            receipt       text        NOT NULL,
            basis_kind    text,
            user_insist  boolean     NOT NULL DEFAULT false,
            operation     text,
            args_digest   jsonb       NOT NULL DEFAULT '{}'::jsonb
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_desk_gate_rejections_date ON desk_gate_rejections (trade_date, created_at)"
    )
    op.execute(
        "COMMENT ON TABLE desk_gate_rejections IS "
        "'DEC-341 · gates.rejections_logged · 作战台两场(endgame_plan / endgame_plan_am)的指令在本地快核之前被写口闸拒掉 ⇒ 一行(独立连接提交 · 拒收照旧抛错)· "
        "快核拒与所引读数不符另落 desk_quick_check_rejections · 两张表并进 query_battle_plan().rejections'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_gate_rejections.gate_key IS "
        "'闸的键:有规则键的用规则键(如 redflag.hard_no_bet · desk.buy_five_lines)· 没有的用稳定短名(如 gate17_same_day_repeat)· 判法 desk_rejections.gate_key_of'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_gate_rejections.receipt IS '拒收回执原文(写口回给执行官的那一句 · 截 2,000 字)'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_gate_rejections.args_digest IS "
        "'入参摘要 {price, stop_loss_trigger, quantity_shares, reason_class, book, entry_class, line_key, operation}(不存整份入参)'"
    )

    # ── 入场类别闭集 ──
    _entry_check(_ENTRY_CLASSES_NEW)


def downgrade() -> None:
    op.execute(
        f"UPDATE opportunity_ledger_daily SET entry_class = NULL WHERE entry_class IN ({_in(_ENTRY_CLASSES_ADD)})"
    )
    _entry_check(_ENTRY_CLASSES_OLD)
    op.execute("DROP TABLE IF EXISTS desk_gate_rejections")
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_view_sql(with_books=False))
    for col in ("book", "book_effective", "stop_basis"):
        op.execute(
            f"ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_{col}"
        )
    for col in ("book", "book_effective", "book_basis", "stop_basis"):
        op.execute(f"ALTER TABLE desk_directives DROP COLUMN IF EXISTS {col}")
