"""0154 · `coverage_dossier` 加 `veto_kind` + `rearm`(R7 · PLAN 阶段1.1 · 2026-08-17).

## 它治什么:**一个量被压扁成 1 个布尔**

`bet_eligible` 是布尔,而「不能下注」其实有**三种寿命完全不同**的原因:

| veto_kind | 语义 | 寿命 | 该怎么办 |
|---|---|---|---|
| `thesis` | 逻辑不成立(商业模式 / 治理 / 财务证伪) | **长** | 别再看了,等基本面变 |
| `price` | 🔴 **逻辑成立,只是现在太贵** | **短** | **武装一条进场腿等它跌下来** |
| `evidence` | 证据不足(资金确认缺席 / 数据缺位) | **中** | 补数据后重判 |

压成一个布尔之后,`price` 档和 `thesis` 档在系统里长得一模一样 ⇒
**「等 74.00」被读成「已经研究过、不行」**,那条本该武装的进场腿从来没有被武装过。

## 真实基数(现查 @2026-08-17 · 🔴 与方案写的不一样,别引用方案里的 24)

`status='active'` 且 `bet_eligible=false` 的档案共 **29** 份,全部带 `veto_reason`(散文)。
其中:

| 口径 | 真值 |
|---|---|
| 正文明写「价位否决」 | **2**(300395 / 600330) |
| 语义上价格条件性(「限于现价」「非标的否决」「不否决入库」) | **5**(+600353 / 601208 / 603162) |
| 方案 §R7 写的 | ~~24~~ ← 那是「有 low 锚」的计数,29/29 都有 |
| 上一轮交接件订正为 | ~~1~~ ← 也不对,真值是 2 |

🔑 **所以 R7 的价值是「向前」的,不是「回填」的**:
只有 2/29 明写,恰恰**因为没有结构字段逼人分类**。有了 `veto_kind` 必填,
今后每一份否决都会被分到三类里去。
⛔ **刻意不解析存量散文**(方案原文:「不做散文解析 —— 低召回会在账上伪装成已覆盖」)
⇒ 存量 29 份 `veto_kind` 留 NULL,语义是**「上线前的历史否决,未分类」**,由日跑核如实报数。

## `rearm` 的结构(`price` 档必填)

```json
{"type": "price_below", "value": 74.00, "basis": "comps mid 锚 · as_of 2026-08-14"}
```
🔴 **必须是结构不是散文**:散文解析的低召回会在账上伪装成「已覆盖」(铁律 39)。

⚠️ R7 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/audits/DESIGN-2026-08-17-FINAL-research-chain-remediation.md §R7
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0154"
down_revision = "0153"
branch_labels = None
depends_on = None

_KINDS = ("thesis", "price", "evidence")


def upgrade() -> None:
    op.add_column(
        "coverage_dossier",
        sa.Column(
            "veto_kind",
            sa.Text,
            comment=(
                "否决的**种类**(R7)· thesis=逻辑不成立(寿命长)/ "
                "price=🔴逻辑成立只是太贵(寿命短 · 该武装进场腿)/ evidence=证据不足(寿命中)· "
                "NULL = 0154 上线前的历史否决,未分类(**刻意不解析存量散文**)"
            ),
        ),
    )
    op.add_column(
        "coverage_dossier",
        sa.Column(
            "rearm",
            sa.JSON().with_variant(sa.dialects.postgresql.JSONB, "postgresql"),
            comment=(
                "🔴 price 档必填的**结构化**重挂条件 {type,value,basis} · "
                "如 {'type':'price_below','value':74.00,'basis':'comps mid 锚 · as_of 2026-08-14'}"
            ),
        ),
    )
    _k = "','".join(_KINDS)
    op.create_check_constraint(
        "ck_dossier_veto_kind",
        "coverage_dossier",
        f"veto_kind IS NULL OR veto_kind IN ('{_k}')",
    )
    # 🔴 不变量而不是豁免(铁律 38⑥):price 档没有 rearm,等于又回到「等价被读成不够格」。
    #    ⚠️ 只约束**新写入**能满足的形态 —— 存量 veto_kind 全 NULL,不受影响。
    op.create_check_constraint(
        "ck_dossier_price_veto_needs_rearm",
        "coverage_dossier",
        "veto_kind IS DISTINCT FROM 'price' OR rearm IS NOT NULL",
    )
    op.create_index(
        "ix_dossier_veto_kind",
        "coverage_dossier",
        ["veto_kind"],
        postgresql_where=sa.text("veto_kind IS NOT NULL"),
    )

    # 🔴 铁律 33 · 必须同段 DROP+CREATE `v_dossier_current`
    #
    # ⚠️ **本条是我在这个 migration 里现场犯错又改过来的**:首版注释写「真核无依赖 view」,
    #    而真查 `pg_views` 命中 `v_dossier_current` —— 它正是
    #    **闸门13 / 证据包 §1.5 / 机会法庭的唯一机械读口**(0104 建)。
    #    它用 `SELECT *` 建,PG 在 CREATE 时就把 `*` 展开成列清单存进 `pg_views.definition`
    #    ⇒ 后续 ADD COLUMN **不会**传播进 view。漏这一步 = 新加的 `veto_kind`/`rearm`
    #    对下游三个消费方**完全不可见**,而且不报错(`SELECT veto_kind FROM v_...` 才会报)。
    #    🔑 「断言过就等于核过」是错的 —— 这正是本轮方案说的「变形边」出现在我自己身上。
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.execute(
        """
        CREATE VIEW v_dossier_current AS
          SELECT DISTINCT ON (code) * FROM coverage_dossier
          WHERE status = 'active' ORDER BY code, version_n DESC
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.drop_index("ix_dossier_veto_kind", table_name="coverage_dossier")
    op.drop_constraint("ck_dossier_price_veto_needs_rearm", "coverage_dossier", type_="check")
    op.drop_constraint("ck_dossier_veto_kind", "coverage_dossier", type_="check")
    op.drop_column("coverage_dossier", "rearm")
    op.drop_column("coverage_dossier", "veto_kind")
    # 🔴 降级也必须把 view 建回来 —— 只 DROP 不 CREATE 会让「唯一机械读口」凭空消失,
    #    而闸门13/证据包/法庭全都读它。降级留下一个更坏的状态,比不降级更危险。
    op.execute(
        """
        CREATE VIEW v_dossier_current AS
          SELECT DISTINCT ON (code) * FROM coverage_dossier
          WHERE status = 'active' ORDER BY code, version_n DESC
        """
    )
