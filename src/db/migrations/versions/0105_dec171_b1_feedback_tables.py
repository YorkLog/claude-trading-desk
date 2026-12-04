"""DEC-171 批1 ③ · 反馈层新表 4 张(源竞赛登记/结算账本/规则登记/规则预算快照)+ 源种子

Revision ID: 0105
Revises: 0104
Create Date: 2026-08-01

⚠️ DEC-171 钦定(2026-08-01 · v4 全链重构批1 地基)· 重大变更需用户当场拍板
   施工权威 = modules/design_E_feedback.md §1.9/§2.1/§2.3(DDL 原样落地)

## 表清单(全新表 · 铁律 35 纯 expand)
   1. source_registry        源登记(新源必先登记才允许写 candidate_source · 闸门侧批2 接)
      种子 9 源:narrative_radar/leader_channel 按 R1 #11 裁定 seed muted(07-31 审计实证:
      t5 37.6%·负α / 27.6%·α−4.83)· industry_chain_map/market_fuse 新 key probation ·
      其余 active(r1_early 55.1% / user_self 54.8% / footprint 58.3% / sunday_briefing / system)
   2. source_contest_ledger  周结算账本(40 交易日窗 · winsorize±15pp · 半衰期 20d · 周日 19:00 job)
   3. rule_registry          规则登记(稳定 ID R-<task>-NNN · text_hash 防偷换统计)
   4. rule_budget_snapshot   规则预算快照(8k/任务 zero-sum · 周日 19:10 job · KPI-⑤ 直读)

## 真测验证(post-upgrade · 双库)
```sql
SELECT source_key, current_status FROM source_registry ORDER BY source_key;  -- 期望 9 行 · 2 muted
SELECT count(*) FROM source_contest_ledger;  -- 期望 0(首次结算周日跑)
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0105"
down_revision = "0104"
branch_labels = None
depends_on = None

_SEED_DATE = "2026-08-01"

# 源种子(design_E §1.1 清单 + R1 #11 初始状态裁定 · 依据=redesign_context 07-31 审计 t5 realized)
_SOURCE_SEED: list[dict[str, object]] = [
    {
        "source_key": "r1_early",
        "display_name": "R1 早期发现(SQL 漏斗)",
        "current_status": "active",
        "mute_reason": None,
    },
    {
        "source_key": "footprint_discovery",
        "display_name": "早期吸筹脚印",
        "current_status": "active",
        "mute_reason": None,
    },
    {
        "source_key": "user_self",
        "display_name": "用户自主提出",
        "current_status": "active",
        "mute_reason": None,
    },
    {
        "source_key": "sunday_briefing",
        "display_name": "周日方向正研",
        "current_status": "active",
        "mute_reason": None,
    },
    {
        "source_key": "system",
        "display_name": "系统兜底桶",
        "current_status": "active",
        "mute_reason": None,
    },
    {
        "source_key": "industry_chain_map",
        "display_name": "产业链地图埋伏(新 key · 旧 industry_chain 封存)",
        "current_status": "probation",
        "mute_reason": None,
    },
    {
        "source_key": "market_fuse",
        "display_name": "大盘保险丝专题(新源)",
        "current_status": "probation",
        "mute_reason": None,
    },
    {
        "source_key": "narrative_radar",
        "display_name": "叙事雷达(初始静音)",
        "current_status": "muted",
        "mute_reason": "seed:07-27~31 审计 t5 win N · 负α · R1 #11 裁定按历史实证 seed muted(影子计分流保恢复门可达)",
    },
    {
        "source_key": "leader_channel",
        "display_name": "龙头频道(初始静音)",
        "current_status": "muted",
        "mute_reason": "seed:07-27~31 审计 t5 win N · αNpp · R1 #11 裁定按历史实证 seed muted(影子计分流保恢复门可达)",
    },
]


def upgrade() -> None:
    # 1 · 源登记
    op.create_table(
        "source_registry",
        sa.Column("source_key", sa.Text, primary_key=True),
        sa.Column("display_name", sa.Text, nullable=False),
        sa.Column("first_seen", sa.Date, nullable=False),
        sa.Column(
            "current_status",
            sa.Text,
            nullable=False,
            server_default="probation",
            comment="probation(新源允许进庭·仓位7折)/active/muted(只进观察池·影子计分流保样本流动)",
        ),
        sa.Column("status_since", sa.Date, nullable=False),
        sa.Column("mute_reason", sa.Text, comment="最近一次静音理由快照"),
        sa.Column(
            "user_override_until", sa.Date, comment="override 粘性截止(4 周内 job 不得自动改状态)"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "current_status IN ('probation','active','muted')", name="ck_source_status"
        ),
        comment="DEC-171 批1 · 源竞赛登记表(design_E §1.1 · 防 candidate_source 拼写碎片化)",
    )
    seed_tbl = sa.table(
        "source_registry",
        sa.column("source_key", sa.Text),
        sa.column("display_name", sa.Text),
        sa.column("first_seen", sa.Date),
        sa.column("current_status", sa.Text),
        sa.column("status_since", sa.Date),
        sa.column("mute_reason", sa.Text),
    )
    op.bulk_insert(
        seed_tbl,
        [
            {
                "source_key": s["source_key"],
                "display_name": s["display_name"],
                "first_seen": _SEED_DATE,
                "current_status": s["current_status"],
                "status_since": _SEED_DATE,
                "mute_reason": s["mute_reason"],
            }
            for s in _SOURCE_SEED
        ],
    )

    # 2 · 周结算账本(PK(settle_date, source_key) 同日重跑幂等 upsert · consec 计数从上期行重 derive)
    op.create_table(
        "source_contest_ledger",
        sa.Column("settle_date", sa.Date, primary_key=True),
        sa.Column(
            "source_key",
            sa.Text,
            sa.ForeignKey("source_registry.source_key"),
            primary_key=True,
        ),
        sa.Column("window_n", sa.Integer, nullable=False, comment="窗口内决策数(40 交易日)"),
        sa.Column(
            "matured_n",
            sa.Integer,
            nullable=False,
            comment="t5 已回填数(<15=immature 不排名不静音)",
        ),
        sa.Column("win_n", sa.Integer),
        sa.Column("win_rate_pct", sa.Numeric(5, 2)),
        sa.Column(
            "avg_t5_alpha_w", sa.Numeric(8, 4), comment="winsorize±15pp + 半衰期20d 衰减加权"
        ),
        sa.Column("raw_avg_alpha", sa.Numeric(8, 4), comment="未处理均值(审计对照)"),
        sa.Column("score_rank", sa.Integer, comment="当期排名(immature 为 NULL)"),
        sa.Column("status_after", sa.Text, nullable=False, comment="本次结算后状态"),
        sa.Column(
            "consec_bad_wk",
            sa.Integer,
            nullable=False,
            server_default="0",
            comment="连续踩静音线周数(重跑幂等:从上一 settle_date 行纯函数重 derive 非自增 · R1 §3)",
        ),
        sa.Column("consec_good_wk", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "details", postgresql.JSONB, comment="co_source 计数/top_theme 集中度/override 记录"
        ),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        comment="DEC-171 批1 · 源竞赛周结算账本(design_E §1.9 · 周日 19:00 source_contest_settle 写)",
    )

    # 3 · 规则登记
    op.create_table(
        "rule_registry",
        sa.Column("rule_id", sa.Text, primary_key=True, comment="R-<task>-NNN 或 @v2 版本行"),
        sa.Column("task_id", sa.Text, nullable=False),
        sa.Column("rule_text", sa.Text, nullable=False),
        sa.Column(
            "text_hash", sa.Text, nullable=False, comment="文本变更强制 bump 版本(防偷换统计)"
        ),
        sa.Column("char_cost", sa.Integer, nullable=False),
        sa.Column("born_date", sa.Date, nullable=False),
        sa.Column("born_reason", sa.Text, comment="触发事件/DEC 引用"),
        sa.Column("scope_note", sa.Text, comment="适用场景(miscite 抽查依据)"),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("cited_n", sa.Integer, nullable=False, server_default="0"),
        sa.Column("supporting_n", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_cited_at", sa.Date),
        sa.CheckConstraint("status IN ('active','untested','deprecated')", name="ck_rule_status"),
        comment="DEC-171 批1 · 规则登记表(design_E §2.1 · 删除走周会+graveyard 防重新发明)",
    )
    op.create_index("ix_rule_registry_task", "rule_registry", ["task_id", "status"])

    # 4 · 规则预算快照(zero-sum 8k/任务 · 周会 12k · KPI-⑤ 规则字符数直读本表)
    op.create_table(
        "rule_budget_snapshot",
        sa.Column("audit_date", sa.Date, primary_key=True),
        sa.Column("task_id", sa.Text, primary_key=True),
        sa.Column(
            "total_chars",
            sa.Integer,
            nullable=False,
            comment="Layer3+显式 Read _shared+INSTRUCTIONS",
        ),
        sa.Column("budget_chars", sa.Integer, nullable=False, comment="8000(周会 12000)"),
        sa.Column("over_budget", sa.Boolean, nullable=False),
        sa.Column("delta_vs_prev", sa.Integer, comment="较上周变化(增且无 deprecated → 违规卡)"),
        sa.Column("details", postgresql.JSONB, comment="文件级字符分解"),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        comment="DEC-171 批1 · 规则预算快照(design_E §2.3 · 周日 19:10 rule_budget_audit 写 · 批1 先出 19 万字符基线账供批3 大赦)",
    )


def downgrade() -> None:
    op.drop_table("rule_budget_snapshot")
    op.drop_index("ix_rule_registry_task", table_name="rule_registry")
    op.drop_table("rule_registry")
    op.drop_table("source_contest_ledger")
    op.drop_table("source_registry")
