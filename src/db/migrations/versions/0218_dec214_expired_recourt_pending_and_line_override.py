"""0218 · DEC-214 expand(PLAN 5.5 · 5.7):`expired_recourt_pending` 状态 + `decisions.line_override_reason`

## ① `expired_recourt_pending` —— **不是只加一个 CHECK 值**

C-4「到期一律必办终态」需要一个机械终态:15:25 到期未裁 ⇒ `trade_plans.status`
置 `expired_recourt_pending`,次日 07:25 兜底卡点名。W5-A 给的 DDL 只有 CHECK 加值,
**总控现查发现那不够 —— 只加 CHECK 会让新状态被四处判据当成"活单"**:

| 判据 | 位置 | 不同批改的后果 |
|---|---|---|
| **部分唯一索引谓词** | `uq_trade_plans_live_identity`(`0140` 建 · `_PRED = status NOT IN (四个终态)`) | 🔴 **最严重**:到期失败的单**继续占着「同标同向唯一」的席位** ⇒ 同一只票再也建不出新单。**这正是 DEC-211 要治的 XXXXXX 那 25 条卖出令换个形态复发** |
| `ON CONFLICT ... WHERE` | `trade_plans.py:299`(注释:「谓词必须与索引**逐字同源**」) | 与索引不同源 ⇒ ON CONFLICT 推断不出目标 |
| `has_live_plan` | `trigger_ledger.py:1302`(注释:「与索引同口径」) | 腿显示"有活宿主" |
| eod_sweep 撤腿 / 台账回填 | `close_trigger.py:1163` / `:1679` | 到期后**腿不被撤 ⇒ 继续 fire** · 这一类失败**不进度量面** |

⇒ 本迁移**同批重建那个部分唯一索引**,谓词与 `trade_plans.TERMINAL_STATUS` 保持同源
(`0140` 已留守卫 `test_terminal_set_matches_index` 钉住两者一致 —— **它会在 Python 侧加值后
自动开始守新值**,不需要新建守卫)。**Python 侧 `TERMINAL_STATUS` 加值 + `_TRANSITIONS`
加边归 W5-A**(代码对偶,它有状态机上下文)。

🔴 **为什么它是终态而不是"非终态"**(总控 2026-09-03 裁 · 写在这里免得下一轮改回去):
机械层对它**已经做完了** —— 承诺到期 = 兑现失败,腿不该再 fire。若把它放进
`PLAN_NON_TERMINAL_STATUS`,它就成了**一个叫「必办终态」却永远不终态的状态**,
那张清单只会越积越长(= DEC-209 查出的「催办层空转一个月」的形状)。
**可见性 ≠ 非终态**:状态是账本事实,提醒是推送职责 —— 可见性靠次日 07:25 兜底卡。
⚠️ 而兜底卡原本是 `LIVE_STATUS` **先筛后取**(`council_watchdog` 现查),那样**永远查不到它**
且当日 `plans` 为空时连卡都不推 ⇒ W5-A 已改为**按状态直查并列** + 空活单反向用例。

## ② `decisions.line_override_reason`(PLAN 5.7 · 与 `size_deviation_reason` 同构)

5.7 的对称门:买入类 `meets_line=False` ⇒ 必传理由,缺则拒。**理由必须落列不落 JSONB**,
因为关账判据是 `sql:` 买入类 `meets_line=false ∧ line_override_reason 空` = 0 —— 要能 SQL 查。
(`meets_line` 已在 `rr_detail` JSONB 里,`(rr_detail->>'meets_line')::bool` 够用,缺的只有这一列。)
**收了不落库比不收更坏**:闸能拦,但「达标却缩手 / 不达线却买」的分布永远查不出来,
而那正是 5.7 的全部意义。

`text NULL` · **不回填**(历史行本来没有这个语义)· **不进任何 CHECK**(自由文本)·
长度上限走 Python 侧 `max_length=500`(同 `size_deviation_reason`)。

## 🔴 视图(铁律 33 · `0139` 有先例,不是新知识)

`decisions` 有**三个视图**(`view_stocks_decisions` / `view_futures_decisions` / `view_lh_decisions`),
它们是 `SELECT *` ⇒ PG 在 CREATE 时就把 `*` 展开成列表,`ALTER TABLE ADD COLUMN` **不传播**。
⇒ 本迁移**同批 DROP + CREATE 三个视图**。漏了它就是 DEC-075 / `0022` 那次事故
(R4 Round 1 四道 hard gate 全 fail · `query_decisions` 报 `UndefinedColumn`)。

⚠️ `trade_plans` 侧**无视图**(现查 `pg_views` 零命中)⇒ ① 不触发铁律 33。

## downgrade

drop 列 + 重建三视图 + 索引谓词退回四值 + CHECK 退回九值。
⚠️ 若届时已有 `expired_recourt_pending` 行,CHECK 退回会失败 —— **那是正确行为**,
先处置数据再降级(与 `0216` 的 origin CHECK 同规矩)。

施工序列:PLAN-2026-09-02 5.5 / 5.7(总控迁移 · W5-A 代码)· 设计 DEC-214 §1.4 / §1.6 · 拍板 DEC-210 C-4。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0218"
down_revision = "0217"
branch_labels = None
depends_on = None

_UQ = "uq_trade_plans_live_identity"
_CK = "ck_trade_plans_status"

#: 旧九值(`0108` 建)
_STATUS_OLD = (
    "provisional",
    "born",
    "armed",
    "triggered",
    "executed",
    "partial",
    "expired",
    "vetoed",
    "unchecked",
)
_NEW_STATUS = "expired_recourt_pending"
_STATUS_NEW = (*_STATUS_OLD, _NEW_STATUS)

#: 终态集 · ⚠️ 与 `src.db.trade_plans.TERMINAL_STATUS` 同源(`0140` 的守卫
#: `test_terminal_set_matches_index` 钉住两者一致 —— Python 侧加值归 W5-A)
_TERMINAL_OLD = ("expired", "executed", "vetoed", "unchecked")
_TERMINAL_NEW = (*_TERMINAL_OLD, _NEW_STATUS)


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _pred(terminal: tuple[str, ...]) -> str:
    return f"status NOT IN ({_lst(terminal)})"


def _drop_decision_views() -> None:
    for v in ("view_stocks_decisions", "view_futures_decisions", "view_lh_decisions"):
        op.execute(f"DROP VIEW IF EXISTS {v}")


def _recreate_decision_views() -> None:
    _drop_decision_views()
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def _swap_status_domain(status: tuple[str, ...], terminal: tuple[str, ...]) -> None:
    """CHECK 值域与部分唯一索引谓词**必须同批换** —— 两者描述同一件事的两面。"""
    op.execute(f"ALTER TABLE trade_plans DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(f"ALTER TABLE trade_plans ADD CONSTRAINT {_CK} CHECK (status IN ({_lst(status)}))")
    op.execute(f"DROP INDEX IF EXISTS {_UQ}")
    op.execute(
        f"CREATE UNIQUE INDEX {_UQ} ON trade_plans "
        f"(trade_date, account_id, code, side, pipeline) WHERE {_pred(terminal)}"
    )


def upgrade() -> None:
    # ── ① trade_plans:CHECK 十值 + 索引谓词把新状态算作终态(释放席位)──
    _swap_status_domain(_STATUS_NEW, _TERMINAL_NEW)
    op.execute(
        "COMMENT ON COLUMN trade_plans.status IS "
        "'预案状态 · expired_recourt_pending = C-4 机械终态(15点25 到期未裁 ⇒ 兑现失败 · "
        "次日 07点25 兜底卡按状态**直查**点名,不经 LIVE_STATUS 筛)· 它是**终态** —— "
        "释放同标同向唯一席位、腿不再 fire、进度量面 · DEC-214 §1.4 · 2026-09-03'"
    )

    # ── ② decisions.line_override_reason(+ 铁律 33 三视图 DROP/CREATE)──
    op.add_column(
        "decisions",
        sa.Column(
            "line_override_reason",
            sa.Text,
            comment="买入类 meets_line=False 时必填的理由(5.7 对称门 · 与 size_deviation_reason 同构)· "
            "🔴 必须是列不是 JSONB —— 关账判据要 SQL 查「meets_line=false ∧ 本列为空 = 0」· "
            "收了不落库比不收更坏(闸能拦但分布永远查不出) · DEC-214 §1.6 · 2026-09-03",
        ),
    )
    _recreate_decision_views()


def downgrade() -> None:
    _drop_decision_views()
    op.drop_column("decisions", "line_override_reason")
    _recreate_decision_views()
    _swap_status_domain(_STATUS_OLD, _TERMINAL_OLD)
