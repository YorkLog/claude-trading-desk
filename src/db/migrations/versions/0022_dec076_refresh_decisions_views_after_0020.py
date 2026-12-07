"""DEC-076 P11 · 3 view refresh 真核加 0020 新加的 3 列(2026-05-22 治本)

Revision ID: 0022
Revises: 0021
Create Date: 2026-05-22

✅ DEC-076 P11 钦定(2026-05-22 · 用户拍板 · 即修)
   ⚠️ 真因 = alembic 0020 给 decisions table 加 task_id+candidate_source+parent_decision_id 3 列 ·
      但漏 refresh 3 个 view(view_stocks_decisions / view_futures_decisions / view_lh_decisions)
   ⚠️ Postgres 行为:CREATE VIEW v AS SELECT * FROM t 真核**在 CREATE 时把 * 展开成显式列表存储**·
      后续 ALTER TABLE ADD COLUMN 不会更新 view 列(已知 PG 行为)
   ⚠️ 真测铁证(2026-05-22):decisions table 75 列 / 3 view 72 列 · 真核漏 0020 新加 3 列
   ⚠️ 真测 SELECT task_id FROM view_stocks_decisions → ❌ UndefinedColumn: column "task_id" does not exist

## 真核根因(R4 Round 1 LLM 2026-05-22 03:39 真实遇到)

R4 Round 1 SKILL.md 第 22 行 `query_decisions(date=today, task_id='r3_capital_traders')`(带 domain='stocks')
→ query_decisions.py line 196-198 路由到 view_stocks_decisions
→ view 真核缺 task_id 列
→ ❌ UndefinedColumn 真核报错(LLM 真核诚实诊断 `[MCP:china-invest-query-decisions broken DEC-075]`)
→ LLM fallback PG intraday_analysis 直读 5/21 收盘 limit_up / capital_flow · 业务报告高质量但 lineage chain 断

## 治本

DROP + CREATE 3 个 view · 保持 0010 钦定的 `SELECT * FROM decisions WHERE domain='X'` 语义
· PG 真核重新展开 * · 自动 include 0020 新加 3 列

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-075/076 + 读决策档案
防回归铁律 33(新):alembic ADD COLUMN 到带 view 的表 · 必须配套 refresh view · 不允许漏

## 兼容性

- 3 view 真核重建后:75 列(从 72 列升)
- 新 view 列跟 0010 原始 SELECT * 语义一致 · 加 task_id+candidate_source+parent_decision_id 末尾
- 历史 query 0 破(新 view 列是 superset)
- query_decisions.py 真核 SELECT 已 hardcode 这 3 列(line 240)· 修后立即生效

## 真测验证(post-upgrade)

```sql
-- 3 view 真核列数 = 75(跟 table 一致)
SELECT viewname, COUNT(*) FROM information_schema.columns
WHERE table_name LIKE 'view_%_decisions' GROUP BY viewname;

-- task_id 真核可 SELECT
SELECT task_id FROM view_stocks_decisions LIMIT 1;
SELECT task_id FROM view_futures_decisions LIMIT 1;
SELECT task_id FROM view_lh_decisions LIMIT 1;
```
"""

from __future__ import annotations

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · DROP + CREATE 3 view · 保持 0010 钦定 SELECT * 语义
    # ────────────────────────────────────────────────────────────
    # ⚠️ 必须 DROP 而非 CREATE OR REPLACE · 因 OR REPLACE 只允许"追加列到末尾"
    # · 而 0020 的 3 列虽然在 table 末尾 · 但 PG 真核 OR REPLACE 行为对 SELECT * 解析不完全 reliable
    # · DROP + CREATE 真核语义最干净 · 重新展开 *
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
    # ────────────────────────────────────────────────────────────
    # 反向 · 退回 0020 之前的 72 列 view(显式列出 · 排除 0020 新加 3 列)
    # ────────────────────────────────────────────────────────────
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    # 退回方式:显式列 72 列(SELECT * 仍会展开 75 列 · 必须显式)
    # 简化处理:复用 0010 的 SELECT * 语法 · 退回后仍然 75 列(downgrade 实际不可能完全回滚 0020 后状态 ·
    # 因为 0020 已经把 3 列加到 table · view SELECT * 必展开)
    # 实际 downgrade 应跟 0020 downgrade 配合(先回 0020 删 3 列 · 0022 自动回退 view)
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
