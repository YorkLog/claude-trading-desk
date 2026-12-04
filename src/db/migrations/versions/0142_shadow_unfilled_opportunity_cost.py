"""0142 · shadow_positions 加四列 —— 未成交单的机会成本上账(DEC-193 P5)

## 为什么加

`pending_work#141`:7/18 影子下注从没成交,系统只把它标成一个状态标签 `trigger_dead`
就完了。业内(Perold 1988 implementation shortfall)把未成交记成**真金白银的损失项**。

## 🔴 但只算「未成交」会给出一个方向对、量级误导的数字

真跑 08-03~08-14 同窗:`main` 窗内 **+6.30%**(敞口 44~47%)vs
`shadow_plan` **−0.31%**(敞口 **8~10%**)⇒ 影子跑输 6.6pp,
**主因是敞口只有真实的五分之一**(下注量太小 · DEC-193 P3 今天才修),不是没成交。
⇒ 本批落的是**三分项归因**的存储面,读法见 `src/analytics/implementation_shortfall.py`。

## 四列 + 一个分类

| 列 | 干什么 |
|---|---|
| `unfilled_kind` | 🔴 **两种 cancelled 经济含义相反,永远不许相加** |
| `ref_price` | 反事实成交价 · **`level_never_reached` 没有它就是没有**,不许拿限价档位冒充 |
| `forgone_ret_pct` | 从 `ref_price` 起算的前瞻收益(%) |
| `forgone_nav_pct` | 净值口径 = 收益 × 本该下的仓位 · **仓位三级来源都空 ⇒ NULL**,不编 |

`unfilled_kind` 取值:
- `fired_not_filled` —— 扳机**真响过**且有基准价 ⇒ **真机会成本**(纸面成交了,我们没有)
- `level_never_reached` —— 挂的限价市场没给到 ⇒ **不是机会成本**(纸面同样没成交)
  实例 `300996`:扳机 `below N`,当天它反向涨停 N 收 N(偏离 +44%)。
  撤防是对的。算成「少赚 33.3%」= 给一笔正确的不下单记账。同批 `002049` 至今 −13.2%,
  没成交是**省了钱**。
- `never_armed` —— 下注单产出了但扳机没建 ⇒ 链路断,不是机会成本
- `court_killed` —— 裁决庭主动撤防 ⇒ 是决定,不是损失

## 铁律核对

- **铁律 33**(加列必 refresh view):真核 `pg_views` 引用 `shadow_positions` 的 view = **0 个** ⇒ 不含 view 重建
- **铁律 35**(expand/contract):纯 expand(只加列)· 运行中旧代码不写这四列 ⇒ 无错位窗
- 四列**全可空**:算不出就留空(降级看得见),不填 0 假装算过 —— 0 与「没算」在这里含义完全不同
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0142"
down_revision = "0141"
branch_labels = None
depends_on = None

_KIND_CHECK = (
    "unfilled_kind IS NULL OR unfilled_kind IN "
    "('fired_not_filled','level_never_reached','never_armed','court_killed')"
)


def upgrade() -> None:
    op.add_column(
        "shadow_positions",
        sa.Column(
            "unfilled_kind",
            sa.Text(),
            nullable=True,
            comment=(
                "未成交分类(DEC-193 P5)· fired_not_filled=真机会成本 / "
                "level_never_reached=限价没触达(**不是**机会成本,纸面同样没成交)/ "
                "never_armed=扳机没建 / court_killed=裁决庭撤防 · 🔴 四类经济含义不同,禁止相加"
            ),
        ),
    )
    op.add_column(
        "shadow_positions",
        sa.Column(
            "ref_price",
            sa.Numeric(14, 4),
            nullable=True,
            comment=(
                "反事实成交价 · 仅 fired_not_filled 有(= playbook_outcomes.basis_price)· "
                "level_never_reached **没有它就是没有**,不许拿限价档位冒充成交价"
            ),
        ),
    )
    op.add_column(
        "shadow_positions",
        sa.Column(
            "forgone_ret_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="从 ref_price 起算的前瞻收益(%)· 横轴只到 t5(playbook_outcomes 无 t20)",
        ),
    )
    op.add_column(
        "shadow_positions",
        sa.Column(
            "forgone_nav_pct",
            sa.Numeric(10, 5),
            nullable=True,
            comment=(
                "净值口径 = forgone_ret_pct × 本该下的仓位 · "
                "仓位三级来源(size_hint / suggested_pct / 按 P3 重算)全空 ⇒ NULL,**不编**"
            ),
        ),
    )
    op.create_check_constraint("ck_shadow_positions_unfilled_kind", "shadow_positions", _KIND_CHECK)


def downgrade() -> None:
    op.drop_constraint("ck_shadow_positions_unfilled_kind", "shadow_positions", type_="check")
    for col in ("forgone_nav_pct", "forgone_ret_pct", "ref_price", "unfilled_kind"):
        op.drop_column("shadow_positions", col)
