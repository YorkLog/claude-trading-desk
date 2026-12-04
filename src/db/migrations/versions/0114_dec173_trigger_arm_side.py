"""DEC-173 · trigger_ledger 武装身份加买卖方向(治「买入腿静默覆写卖出止损」)

Revision ID: 0114
Revises: 0113
Create Date: 2026-08-08

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md

## 问题(2026-08-05 / 08-06 两次实证 · 后者摧毁真实硬止损)

武装幂等键 = `uq_trigger_ledger_armed_identity (code, armed_by, trigger_type) WHERE status='armed'`
—— **不含买卖方向**。于是同一 armer 对同一只票的「跌破 X 就买」与「跌破 Y 就卖」
共用一把钥匙,后写的原地覆写先写的:

- **2026-08-06**:`record_trade_plan(XXXXXX, side='add', pullback_entry N)` 覆写了
  #1291 —— 那是 XXXXXX 的 **executable 硬止损**(`below N · action_on_fire='sell'` ·
  对应 holding_thesis kill①)。写后 #1291 变成 `below 41.3 · buy`,**止损消失、持仓裸奔**,
  而台账里那一行 id 还在 = 次日哨兵读到「有止损在位」的假象(最危险的静默失效)。
- **2026-08-05**:XXXXXX 的 `below 191 advisory 证伪腿`(跌破即认错并喂 winrate_strata)
  被 `below 226.5 executable 买入甜点腿`覆写 —— **买入计划顺手删掉了自己的证伪条件**。

两次都不是「谁写错了」,是**幂等键少了一维**:进场腿与离场腿在数据模型里是同一个东西。

## 修法(结构性 · 不靠自觉)

`arm_side` 进幂等键 —— 买入腿与卖出腿从此是两行,**物理上无法互相覆写**:

1. 加列 `arm_side TEXT NOT NULL DEFAULT 'buy'` + CHECK in ('buy','sell')
2. 存量按 `action_on_fire` 关键词回填(与 `trigger_ledger._is_buy_side()` 同一套 sell 标记:
   sell/reduce/trim/清仓/减仓/止损/离场/卖 · 缺值→buy,与纯函数默认一致)
3. 幂等键 `(code, armed_by, trigger_type)` → `(code, armed_by, trigger_type, arm_side)`
   (索引名沿用,避免留下悬空引用)

## 铁律 33:pg_views 实查 trigger_ledger **无挂 view**(2026-08-08)⇒ 无需 refresh view。

## 铁律 35:本次是**改幂等键**不是纯 expand —— 新索引严格比旧索引宽松(多一列),
   存量零冲突;但 `ON CONFLICT (code,armed_by,trigger_type)` 的**旧代码**在新索引下
   会报 `InvalidColumnReference`。故部署三步必须走全:
   ① migration ② `pm2 restart china-invest-scheduler` ③ **Cowork app 重启**(红线8 ·用户)。
   选在 **2026-08-08 周六(非交易日)** 执行:窗口内无任何交易日 LLM 任务武装价格腿。

## 真测验证
```sql
SELECT arm_side, count(*) FROM trigger_ledger GROUP BY arm_side;
SELECT indexdef FROM pg_indexes WHERE indexname='uq_trigger_ledger_armed_identity';
-- 同 code 同 armer 同 type 买卖双行可并存(0114 前不可能):
SELECT code, armed_by, trigger_type, count(DISTINCT arm_side) FROM trigger_ledger
WHERE status='armed' GROUP BY 1,2,3 HAVING count(DISTINCT arm_side) > 1;
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0114"
down_revision = "0113"
branch_labels = None
depends_on = None

# ⚠️ 与 src/db/trigger_ledger.py::_is_buy_side 的 sell_markers 逐字一致(两处改必须同步改)
#
# 🔴 **2026-08-19 · 已知缺陷,本文件不改(migration 已执行,逻辑不可变)**:
#    下面的回填 SQL 用 `LIKE '%卖%'` ⇒ 会命中中性词「**买卖**」
#    ⇒ 把「(本裁决不预授权任何买卖)」这类**规范书写的买入侧 advisory 腿**回填成 `sell`。
#    真实影响 6 行(4 行当时仍 armed)· 详见 `ISSUE-0818G`。
#    治本在 `_is_buy_side`(匹配前剔 `_NEUTRAL_PHRASES`),**存量已按修好的函数重算全表**。
#    📌 **若在新环境从头跑 migration**:本回填仍会灌出错误方向 —— 守卫
#    `tests/integration/test_dec173b_ledger_and_ratchet.py::TestArmSideMatchesFunction`
#    会当场报红,届时按 `arm_side_of` 重算一次即可(不要来改本文件)。
_SELL_MARKERS = ("sell", "reduce", "trim", "清仓", "减仓", "止损", "离场", "卖")


def upgrade() -> None:
    op.add_column(
        "trigger_ledger",
        sa.Column(
            "arm_side",
            sa.Text(),
            nullable=False,
            server_default="buy",
            comment="武装腿买卖方向(DEC-173 · 进幂等键 · 治买入腿覆写卖出止损)",
        ),
    )
    # 存量回填:action_on_fire 含 sell 标记 → 'sell';其余(含 NULL)→ 'buy'
    # (与 _is_buy_side 纯函数「缺 action_on_fire 默认买入侧」的保守语义一致)
    cond = " OR ".join(f"lower(coalesce(action_on_fire,'')) LIKE '%%{m}%%'" for m in _SELL_MARKERS)
    op.execute(f"UPDATE trigger_ledger SET arm_side = 'sell' WHERE {cond}")  # noqa: S608
    op.create_check_constraint(
        "ck_trigger_ledger_arm_side", "trigger_ledger", "arm_side IN ('buy','sell')"
    )
    # 幂等键换代(名字沿用 · 新键严格更宽松 ⇒ 存量无冲突)
    op.drop_index("uq_trigger_ledger_armed_identity", table_name="trigger_ledger")
    op.create_index(
        "uq_trigger_ledger_armed_identity",
        "trigger_ledger",
        ["code", "armed_by", "trigger_type", "arm_side"],
        unique=True,
        postgresql_where=sa.text("status = 'armed'"),
    )


def downgrade() -> None:
    # ⚠️ 回滚前必须先确认无「同 code+armer+type 买卖双行同时 armed」,否则旧唯一键建不起来
    op.drop_index("uq_trigger_ledger_armed_identity", table_name="trigger_ledger")
    op.create_index(
        "uq_trigger_ledger_armed_identity",
        "trigger_ledger",
        ["code", "armed_by", "trigger_type"],
        unique=True,
        postgresql_where=sa.text("status = 'armed'"),
    )
    op.drop_constraint("ck_trigger_ledger_arm_side", "trigger_ledger", type_="check")
    op.drop_column("trigger_ledger", "arm_side")
