"""ISSUE-0817K · 一张预案的两条同型买入腿可以同时武装(`pending_work#156`)

## 病(2026-08-14 起,XXXXXX 卡了 4 天没有进场腿在盯盘)

`trade_plans` 里两条腿名字本来就不同(`sweet` 甜点档 / `pullback_entry` 回踩档),
但写入 `trigger_ledger` 时被 `trade_plan_tools.py` 里**一行改名**抹平:

    ledger_leg = "pullback_entry" if leg_kind == "sweet" else leg_kind

⇒ 两条 trigger 行 `leg` 全是 `pullback_entry`、`trigger_type` 全是 `below`、
`arm_side` 全是 `buy` ⇒ 撞上唯一索引
`uq_trigger_ledger_armed_identity (code, armed_by, trigger_type, arm_side) WHERE status='armed'`
⇒ 批量转态 `UPDATE ... WHERE status='pending_arm'` **一条冲突整条回滚**
⇒ 后果不是「挂上一条」,是**一条都挂不上**(#1374 / #1375 双双停在 `pending_arm`)。

🔑 **那行改名为什么存在**:`ck_trigger_ledger_leg` 的枚举里**没有 `sweet`**,
不改名就写不进去。⇒ 它是被 CHECK 逼出来的权宜,不是设计意图。

## 治法(三件一起,少一件都不成立)

1. **CHECK 扩枚举**加 `sweet`(expand · 纯放宽,存量零影响)
2. **唯一键加 `COALESCE(leg,'')`** —— 让「不同腿」成为两把钥匙
3. 写入侧停止改名(在 `trade_plan_tools.py`,不在本迁移)

## 🔴 为什么是 `COALESCE(leg,'')` 而不是别的三个候选

- **`leg` 裸列进键** ❌ —— 617 行里 **583 行 `leg` 是 NULL**,而 PG 唯一索引里
  NULL 互不冲突 ⇒ 会**削弱**约束,而且正好削在最可能是老止损的那批 armed 行上。
- **`COALESCE(value,-1)` 进键** ❌ —— 看着能分开两档(119.60 / 117.30),
  但 `ON CONFLICT ... DO UPDATE SET value=EXCLUDED.value` 正是**同一条腿改价重武装**的路径;
  把 value 进键 ⇒ 每天重挂一次就**新增一行**而不是原地改价,armed 会越堆越多、撞爆
  `EXECUTABLE_ARMED_CAP=12`。XXXXXX 自己的历史就有 N → N → N → N 的连续改价。
- **给第二档换个 `trigger_type`** ❌ —— `trigger_type` 的 CHECK 只有 `above/below/event`,
  两档都是 `below`,塞假类型是语义错误(2026-08-17 拍板过③,施工时被真核推翻)。

## 🔴 DEC-173 防覆盖保护:逐位不变(这是本迁移唯一不能出错的地方)

那条唯一索引救过两次真实止损(08-06 XXXXXX 加仓预案就地覆写了 executable 硬止损)。
`COALESCE(leg,'')` 对**每一条存量行**的键值都与今天完全相同:
NULL → `''`(583 行)· `pullback_entry` → `pullback_entry`(其余)。
⇒ **今天会被拦的,明天照样被拦**;放开的只有「两条**名字真的不同**的腿」这一种新情形,
而那正是用户2026-08-17 拍板的意图((略))。

Revision ID: 0156
Revises: 0155
"""

from alembic import op

revision = "0156"
down_revision = "0155"
branch_labels = None
depends_on = None

_CK = "ck_trigger_ledger_leg"
_OLD_LEGS = (
    "auction_entry",
    "pullback_entry",
    "tail_entry",
    "tail_exit",
    "overnight_stop",
    "intraday_stop",
    "conditional_exit",
    "strength_exit",
    "breakout_entry",
)
_NEW_LEGS = (*_OLD_LEGS, "sweet")

_UQ = "uq_trigger_ledger_armed_identity"
_UQ_OLD = "(code, armed_by, trigger_type, arm_side) WHERE status = 'armed'"
_UQ_NEW = "(code, armed_by, trigger_type, arm_side, COALESCE(leg, '')) WHERE status = 'armed'"


def _sql_in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute(f"ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(
        f"ALTER TABLE trigger_ledger ADD CONSTRAINT {_CK} "
        f"CHECK (leg IS NULL OR leg IN ({_sql_in(_NEW_LEGS)}))"
    )
    op.execute(f"DROP INDEX IF EXISTS {_UQ}")
    op.execute(f"CREATE UNIQUE INDEX {_UQ} ON trigger_ledger {_UQ_NEW}")


def downgrade() -> None:
    # ⚠️ 回滚前若已有 leg='sweet' 的行,CHECK 会拒 —— 先把它们改回 'pullback_entry'。
    #    这里不自动改数据(静默改语义比报错更坏),只把约束还原;真要回滚由人先清。
    op.execute(f"DROP INDEX IF EXISTS {_UQ}")
    op.execute(f"CREATE UNIQUE INDEX {_UQ} ON trigger_ledger {_UQ_OLD}")
    op.execute(f"ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS {_CK}")
    op.execute(
        f"ALTER TABLE trigger_ledger ADD CONSTRAINT {_CK} "
        f"CHECK (leg IS NULL OR leg IN ({_sql_in(_OLD_LEGS)}))"
    )
