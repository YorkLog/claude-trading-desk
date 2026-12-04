"""0257 · expand:新表 `pledge_holder_latest` + `ck_winrate_strata_dim` 15 → 17 值(2026-09-23 第二轮 ·用户四项拍板)

## ① `pledge_holder_latest`(`#747` ② 第二腿 ·用户拍板(略)= DEC-230 §9 补记)

控股股东 / 大股东**持股口径**质押比:tushare `pledge_detail` 每票每位股东**最新公告行**的
`pledged_amount ÷ holding_amount`(603636 实控人 66.27%,而机械红旗此前只读总股本口径 22.11% ⇒ pass)。
写方 `src/fetch/tushare_pledge_holder.py`(每交易日 17:35 · 研究面宇宙);读方 `redflag_daily._flag_pledge` 第二腿
(实控人整词命中 ∧ ≥80% ⇒ advisory)。PK (code, holder_name) · 幂等 upsert。

## ② `decision_winrate_strata.ck_winrate_strata_dim` 加 `ignition_source` / `ignition_kind`(周会 §5.6 ② ·用户拍板(略))

第 16 维 = F0 来源串切词(`shortlist_daily.sources` · 「点火席+市场主线」一票多源各计一次 · 桶间不相加)·
第 17 维 = `t1_qualifier_daily.ignition_kind`。没有它们,周会 §4 ②③⑥b 每周 `DEP_MISSING`。
三份镜像同批(`STRATUM_DIMS` 元组 · 本 CHECK · `_stratum_values_for_row` 产出 · 0212 教训:少一处 = 16:15 整 job 死)。

## 视图(铁律 33)

`pg_views.definition ~ 'decision_winrate_strata'` 零命中(0212 核过)· 新表无 view ⇒ 配套 refresh 0 个 view。

## 部署

① `alembic upgrade head`(生产库需 `$env:CHINA_INVEST_ALLOW_PROD_MIGRATION="1"`)→ ② `pm2 restart china-invest-scheduler`
→ ③ `uv run python -c "from src.fetch.tushare_pledge_holder import run_pledge_holder as r; print(r())"` 首灌。
① 未做:17:35 新 job 报 UndefinedTable(不静默)· 16:15 strata 写两维被 CHECK 拒 ⇒ 整 job 死 —— 所以 ① 必须先于 ②。

expand-only(铁律 35):只建表、只放宽枚举;downgrade 先删两维行再收回 CHECK,再 drop 表。

Revision ID: 0257
Revises: 0256
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0257"
down_revision: str | Sequence[str] | None = "0256"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 0212 之后库里的 15 值(12 + pre5 / pre20 / dist_ignition)
_STRATA_DIMS_OLD = (
    "entry_stage",
    "link_role",
    "position_role",
    "confidence_bucket",
    "action_type",
    "direction_key",
    "candidate_source",
    "task_id",
    "holding_horizon",
    "regime",
    "realize_basis",
    "campaign_role",
    "pre5_bucket",
    "pre20_bucket",
    "dist_ignition_bucket",
)
_STRATA_DIMS_ADDED = ("ignition_source", "ignition_kind")
_STRATA_DIMS_NEW = (*_STRATA_DIMS_OLD, *_STRATA_DIMS_ADDED)


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS pledge_holder_latest (
            code                 varchar(10)  NOT NULL,
            holder_name          text         NOT NULL,
            ann_date             date,
            holding_amount       numeric(20,4),
            pledged_amount       numeric(20,4),
            pledge_pct_of_holder numeric(8,2),
            holder_total_ratio   numeric(10,4),
            source_vendor        text         NOT NULL DEFAULT 'tushare',
            updated_at           timestamptz  NOT NULL DEFAULT now(),
            PRIMARY KEY (code, holder_name)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE pledge_holder_latest IS "
        "'控股股东 / 大股东持股口径质押比 · tushare pledge_detail 每票每股东最新公告行 · "
        "pledged_amount ÷ holding_amount(万股)· 写方 tushare_pledge_holder 17:35 · 读方 redflag _flag_pledge 第二腿 · 0257 2026-09-23'"
    )
    op.execute(
        "COMMENT ON COLUMN pledge_holder_latest.pledge_pct_of_holder IS "
        "'持股口径质押比 % = 累计质押总数 ÷ 该股东持股总数(不是总股本口径 pledge_stat_weekly.pledge_ratio)'"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_pledge_holder_latest_pct ON pledge_holder_latest (pledge_pct_of_holder)"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_NEW)}))"
    )


def downgrade() -> None:
    op.execute(
        f"DELETE FROM decision_winrate_strata WHERE stratum_dim IN ({_lst(_STRATA_DIMS_ADDED)})"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_OLD)}))"
    )
    op.execute("DROP TABLE IF EXISTS pledge_holder_latest")
