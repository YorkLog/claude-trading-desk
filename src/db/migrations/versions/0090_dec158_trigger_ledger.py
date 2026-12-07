"""DEC-158 Batch B1 · trigger_ledger 触发器独立台账表(expand-only)+ 遗留 JSONB 回灌

Revision ID: 0090
Revises: 0089
Create Date: 2026-07-04

⚠️ DEC-158 钦定(2026-07-04 · 用户拍板 §2-3/§2-4)· 重大变更需用户当场拍板
详见 docs/proposals/DEC-158-PLAN-execution-chain-overhaul-2026-07-04.md §4 Batch B

## 为什么(根因 · 审计 §1)

armed_triggers 只活在 candidate_pool JSONB:94 只武装/134 触发器里 fired 未清 45 +
过期未清 24 = 51.5% 死触发器;无撤防 API(evening「撤防」只是文字);三写方
(r1_leader/record_decision/trigger_scan)整组 COALESCE 互相覆盖(07-03 lhb 武装被
r1_leader 每日重建抹掉实证);armed_by unknown 13。

## 改动(本 migration = expand-only · 铁律 35 两段式之第一段)

1. 新建 trigger_ledger:触发器全生命周期台账(armed→fired/expired/disarmed/replaced ·
   fired 行永久留存 + disposed_at/disposed_action 处置登记)。
2. 回灌:candidate_pool.armed_triggers JSONB 既有触发器逐条导入 ledger(状态按
   fired_at/expiry 推导 · armed_by 缺省 'unknown' · 数字 value 才进 value 列 ·
   event 文字并入 confirm)——fired/expired 历史不丢(51.5% 死触发器进台账受管)。
3. 回灌后去重(同 code+armed_by+trigger_type 多条 armed 只留最新 · 其余标 replaced)
   → 再建 partial UNIQUE 索引(幂等 upsert 键 · B2 合并语义底座)。

candidate_pool.armed_triggers JSONB 过渡期双写(ledger 为主 + 镜像供旧读方)· 收口
contract 另立后续小 DEC(铁律 35 · 本案不做)。无关联 view → 铁律 33 N/A。

## 真核现状(动手前 · live PG 2026-07-04)

head=0089 · candidate_pool(code PK/armed_triggers JSONB)· 无 trigger_ledger。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0090"
down_revision: str | Sequence[str] | None = "0089"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 数字判定(value/fired_price 只收纯数字 · event 文字 value 并入 confirm)
_NUM_RE = r"^-?[0-9]+(\.[0-9]+)?$"
# ISO 日期头(expiry/armed_at/fired_at 宽松解析 · 垃圾串不炸 migration)
_DATE_RE = r"^\d{4}-\d{2}-\d{2}"

_BACKFILL_SQL = f"""
INSERT INTO trigger_ledger
    (code, trigger_type, value, confirm, expiry, action_on_fire,
     armed_by, armed_at, status, fired_at, fired_price)
SELECT
    cp.code,
    CASE WHEN t->>'type' IN ('above', 'below', 'event') THEN t->>'type' ELSE 'event' END,
    CASE WHEN (t->>'value') ~ '{_NUM_RE}' THEN (t->>'value')::numeric END,
    NULLIF(concat_ws(' · ',
        CASE WHEN t->>'value' IS NOT NULL AND NOT ((t->>'value') ~ '{_NUM_RE}')
             THEN 'event:' || (t->>'value') END,
        t->>'confirm'), ''),
    CASE WHEN (t->>'expiry') ~ '{_DATE_RE}'
         THEN substring(t->>'expiry' from 1 for 10)::date END,
    t->>'action_on_fire',
    COALESCE(NULLIF(t->>'armed_by', ''), 'unknown'),
    COALESCE(CASE WHEN (t->>'armed_at') ~ '{_DATE_RE}'
                  THEN (t->>'armed_at')::timestamptz END, now()),
    CASE WHEN NULLIF(t->>'fired_at', '') IS NOT NULL THEN 'fired'
         WHEN (t->>'expiry') ~ '{_DATE_RE}'
              AND substring(t->>'expiry' from 1 for 10)::date < CURRENT_DATE THEN 'expired'
         ELSE 'armed' END,
    CASE WHEN (t->>'fired_at') ~ '{_DATE_RE}' THEN (t->>'fired_at')::timestamptz END,
    CASE WHEN (t->>'fired_price') ~ '{_NUM_RE}' THEN (t->>'fired_price')::numeric END
FROM candidate_pool cp,
     jsonb_array_elements(cp.armed_triggers) AS t
WHERE cp.armed_triggers IS NOT NULL
  AND jsonb_typeof(cp.armed_triggers) = 'array'
"""

# 回灌去重:同 (code, armed_by, trigger_type) 多条 armed → 只留 trigger_id 最大(最新)·
# 其余标 replaced(不删 · 台账诚实)· 为 partial UNIQUE 索引扫清障碍
_DEDUPE_SQL = """
UPDATE trigger_ledger
SET status = 'replaced'
WHERE status = 'armed'
  AND trigger_id NOT IN (
      SELECT max(trigger_id) FROM trigger_ledger
      WHERE status = 'armed'
      GROUP BY code, armed_by, trigger_type
  )
"""


def upgrade() -> None:
    op.create_table(
        "trigger_ledger",
        sa.Column("trigger_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("trigger_type", sa.Text, nullable=False),
        # 数字触发价(above/below 必有 · event 可空[文字条件并入 confirm])
        sa.Column("value", sa.Numeric(18, 4), nullable=True),
        sa.Column("confirm", sa.Text, nullable=True),
        sa.Column("expiry", sa.Date, nullable=True),
        sa.Column("action_on_fire", sa.Text, nullable=True),
        sa.Column("armed_by", sa.Text, nullable=False),
        sa.Column(
            "armed_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'armed'")),
        sa.Column("fired_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("fired_price", sa.Numeric(18, 4), nullable=True),
        # fired 后的处置登记(B4 fired 必处置硬闸读)· 处置不改 status(fired 历史永久留存)
        sa.Column("disposed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("disposed_action", sa.Text, nullable=True),
        sa.Column("disarm_reason", sa.Text, nullable=True),
        # 被替换时指向接任触发器(r1_leader 每日重建 · 自引用)
        sa.Column(
            "superseded_by",
            sa.BigInteger,
            sa.ForeignKey("trigger_ledger.trigger_id", name="fk_trigger_ledger_superseded"),
            nullable=True,
        ),
        # 武装来源决策(可空 · r1_leader 等 job 侧无 decision)
        sa.Column(
            "source_decision_id",
            sa.dialects.postgresql.UUID(as_uuid=False),
            nullable=True,
        ),
        sa.CheckConstraint(
            "trigger_type IN ('above', 'below', 'event')",
            name="ck_trigger_ledger_type",
        ),
        sa.CheckConstraint(
            "status IN ('armed', 'fired', 'expired', 'disarmed', 'replaced')",
            name="ck_trigger_ledger_status",
        ),
    )
    op.create_index("ix_trigger_ledger_code_status", "trigger_ledger", ["code", "status"])
    op.create_index("ix_trigger_ledger_status_expiry", "trigger_ledger", ["status", "expiry"])

    # 回灌既有 JSONB 触发器(fired/expired 历史进台账)→ 去重 → 建幂等 upsert 键
    op.execute(_BACKFILL_SQL)
    op.execute(_DEDUPE_SQL)
    op.create_index(
        "uq_trigger_ledger_armed_identity",
        "trigger_ledger",
        ["code", "armed_by", "trigger_type"],
        unique=True,
        postgresql_where=sa.text("status = 'armed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_trigger_ledger_armed_identity", table_name="trigger_ledger")
    op.drop_index("ix_trigger_ledger_status_expiry", table_name="trigger_ledger")
    op.drop_index("ix_trigger_ledger_code_status", table_name="trigger_ledger")
    op.drop_table("trigger_ledger")
