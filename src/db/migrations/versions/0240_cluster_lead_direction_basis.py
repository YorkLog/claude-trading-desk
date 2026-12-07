"""新簇线索「已在方向内」要说出**凭什么** —— `pending_work #496`(2026-09-09)

## 病:判「不在任何已知方向内」时漏了 D6 定义的一半

DEC-218 **D6** 把「方向内」定死为三段并集:
`key_stocks` ∪ 链图全节点 ∪ **映射概念成员**(`parallel_sectors.concept_code` → `ths_concept_member`)。
而 `ignition_cluster_leads._SQL_KNOWN_MEMBERS` 只读了 `key_stocks` 一段。

实证(2026-09-08 证据包):尿素簇被标「不在任何已知方向内 · 新簇候选」,
而同一份包的 F0 行印着 XXXXXX / XXXXXX 挂 `concept:881263.TI`,
881263.TI 正是 `agrochem_supply_reset` 的 `parallel_sectors[0]` ⇒ 按 D6 全部氮肥票**早已在方向内**。
⇒ 「新簇」标签为假,而研判场每晚只有 ≤3 个新簇立项位,一个假标签就占掉一个满血席位。
(与 `#464`「KB 已立项未落库方向被当成全新簇」是同型第二例、不同机理。)

## 为什么同时要一列 `in_direction_basis`

补上概念成员之后立刻冒出第二个问题:**概念映射会「名窄码宽」**。
`agrochem_supply_reset` 的 `parallel_sectors[0]` 名叫「农化制剂出海」,
挂的却是 `881263.TI`(`concept_code_basis='manual:农化制品'`= 整个农化制品行业 61 家)
⇒ 这 61 家会一次性全变成「已认识」。按 D6 这个判定**是对的**(映射就是这么定的),
但它是不是**好**的映射,得让人每晚看得见才改得动。

⇒ 覆盖判定同时落一列「凭什么算覆盖」(`key_stocks` 重叠 / 概念 `88xxxx.TI` 成员 /
概念代码本身就是该方向的一环)。**不写这一列,「名窄码宽」就只能靠下一次审计撞见**
—— 而这轮台账里已经有两条是这么被撞见的。

⚠️ 本迁移**不动任何 `concept_code` 映射**(那是研判场 / 周日正研的判断,
机器不替它选映射);只让判据完整、让依据可见。

Revision ID: 0240
Revises: 0239
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0240"
down_revision = "0239"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ignition_cluster_leads",
        sa.Column(
            "in_direction_basis",
            sa.Text(),
            nullable=True,
            comment=(
                "`in_active_direction` 非空时说明**凭什么**算已覆盖:"
                "`concept:<code>`(本簇的概念代码就是该方向的一环 · 定义级)/ "
                "`members:<n>@<来源>`(成员重叠 n 只 · 来源 = key_stocks 或某个映射概念)。"
                "NULL 且 `in_active_direction` 非空 = 本列上线前的行 · `pending_work #496`"
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column("ignition_cluster_leads", "in_direction_basis")
