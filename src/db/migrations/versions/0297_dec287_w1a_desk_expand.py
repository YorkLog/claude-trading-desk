"""0297 · DEC-287 W1-A 作战台 expand(2026-10-14 · 纯 expand · 铁律 35 · 不 contract)

## 改什么(每条对应工单 W1-A 的一步 · 拍板 DEC-287 §1 D / H 表)

| 步 | 表 | 变更 |
|---|---|---|
| A.2 D-5 两段窗 | `desk_arrival_pending` | 加列 `watch_until timestamptz`(执行官裁「看 N 分钟」的到期时刻 · N ≤ `arrival_router.WATCH_MAX_MIN`)· `verdict` CHECK 加值 `watch` |
| A.9 ③ 看窗状态(用户 2026-10-14 拍板)| `desk_arrival_pending` | `status` CHECK 加值 `watching`(裁 watch ⇒ awaiting_ai → watching;到期未裁 ⇒ 直推原卡一次 ⇒ timeout_pushed;裁 abandon / 买 / 卖 ⇒ ai_resolved)· 开放行部分索引改 `status IN ('awaiting_ai','watching')`;`verdict='wait'` 旧行不动(CHECK 保留 wait 值只为历史行)|
| A.4 D-1 写口 | `desk_directives` | 加列 `basis_kind text`(hard_clause / discretion / reading_shift · CHECK)· `basis_readings jsonb`(discretion 四样读数 / reading_shift ≥3 条带时间戳读数 / hard_clause 的机器核条件) |
| A.3 D-2 拆 6 位码 | `desk_directives` | 加列 `user_ack jsonb`(清单外买入的用户对话原话 + 时点 · 取代拍板码)· `desk_offlist_proposals` **停写不删**(90 天后另批 contract) |
| A.7 D-8 轻记账 | `desk_directives` | 加列 `timing_only boolean NOT NULL DEFAULT false`(「认同方向、不认同时点」· `directive_response(timing_only=true)`)|
| A.11-8 M-6(W0 定)| `desk_directives` | 加列 `response_scope text NOT NULL DEFAULT 'this_directive'` CHECK (this_directive / all_reduce_today):用户否决的范围 —— `all_reduce_today` = 当日同仓全部减仓 / 卖出都不要(H-3 据此拦同仓后续 reduce / sell;stop 机器核 / falsification / reading_shift 除外)|

铁律 33:`desk_directives` 有视图 `v_desk_directive_ledger`(0292 建 · 列名显式列出)⇒ 同一迁移内 DROP + CREATE 把新列带进去;
`desk_arrival_pending` 无视图依赖(2026-10-14 测试库 pg_depend 现查)。

部署顺序:代码先上而本迁移未跑 ⇒ 写口对新列的 INSERT 会 UndefinedColumn —— **本迁移与 W1-A 代码是同一个原子部署单元**
(铁律 35:迁移 → 核 current = heads → 桌面应用完全重启);存量行三列默认 NULL / false 即对。

Revision ID: 0297
Revises: 0296
Create Date: 2026-10-14
"""

from __future__ import annotations

from alembic import op

revision = "0297"
down_revision = "0296"
branch_labels = None
depends_on = None

_VERDICTS = "('buy','sell','wait','abandon','hold','watch')"  # wait 已退役(写口拒收)· 值留给历史行
_VERDICTS_OLD = "('buy','sell','wait','abandon','hold')"
_STATUSES = "('awaiting_ai','watching','ai_resolved','timeout_pushed','expired')"
_STATUSES_OLD = "('awaiting_ai','ai_resolved','timeout_pushed','expired')"
_BASIS_KINDS = "('hard_clause','discretion','reading_shift')"

_LEDGER_VIEW_SQL = """
CREATE VIEW v_desk_directive_ledger AS
SELECT dd.decision_id, dd.trade_date, dd.task_id, dd.code, dd.action, dd.playbook_ref,
       dd.parent_decision_id, dd.arrival_id, dd.offlist, dd.quick_check, dd.card_sent_at,
       dd.user_response, dd.responded_at, dd.response_note,
       dd.basis_kind, dd.basis_readings, dd.user_ack, dd.timing_only, dd.response_scope,
       d.target_position_pct, d.reasons, d.created_at AS decided_at,
       (SELECT min(f.created_at) FROM decisions f
         WHERE f.stock_code = dd.code AND f.decision_class = 'execution'
           AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at
           AND f.created_at::date = dd.trade_date) AS first_fill_at
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""

_LEDGER_VIEW_SQL_OLD = """
CREATE VIEW v_desk_directive_ledger AS
SELECT dd.decision_id, dd.trade_date, dd.task_id, dd.code, dd.action, dd.playbook_ref,
       dd.parent_decision_id, dd.arrival_id, dd.offlist, dd.quick_check, dd.card_sent_at,
       dd.user_response, dd.responded_at, dd.response_note,
       d.target_position_pct, d.reasons, d.created_at AS decided_at,
       (SELECT min(f.created_at) FROM decisions f
         WHERE f.stock_code = dd.code AND f.decision_class = 'execution'
           AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at
           AND f.created_at::date = dd.trade_date) AS first_fill_at
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""


def upgrade() -> None:
    # ── A.2 · D-5 两段窗 ──────────────────────────────────────────────
    op.execute("ALTER TABLE desk_arrival_pending ADD COLUMN IF NOT EXISTS watch_until timestamptz")
    op.execute(
        "COMMENT ON COLUMN desk_arrival_pending.watch_until IS "
        "'DEC-287 D-5 · 执行官裁「看 N 分钟」(verdict=watch · N ≤ 5;放弃条款带 HH:MM 未到点可看到该时点 ≤ 60 · A.11-5)的到期时刻 = deadline_at;"
        "期间 status = watching(A.9 ③)、腿不消耗;到期仍无裁定 ⇒ 15 秒扫描直推原执行卡一次 ⇒ timeout_pushed · 每次到价只许看一次'"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending DROP CONSTRAINT IF EXISTS desk_arrival_pending_verdict_check"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending ADD CONSTRAINT desk_arrival_pending_verdict_check "
        f"CHECK (verdict IN {_VERDICTS})"
    )
    # ── A.9 ③ · 看窗状态 watching ────────────────────────────────────
    op.execute(
        "ALTER TABLE desk_arrival_pending DROP CONSTRAINT IF EXISTS desk_arrival_pending_status_check"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending ADD CONSTRAINT desk_arrival_pending_status_check "
        f"CHECK (status IN {_STATUSES})"
    )
    op.execute("DROP INDEX IF EXISTS ix_desk_arrival_pending_open")
    op.execute(
        "CREATE INDEX ix_desk_arrival_pending_open ON desk_arrival_pending (status, deadline_at) "
        "WHERE status IN ('awaiting_ai','watching')"
    )
    op.execute(
        "COMMENT ON COLUMN desk_arrival_pending.status IS "
        "'awaiting_ai 待执行官裁(90 秒第一段)/ watching 看窗中(裁 watch · 到 watch_until · DEC-287 D-5 · A.9)/ ai_resolved 已裁 / "
        "timeout_pushed 到期原卡已直推一次(90 秒或看窗到期 · 执行官仍可补判)/ expired'"
    )
    # ── A.3 / A.4 / A.7 · 指令账新列 ───────────────────────────────────
    op.execute("ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS basis_kind text")
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_basis_kind"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_basis_kind "
        f"CHECK (basis_kind IS NULL OR basis_kind IN {_BASIS_KINDS})"
    )
    op.execute(
        "COMMENT ON COLUMN desk_directives.basis_kind IS "
        "'DEC-287 D-1 · 指令依据类:hard_clause(剧本硬条款 · 止损 / 证伪机器核条件语言、时间止损 / 放弃线只核引了哪条 · L-3)/ "
        "discretion(执行官裁量 · 必带四样读数)/ reading_shift(剧本外持仓卖出 · ≥3 条带时间戳读数 · 只许卖减)· 写方 record_decision 作战台路径 · "
        "段 C 当晚按它逐条打分 · NULL = 本迁移前的旧指令'"
    )
    op.execute("ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS basis_readings jsonb")
    op.execute(
        "COMMENT ON COLUMN desk_directives.basis_readings IS "
        "'DEC-287 D-1 · 随 basis_kind 的读数:discretion ⇒ {tape_absorb, big_order_dir, sector_strength, order_book} 各一句;"
        'reading_shift ⇒ ["HH:MM 读数", …] ≥3 条;hard_clause(stop / falsification)⇒ {op, value, observed, at} 机器核条件\''
    )
    op.execute("ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS user_ack jsonb")
    op.execute(
        "COMMENT ON COLUMN desk_directives.user_ack IS "
        "'DEC-287 D-2 · 清单外买入(reason_class=offlist_approved)的用户对话拍板凭据 {quote: 原话 ≥6 字, at: HH:MM} · "
        "取代 6 位拍板码(desk_offlist_proposals 停写不删)· 没有这一格 = 没拍板'"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS timing_only boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "COMMENT ON COLUMN desk_directives.timing_only IS "
        "'DEC-287 D-8 · 用户回应(略)的轻记账(directive_response(timing_only=true) · response_note 写一句原话 + 条件)· "
        "段 C 与持仓法庭可读 · 不开 DEC-236 正式分歧'"
    )
    # ── A.11-8 M-6 · 否决范围 ──────────────────────────────────────────
    op.execute(
        "ALTER TABLE desk_directives ADD COLUMN IF NOT EXISTS response_scope text NOT NULL DEFAULT 'this_directive'"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_response_scope"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_response_scope "
        "CHECK (response_scope IN ('this_directive','all_reduce_today'))"
    )
    op.execute(
        "COMMENT ON COLUMN desk_directives.response_scope IS "
        "'A.11-8 M-6(W0 定)· 用户否决的范围:this_directive 只否这一条 / all_reduce_today 当日同仓全部减仓 · 卖出都不要"
        "(H-3 据此拦同仓后续 reduce / sell;stop 机器核成立 / falsification / reading_shift 新读数除外)· directive_response(scope=…)写'"
    )
    # ── 铁律 33 · 视图带上新列 ─────────────────────────────────────────
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_LEDGER_VIEW_SQL)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_LEDGER_VIEW_SQL_OLD)
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_response_scope"
    )
    op.execute("ALTER TABLE desk_directives DROP COLUMN IF EXISTS response_scope")
    op.execute("ALTER TABLE desk_directives DROP COLUMN IF EXISTS timing_only")
    op.execute("ALTER TABLE desk_directives DROP COLUMN IF EXISTS user_ack")
    op.execute("ALTER TABLE desk_directives DROP COLUMN IF EXISTS basis_readings")
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_basis_kind"
    )
    op.execute("ALTER TABLE desk_directives DROP COLUMN IF EXISTS basis_kind")
    # ⚠️ 退回旧 CHECK 前须无 verdict='watch' / status='watching' 行(有就先清 —— 那是正确行为,不是缺陷)
    op.execute("DROP INDEX IF EXISTS ix_desk_arrival_pending_open")
    op.execute(
        "CREATE INDEX ix_desk_arrival_pending_open ON desk_arrival_pending (status, deadline_at) "
        "WHERE status = 'awaiting_ai'"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending DROP CONSTRAINT IF EXISTS desk_arrival_pending_status_check"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending ADD CONSTRAINT desk_arrival_pending_status_check "
        f"CHECK (status IN {_STATUSES_OLD})"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending DROP CONSTRAINT IF EXISTS desk_arrival_pending_verdict_check"
    )
    op.execute(
        "ALTER TABLE desk_arrival_pending ADD CONSTRAINT desk_arrival_pending_verdict_check "
        f"CHECK (verdict IN {_VERDICTS_OLD})"
    )
    op.execute("ALTER TABLE desk_arrival_pending DROP COLUMN IF EXISTS watch_until")
