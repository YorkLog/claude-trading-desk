"""0207 · DEC-211 expand 段(PLAN-2026-09-02 2.5):预案↔方向链接 · 兑现承诺挂持仓 · 腿重武装计数

## 三张表各加什么(全部 nullable 或带默认 · 既有行一字不动)

| 表 | 列 | 谁写 · 谁读 |
|---|---|---|
| `trade_plans` | `direction_key text` | `record_trade_plan` 建单时从 decision 或当日 `direction_snapshot` 派生,写不出留 NULL 并回执(W2-A 2.4/2.7);存活核 `plan_survival` 读它判 `active_directions.status='retired'` ⇒ `vetoed`(W2-B N)。**无 FK**:`active_directions` 周日大研全表重写(铁律 38②实证),FK 会把预案跟方向表的生命周期绑死 |
| `holdings` | `realize_deadline date` · `realize_window_td int` · `realize_basis text` | 成交回报或 `upsert_holding_thesis` 写(DEC-211 §1.2「兑现承诺挂持仓」);`trade_plans.realize_*` 三列 0/85 从未被写 = 装了没通电的第二份真相 ⇒ B 轮 2.15 contract 掉(**本迁移不动它们**,铁律 35 两段间隔一次重启) |
| `trigger_ledger` | `rearm_count int NOT NULL DEFAULT 0` · `last_fired_on date` | §④ 日终复位:`triggered ∧ 当日无成交 ∧ expiry > today ⇒ 回 armed`(`rearm_count+1` · `last_fired_on`),第 3 次响仍未成交 ⇒ 进庭必办(W2-A 2.6) |

## 性质

纯 expand(铁律 35)。downgrade 对称 drop 三处(`rearm_count` 回滚会丢重武装计数 —— 那是 §④ 的留痕,
回滚前先 `SELECT count(*) FROM trigger_ledger WHERE rearm_count > 0` 看一眼)。

## 视图(铁律 33)· `_DECISIONS_INSERT_COLUMNS`

- **配套 refresh 0 个 view**:2026-09-02 现查 `pg_views` —— `definition ~ '(trade_plans|holdings|trigger_ledger)\\b'`
  **零命中**(`decisions` 三视图只引用 `decisions`)。不是「忘了」,是真的没有。
- `_DECISIONS_INSERT_COLUMNS` **不涉及**:本迁移不动 `decisions`。`test_decisions_view_table_parity` 照守。

## `realize_basis` 的 CHECK 不复制枚举,直接引用 `decisions` 的同名约束

`ck_holdings_realize_basis` 的表达式在迁移时从 `pg_get_constraintdef('ck_decisions_realize_basis')` 读出来照抄
(列名同为 `realize_basis`,表达式逐字可复用)⇒ 三张表(decisions / trade_plans / holdings)的枚举**只有一处真相**
(0176 `_BASES` · DEC-198「不新造词表」),本文件里没有第二份四值列表。找不到那条约束就 raise,不猜。
`tests/integration/test_migration_0207_0208_expand.py::test_holdings_realize_basis_check_mirrors_decisions` 钉住。

施工序列:PLAN-2026-09-02 2.5(总控)· 设计 DEC-211 §1.2 / §1.3 · 拍板 DEC-210 A-1 / A-3。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0207"
down_revision = "0206"
branch_labels = None
depends_on = None


def _fetch_constraint_def(conname: str) -> str:
    """读一条既有 CHECK 的表达式(形如 `CHECK ((...))`)· 找不到就 raise(不许猜枚举)"""
    conn = op.get_bind()
    row = conn.execute(
        sa.text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = :n"),
        {"n": conname},
    ).fetchone()
    if row is None or not row[0]:
        raise RuntimeError(
            f"0207: 找不到约束 {conname} —— realize_basis 枚举的单一真相在 decisions 表上(0176),"
            "没有它就不能给 holdings 建镜像 CHECK;先核 decisions 表再跑本迁移"
        )
    return str(row[0])


def upgrade() -> None:
    # ── trade_plans.direction_key(无 FK · 见 docstring)──
    op.execute("ALTER TABLE trade_plans ADD COLUMN IF NOT EXISTS direction_key text")
    op.execute(
        "COMMENT ON COLUMN trade_plans.direction_key IS "
        "'预案↔主线方向链接(= active_directions.direction_key · 无 FK:方向表周日全表重写)· "
        "建单时从 decision 或当日 direction_snapshot 派生,写不出留 NULL · "
        "存活核按它判 direction retired ⇒ vetoed · DEC-211 §1.3 · PLAN 2.5 · 2026-09-02'"
    )

    # ── holdings.realize_*(兑现承诺挂持仓 · DEC-211 §1.2)──
    op.execute("ALTER TABLE holdings ADD COLUMN IF NOT EXISTS realize_window_td integer")
    op.execute("ALTER TABLE holdings ADD COLUMN IF NOT EXISTS realize_basis text")
    op.execute("ALTER TABLE holdings ADD COLUMN IF NOT EXISTS realize_deadline date")
    basis_check = _fetch_constraint_def("ck_decisions_realize_basis")
    op.execute(f"ALTER TABLE holdings ADD CONSTRAINT ck_holdings_realize_basis {basis_check}")
    op.execute(
        "ALTER TABLE holdings ADD CONSTRAINT ck_holdings_realize_window "
        "CHECK (realize_window_td IS NULL OR realize_window_td >= 1)"
    )
    op.execute(
        "COMMENT ON COLUMN holdings.realize_window_td IS "
        "'兑现窗口(交易日 · 从买入日起算 · 1=次日)· 成交回报或 upsert_holding_thesis 写 · "
        "DEC-211 §1.2 兑现承诺挂持仓 · 2026-09-02'"
    )
    op.execute(
        "COMMENT ON COLUMN holdings.realize_basis IS "
        "'兑现依据(枚举与 decisions.realize_basis 同一约束表达式 · 0176 四类 · 不新造词)· "
        "DEC-211 §1.2 · 2026-09-02'"
    )
    op.execute(
        "COMMENT ON COLUMN holdings.realize_deadline IS "
        "'兑现到期日(= 买入日 + realize_window_td 个交易日 · trading_days 口径)· "
        "到期未兑现 = 兑现失败 ⇒ 必办终态(DEC-210 C-4)· DEC-211 §1.2 · 2026-09-02'"
    )

    # ── trigger_ledger.rearm_count / last_fired_on(§④ 日终复位留痕 · DEC-211 §1.2)──
    op.execute(
        "ALTER TABLE trigger_ledger ADD COLUMN IF NOT EXISTS rearm_count integer NOT NULL DEFAULT 0"
    )
    op.execute("ALTER TABLE trigger_ledger ADD COLUMN IF NOT EXISTS last_fired_on date")
    op.execute(
        "ALTER TABLE trigger_ledger ADD CONSTRAINT ck_trigger_ledger_rearm_count "
        "CHECK (rearm_count >= 0)"
    )
    op.execute(
        "COMMENT ON COLUMN trigger_ledger.rearm_count IS "
        "'日终复位次数(triggered ∧ 当日无成交 ∧ plan 未到期 ⇒ 回 armed 时 +1)· "
        "第 3 次响仍未成交 ⇒ 进庭必办 · DEC-211 §1.2(撤 DEC-187 §④)· 2026-09-02'"
    )
    op.execute(
        "COMMENT ON COLUMN trigger_ledger.last_fired_on IS "
        "'最近一次 fire 的交易日(日终复位时写 · 与 fired_at 分工:fired_at 随复位清回 NULL,本列留痕)· "
        "DEC-211 §1.2 · 2026-09-02'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS ck_trigger_ledger_rearm_count")
    op.execute("ALTER TABLE trigger_ledger DROP COLUMN IF EXISTS last_fired_on")
    op.execute("ALTER TABLE trigger_ledger DROP COLUMN IF EXISTS rearm_count")

    op.execute("ALTER TABLE holdings DROP CONSTRAINT IF EXISTS ck_holdings_realize_window")
    op.execute("ALTER TABLE holdings DROP CONSTRAINT IF EXISTS ck_holdings_realize_basis")
    op.execute("ALTER TABLE holdings DROP COLUMN IF EXISTS realize_deadline")
    op.execute("ALTER TABLE holdings DROP COLUMN IF EXISTS realize_basis")
    op.execute("ALTER TABLE holdings DROP COLUMN IF EXISTS realize_window_td")

    op.execute("ALTER TABLE trade_plans DROP COLUMN IF EXISTS direction_key")
