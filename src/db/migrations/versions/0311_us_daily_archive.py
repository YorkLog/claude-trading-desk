"""0311 · 美股日线落档 `us_daily_archive` + 翻页进度 `us_daily_archive_progress`(2026-10-18 夜 · 周会 #965 ① 顺带 · 纯 expand · 铁律 35)

## 为什么有这两张表

美股日线唯一主源是 iFinD 行情池(DEC-230)。行情池周配额被回测 / 终端取数用尽(-4302)时,指数有 tushare `index_global` 应急口,
**个股 / ETF / SOX / VIX 没有** ⇒ 周日周会扫底、研判场美股对标、哨兵外盘读数只能记 data_gap。tushare `us_daily` 能补,但实测
(10-18 夜):单次最多 8,000 行(按交易日拉不全美股 · NVDA / MU 不在首页)· 首调后 1 次 / 分钟、连调两次后 1 次 / 小时
⇒ 按需现查不够用。复用现成设计「PG 落档 + 断供时读档」(期货 / 生猪 `*_archive` 表 · 证据包 PG-first):0-LLM job 每小时翻一页
落进本表,`get_us_stock_daily` 在 iFinD 烧穿时读档(标 `tushare_us_daily_archive` · 不复权)。

## 口径

- 一行 = 一只美股(`ts_code` = tushare 美股代码 · 如 NVDA)× 一个美国交易日;价格单位美元、**不复权**(iFinD 主源是前复权 ·
  只在断供时读本表,读方行上标 adjust)。
- 进度表一行 = 一个美国交易日:已落行数 / 已翻页数 / 末页行数 / 是否拉全(末页不足 8,000 行 = 拉全)。

部署:代码先上而本迁移未跑 ⇒ 落档 job 报表不存在(软失败)、断供读档返空并照旧报错;迁移先跑而代码未上 ⇒ 表空。
新表,无 view 依赖(铁律 33 不涉)。⚠️ 注释里只用「· 」/ 全角冒号(SQLAlchemy text() 把 ASCII 冒号当 bind 参数)· 不用单引号与百分号。

Revision ID: 0311
Revises: 0310
Create Date: 2026-10-18
"""

from __future__ import annotations

from alembic import op

revision = "0311"
down_revision = "0310"
branch_labels = None
depends_on = None

DDL_CREATE = """
CREATE TABLE IF NOT EXISTS us_daily_archive (
    ts_code        text NOT NULL,
    trade_date     date NOT NULL,
    open           double precision,
    high           double precision,
    low            double precision,
    close          double precision,
    pre_close      double precision,
    pct_change     double precision,
    vol            double precision,
    amount         double precision,
    vwap           double precision,
    source_vendor  text NOT NULL DEFAULT 'tushare',
    fetched_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (ts_code, trade_date)
);
CREATE TABLE IF NOT EXISTS us_daily_archive_progress (
    trade_date      date PRIMARY KEY,
    rows_fetched    integer NOT NULL DEFAULT 0,
    pages           integer NOT NULL DEFAULT 0,
    last_page_rows  integer,
    complete        boolean NOT NULL DEFAULT false,
    last_try_at     timestamptz,
    note            text
);
"""

_INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS ix_us_daily_archive_date ON us_daily_archive (trade_date)",
)

_COMMENTS: tuple[str, ...] = (
    "COMMENT ON TABLE us_daily_archive IS '美股日线落档 · tushare us_daily 每小时翻一页 · 只在 iFinD 行情池烧穿时由 get_us_stock_daily 读 · 不复权 · 美元'",
    "COMMENT ON COLUMN us_daily_archive.ts_code IS 'tushare 美股代码(如 NVDA · SOXX)'",
    "COMMENT ON COLUMN us_daily_archive.trade_date IS '美国交易日'",
    "COMMENT ON COLUMN us_daily_archive.pct_change IS '当日涨跌幅 · 单位为百分数'",
    "COMMENT ON COLUMN us_daily_archive.vol IS '成交量 · 股'",
    "COMMENT ON COLUMN us_daily_archive.amount IS '成交额 · 美元'",
    "COMMENT ON TABLE us_daily_archive_progress IS '美股日线落档翻页进度 · 一行一个美国交易日 · 末页不足 8000 行即拉全'",
    "COMMENT ON COLUMN us_daily_archive_progress.complete IS '拉全 · 末页不足一页上限 · 或多日前查无行(休市)'",
)


def upgrade() -> None:
    op.execute(DDL_CREATE)
    for stmt in _INDEXES:
        op.execute(stmt)
    for stmt in _COMMENTS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS us_daily_archive_progress")
    op.execute("DROP TABLE IF EXISTS us_daily_archive")
