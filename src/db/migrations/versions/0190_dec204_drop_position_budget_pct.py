"""0190 · DEC-204 · 撤销 `active_directions.position_budget_pct`(幽灵闸)

## 撤的是什么

`position_budget_pct` 由 0168(v6 蓝图 2026-08-27)建入,MCP description 称它
「**方向级集中度信封(全案唯一新闸)**」,`daily_council` spec 把它列进「照常生效」的
信封清单。**而全仓搜(含 tests / spec)只找得到写口** —— 没有任何代码把它当闸用,
`active_directions` 12 条 active 链上它 **0/12**,一行数据都没有。
⇒ 读 spec 的人和 LLM 都会以为方向级集中度**有人在管**,而实际上没有。

## 🔴 为什么是撤销而不是实现

**同一个问题,V6 里已经被裁过,而且裁的是相反的做法 —— 还不止一次:**

1. **DEC-203 §3.3(2026-08-29,比 v6 蓝图晚两天)**:集中度改按 `realize_basis` 看,
   「**不拍新 cap · 占比上卡面 · 裁量交庭**」。落地 = `_basis_exposure_lines()`。
2. **`SAME_INDUSTRY_CAP = None`**(`src/core/industry.py`)+ `_industry_concurrency_lines()`:
   行业级同样是**显形不设闸**。原文「拍一个『同行业最多几条买入腿』的数,
   就是开一个新的怯懦闸」。
3. **`src/analytics/direction_resonance.py` 台账原话**:
   「**集中度闸若要设,应挂第③层实证聚类,不挂第①层叙事标签**」——
   而 `active_directions` 正是第①层叙事标签。

⇒ 留着它 = spec 在骗读者。**要么实现要么撤掉,不许留第三态**(2026-08-30 用户拍板
「站在全局想一下我们是不是在 V6 已经解了,还需要留着嘛」)。

## 撤完之后方向级集中度谁管

`evidence_pack_render._direction_exposure_lines()`(本批新增)——
**机器算的实际占比,只报不拦**,与 basis / 行业两行同族。
它补的是一个真缺口:一条主线链上的票可以横跨多个申万行业、挂不同 `realize_basis`,
⇒ 现有那两行**都照不到它们是同一件事**。首跑实测 `ai_compute_chain` 已占 **38.1%**,
另有 2 张 armed 买入腿在同一条链上 —— 这个数此前在任何卡面上都不存在。

## 数据安全

`position_budget_pct` **全库 0 行非空**(2026-08-30 现查),DROP 不丢任何信息。
⚠️ 因此 downgrade 只重建空列,**不可能恢复值** —— 但也没有值可恢复。

Revision ID: 0190
Revises: 0189
"""

from __future__ import annotations

from alembic import op

revision = "0190"
down_revision = "0189"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE active_directions DROP COLUMN IF EXISTS position_budget_pct")


def downgrade() -> None:
    op.execute("ALTER TABLE active_directions ADD COLUMN IF NOT EXISTS position_budget_pct numeric")
