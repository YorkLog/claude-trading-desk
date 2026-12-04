"""0150 · `handoff_registry` 交接边台账(R13 · 2026-08-17).

## 它治什么

2026-08-17 审计的元发现:**系统 = 节点 + 边。我们一直在审节点,病全在边上。**

现有自检登记十几项,问的全是**节点问题**:任务跑了吗 / 产物有吗 / 会话死了吗 /
skill 调了吗。产业链深研的 `chain.md` 那条边在这些问题下**全绿**,而它已经废了 44 天。

一条交接边 = 上游产出 → 下游消费。健康要过**五问**:

| # | 问 | chain.md 当时的答案 |
|---|---|---|
| 1 | 起点对不对 —— 上游拿到该有的输入了吗 | ✅ |
| 2 | 产出真有吗 —— 有产物、且新鲜 | ✅ 17 份,最新昨天 |
| 3 | 🔴 **落点 = 读点吗** | ❌ 写 `var/`,读 `KB/`,中间要人搬 |
| 4 | 消费真发生吗 —— 读方读到的是**最新的**吗 | ❌ 读到了,但是 44 天前的 |
| 5 | 🔴 **断了会有人知道吗** | ❌ 零告警 |

**高危三特征**(命中两个即重点查):跨载体(`var/`→KB/git/`spaces.json`/沙箱)·
中间有人工动作 · **下游读到旧数据不报错**。
🔴 最毒的是第三条:**读不到会报错,读到旧的不会。**

## 🔴 刻意**不**登记的东西:PG 表边

`docs/generated/TABLES.md` 已经把「表 × 写方 × MCP 读 × 证据包 × L1/L2/L3」全量机器生成了,
而且**它是每次 ship 重跑的**。在这里再抄一份 = 铁律 40.3 #1「能引用就不要复制」的反面,
必漂。

⇒ 本表的范围 = **`TABLES.md` 结构上看不见的那些边**:
1. **非 PG 载体**(`var/` 文件 / KB markdown / git / `spaces.json` / 沙箱 / 飞书卡 / HTML)
2. **载体是 PG 但消费只是「看有没有」不看内容** —— 表级索引会显示「有读方」而内容无人消费
   (真核:读 `cowork_outputs` 的 15 个模块里 13 个是 watchdog/推送/巡逻,**只有 1 个真消费内容**)
3. **spec 层声明的任务→任务交接**(`TABLES.md` 的 L1/L2/L3 列只答「提到过」,不答「真交接」)

机器筛出的范围(2026-08-17 真跑):146 job / 73 模块中 **29 个模块**的产物触及非 PG 载体。

## 为什么是表不是 md

`pending_work`(PG 表 · 有 MCP 读写口 · 有到期触发)从不漏;
`SYSTEM_ISSUES_BACKLOG`(纯 md · 零机器面)必漏。
**把一个高频低注意力的动作交给零机器面的载体,漏是必然的,不是偶然的。**

## `verify` 语法沿用台账那套(不新发明)

`sql:` / `pytest:` / `absent:` / `exists:` / `fresh:` / `manual` —— 走
`src/fetch/issue_verify.py::run_one` 同一个 runner(含恒真判据拦截)。
🔴 **写不出判据就如实写 `manual`,不许拿恒真判据占位** —— 那会让系统把断掉的边
报成健康,比没有判据更坏(铁律 40.1 同款条款)。

⚠️ R13 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/audits/DESIGN-2026-08-17-FINAL-research-chain-remediation.md §11 R13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0150"
down_revision = "0149"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "handoff_registry",
        sa.Column(
            "edge_key",
            sa.Text,
            nullable=False,
            comment="边的稳定标识 · 形如 'industry_chain_research→chain.md→KB'",
        ),
        sa.Column("producer", sa.Text, nullable=False, comment="上游:任务名 / job operation / 人"),
        sa.Column("consumer", sa.Text, nullable=False, comment="下游:任务名 / job / MCP / 人"),
        sa.Column(
            "artifact", sa.Text, nullable=False, comment="产物:表名 / 文件路径模式 / KB 目录"
        ),
        sa.Column(
            "handoff_kind",
            sa.Text,
            nullable=False,
            comment="pg / file / kb / git / layer2 / sandbox / feishu / spec",
        ),
        sa.Column(
            "human_step",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="🔴 高危标记:中间有没有人工动作(chain.md 就死在这里 44 天)",
        ),
        sa.Column(
            "stale_is_silent",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="🔴 最毒的一条:下游读到**旧数据**会不会报错。false=会报错;true=不会",
        ),
        sa.Column(
            "expected_freshness_days",
            sa.Integer,
            comment="应更新频率(天)· NULL = 事件驱动,不按日历判",
        ),
        sa.Column(
            "verify",
            sa.Text,
            comment="机器判据 sql:/pytest:/absent:/exists:/fresh:/manual · 约定「判据为真 = 这条边是通的」",
        ),
        sa.Column("last_verified", sa.DateTime(timezone=True), comment="日跑 job 回写"),
        sa.Column(
            "status",
            sa.Text,
            nullable=False,
            server_default="unknown",
            comment="ok / broken / stale / no_criterion / unknown · 日跑 job 回写",
        ),
        sa.Column("note", sa.Text, comment="边级五问答不出③④ 的,把原因写这里"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("edge_key", name="pk_handoff_registry"),
        sa.CheckConstraint(
            "handoff_kind IN ('pg','file','kb','git','layer2','sandbox','feishu','spec')",
            name="ck_handoff_kind",
        ),
        sa.CheckConstraint(
            "status IN ('ok','broken','stale','no_criterion','unknown')",
            name="ck_handoff_status",
        ),
        # 🔴 高危边必须有判据或明确写 manual —— 「人工环节 + 旧数据不报错」正是 chain.md 的形状,
        #   这种边如果连判据都没有,等于登记了一个自己也不看的清单。
        sa.CheckConstraint(
            "NOT (human_step AND stale_is_silent) OR verify IS NOT NULL",
            name="ck_handoff_high_risk_needs_verify",
        ),
    )
    op.create_index("ix_handoff_status", "handoff_registry", ["status"])
    op.create_index("ix_handoff_high_risk", "handoff_registry", ["human_step", "stale_is_silent"])


def downgrade() -> None:
    op.drop_index("ix_handoff_high_risk", table_name="handoff_registry")
    op.drop_index("ix_handoff_status", table_name="handoff_registry")
    op.drop_table("handoff_registry")
