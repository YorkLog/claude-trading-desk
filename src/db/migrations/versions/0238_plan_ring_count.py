"""预案「响过几次」计在预案上 —— `pending_work #506`(2026-09-09)

## 病:进庭升级判据**结构上恒不触发**

DEC-211 §1.2 日终复位定了一条纪律:**「第 3 次响仍未成交 ⇒ 推卡进庭必办」**
(机器复位三次还没成交,是判断问题不是机械问题)。
而它的实现拿的是 `_rearm_plan_legs()` 返回的 `max_rearm` ——
那个数来自 **`trigger_ledger.rearm_count`**,只有**在台账里有行的腿**才有。

🔴 **窗口腿(`auction` / `auction_exit`)在 `trigger_ledger` 里没有行**:
它们由 `auction_trigger` 直接读 `trade_plans.legs` 求值,不经台账。
⇒ 一张**靠窗口腿触发**的单,`_rearm_plan_legs` 找不到任何 `fired` 腿 ⇒
`rearmed=0 · max_rearm=0` ⇒ **永远到不了阈值 3**,于是它在 armed↔triggered 之间
无限循环直到 `expiry`,**没有任何终态**。

实证(2026-09-09 现查 · XXXXXX `cff2a76d`):
`triggered_at=2026-09-03 09:26`、`expiry=2026-09-30`,
09-03 / 09-04 / 09-07 / 09-08 / 09-09 **五个交易日**每天 15:25 都真跑了复位,
日志逐日写着 `腿重武装 0 条 · 第 0 次响` —— 复位在跑、计数恒 0、进庭永不发生。
它的两条腿:`auction_exit`(60% · **无 trigger_id**)+ `conditional_exit`(40% · #1389)。
⇒ 每天 09:26 竞价扳机重复触发同一条腿,而 DEC-171「**决议必达终态**」被绕过 ——
那正是 XXXXXX 那 25 条无终态卖出令换来的契约。

## 治法:计数放到**响的那个东西**上

「复位了几次」的主语是**预案**,不是腿。腿级 `rearm_count` 继续留着记
「这条腿是第几次被重挂」(它答的是另一个问题),**升级判据改读预案级**。
这样两类载体(台账腿 / 窗口腿)一视同仁,不依赖腿有没有台账行。

⚠️ **不在本迁移里给窗口腿补台账行** —— 那是「买入侧腿型与执行窗」(`pending_work #497`)
的拍板面,碰使命段两个执行窗,按 CLAUDE.md 变更流程要用户当场拍板。
本迁移只保证**无论腿长什么样,响够三次都进庭**。

## 存量为什么不回填

没有任何表记过预案的状态迁移历史(`trade_plans` 只有当前态),
「`cff2a76d` 到底响了几次」只能从 pm2 日志人肉数 —— 那是推测不是记录。
⇒ 存量一律 `0` 起算(= 从本迁移之后开始诚实计数),不编数字。
唯一在场的滞留单 `cff2a76d` 会在下一次复位时计到 1,三个交易日后进庭。

Revision ID: 0238
Revises: 0237
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0238"
down_revision = "0237"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "trade_plans",
        sa.Column(
            "ring_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment=(
                "本单被日终复位过几次(= 响过几次没成交)· 写方唯一 = "
                "`close_trigger._sweep_with_conn` §④ · DEC-211 §1.2 进庭阈值读它。"
                "🔴 与 `trigger_ledger.rearm_count` 不是同一个数:那个按**腿**计,"
                "窗口腿(auction/auction_exit)在台账里没有行 ⇒ 腿级计数对它恒 0"
                "(`pending_work #506` 的死法)。本列按**单**计,与腿的载体形态无关。"
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column("trade_plans", "ring_count")
