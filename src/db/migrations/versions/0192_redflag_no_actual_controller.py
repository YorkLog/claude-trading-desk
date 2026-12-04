"""0192 · DEC-204 · 红旗门加 `no_actual_controller`(advisory · 双向信号)

## 为什么加这一旗

A 股有一批公司**真的没有实际控制人**(平安银行 000001 / 万科A 000002 / 中兴 000063 /
南玻A 000012 / 中国宝安 000009 …)。iFinD 对它们真调成功且**明确返空**,而
`ifind_supplement._upsert_rows` 的「全空内容行不写」守卫会把整行丢掉
(那条守卫本身是对的:写空行会盖掉旧行的股东事实)⇒
**「没有实际控制人」与「我们没取到实控人」在库里长得一模一样。**

实测 2026-08-30(0191 上线后首跑):`known` **5,194** / `none` **348** / `unknown` **10**。
⇒ 红旗门宇宙 5,570 只里 **348 只(6.2 pct)** 的这条事实此前**全系统不可见**。

## 为什么是 advisory 不是 hard

它是**双向**的:控制权可争夺 ⇒ 举牌/重组/混改预期的结构性土壤(正面);
治理真空、无人对长期负责(负面)。方向由庭判,机器只负责让它**上桌必答**。
设成 hard 等于把平安银行、万科这类一票拒 —— 那是新造一道怯懦闸(DEC-183 刚移除过一批)。

三态映射:`none` → **flag** · `known` → pass · `unknown`/无行 → **no_data**
(如实标缺维,**不当 pass 蒙混** —— 「没核验」既不是有也不是没有)。

⚠️ `flag_id` 的 CHECK 是**闭集**(DEC-202 拍板:闸门 18 closed-set 翻转)——
新旗必须走迁移进闭集,这道约束在本批第一次真跑时**当场把我拦下来了**,
它不是装饰。

Revision ID: 0192
Revises: 0191
"""

from __future__ import annotations

from alembic import op

revision = "0192"
down_revision = "0191"
branch_labels = None
depends_on = None

_FLAGS = (
    "st_delist",
    "audit_opinion",
    "pledge",
    "goodwill",
    "rr_geometry",
    "deduct_valuation",
    "ocf_triangle",
    "holder_reduction",
    "unlock",
    "chips",
    "consensus_gap",
    "segment",
    "direction_context",
    "swing_fund_leg",
    "major_asset_event",
    "swing_fund_leg_mkt",
    "no_actual_controller",  # ⭐ 0192 新增
)


def upgrade() -> None:
    vals = ", ".join(f"'{f}'" for f in _FLAGS)
    op.execute("ALTER TABLE redflag_daily DROP CONSTRAINT IF EXISTS ck_redflag_flag_id")
    op.execute(
        f"ALTER TABLE redflag_daily ADD CONSTRAINT ck_redflag_flag_id "
        f"CHECK (flag_id = ANY (ARRAY[{vals}]::text[]))"
    )


def downgrade() -> None:
    vals = ", ".join(f"'{f}'" for f in _FLAGS if f != "no_actual_controller")
    op.execute("DELETE FROM redflag_daily WHERE flag_id = 'no_actual_controller'")
    op.execute("ALTER TABLE redflag_daily DROP CONSTRAINT IF EXISTS ck_redflag_flag_id")
    op.execute(
        f"ALTER TABLE redflag_daily ADD CONSTRAINT ck_redflag_flag_id "
        f"CHECK (flag_id = ANY (ARRAY[{vals}]::text[]))"
    )
