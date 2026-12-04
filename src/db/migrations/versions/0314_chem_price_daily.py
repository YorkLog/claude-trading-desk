"""0314 · 化工产品现货价表 `chem_price_daily`(2026-10-22 · `pending_work #949` · 纯 expand · 铁律 35)

## 为什么

`organosilicon_dmc_repricing`(DMC 成交价周均 13,600 / 15,000 两条线)与 `fluorspar_fluorochem_chain`(萤石 3,500 · R32 55,000 / 70,000)
的证伪 / 升档条款都是一手价格线,系统里没有落库读口,研判场每晚靠搜新闻核价、常 data_gap。
iFinD 经济数据库有生意社基准价(超级命令元数据 · 2026-10-22 真调更新到 10-21)⇒ 写方 `src/fetch/ifind_chem_price_edb.py` 每日 18:07 落库,
证据包方向页「上游读数」列按 `DIRECTION_SPOT` 映射印出。

## 表

主键 (indicator, price_date) · `freq` ∈ day / week · `price_org` = 价格机构(生意社 / 同花顺金融)· `edb_code` = iFinD 代码 ·
`release_ts` = EDB 给的发布时刻文本 · 无 view 依赖(铁律 33 不涉)。

部署顺序:迁移先跑而代码未上 ⇒ 空表无人写(无害);代码先上而迁移未跑 ⇒ 18:07 写方报错(软失败进日报)、方向页现货格印「无行」。
⚠️ SQL 里不用 ASCII 冒号与百分号。

Revision ID: 0314
Revises: 0313
Create Date: 2026-10-22
"""

from __future__ import annotations

from alembic import op

revision = "0314"
down_revision = "0313"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS chem_price_daily (
            indicator   TEXT NOT NULL,
            price_date  DATE NOT NULL,
            value       DOUBLE PRECISION NOT NULL,
            unit        TEXT NOT NULL,
            freq        TEXT NOT NULL,
            price_org   TEXT NOT NULL,
            edb_code    TEXT NOT NULL,
            release_ts  TEXT,
            source      TEXT NOT NULL DEFAULT 'ifind_edb',
            fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (indicator, price_date),
            CONSTRAINT ck_chem_price_freq CHECK (freq IN ('day', 'week'))
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE chem_price_daily IS "
        "'化工产品现货价(iFinD 经济数据库 · 生意社基准价 / 同花顺周度市场价)· 写方 src/fetch/ifind_chem_price_edb.py 每日 18:07 · #949'"
    )
    op.execute("COMMENT ON COLUMN chem_price_daily.price_org IS '价格机构(生意社 / 同花顺金融)'")
    op.execute("COMMENT ON COLUMN chem_price_daily.release_ts IS 'EDB 返回的发布时刻文本(rtime)'")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chem_price_daily")
