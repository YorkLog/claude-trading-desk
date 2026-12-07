"""B-3 第 2 批 · traders 索引 + name UNIQUE 约束(seed 55 画像幂等用)

Revision ID: 0004
Revises: 0003
Create Date: 2026-04-27

主方案对应:
- 附录 G(line 3360-3386)钦定 55 画像入 traders 表
- 超一线 7 + 一线 28 + 机构 10 + 二线池 10 留 sub-batch 3(决策 4)

设计取舍(防"凭感觉" · 防"提前抽象"):
- 仅加 name UNIQUE + 索引 · 不加 PG CHECK on JSONB profile(决策 3 · profile schema 演变快)
- name UNIQUE = scripts/seed_traders_55.py 用 ON CONFLICT (name) 幂等键
- seats 不加 seat_name UNIQUE · 0001 seats.seat_code 已 UNIQUE · seed 用 seat_code = "auto_" + sha1(seat_name)[:12]
- helper 应用层校验 12 维 schema(src/db/traders.py · 决策 1/3)

⚠️ 决策 9 钦定(2026-04-27)· 主方案附录 G 名字括注疑误 5 处 + 2 网络昵称身份不明
重大变更需用户当场拍板 · 不允许凭感觉删除 name UNIQUE
历史背景:Phase A.1 WebSearch 实证发现差异 · 用户拍板"主方案字面 + WebSearch 实证 + 诚实标 + status='observe'"
处理方式:
  - traders.name = 主方案附录 G 字面(显式 display_name 兜底)
  - profile.real_name = WebSearch 实证真名
  - profile.meta.naming_note = 诚实标差异 · 不掩盖
  - 量化小哥 / 做 T 大佬 / 北八道 等 status='observe' · 不影响 get_top_tier_list active 主查询
详见 docs/PROGRESS_TRACKER.md b3-batch2 段 · docs/known_limitations.md L-B3-* 段

红线落实:
- 红线 9 · 不写时段判断 · seed 24/7 可跑
- 红线 2 · 不抽象 trader_profile_schema 子表 · 12 维全 JSONB
- 红线 7 · 无 anthropic / openai · 纯 SQL DDL
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_traders_name",
        "traders",
        ["name"],
    )

    # === traders 索引(防 seed 大量 UPSERT 慢 · 防 MCP get_top_tier_list 全表扫)===
    # name UNIQUE → PG 自动建索引 · 不需另建 idx_traders_name
    op.create_index("idx_traders_tier", "traders", ["tier"])
    op.create_index("idx_traders_status", "traders", ["status"])


def downgrade() -> None:
    op.drop_index("idx_traders_status", table_name="traders")
    op.drop_index("idx_traders_tier", table_name="traders")
    op.drop_constraint("uq_traders_name", "traders", type_="unique")
