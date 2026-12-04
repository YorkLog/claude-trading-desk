"""0249 · `ignition_cluster_leads` 成员两列名实分开(A4 · `pending_work #566` ② · 2026-09-17)· **expand**

## 病

`member_codes` 存的是 `hit`(点火池 − 研究池里落在该簇的那几只),**不是板块全体成员** —— 列名会骗人;
而全体成员名单在写库那一刻就丢了(`ths_concept_member` 是每日覆盖写的快照,不落这里历史就没了)。
实证 2026-09-10:研判场新簇立项位要逐只真核玻纤簇「成员 8」、内存簇「成员 5」,完整名单物理不可得,
两席只能声明式重建。

## 治(expand / contract 两段 · 铁律 35)

- **本迁移(expand)**:加 `hit_codes`(入池码)与 `all_member_codes`(20:12 那一刻的板块全体成员快照);
  历史行 `hit_codes := member_codes` 回填(`all_member_codes` 历史无从回填 · 留 NULL = 如实缺位);
  `member_codes` 去 NOT NULL —— 新代码只写两新列,不再写它。
- **0251(contract)**:再补一次回填(scheduler 重启前旧代码可能又写过几行)→ `hit_codes` SET NOT NULL →
  drop `member_codes`。在 DEC-230 §7 第 17 步 `upgrade head` 跑(scheduler 已按新代码重启之后)。

无视图 / 外键依赖(`pg_depend` 现查 0)⇒ 铁律 33 N/A。纯 expand:旧写方照写 `member_codes` 照常工作。

Revision ID: 0249
Revises: 0248
"""

from __future__ import annotations

from alembic import op

revision = "0249"
down_revision = "0248"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ignition_cluster_leads ADD COLUMN IF NOT EXISTS hit_codes jsonb")
    op.execute("ALTER TABLE ignition_cluster_leads ADD COLUMN IF NOT EXISTS all_member_codes jsonb")
    op.execute("UPDATE ignition_cluster_leads SET hit_codes = member_codes WHERE hit_codes IS NULL")
    op.execute("ALTER TABLE ignition_cluster_leads ALTER COLUMN member_codes DROP NOT NULL")
    op.execute(
        "COMMENT ON COLUMN ignition_cluster_leads.hit_codes IS "
        "$c$入池码:点火池 − 研究池 里落在本簇的票(= lead_score 的分子)· 0249 起$c$"
    )
    op.execute(
        "COMMENT ON COLUMN ignition_cluster_leads.all_member_codes IS "
        "$c$20:12 写库那一刻的板块全体成员快照(ths_concept_member 覆盖写 · 不落这里历史就没了)· "
        "0249 起 · 更早的行 NULL = 当时没存$c$"
    )
    op.execute(
        "COMMENT ON COLUMN ignition_cluster_leads.member_codes IS "
        "$c$⚠️ 旧列 · 名为成员实为入池码(= hit_codes)· 0249 起停写 · 0251 删$c$"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE ignition_cluster_leads SET member_codes = hit_codes "
        "WHERE member_codes IS NULL AND hit_codes IS NOT NULL"
    )
    op.execute("DELETE FROM ignition_cluster_leads WHERE member_codes IS NULL")
    op.execute("ALTER TABLE ignition_cluster_leads ALTER COLUMN member_codes SET NOT NULL")
    op.execute("ALTER TABLE ignition_cluster_leads DROP COLUMN IF EXISTS all_member_codes")
    op.execute("ALTER TABLE ignition_cluster_leads DROP COLUMN IF EXISTS hit_codes")
