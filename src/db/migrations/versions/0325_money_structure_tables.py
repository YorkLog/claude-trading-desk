"""钱的结构:股指期权隐波日表 + 全量 ETF 日线(设计稿 2026-11-01 A7 · B6)

- `index_option_iv_daily`:IO / HO / MO 近月平值隐波与滚动 z · 写方 `src/fetch/index_option_iv.py`
- `etf_daily_quotes`:全部场内 ETF 日线 + 按板幅算的涨跌停价 · 写方 `src/fetch/etf_daily_quotes.py`
ETF 不进 `daily_quotes`:那张表的读方大多按「全 A 个股」算广度,混进来会污染。
"""

from __future__ import annotations

from alembic import op

revision = "0325"
down_revision = "0324"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS index_option_iv_daily (
            trade_date  DATE NOT NULL,
            variety     TEXT NOT NULL,
            expiry      DATE NOT NULL,
            dte         INTEGER NOT NULL,
            fwd         DOUBLE PRECISION,
            iv_atm      DOUBLE PRECISION NOT NULL,
            iv_z        DOUBLE PRECISION,
            iv_chg_z    DOUBLE PRECISION,
            source      TEXT NOT NULL DEFAULT 'tushare',
            pulled_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, variety)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE index_option_iv_daily IS "
        "'股指期权近月平值隐波(到期 7~60 天 · 结算价反推 · Black-76)· variety = IF / IH / IM(标的期指品种)· "
        "iv_z / iv_chg_z = 相对过去 60 日(不含当日 · 至少 40 日)的滚动 z · 写方 src/fetch/index_option_iv.py'"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS etf_daily_quotes (
            trade_date  DATE NOT NULL,
            code        TEXT NOT NULL,
            open        DOUBLE PRECISION,
            high        DOUBLE PRECISION,
            low         DOUBLE PRECISION,
            close       DOUBLE PRECISION,
            pre_close   DOUBLE PRECISION,
            pct_chg     DOUBLE PRECISION,
            vol_shou    DOUBLE PRECISION,
            amount_yuan DOUBLE PRECISION,
            up_limit    DOUBLE PRECISION,
            down_limit  DOUBLE PRECISION,
            source      TEXT NOT NULL DEFAULT 'tushare',
            pulled_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, code)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_etf_daily_quotes_code ON etf_daily_quotes (code, trade_date DESC)"
    )
    op.execute(
        "COMMENT ON TABLE etf_daily_quotes IS "
        "'全部场内 ETF 日线(tushare fund_daily)· amount_yuan 单位元 · vol_shou 单位手 · up_limit / down_limit 只算股票型 ETF"
        "(宽基 ±10% · 创业板 / 科创 ±20% · 跨境与商品留空)· 写方 src/fetch/etf_daily_quotes.py'"
    )

    # 恐慌腿三只 ETF 进 stocks:decisions 有外键到 stocks.code · 写口闸门 12 按 stocks.name 核名字
    op.execute(
        """
        INSERT INTO stocks (code, name, market, board)
        VALUES ('512100', '南方中证1000ETF', 'SH', 'main'),
               ('510300', '华泰柏瑞沪深300ETF', 'SH', 'main'),
               ('159915', '易方达创业板ETF', 'SZ', 'chinext')
        ON CONFLICT (code) DO NOTHING
        """
    )
    op.execute("ALTER TABLE limit_list_daily ADD COLUMN IF NOT EXISTS open_times_alt INTEGER")
    op.execute(
        "COMMENT ON COLUMN limit_list_daily.open_times_alt IS "
        "'另一源(tushare limit_list_d)的开板次数 · 只作对账 · 差 ≥3 证据包并印两个数(600118 16 vs 8 实证)'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE limit_list_daily DROP COLUMN IF EXISTS open_times_alt")
    op.execute("DROP TABLE IF EXISTS etf_daily_quotes")
    op.execute("DROP TABLE IF EXISTS index_option_iv_daily")
