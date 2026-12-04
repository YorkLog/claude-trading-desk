"""ISSUE-0816Q · 给名字带 `_pct` 但存小数的列补注释(2026-08-16)

## 病

`trigger_ledger.suggested_position_pct` 叫「建议仓位**百分比**」,而里面存的是
`0.015 / 0.02 / 0.03 / 0.05 / 0.08` —— 这些是**小数**(1.5% / 2% / …),不是百分数。
**任何按名字理解它的代码都会差 100 倍。** 而列注释是空的 ⇒ 除了读源码没有第二条路知道。

真核 @2026-08-16:57 行非空,**最大值 0.2500**,`> 1` 的 **0 行** ⇒ 全库确为 0-1 小数,
口径一致(不是混存),问题纯粹在**没人告诉你它是哪一种**。

## 为什么是加注释而不是改名/改值

- 改名 = 动一个已被 4 处消费方读的列名(`record_trade_plan` / `trigger_scan` /
  卡面渲染 / 台账查询),收益只是好看,风险是漏改一处就静默错 100 倍;
- 改值(×100 存成真百分数)= 同样的漏改风险,而且要回填 57 行历史;
- **注释是唯一「零行为变更 + 把信息补到位」的做法** —— 而这个 ISSUE 的伤害面本来就是
  「信息不在场」,不是「值错了」。

⚠️ `col_description` 是 `issue_verify` 那条判据读的东西(判「注释非空」),
所以这条 migration 同时把该 ISSUE 变成机器可判的。

⚠️ 纯注释变更 · 无 schema 变化 · 无 view 依赖 · 零回滚风险。
"""

from __future__ import annotations

from alembic import op

revision = "0149"
down_revision = "0148"
branch_labels = None
depends_on = None

_COMMENT = (
    "🔴 单位是 **0-1 小数**,不是百分数 —— 名字里的 `_pct` 是历史遗留(ISSUE-0816Q)。"
    "真核 @2026-08-16:57 行非空、最大 0.25、>1 的 0 行 ⇒ 全库口径一致。"
    "按名字当百分数用会差 100 倍。渲染成人读的百分比时记得 ×100。"
)


def upgrade() -> None:
    op.execute(f"COMMENT ON COLUMN trigger_ledger.suggested_position_pct IS '{_COMMENT}'")


def downgrade() -> None:
    op.execute("COMMENT ON COLUMN trigger_ledger.suggested_position_pct IS NULL")
