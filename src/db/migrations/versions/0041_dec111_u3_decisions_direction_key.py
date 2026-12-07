"""DEC-111 U3 · decisions 加 direction_key 血缘列 + refresh 3 view(铁律33)(2026-06-03 ship)

Revision ID: 0041
Revises: 0040
Create Date: 2026-06-03

⚠️ DEC-111 U3 追踪结构钦定(北极星升级 批4 · PHASE3 §0.4 D-3 用户拍板 备选 B)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-111-*.md + docs/proposals/NORTHSTAR_UPGRADE_2026-06-03_PHASE3_DESIGN.md U3

## 为什么加 direction_key(根因2 · 产业链 edge 证伪闭环)

根因2:系统从没干净记录「漏斗每日推荐了哪只 + 推荐 alpha + 来自哪 source / 哪条产业方向」·
「漏斗加胜率还是噪音」在数据层根本回答不了。北极星 = 吃透产业链沿 lead-lag 找早期 ·
验证 edge 必须能按【产业方向】分层算胜率(lead vs lag / 早期 vs 主流)。

direction_key = decisions 到 active_directions(DEC-109 Phase 1b · 漏斗1 周末研究写的活跃主线)的
血缘列:漏斗2 在某 active 方向内选出的推荐 → 记下它来自哪条方向 → winrate_strata 按 direction_key
分层 → 检验「这条方向的推荐 alpha 真的更高吗」。打通「产业方向 → 推荐 → alpha」闭环。

## FK 行为选择(ON DELETE SET NULL · Claude 定夺 · PHASE3 §0.7 实现细节)

- **加硬 FK**(非 reflections.decision_id 那种软引用):FK 本身是「防 LLM 瞎填方向」的**数据库层
  enforce**(传一个不存在的 direction_key → FK 直接拒写)· 对应 U3.1 反偷懒「direction_key 不能瞎填」。
  闸门层再校验 ∈ **active** 方向(status='active' · 非 retired)· 双层。
- **ON DELETE SET NULL**(非 RESTRICT):direction_key 是血缘/审计列 · 决策记录是 point-in-time
  历史(最高价值)· 永不应因引用表操作被阻塞/删除 · active_directions 是 retire 模型
  (status=retired 不物理删 · FK 引用仍有效 · SET NULL 日常不触发)· 万一真物理删方向 ·
  决策保留 + direction_key 置 NULL(降级为「方向外标」语义 · 可接受)。
- nullable:方向外早期标(红线9 不排除)无方向 → 留 NULL(不强制每条都有方向)。

## 铁律 33 配套(关键 · 历史真崩过 · 见 0022 / 0034)

decisions 表有 3 个 view(view_stocks_decisions / view_futures_decisions / view_lh_decisions
= `SELECT * FROM decisions WHERE domain='X'`)· PG `CREATE VIEW ... SELECT *` 在 CREATE 时把 *
**展开成显式列表存储** · 后续 `ALTER TABLE ADD COLUMN` 不传播到 view → 必须**同 migration
DROP+CREATE 3 view** 重新展开 *(照抄 0034 治本模板)· 否则 query_decisions(domain=...) 路由到
view 时 `direction_key` UndefinedColumn(2026-05-22 R4 Round 1 真崩过 task_id 同款)。
CI `tests/integration/test_decisions_view_table_parity.py` 守护 view 列 == table 列(动态 ·
加列后 table 77 列 · 漏 refresh → view 仍 76 列 → 测试 fail 立即捕获)。

## 真核现状(2026-06-03 动手前真核 · 非凭方案)

- alembic head = 0040(双库) · decisions 76 列无 direction_key · 3 view parity 干净(76=76=76=76)
- active_directions 0 行(首个周日 weekly_review 未跑 · FK 引用空表安全 · 历史 429 决策 direction_key 全 NULL 不触发 FK)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision: str = "0041"
down_revision: str | Sequence[str] | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """ADD COLUMN direction_key + FK(SET NULL) + 部分 index · 然后 DROP+CREATE 3 view(铁律33)."""
    # 1 · ADD COLUMN direction_key TEXT NULL(nullable · 方向外早期标留 NULL · 历史行默认 NULL)
    op.add_column(
        "decisions",
        sa.Column("direction_key", sa.Text, nullable=True),
    )
    # 2 · 硬 FK → active_directions.direction_key(PK·TEXT)· 防 LLM 瞎填不存在方向(反偷懒数据库层)
    #     ON DELETE SET NULL:血缘列 · 决策永不被引用表生命周期阻塞 · retire 模型日常不触发
    op.create_foreign_key(
        "fk_decisions_direction_key",
        "decisions",
        "active_directions",
        ["direction_key"],
        ["direction_key"],
        ondelete="SET NULL",
    )
    # 3 · 部分索引(只索引非 NULL · 绝大多数行 direction_key=NULL · 与 position_role 同款)
    op.create_index(
        "idx_decisions_direction_key",
        "decisions",
        ["direction_key"],
        postgresql_where=sa.text("direction_key IS NOT NULL"),
    )

    # 4 · 铁律33 · DROP + CREATE 3 view 重新展开 *(照抄 0034 模板 · 自动 include direction_key)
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


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view(否则 drop_column 被 view SELECT* 依赖阻塞)· drop FK/index/column · 重建 view."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    op.drop_index("idx_decisions_direction_key", table_name="decisions")
    op.drop_constraint("fk_decisions_direction_key", "decisions", type_="foreignkey")
    op.drop_column("decisions", "direction_key")

    # 重建 3 view(回到 0040 的 76 列状态 · SELECT * 自动展开当前列)
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
