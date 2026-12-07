"""批0 0.6 · 规则预算账加 enabled / 载荷分类 / INSTRUCTIONS 漂移三列

Revision ID: 0119
Revises: 0118
Create Date: 2026-08-09

⚠️ 批0 钦定(2026-08-09 · 用户拍板(略))· 重大变更需当场拍板
   施工单 = docs/BATCH0-2026-08-09.md §0.6

## 这张账现在为什么没用(真核 @2026-08-08 快照)

不是数字算错了 —— `rule_budget.py` 的字符口径本来就是 `len(text)`(不是 `wc -c`),
这一点复核过是对的。**错的是信噪比**:

    快照 23 个任务 · **19 个超预算**
    其中 enabled 的只有 **5 个**(industry_chain_research 155,783 / weekly_review 103,314 /
                                eod_log 20,868 / anchor_daily_recalib 15,344 / daily_council 8,451)
    ⇒ **74% 的「超预算」行是已停用任务的死重**

周会拿这张账做规则预算评审时,要在 19 行里自己认出那 5 行 —— 认不出来就等于没有这张账。
总账口径同样失真:1,759,481 字符里 enabled 只占 327,494 = **18.6%**(死重 81.4%)。

## 三个真缺口(每个都影响「这张账能不能用」)

1. **`enabled` 缺列**:遍历源是**文件系统目录**(`scan_task_specs` 扫
   `cowork-projects-source/scheduled-tasks/*/SKILL.md`),而 enabled 只存在于 Layer2
   注册表(`scheduled-tasks.json`)—— 账上根本没有这个维度。

2. **遍历源漏任务**:`industry_chain_research_wed`(**enabled** · 周三档)
   **没有自己的 Layer3 目录** —— 它的 Layer1 stub 明写「Read
   `industry_chain_research/SKILL.md` 全文 · 与周日同一份 spec」⇒ 按目录遍历**完全不入账**。
   真实负载 = **155,783 字符**(与周日档同一份),而不是此前估的 122k。
   ⚠️ 但**不能简单改成「按 Layer2 遍历」**:Layer2 里还挂着 `sunday_briefing_prep`
   (disabled · stub 616 字符 · 自称「⛔ 已退役(DEC-163 批4 · 2026-07-12 Q4c 用户拍板)·
   待用户在 Cowork UI 删除」—— 至今 28 天没删)。硬遍历会把已退役 stub 也拉进账。
   ⇒ 正解 = **Layer2 遍历 + 带 enabled + 解析 stub 真实指向的 Layer3 路径**(不按 task 名猜目录)。

3. **INSTRUCTIONS 读的是 git 副本,不是 LLM 真读的那份**:`run_rule_budget_audit` 读
   `cowork-projects-source/<project>/INSTRUCTIONS.md`,而 LLM 真正加载的是 `spaces.json`
   里手贴的第 9 层载体。已有 `instructions_drift_check`(16:40)在对账,**预算账没接它**
   ⇒ 账面负载与真实负载可能长期不等而无人知。

## 本 migration 只做 expand(铁律35)

加四列、全可空、无回填、不动任何既有列 —— 旧代码读老列照常工作。
`payload_kind` 记载荷分类(`llm_read` / `bash_exec`):`_shared/postflight_check.py`
28,363 字符是 **Bash 跑的脚本**、`DASHBOARD_TEMPLATE.html` 4,233 是渲染模板,
两者都被 `_SHARED_REF_RE`(正则含 `.py`/`.html`)计成了「LLM 要读的规则」。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0119"
down_revision = "0118"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # enabled:该 task 在 Layer2 注册表里是否启用(None = Layer2 查不到,如实标不猜)
    op.add_column("rule_budget_snapshot", sa.Column("task_enabled", sa.Boolean(), nullable=True))
    # llm_read_chars:剔除 bash_exec 类载荷后的「LLM 真要读的字符」
    op.add_column("rule_budget_snapshot", sa.Column("llm_read_chars", sa.Integer(), nullable=True))
    # instructions_ui_chars:spaces.json 手贴副本的真实字符数(LLM 真读的那份)
    op.add_column(
        "rule_budget_snapshot", sa.Column("instructions_ui_chars", sa.Integer(), nullable=True)
    )
    # instructions_drift:git 副本与 UI 副本是否不一致(True = 账面负载不等于真实负载)
    op.add_column(
        "rule_budget_snapshot", sa.Column("instructions_drift", sa.Boolean(), nullable=True)
    )
    # 周会只关心 enabled 且超预算的那几行 —— 给它一条索引,别让人在 19 行里自己挑
    op.create_index(
        "ix_rule_budget_enabled_over",
        "rule_budget_snapshot",
        ["audit_date", "task_enabled", "over_budget"],
    )


def downgrade() -> None:
    op.drop_index("ix_rule_budget_enabled_over", table_name="rule_budget_snapshot")
    op.drop_column("rule_budget_snapshot", "instructions_drift")
    op.drop_column("rule_budget_snapshot", "instructions_ui_chars")
    op.drop_column("rule_budget_snapshot", "llm_read_chars")
    op.drop_column("rule_budget_snapshot", "task_enabled")
