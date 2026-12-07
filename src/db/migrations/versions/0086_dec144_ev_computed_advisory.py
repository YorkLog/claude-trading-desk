"""DEC-144 D1/1c · decisions 加 ev_computed advisory 列 + refresh 3 view(铁律33/35)(2026-06-20 ship)

Revision ID: 0086
Revises: 0085
Create Date: 2026-06-20

⚠️ DEC-144 钦定(2026-06-20 · 用户拍板批3 现在开工)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-144-funnel-skill-eps-upgrade-2026-06-20.md + 施工单 §3.2/§9C/§9D

## 为什么加 ev_computed(D1/1c · EV 闸 codify 为可对账 artifact)

提案 §3.2 坐实:EV 闸 = 使命核心闸门却 100% 靠 LLM 自律——概率项已在 producer 算好
(intel_jobs._track_calibrated_prob → model_calibration.by_horizon · DEC-138 A),但**赔率先验、
EV 乘法、EV>0 判定全部只以文本经工具 description 返回给 LLM 口算自裁**(record_decision.py
grep calibrated_prob = 0)。后果:PG 无任何 artifact 记录"这笔决策的 EV 究竟算没算/算成多少"→
同候选不同 task/不同日得不一致 EV 无法对账 → **校准闭环反馈的是「LLM 自报 EV」而非「系统真算 EV」·
校准信号被污染** → 4-6 周后用胜率验 edge 时无法区分赔率先验错/概率公式错/LLM 没按公式跑。

治本(D1):record_decision 买入类决策落库时 **系统侧确定性复算 EV** = 该轨 calibrated_prob
(by_horizon · producer 已 codify §18 先验态) × 轨道赔率 − 成本(p×win − (1−p)×loss · t1 5.0/3.5 ·
swing 12/8 · core 无定点赔率[动态估值退出]→ 留 NULL)→ 写本列。给「系统侧 EV」与「LLM 侧 action」
留**对账锚**,去污染校准闭环。

## 🔴 ev_computed 永为 advisory · 不进任何 gate(钉死 · 红队 M3 警示)

对齐 DEC-139(buy 闸 = 入轨门槛 + EV>0 · 由 LLM 侧裁决 · 概率不设硬下限)· 本列**纯对账/审计锚**·
record_decision 14 道闸门**无一**读它做拦截 · **升 gate 须另走 DEC**(防 advisory 悄升 gate 螺旋)。

## 铁律 33 + 铁律 35 配套

decisions 3 view(view_stocks/futures/lh_decisions = SELECT * 展开存储)· ADD COLUMN 不传播
→ 必须**同 migration DROP+CREATE 3 view**(照抄 0081 模板 · CI test_decisions_view_table_parity 守护)。
**expand-only**(纯加列无 drop · 老代码不写该列只留 NULL · 不重演 0078 事故A 的 schema-leads-code 断裂)·
铁律35 三步原子部署:migration → 重启 scheduler → 用户重启 Cowork app(check_schema_code_parity 全绿)。

## 真核现状(2026-06-20 动手前)

- alembic head = 0085(生产+测试)· decisions 无 ev_computed · 3 view parity 干净
- 消费者核(红队修正2):query_decision_aggregates(group_by=source)→ backtest_aggregator.aggregate
  → query_decisions_pg **走 view**(view_*_decisions · 有 UndefinedColumn table fallback)· 仅 GROUP BY
  named 列不引 ev_computed → 本 view refresh 覆盖之 · 加列对其透明
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision: str = "0086"
down_revision: str | Sequence[str] | None = "0085"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _recreate_views() -> None:
    """DROP + CREATE 3 view 重新展开 *(照抄 0081 模板 · 铁律33)."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def upgrade() -> None:
    """ADD COLUMN ev_computed(advisory · nullable · 无 CHECK 无 index)· 然后 refresh 3 view(铁律33)."""
    op.add_column(
        "decisions",
        sa.Column("ev_computed", sa.Float, nullable=True),
    )
    _recreate_views()


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view · drop column · 重建 view(可逆 · 铁律35 真测 downgrade)."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.drop_column("decisions", "ev_computed")
    _recreate_views()
