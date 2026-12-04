"""0137 · `data_quality_tier` 三层质量标签落库 + 校准读数加口径版本维(2026-08-16 · 阶段 1 项1)

## 两件事同一批,因为它们是同一个病的两半

**机器③(DESIGN-C §1)**:判断层与度量层混用同一个量 ——
> 下游读到一个数,**无法知道它是量出来的还是想出来的**。

**DEC-183 §7**:校准统计混用不同口径的样本 ——
> 下游读到一个胜率,**无法知道它是哪一版口径下算出来的**。

前者是「这个数是什么」,后者是「这个数下面的样本是什么」。两条都是**溯源缺位**,
业界给的也是同一个解法(分层数据管理 + 溯源:「捕获每个流水线阶段的溯源、变换、版本、
质量指标与归属」)。

---

## ① `data_quality_tier` —— 字段级质量层 + 数据契约要件

代码侧单一真相在 `src/core/quality_tier.py`(**注册表本体在代码里**,本表是它的落库镜像,
由 `scripts/seed_data_quality_tier.py` 幂等灌入)。为什么两边都要:

- **代码侧**:`worst()` 要在 20:08 build 路径里被调用来算派生量的层,不能走 DB 往返
- **DB 侧**:MCP / SQL / `gen_system_map` 契约校验(阶段 2 线B)要能 JOIN 它

契约四问全部 NOT NULL(**回答什么问题 / 单位与值域 / 声明的消费方 / 无数据时返什么**)——
写不出这四个的字段,就是机器① 的下一个受害者。

🔴 **`falsifiable_by` 对 L3 强制**(CHECK 约束):机器③ 的第二条铁律「L3 必须可证伪」
在此机械化。写不出「什么情况下算它错了」的 LLM 判断,不许进决策面。

🔴 **刻意 _不_ 加的约束**:「L3 不得单独作为闸门」**没有**做成 CHECK。
真核下来 `coverage_dossier.bet_eligible` / `shortlist.gate` 正是这样的闸,
而它是「先覆盖后下注」(DEC-171 资格门)的全部载体 —— 照铁律① 字面加 CHECK,
等于**拆掉档案门**,两条钦定在这里正面冲突。按**铁律 41.6**:列冲突 → 问用户,不自行改。
⇒ 落地形态 = `quality_tier.l3_sole_gates()` 枚举 + 进 18:20 运维日报,**让冲突可见,不静默消化**。

---

## ② `calibration_metrics_daily.spec_cohort` —— 口径版本维

DEC-183 §7:切点**只能用口径变更日**(与结果无关)、**事先声明**、**零删除**。
三个真实切点见 `src/core/spec_cohort.py`。

真核 @2026-08-16 首跑读数(也是加这一维的全部理由):

    段            校准配对   BSS       ECE
    C0_pre_CAL02      20   −0.1905   0.2000
    C1_CAL02         218   −0.0565   0.1257
    C2_DEC163b1      206   −0.0698   0.1900
    C3_DEC171v4       51   −0.1779   0.2301   ← 当前口径
    不分段(旧读数)  495   −0.0516   0.1461

⇒ ① **当前口径只占 10.3% 的样本**,在用读数近九成来自已作废口径;
   ② **不分段的数在美化现状**(−0.0516 vs 当前口径 −0.1779);
   ③ **core 轨在当前口径下配对样本 = 0**(C1 54 / C2 12 / C3 **0**),而 C1 那段 BSS = −1.2158。
在此之前这三条全部不可见 —— 因为没有任何地方记「这条样本属于哪个口径」。

⚠️ **不删任何一段、不加权、不排除** —— 本批只贴标签。谁该被排除是读数方的显式决定。

⚠️ 阶段 1 项1 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/audits/DESIGN-2026-08-15-C-root-cause-program.md §1 机器③ +
     docs/decisions/DEC-183-remove-winrate-maturity-gates-2026-08-16.md §7
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0137"
down_revision = "0136"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_quality_tier",
        sa.Column(
            "field_key",
            sa.Text,
            nullable=False,
            comment="'表.列' / 'pack.段.字段' / 'shortlist.列' · 与 src/core/quality_tier.py 同键",
        ),
        sa.Column(
            "tier", sa.Text, nullable=False, comment="L1 机器真值 / L2 外部推导 / L3 本系统判断"
        ),
        sa.Column(
            "l3_kind", sa.Text, comment="tier=L3 时:llm(LLM 判断)/ design_constant(判断常量)"
        ),
        sa.Column("produced_by", sa.Text, nullable=False, comment="谁产的(模块 / 任务 / 外部源)"),
        sa.Column("question", sa.Text, nullable=False, comment="契约①:这个字段回答什么问题"),
        sa.Column("unit_domain", sa.Text, nullable=False, comment="契约②:单位与值域"),
        sa.Column(
            "consumers", sa.JSON, nullable=False, comment="契约③:声明的消费方(阶段2 据此对账)"
        ),
        sa.Column(
            "on_missing", sa.Text, nullable=False, comment="契约④:无数据时返什么(治静默返空)"
        ),
        sa.Column(
            "gate_role",
            sa.Text,
            nullable=False,
            server_default="display",
            comment="gate 单独定生死 / rank 进排序键 / input 进公式 / display 只给人看",
        ),
        sa.Column("falsifiable_by", sa.Text, comment="L3 必填:什么情况下算它错了"),
        sa.Column("varies_by_row", sa.Text, comment="层逐行不同时,记录逐行出处的字段名"),
        sa.Column(
            "owner_ref", sa.Text, comment="指向另一注册表(如 constant_registry:KEY)· 防重复管理"
        ),
        sa.Column("notes", sa.Text),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("field_key", name="pk_data_quality_tier"),
        sa.CheckConstraint("tier IN ('L1','L2','L3')", name="ck_dqt_tier"),
        sa.CheckConstraint(
            "gate_role IN ('gate','rank','input','display')", name="ck_dqt_gate_role"
        ),
        # 🔴 机器③ 铁律②「L3 必须可证伪」的机械化 —— 写不出证伪条件的判断不许进决策面
        sa.CheckConstraint(
            "tier <> 'L3' OR (falsifiable_by IS NOT NULL AND l3_kind IS NOT NULL)",
            name="ck_dqt_l3_needs_falsifiable",
        ),
    )
    op.create_index("ix_dqt_tier_role", "data_quality_tier", ["tier", "gate_role"])

    # ② 校准读数加口径版本维(DEC-183 §7)· PK 扩位 ⇒ 同一天可并存多段读数
    op.add_column(
        "calibration_metrics_daily",
        sa.Column(
            "spec_cohort",
            sa.Text,
            nullable=False,
            server_default="__all__",
            comment="口径版本段(src/core/spec_cohort.py)· '__all__'=不分段的全窗读数(与旧行同义)",
        ),
    )
    op.drop_constraint("pk_calibration_metrics_daily", "calibration_metrics_daily", type_="primary")
    op.create_primary_key(
        "pk_calibration_metrics_daily",
        "calibration_metrics_daily",
        ["date", "account_id", "track", "spec_cohort"],
    )


def downgrade() -> None:
    op.drop_constraint("pk_calibration_metrics_daily", "calibration_metrics_daily", type_="primary")
    op.execute("DELETE FROM calibration_metrics_daily WHERE spec_cohort <> '__all__'")
    op.create_primary_key(
        "pk_calibration_metrics_daily",
        "calibration_metrics_daily",
        ["date", "account_id", "track"],
    )
    op.drop_column("calibration_metrics_daily", "spec_cohort")
    op.drop_index("ix_dqt_tier_role", table_name="data_quality_tier")
    op.drop_table("data_quality_tier")
