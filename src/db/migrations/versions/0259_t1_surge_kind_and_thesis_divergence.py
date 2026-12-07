"""0259 · expand:`t1_qualifier_daily` 点火类型加 `mainline_member_surge`(DEC-237 ②)+ `holding_thesis.divergence`(DEC-236)

## ① `ck_t1_qualifier_kind` 4 → 5 值(DEC-237 ② · 2026-09-24 用户拍板 a)

两槽 §4 候选面第三支「簇内未涨停强候选」(DEC-234 A3 第五点火源 `mainline_member_surge`)在方向点火 / 证据包 /
就绪包 ⑦b 都有,唯独没进闸门 18 查的这张资格单 ⇒ 08-01 起 `origin='endgame_plan'` 买入单恒 0(封死的首板 / 二板无价位,
有价位的那支进不了资格单)。写方 `t1_fast_lane._mainline_surge_candidates` 同批;`IGNITION_KINDS` 镜像本 CHECK。

## ② `holding_thesis.divergence JSONB`(DEC-236 · 2026-09-24 用户拍板 A)

人机分歧的终态载体:`{state: open|closed, opened_at, reason, user_decision_id, court_decision_id, opened_by,
closed_at, release: kill_hit|user_agreed, closed_by}`。`state='open'` ⇒ `record_trade_plan` 对本仓卖出侧拒收
(`divergence_release` 才放行)· `query_pending_rulings` 的 `hm_divergence_open`(queue=False · 显形不响铃)·
`list_holding_theses` 透出。XXXXXX 卖腿响 14 次零成交、仓位闸超限 Npp 无终态 = 缺这一格。

expand-only(铁律 35):放宽 CHECK + 加可空列;downgrade 先删 surge 行再收回 CHECK,再 drop 列。

## 部署

① `alembic upgrade head`(生产库需 `$env:CHINA_INVEST_ALLOW_PROD_MIGRATION="1"`)→ ② `pm2 restart china-invest-scheduler`
→ ③ 用户完全重启 Cowork。① 未做:资格单写第五类被 CHECK 拒 ⇒ 整批 UPSERT 回滚(盘中每 5 分钟报错 · 不静默);
`set_holding_divergence` 报 UndefinedColumn。

Revision ID: 0259
Revises: 0258
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0259"
down_revision: str | Sequence[str] | None = "0258"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS_OLD = ("ladder", "limit_wave", "catalyst_direct", "theme_news")
_KINDS_NEW = (*_KINDS_OLD, "mainline_member_surge")


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'::text" for v in vals)


def upgrade() -> None:
    op.execute("ALTER TABLE t1_qualifier_daily DROP CONSTRAINT IF EXISTS ck_t1_qualifier_kind")
    op.execute(
        "ALTER TABLE t1_qualifier_daily ADD CONSTRAINT ck_t1_qualifier_kind "
        f"CHECK (ignition_kind = ANY (ARRAY[{_in(_KINDS_NEW)}]))"
    )
    op.execute("ALTER TABLE holding_thesis ADD COLUMN IF NOT EXISTS divergence JSONB NULL")
    op.execute(
        "COMMENT ON COLUMN holding_thesis.divergence IS "
        "'DEC-236 · 人机分歧态 {state, opened_at, reason, user_decision_id, court_decision_id, "
        "opened_by, closed_at, release, closed_by} · open 时 record_trade_plan 卖出侧拒收'"
    )


def downgrade() -> None:
    op.execute("DELETE FROM t1_qualifier_daily WHERE ignition_kind = 'mainline_member_surge'")
    op.execute("ALTER TABLE t1_qualifier_daily DROP CONSTRAINT IF EXISTS ck_t1_qualifier_kind")
    op.execute(
        "ALTER TABLE t1_qualifier_daily ADD CONSTRAINT ck_t1_qualifier_kind "
        f"CHECK (ignition_kind = ANY (ARRAY[{_in(_KINDS_OLD)}]))"
    )
    op.execute("ALTER TABLE holding_thesis DROP COLUMN IF EXISTS divergence")
