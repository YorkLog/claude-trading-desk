"""DEC-171 批1 ③ · 研究资产层新表 3 张(覆盖档案/工单队列/覆盖名单)+ v_dossier_current 视图

Revision ID: 0104
Revises: 0103
Create Date: 2026-08-01

⚠️ DEC-171 钦定(2026-08-01 · v4 全链重构批1 地基)· 重大变更需用户当场拍板
   施工权威 = modules/design_A_dossier.md §3.1/§5.1/§6.3(DDL 原样落地)

## 表清单(全新表 · 铁律 35 纯 expand)
   1. coverage_dossier   档案 append-only 版本表(14 维 full / 6 维 light · 估值锚/kill 底稿机读)
      + v_dossier_current 视图(DISTINCT ON (code) 最新 active 版 · 闸门13/证据包/法庭唯一读口)
      ⚠️ 视图用 SELECT * · 未来给 coverage_dossier ADD COLUMN 必须同段 DROP+CREATE 本视图(铁律 33)
   2. dossier_queue      覆盖工单队列(状态机范式照抄 trigger_ledger · 幂等 uq_dq_open)
   3. coverage_universe  Tier 名单登记表(周会唯一写方 · 4 读方已落名 design_A §6.3)

## 真测验证(post-upgrade · 双库)
```sql
SELECT table_name FROM information_schema.tables WHERE table_name IN
 ('coverage_dossier','dossier_queue','coverage_universe');
SELECT viewname FROM pg_views WHERE viewname='v_dossier_current';
SELECT indexname FROM pg_indexes WHERE tablename='dossier_queue';  -- 期望含 idx_dq_pick + uq_dq_open
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0104"
down_revision = "0103"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1 · 覆盖档案(append-only:任何刷新=新行 version_n+1 · 旧行 status→stale · retired 不删行)
    op.create_table(
        "coverage_dossier",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column(
            "name", sa.String(32), nullable=False, comment="闸门12 真核名(stocks 表取 · 不手写)"
        ),
        sa.Column("dossier_type", sa.String(8), nullable=False, comment="full(14维)/light(6维)"),
        sa.Column("version_n", sa.Integer, nullable=False, comment="每 code 递增"),
        sa.Column("supersedes_id", sa.BigInteger, sa.ForeignKey("coverage_dossier.id")),
        sa.Column(
            "refresh_scope",
            sa.String(12),
            nullable=False,
            server_default="all",
            comment="all/incremental(增量版未刷维度复制上一版并标 carried_from)",
        ),
        sa.Column("status", sa.String(8), nullable=False, server_default="active"),
        sa.Column(
            "bet_eligible", sa.Boolean, nullable=False, comment="魔鬼终审下注资格(否决≠档案不入库)"
        ),
        sa.Column("veto_reason", sa.Text, comment="否决理由 ≥50 字必附反证数据(反向证据门对称)"),
        sa.Column(
            "track_affinity", postgresql.JSONB, nullable=False, comment='["core","swing"] 多选'
        ),
        sa.Column("thesis_statement", sa.Text, nullable=False),
        sa.Column("comprehensive_score", sa.Numeric(4, 2), comment="14 维加权(沿 skill-13 权重)"),
        sa.Column(
            "dims",
            postgresql.JSONB,
            nullable=False,
            comment="{D1:{score,summary,fields,citations,carried_from},...}",
        ),
        sa.Column(
            "valuation_anchor",
            postgresql.JSONB,
            nullable=False,
            comment="{low,mid,high,method,key_assumptions[],as_of_price,as_of_date,pe_ttm_pctile}",
        ),
        sa.Column(
            "kill_conditions",
            postgresql.JSONB,
            nullable=False,
            comment="canonical schema(R1 §4-3):[{condition_text,type,threshold,monitor_source,horizon_applicability}] · 持仓票 kill 唯一裁决依据仍=holding_thesis(档案=上游底稿)",
        ),
        sa.Column(
            "capital_profile", postgresql.JSONB, comment="五主体筹码性格初判(与 20:03 标签互为基线)"
        ),
        sa.Column(
            "confidence", sa.SmallInteger, nullable=False, comment="五件套 · 落库不上卡(决议7)"
        ),
        sa.Column("falsification", sa.Text, nullable=False, comment="五件套 ≥50 字"),
        sa.Column(
            "citations", postgresql.JSONB, nullable=False, comment="五件套 4 类 + DOSSIER 第5类"
        ),
        sa.Column("training_data_pct", sa.Numeric(4, 3), nullable=False, comment="五件套 <0.10"),
        sa.Column(
            "anchor_stale_flag",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
            comment="anchor_daily_recalib 机械打旗(偏离 >20%full/15%light)",
        ),
        sa.Column("produced_by", sa.String(64), nullable=False, comment="task run 血缘标识"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("dossier_type IN ('full','light')", name="ck_dossier_type"),
        sa.CheckConstraint("refresh_scope IN ('all','incremental')", name="ck_dossier_scope"),
        sa.CheckConstraint("status IN ('active','stale','retired')", name="ck_dossier_status"),
        sa.UniqueConstraint("code", "version_n", name="uq_dossier_code_version"),
        comment="DEC-171 批1 · 覆盖档案 append-only 版本表(研究资产 · design_A §5.1)",
    )
    op.create_index("ix_dossier_code_status", "coverage_dossier", ["code", "status"])

    # 视图:每 code 最新 active 版(闸门13/证据包 §1.5/法庭 唯一机械读口)
    # ⚠️ SELECT * 展开于 CREATE 时(铁律 33)· 未来 ADD COLUMN 必须同段 DROP+CREATE 本视图
    op.execute(
        """
        CREATE VIEW v_dossier_current AS
          SELECT DISTINCT ON (code) * FROM coverage_dossier
          WHERE status = 'active' ORDER BY code, version_n DESC
        """
    )

    # 2 · 覆盖工单队列(design_A §3.1 DDL 原样)
    op.create_table(
        "dossier_queue",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column("dossier_type", sa.String(8), nullable=False),
        sa.Column("refresh_scope", sa.String(12), nullable=False, server_default="all"),
        sa.Column(
            "affected_dims", postgresql.JSONB, comment="['D3','D6','D14'] · incremental 时必填"
        ),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("requested_by", sa.String(32), nullable=False),
        sa.Column("priority_score", sa.Integer, nullable=False, comment="design_A §3.2 公式"),
        sa.Column("status", sa.String(12), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.SmallInteger, nullable=False, server_default="0"),
        sa.Column("scheduled_for", sa.Date, comment="预计执行晚 · NULL=尽快"),
        sa.Column("result_dossier_id", sa.BigInteger, sa.ForeignKey("coverage_dossier.id")),
        sa.Column("fail_note", sa.Text),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("dossier_type IN ('full','light')", name="ck_dq_type"),
        sa.CheckConstraint("refresh_scope IN ('all','incremental')", name="ck_dq_scope"),
        sa.CheckConstraint(
            "reason IN ('pre_bet_gate','holding_event','holding_cycle','event_earnings',"
            "'event_announcement','event_price','event_flow','event_thesis_boundary',"
            "'event_pledge','monthly_baseline','direction_map_precover','upgrade_to_full','manual')",
            name="ck_dq_reason",
        ),
        sa.CheckConstraint(
            "status IN ('queued','in_progress','done','failed','cancelled','superseded')",
            name="ck_dq_status",
        ),
        comment="DEC-171 批1 · 覆盖工单队列(17:00 流水线取单 · 20:15 事件扫描写方)",
    )
    op.execute(
        """
        CREATE INDEX idx_dq_pick ON dossier_queue (status, priority_score DESC, created_at)
            WHERE status = 'queued'
        """
    )
    # 幂等:同 code 同 reason 未完成工单不重复开(入队 job 做合并 UPDATE:优先级取 max/维度取并集)
    op.execute(
        """
        CREATE UNIQUE INDEX uq_dq_open ON dossier_queue (code, reason)
            WHERE status IN ('queued','in_progress')
        """
    )

    # 3 · 覆盖名单登记表(周会唯一写方 · zero-sum 裁定留痕 · 出名单软删可重进)
    op.create_table(
        "coverage_universe",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column(
            "tier", sa.Text, nullable=False, comment="H(持仓)/A_full(core 埋伏 ≤15)/A_light(≤25)"
        ),
        sa.Column("added_by", sa.Text, nullable=False),
        sa.Column("note", sa.Text, comment="进出名单理由(zero-sum 裁定留痕)"),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("tier IN ('H','A_full','A_light')", name="ck_coverage_tier"),
        comment="DEC-171 批1 · 档案覆盖名单(读方:事件扫描范围/周日积压批选单/名单卡/覆盖率仪表 · design_A §6.3)",
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_coverage_universe_active ON coverage_universe (code)
            WHERE removed_at IS NULL
        """
    )


def downgrade() -> None:
    op.drop_table("coverage_universe")
    op.drop_table("dossier_queue")
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.drop_index("ix_dossier_code_status", table_name="coverage_dossier")
    op.drop_table("coverage_dossier")
