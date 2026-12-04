"""0174 · wiring 探针补 `cadence_days` + 反证 SQL 可自动派生(0173 施工中三次实测逼出来的)

## 为什么 0173 落地当天就要补这一刀

0173 的探针契约是「liveness_sql 自己写死窗口 + counterproof_sql 单独写一条」。
**它在第一次真跑时连栽三次**,而且三次都栽在我自己手写的探针上:

| 第几次 | 写法 | 实测结果 | 根因 |
|---|---|---|---|
| 1 | 窗口 7 天 · 两个独立计数 | 误报 `active`(`done_7d=34`) | 窗口跨过 v6 换代日,把 v5 的消费算成活线 |
| 2 | 反证把 `>= CURRENT_DATE-7` 换成 `>= '2020-01-01'` | **被 verify_counterproof 当场拒**(两端返真) | 把下界往前挪 = 把全表都算进去,不是构造「断」 |
| 3 | 窗口收到 3 天、再改成关联式 5 天 | 仍误报 `active`(`of_which_done=4`) | 边界正好压在最后一次出队(08-26)上 |

⇒ **两个可机械消除的错误类**:
1. **窗口是随手选的数** —— 它其实是「这条线多久该动一次」的表达,应该由 wire 声明节律,
   由代码统一算窗,而不是每条探针各写各的字面量。
2. **反证 SQL 要人另写一条** —— 而它 95% 的情形就是「同一条 SQL 换一个载体上线前的窗」。
   让人手写 = 白送一个出错面,我已经当场证明它会出错。

## 本次改动

- 加 `cadence_days`:这条线的节律(日更=1 / 周更=5 / 月更=21 / 事件驱动按预期间隔)。
  活性窗 = `[today − cadence_days × 2, today]` —— **×2 是留一个节律的缓冲**,
  不是拍的:一条日更线昨天没动可能是节假日,连着两个节律没动才叫断。
- `counterproof_sql` 改 **nullable**:`liveness_sql` 用了 `%(win_start)s` / `%(win_end)s`
  占位符的,反证由代码自动派生(同一条 SQL + 系统建库前的固定窗)⇒ 无从写错。
  非窗口式探针(rule / promise 类常见)仍**必须**自带 counterproof_sql,由 CHECK 强制。

⚠️ 0173 落库至今只有 1 行(施工中的冒烟行),`counterproof_sql` 由 NOT NULL 放宽为
条件必填 = **纯 expand**(铁律 35),既有行合法性不变 ⇒ 回滚安全。
"""

from __future__ import annotations

from alembic import op

revision = "0174"
down_revision = "0173"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE wiring_registry "
        "ADD COLUMN IF NOT EXISTS cadence_days integer NOT NULL DEFAULT 1"
    )
    op.execute(
        "ALTER TABLE wiring_registry "
        "ADD CONSTRAINT ck_wiring_cadence_positive CHECK (cadence_days >= 1)"
    )
    op.execute("ALTER TABLE wiring_registry ALTER COLUMN counterproof_sql DROP NOT NULL")
    # 反证要么自带,要么探针是窗口式(代码自动派生)· 二者必居其一
    op.execute(
        """
        ALTER TABLE wiring_registry ADD CONSTRAINT ck_wiring_counterproof_available CHECK (
            counterproof_sql IS NOT NULL
            OR liveness_sql LIKE '%%(win_start)s%%'
        )
        """
    )
    op.execute(
        "COMMENT ON COLUMN wiring_registry.cadence_days IS "
        "'这条线多久该动一次(日更=1/周更=5/月更=21)· 活性窗 = today − cadence_days×2 "
        "· ×2 = 留一个节律缓冲(连着两个节律没动才叫断)'"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE wiring_registry DROP CONSTRAINT IF EXISTS ck_wiring_counterproof_available"
    )
    op.execute("UPDATE wiring_registry SET counterproof_sql = '' WHERE counterproof_sql IS NULL")
    op.execute("ALTER TABLE wiring_registry ALTER COLUMN counterproof_sql SET NOT NULL")
    op.execute("ALTER TABLE wiring_registry DROP CONSTRAINT IF EXISTS ck_wiring_cadence_positive")
    op.execute("ALTER TABLE wiring_registry DROP COLUMN IF EXISTS cadence_days")
