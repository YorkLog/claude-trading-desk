"""0208 · DEC-212 §1.6 expand 段(PLAN-2026-09-02 3.2):`daily_quotes.adj_factor` + 视图 `daily_quotes_qfq`

## 为什么(审计 M6 · lane-L5 F-03)

全链价格序列不复权 ⇒ XXXXXX 除权后 ATR20 N → N,止损宽度 / 目标权重 / 60d·250d 位阶 /
t20 alpha / 保护位重置全建在错 σ 上。T≤10 世界里 ATR20 是唯一几何分母,量尺先于任何用它的闸(PLAN §0 #1)。

## 加什么

- `daily_quotes.adj_factor numeric`(nullable):tushare `adj_factor`(累计复权因子 · 只在除权除息日跳变 ·
  单调不减)。写入 = W2-C 3.2 的增量 job + 一次性回填脚本 `scripts/backfill_adj_factor.py`(总控真跑)。
  336 万行 600MB 的表加 nullable 无默认列 = 只改 catalog,零重写。
- 视图 `daily_quotes_qfq`:**前复权口径**(与 tushare `pro_bar(adj='qfq')` 同义)——

  ```
  qfq_ratio  = adj_factor(该行) / latest_adj_factor(该 code 最近一个非 NULL 的 adj_factor)
  open/high/low/close(视图列) = round(原价 × qfq_ratio, 4)
  ```

  - **「最新」= 该 code 全表最近一个非 NULL 因子**,不是「截至该行日期」。前复权的本性就是历史价随最新除权
    整体平移,同一条查询内自洽;跨日比较(ATR / MA / 位阶 / t_n alpha)正需要这个性质。
  - **行内 `adj_factor` 为 NULL ⇒ 四个复权价为 NULL,行本身保留(LEFT JOIN LATERAL)**。不回落原价:
    未知的数不许冒充已知(「已知的数不许抹成 NULL」的对偶)。读方遇 NULL 要显式处理,不许 COALESCE 成原价。
  - `volume` / `amount` / `pe_*` / `pb` / `turnover_rate` / `mcap_yi` / `total_shares` **原样透传**(与价格无关或
    本就按当日口径),另给 `open_raw / high_raw / low_raw / close_raw / adj_factor / latest_adj_factor / qfq_ratio`
    七列供对账与卡面印「@复权」。
  - 「最近非 NULL 因子」走 `LEFT JOIN LATERAL (… ORDER BY trade_date DESC LIMIT 1)`,命中 PK `(code, trade_date)`
    倒序索引扫描;视图对 `code` / `trade_date` 的 WHERE 直接下推到基表 ⇒ 单票查询毫秒级,全市场 60 日窗
    = 每行一次索引探针(不做全表窗口函数,那会让 `sector_state._breadth` 类全市场读方每次扫 336 万行)。
  - 列名 `open/high/low/close` 在**本视图**里就是复权价(视图名已声明口径);读方「改读 `daily_quotes_qfq`」
    = 换表名即可,不必改列名(W2-C 3.3 七处读方)。

## 视图列表是显式列不是 `SELECT *`

⇒ 以后给 `daily_quotes` 加列**不会**触发铁律 33 的「view 列冻结」病(新列本来就不会进本视图);
若新列**需要**暴露到 qfq 面,改本视图定义另起 migration。

## downgrade

DROP VIEW + DROP COLUMN —— **会丢掉已回填的 adj_factor**(回填全表约 336 万行 · tushare 分页拉取)。
回滚前先 `SELECT count(*) FROM daily_quotes WHERE adj_factor IS NOT NULL`。

施工序列:PLAN-2026-09-02 3.2(总控 expand · W2-C 代码与回填 · 3.3 七处读方)· 设计 DEC-212 §1.6 · 拍板 DEC-210 E-4 前提。
关账判据(DEC-212 §5):研究面 9 个除权日在 `dividend_events` 9/9;修正版 ISSUE-0831D(qfq)= 0;
XXXXXX 型除权后 ATR20 不再 N~N×;回填后近 250 日 `adj_factor IS NULL` 占比 <1%。
"""

from __future__ import annotations

from alembic import op

revision = "0208"
down_revision = "0207"
branch_labels = None
depends_on = None

_VIEW_NAME = "daily_quotes_qfq"

# 口径全文见 docstring;这里只放 SQL。round(…, 4):A 股原价两位小数,复权价惯例保留四位。
_VIEW_SQL = f"""
CREATE VIEW {_VIEW_NAME} AS
SELECT
    q.code,
    q.trade_date,
    round(q.open  * r.qfq_ratio, 4) AS open,
    round(q.high  * r.qfq_ratio, 4) AS high,
    round(q.low   * r.qfq_ratio, 4) AS low,
    round(q.close * r.qfq_ratio, 4) AS close,
    q.volume,
    q.amount,
    q.pe_static,
    q.pb,
    q.turnover_rate,
    q.pe_ttm,
    q.mcap_yi,
    q.total_shares,
    q.open  AS open_raw,
    q.high  AS high_raw,
    q.low   AS low_raw,
    q.close AS close_raw,
    q.adj_factor,
    r.latest_adj_factor,
    r.qfq_ratio
FROM daily_quotes q
LEFT JOIN LATERAL (
    SELECT l.adj_factor AS latest_adj_factor,
           q.adj_factor / NULLIF(l.adj_factor, 0) AS qfq_ratio
    FROM daily_quotes l
    WHERE l.code = q.code AND l.adj_factor IS NOT NULL
    ORDER BY l.trade_date DESC
    LIMIT 1
) r ON true
"""


def upgrade() -> None:
    op.execute("ALTER TABLE daily_quotes ADD COLUMN IF NOT EXISTS adj_factor numeric")
    op.execute(
        "COMMENT ON COLUMN daily_quotes.adj_factor IS "
        "'tushare adj_factor(累计复权因子 · 只在除权除息日跳变 · 单调不减)· 写方:W2-C 增量 job + "
        "scripts/backfill_adj_factor.py · 读方走视图 daily_quotes_qfq 不自算 · NULL = 未回填(不许当 1 用)· "
        "DEC-212 §1.6 · PLAN 3.2 · 2026-09-02'"
    )
    op.execute(f"DROP VIEW IF EXISTS {_VIEW_NAME}")
    op.execute(_VIEW_SQL)
    op.execute(
        f"COMMENT ON VIEW {_VIEW_NAME} IS "
        "'前复权日线(open/high/low/close = 原价 × adj_factor / 该 code 最近非 NULL adj_factor · round 4)· "
        "adj_factor NULL 行保留但复权价为 NULL(不回落原价)· *_raw / adj_factor / latest_adj_factor / qfq_ratio "
        "供对账 · 跨日比价读方(ATR / MA / 位阶 / t_n alpha)改读本视图 · DEC-212 §1.6 · 2026-09-02'"
    )


def downgrade() -> None:
    op.execute(f"DROP VIEW IF EXISTS {_VIEW_NAME}")
    op.execute("ALTER TABLE daily_quotes DROP COLUMN IF EXISTS adj_factor")
