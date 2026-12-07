"""0253 · expand:表 `eps_shadow_ledger` —— 系统自测 EPS 影子对账账本(DEC-144 §5 ② · 2026-09-18 票级接全)

## 为什么

DEC-144 §5 ②「落库 + 事后对账:matured 后比 system_eps / consensus_eps / actual 三者偏差」立于 2026-06-20,
到 2026-09-18 现查 **src 0 行**从没建过;而 `active_directions` 只存最新一版 `system_eps_forward`(ICR 重写即覆盖),
点估计的历史不留下来,「方法对不对」永远没有数据。用户 2026-09-18 拍板(略)。

## 改什么(expand · 铁律 35 · 只建表 · 不动任何旧表 / view)

`eps_shadow_ledger`:每份 `system_eps_forward`(票级 `key_stocks[].system_eps_forward` / 方向级带 `code` 的)
按 (code, fy, as_of, level, direction_key) **快照一次**,记当时券商同财年中位与家数(`consensus_forward` 单一口径),
财年年报 / 快报出来后填实际 EPS。写方 = `src/fetch/eps_shadow_ledger.py`(18:12 日跑 · 0-LLM);
读方 = `var/outputs/eps_shadow-latest.md` → 周会 §3 读方表。**信心计不是闸**(DEC-144 D3):不据它改目标价、不提权。

## 部署顺序

① `alembic upgrade head` → ② `pm2 restart china-invest-scheduler`(新 job 注册)。① 未做时 job 报 UndefinedTable 不静默。
"""

from __future__ import annotations

from alembic import op

revision = "0253"
down_revision = "0252"
branch_labels = None
depends_on = None

_DDL = """
CREATE TABLE eps_shadow_ledger (
    id             bigserial PRIMARY KEY,
    code           text        NOT NULL,
    fy             integer     NOT NULL,
    as_of          date        NOT NULL,
    level          text        NOT NULL CHECK (level IN ('stock', 'direction')),
    direction_key  text        NOT NULL,
    eps_bear       numeric,
    eps_base       numeric,
    eps_bull       numeric,
    method         text,
    consensus_eps  numeric,
    consensus_n    integer,
    consensus_as_of date,
    actual_eps     numeric,
    actual_source  text        CHECK (actual_source IS NULL OR actual_source IN ('annual_report', 'express')),
    actual_ann_date date,
    captured_at    timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (code, fy, as_of, level, direction_key)
)
"""

_COMMENTS = (
    "COMMENT ON TABLE eps_shadow_ledger IS "
    "'DEC-144 §5 ② 系统自测 EPS 影子对账:system_eps_forward 快照 × 券商同财年中位 × 年报/快报实际 EPS · "
    "写方 src/fetch/eps_shadow_ledger.py 18:12 · 读方 var/outputs/eps_shadow-latest.md(周会 §3)· 信心计不是闸'",
    "COMMENT ON COLUMN eps_shadow_ledger.level IS 'stock = key_stocks[].system_eps_forward(票级) · direction = valuation_anchor.system_eps_forward 带 code(锚票镜像)'",
    "COMMENT ON COLUMN eps_shadow_ledger.consensus_eps IS '快照时券商同财年 EPS 中位(consensus_forward 单一口径 · 新鲜度筛 · NULL = 当时无 ≥1 家覆盖)'",
    "COMMENT ON COLUMN eps_shadow_ledger.actual_eps IS '财年实际 EPS:financial_statements <fy>Q4.eps(annual_report)优先,缺则 earnings_express <fy>-12-31.diluted_eps(express)'",
)


def upgrade() -> None:
    op.execute(_DDL)
    for c in _COMMENTS:
        op.execute(c)
    op.execute("CREATE INDEX ix_eps_shadow_ledger_code_fy ON eps_shadow_ledger (code, fy)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS eps_shadow_ledger")
