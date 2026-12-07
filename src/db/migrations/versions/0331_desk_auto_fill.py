"""0331 · expand:执行官直接成交期(2026-11-11 用户拍板 · DEC-332 · 施工单 §5.1 / §5.4 / §5.5)

依据:`docs/audits/PLAN-2026-11-09-chain-construction.md` §5。

| 表 / 列 | 约定 | 写方 | 读方 |
|---|---|---|---|
| `desk_directives.fill_status` | 5.1 · `resting` 挂单中 / `filled` 已成交 / `expired_unfilled` 当日未成交 / `withdrawn` 执行官撤回 · NULL = 本迁移前的旧指令 | `src/db/desk_fill.py`(即时成交 · `desk_auto_fill` 每分钟挂单扫 · 15:00 后过期)· `src/db/execution_book.py`(任何一条成交记账路径落到指令决策上都标 filled)· `desk_act.withdraw_directive` | `query_battle_plan` 指令账 · 作战台事件流 · 当日挂单未成交汇总 · 三段账 / 自评 |
| `desk_directives.filled_at` / `fill_price` / `fill_source` | 5.1 · 成交时刻 / 成交价(那一刻的现价 · 在限价以内)/ 来源 `auto` 机器按行情记 · `user_report` 人工回报(应急更正 · 将来券商回报) | 同上 | 同上 |
| `desk_directives.fill_detail` | 最近一次核价读数 {reason, price_now, limit, phase, at}(挂着的原因:未到价 / 封死 / 停牌 / T+1 · 卡面与汇总印) | `src/db/desk_fill.py` | 同上 |
| `desk_directives.fill_status_at` | 成交状态最近一次**变化**的时刻(作战台事件流游标 · DIRECTIVE_FILLED / DIRECTIVE_RESTING 每次变化报一行) | 同上 | `scripts/desk/desk_events.py` |
| `desk_directives.basis_kind` CHECK 加 `user_insist` | 5.4 · 用户在作战台坚持而执行官有不同意见 ⇒ 照办(`basis_readings` 必带 `user_words` + `desk_view`)· 快核底线照拦 | `record_decision` 作战台路径 | 段 C / 自评「用户坚持」组 |
| `desk_arrival_pending.leg_kind` CHECK 加 `protect` | 5.2 · 保护性卖出腿(止损 · 证伪 · 写死卖出档 · 14:48 尾盘腿)也先交执行官 ⇒ 待判行要能落 `protect`(0292 只收 entry / realize) | `arrival_router.defer_card` | 作战台事件流 · 超时扫描 · 自评「缺席 / 超时」组 |
| `decision_winrate_strata.data_era` CHECK 加 `auto_fill` | 5.5 · 纪元第四段:庭日 ≥ 2026-11-11(= 11-11 夜庭 → 11-12 盘中 · 第一个直接成交交易日 · `src/core/exec_era.py`)· `post_0917` 止于庭日 2026-11-10 · 段与段不相加 | `src/fetch/winrate_strata.py` | `query_winrate_strata` |

🔴 铁律 33:`desk_directives` 有视图 `v_desk_directive_ledger`(0330 定义)⇒ 同一迁移 DROP + CREATE,末尾追加五个新列(列序 / 列型不动)。
`decision_winrate_strata` 无视图依赖。expand-only(铁律 35):只加列 · 只放宽 CHECK(新值是超集)· 不动旧列;downgrade 逆序还原。
部署顺序:代码与本迁移同一原子部署单元(迁移 → current = heads → scheduler 重启 → 桌面应用完全重启);
代码先上而迁移未跑 ⇒ 写 fill_* 列 UndefinedColumn —— `desk_fill` 的写入包了保存点,失败只记一行 warning,不拖垮指令落库。

Revision ID: 0331
Revises: 0330
"""

from __future__ import annotations

from alembic import op

revision = "0331"
down_revision = "0330"
branch_labels = None
depends_on = None

#: 与 `src/db/desk_fill.FILL_STATUSES` / `FILL_SOURCES` 同一份(测试钉相等)
_FILL_STATUSES = ("resting", "filled", "expired_unfilled", "withdrawn")
_FILL_SOURCES = ("auto", "user_report")
_BASIS_KINDS_OLD = ("hard_clause", "discretion", "reading_shift")
_BASIS_KINDS = (*_BASIS_KINDS_OLD, "user_insist")
_LEG_KINDS_OLD = ("entry", "realize")
_LEG_KINDS = (*_LEG_KINDS_OLD, "protect")
_ERAS_OLD = ("all", "pre_0917", "post_0917")
_ERAS = (*_ERAS_OLD, "auto_fill")


def _in(vals: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in vals) + ")"


#: 0330 的定义(downgrade 还原 · 逐字)
_LEDGER_VIEW_SQL_0330 = """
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
             AND COALESCE(x->>'executed_at', x->>'recorded_at') IS NOT NULL)
       ) AS first_fill_at,
       dd.initiative_kind, dd.price_trace, dd.rotation_of
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""

#: 本迁移:末尾追加五列(成交状态 · 时刻 · 价 · 来源 · 最近核价读数)
_LEDGER_VIEW_SQL = """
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
             AND COALESCE(x->>'executed_at', x->>'recorded_at') IS NOT NULL)
       ) AS first_fill_at,
       dd.initiative_kind, dd.price_trace, dd.rotation_of,
       dd.fill_status, dd.filled_at, dd.fill_price, dd.fill_source, dd.fill_detail
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""

_COL_COMMENTS = {
    "fill_status": (
        "DEC-332 · 执行官直接成交期指令成交状态:resting 挂单中(未到价 / 封死 / 停牌 / T+1 不够)/ filled 已成交 / "
        "expired_unfilled 当日 15:00 后未成交(指令当日有效)/ withdrawn 执行官撤回 · NULL = 0331 前的旧指令 · "
        "写方 src/db/desk_fill.py + src/db/execution_book.py + desk_act.withdraw_directive"
    ),
    "filled_at": "DEC-332 · 成交时刻(机器核到可成交那一拍 · 或人工回报的成交时刻)",
    "fill_price": "DEC-332 · 成交价(那一刻的现价 · 在限价以内 · 不做滑点模拟 · 费用照现有记账路径)",
    "fill_source": "DEC-332 · 成交来源:auto 机器按行情记(指令即成交)· user_report 人工回报(应急更正 · 将来券商回报)",
    "fill_detail": (
        "DEC-332 · 最近一次核价读数 {reason, price_now, limit, phase, at}(挂着的原因 · 卡面与当日挂单未成交汇总印)"
    ),
    "fill_status_at": "DEC-332 · 成交状态最近一次变化的时刻(作战台事件流 DIRECTIVE_FILLED / DIRECTIVE_RESTING 的游标)",
}


def upgrade() -> None:
    op.execute(
        "ALTER TABLE desk_directives "
        "ADD COLUMN IF NOT EXISTS fill_status text, "
        "ADD COLUMN IF NOT EXISTS filled_at timestamptz, "
        "ADD COLUMN IF NOT EXISTS fill_price numeric, "
        "ADD COLUMN IF NOT EXISTS fill_source text, "
        "ADD COLUMN IF NOT EXISTS fill_detail jsonb, "
        "ADD COLUMN IF NOT EXISTS fill_status_at timestamptz"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_fill_status"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_fill_status "
        f"CHECK (fill_status IS NULL OR fill_status IN {_in(_FILL_STATUSES)})"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_fill_source"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_fill_source "
        f"CHECK (fill_source IS NULL OR fill_source IN {_in(_FILL_SOURCES)})"
    )
    for col, text in _COL_COMMENTS.items():
        assert "'" not in text
        op.execute(f"COMMENT ON COLUMN desk_directives.{col} IS '{text}'")
    # 挂单扫只看当日在途 ⇒ 部分索引
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_desk_directives_resting ON desk_directives (trade_date) "
        "WHERE fill_status IS NULL OR fill_status = 'resting'"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_desk_directives_fill_status_at ON desk_directives (fill_status_at)"
    )
    # 5.4 · basis_kind 加 user_insist(超集 · expand 安全)
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_basis_kind"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_basis_kind "
        f"CHECK (basis_kind IS NULL OR basis_kind IN {_in(_BASIS_KINDS)})"
    )
    # 5.2 · 待判行收 protect(超集 · 0292 内联 CHECK 的自动名)
    op.execute(
        "ALTER TABLE desk_arrival_pending DROP CONSTRAINT IF EXISTS desk_arrival_pending_leg_kind_check"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending DROP CONSTRAINT IF EXISTS ck_desk_arrival_pending_leg_kind"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending ADD CONSTRAINT ck_desk_arrival_pending_leg_kind "
        f"CHECK (leg_kind IN {_in(_LEG_KINDS)})"
    )
    # 5.5 · 纪元第四段 auto_fill(超集)
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_data_era"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_data_era "
        f"CHECK (data_era IN {_in(_ERAS)})"
    )
    # 铁律 33 · 视图带上新列
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_LEDGER_VIEW_SQL)
    op.execute(
        "COMMENT ON VIEW v_desk_directive_ledger IS "
        "'作战台指令账 · first_fill_at = 另起成交行与指令自身成交取早的那个(0330)· 末尾五列 = 直接成交期的成交状态(0331 · DEC-332)'"
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_LEDGER_VIEW_SQL_0330)
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_data_era"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_data_era "
        f"CHECK (data_era IN {_in(_ERAS_OLD)}) NOT VALID"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending DROP CONSTRAINT IF EXISTS ck_desk_arrival_pending_leg_kind"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending ADD CONSTRAINT desk_arrival_pending_leg_kind_check "
        f"CHECK (leg_kind IN {_in(_LEG_KINDS_OLD)}) NOT VALID"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_basis_kind"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_basis_kind "
        f"CHECK (basis_kind IS NULL OR basis_kind IN {_in(_BASIS_KINDS_OLD)}) NOT VALID"
    )
    op.execute("DROP INDEX IF EXISTS ix_desk_directives_fill_status_at")
    op.execute("DROP INDEX IF EXISTS ix_desk_directives_resting")
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_fill_source"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_fill_status"
    )
    for c in (
        "fill_status_at",
        "fill_detail",
        "fill_source",
        "fill_price",
        "filled_at",
        "fill_status",
    ):
        op.execute(f"ALTER TABLE desk_directives DROP COLUMN IF EXISTS {c}")
