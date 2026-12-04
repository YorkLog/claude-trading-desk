"""0130 · `verifiable_claims` 可证伪声明回路(2026-08-15 · 阶段 0 A 项 · 机器⑦)

## 为什么建这张表(DESIGN-C 漏掉的第七台机器)

系统每天产生大量**声明**,但没有一条统一的「声明 → 到期 → 机械判定 → 落库」回路:

| 声明 | 现状(2026-08-15 真核) |
|---|---|
| 决策的 `falsification` | 7 月起 **636/648 已填 · 均长 358 字 · 带 ①②③④ 编号子句** —— 而 `recommendation_outcomes.hit_falsifiable` **82 行全 NULL**,从上线起没有任何东西判过它 |
| 告警 | 报了就报了,没人判真假 ⇒ 假阳性率不可知(C 项要读的正是这个) |
| D8.1 挑战 agent | 它存在的**全部理由**就是改变判断 —— 而「改没改」从没被测过 |
| 常量 | 写下后没人复核它是否已饱和/失效 |

⇒ 五处同型 ⇒ 按项目自己的 YAGNI 规矩(同类 <3 次不抽象,这里有 4-5 次)**抽象是正确的**:
   机制建一次,四处接进去。

## 🔴 为什么是「结构化子句」而不是「解析散文」

`falsification` 是 LLM 写的自然语言。**解析散文是个陷阱**:正则抽取只能覆盖最规整的那几种句式,
低召回率却会在台账上显示成「已覆盖」—— 这正是本项目反复栽的那个形状(铁律 39)。

⇒ 正解 = **在写入时要结构**:`record_decision` 收一个可选的 `falsification_clauses` 数组,
每条子句自带 `condition_json` 与 `due_at`。**expand/contract 两段**:
- **expand(现在)**:字段 optional + 填充率遥测
- **contract(填充率稳定后)**:转 required

⚠️ 存量 636 条散文**不做回溯解析**,也不假装它们被覆盖了 —— 它们的 verdict 就是「无结构化子句」,
在账上看得见。这是诚实的零,不是伪装的覆盖。

## 判定语义(命名刻意不用 true/false)

`verdict`:
- `pending`       尚未到期
- `triggered`     🔴 **证伪条件命中 ⇒ 原判断被推翻**
- `not_triggered` 到期未命中 ⇒ 原判断此项未被证伪
- `undecidable`   **数据不足或条件非机械可判**(如「公告全文显示标的为产业类新业务」)——
                  这是**正确读数不是失败**,且必须可计数:undecidable 占比是这套机制的能力边界仪表
- `expired`       到期时标的已不在观察面(清仓/退市等)· 与 undecidable 分开,原因不同

🔴 **双向验收**(纪律 3):有 claim 到期未判 = 红;判定结果**全落一档**(全 triggered 或全
not_triggered)= 红 —— 那说明判据没有区分力,和「没判」一样没用。

⚠️ 0130 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0130"
down_revision = "0129"
branch_labels = None
depends_on = None

#: 四类声明 —— 后两类**本轮只留槽不产数据**,阻塞依据写在这里(铁律 41.1 硬条款)
#: - `alert`:producer 需要 `alert_history.falsify_condition` 列,那是 **C 项**的活(具名阻塞)
#: - `constant_saturation`:producer 需要 `constant_registry` 表,那是 **D 项**的活(表现在不存在)
#: 两者都满足铁律 41.2 三判据:真阻塞(那两个载体确实不存在)· 真子集(evaluator 分派表已留位)·
#: 等待自产解药(C/D 就在本阶段紧随其后)。
_CLAIM_TYPES = ("falsification", "challenge_stance", "alert", "constant_saturation")
_VERDICTS = ("pending", "triggered", "not_triggered", "undecidable", "expired")


def upgrade() -> None:
    def _in(vals: tuple[str, ...]) -> str:
        return ", ".join(f"'{v}'" for v in vals)

    op.create_table(
        "verifiable_claims",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("claim_type", sa.Text, nullable=False),
        sa.Column(
            "subject_ref",
            sa.Text,
            nullable=False,
            comment="声明的主体 · 形如 'decision:1234' / 'alert:cowork_stuck' / 'constant:POOL_CAP'",
        ),
        sa.Column(
            "code", sa.Text, comment="标的裸码(有则填 · 让 evaluator 不必再解析 subject_ref)"
        ),
        sa.Column(
            "clause_no", sa.Integer, comment="同一主体内的子句序号(对应 falsification 的 ①②③)"
        ),
        sa.Column(
            "claim_text", sa.Text, nullable=False, comment="人读的原话 · 判定报告要能引回原文"
        ),
        sa.Column(
            "condition_json",
            sa.JSON,
            comment="机械判据 · {metric, op, value, window_days, consecutive, aggregate} · "
            "NULL 或 mechanical=false ⇒ 判 undecidable(不是失败,是能力边界)",
        ),
        sa.Column("due_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("verdict", sa.Text, nullable=False, server_default="pending"),
        sa.Column("verified_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("evidence_json", sa.JSON, comment="判定时读到的真值 + 取数口径(事后可复算)"),
        sa.Column(
            "undecidable_reason", sa.Text, comment="undecidable 的具体原因(用于统计能力边界)"
        ),
        sa.Column(
            "origin",
            sa.Text,
            nullable=False,
            server_default="producer",
            comment="producer=生产链写入 / manual_seed=人工结构化的真实子句(验证用 · 统计需可剔除)",
        ),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint(f"claim_type IN ({_in(_CLAIM_TYPES)})", name="ck_vc_type"),
        sa.CheckConstraint(f"verdict IN ({_in(_VERDICTS)})", name="ck_vc_verdict"),
        sa.CheckConstraint(
            "(verdict = 'pending') = (verified_at IS NULL)", name="ck_vc_verified_at_consistent"
        ),
        sa.UniqueConstraint("claim_type", "subject_ref", "clause_no", name="uq_vc_subject_clause"),
        comment=(
            "可证伪声明回路(0130 · 2026-08-15 · 阶段 0 A 项 · 机器⑦)· "
            "声明→到期→机械判定→落库 · 四类 producer 共用一套 evaluator 分派 · "
            "🔴 存量散文 falsification 不做回溯解析(低召回会伪装成已覆盖)· "
            "双向验收:到期未判=红 / 判定全落一档=红(判据无区分力)"
        ),
    )
    op.create_index(
        "ix_vc_due_pending",
        "verifiable_claims",
        ["due_at"],
        postgresql_where=sa.text("verdict = 'pending'"),
    )
    op.create_index("ix_vc_type_verdict", "verifiable_claims", ["claim_type", "verdict"])
    op.create_index("ix_vc_subject", "verifiable_claims", ["subject_ref"])


def downgrade() -> None:
    op.drop_index("ix_vc_subject", table_name="verifiable_claims")
    op.drop_index("ix_vc_type_verdict", table_name="verifiable_claims")
    op.drop_index("ix_vc_due_pending", table_name="verifiable_claims")
    op.drop_table("verifiable_claims")
