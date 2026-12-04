"""0307 · 东财个股人气榜日表 `hot_rank_em_daily`(DEC-287 F-3 · W2-5 · 2026-10-14 · 纯 expand · 铁律 35)

## 为什么是新表,不是 `hot_rank_daily` 加一个 `market='em'`(现查 @2026-10-14 · 三处会被混写)

`hot_rank_daily` 的 `market` 列本来就是来源维度(`ths` / 已清出的 `dc`),按理最省事。但这张表的**读方里有四处不分来源**:
① 17:15 新鲜度断言与 06:30 `morning_backfill` 过期判定都是 `max(trade_date)`(东财行一落,同花顺断供也显「新鲜」——
DEC-221 的「次源填得越满、主源掉得越隐蔽」同形);② MCP `query_hot_rank` 不带 `market` 时按名次混排两家(同一个第 1 名出现两次);
③ `config/expected_set_baseline.json` 钉的是每日 5000 行量级;④ `query_hot_rank` 描述与守卫 `test_hot_rank_dc_retired_disclosure`
钉着「东财人气已退役、不再接入」。四处都在 W2-5 文件边界外,混写等于留四个静默回归。
⇒ 与 `capital_flow_dc_daily`(东财口径独立量)/ `hot_keywords_daily`(DEC-261 东财热搜)同一做法:**独立量独立表**,两家名次不互换。

## 表的口径(一行 = 一只票 × 一个交易日)

- 来源:东财个股人气榜 —— 榜单前 100 = `emappdata` 的 `getAllCurrentList`(即 `ak.stock_hot_rank_em` 的第一跳;它的第二跳 push2 本机 14:13 连续 8/8 ProxyError 且我们不存价格,故不走) + `ak.stock_hot_rank_latest_em` 单票口(2026-10-14 真调)· 单源例外(DEC-230 原则 1 开口 · DEC-287 F-3)。
- **只作拥挤读数进仓位与止损,不定段**(DEC-253 · 哲学 7)。
- 宇宙 = 榜单前 100 ∪ 证据包宇宙(`select_persona_universe`);榜外且不在宇宙的票**没有行**(= 未采,不是「榜外冷门」)。
- 抓取时点 = 17:16(同花顺 17:15 之后):是盘后时点榜,不是收盘榜;`calc_time` 是东财自己的计算时刻。

部署:代码先上而本迁移未跑 ⇒ 17:16 job 返 `error`(表不存在)走软失败告警、证据包 / 就绪包不印东财名次不毁包;迁移先跑而代码未上 ⇒ 表空。
本表为新表,无 view 依赖(铁律 33 不涉)。⚠️ 注释里只用「· 」/ 全角冒号(SQLAlchemy text() 把 ASCII 冒号当 bind 参数 · 0304 / 0305 同款)。

Revision ID: 0307
Revises: 0306
Create Date: 2026-10-14
"""

from __future__ import annotations

from alembic import op

revision = "0307"
down_revision = "0306"
branch_labels = None
depends_on = None

#: 建表 DDL 单一出处(`tests/unit/fetch/test_em_hot_rank.py` 读它在 TEMP 表上跑真写,不再手抄一份)
DDL_CREATE = """
CREATE TABLE IF NOT EXISTS hot_rank_em_daily (
    trade_date      date        NOT NULL,
    code            text        NOT NULL,
    stock_name      text,
    hot_rank        integer     NOT NULL,
    rank_universe   integer,
    rank_change     integer,
    his_rank_change integer,
    calc_time       timestamptz,
    endpoint        text        NOT NULL,
    source_vendor   text        NOT NULL DEFAULT 'akshare_em',
    pulled_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (trade_date, code),
    CONSTRAINT ck_hot_rank_em_rank_pos CHECK (hot_rank >= 1),
    CONSTRAINT ck_hot_rank_em_endpoint CHECK (endpoint IN ('list_top100', 'latest_by_symbol', 'history_by_symbol'))
)
"""

DDL_INDEX = "CREATE INDEX IF NOT EXISTS ix_hot_rank_em_daily_code_date ON hot_rank_em_daily (code, trade_date DESC)"

_COMMENTS: tuple[str, ...] = (
    "COMMENT ON TABLE hot_rank_em_daily IS 'DEC-287 F-3 · W2-5 · 东财个股人气榜日表(AKShare 单源例外)· 一行一只票一个交易日 · "
    "只作拥挤读数进仓位与止损 · 不定段 · 与同花顺 hot_rank_daily 是两套名次不互换 · 宇宙 = 榜单前 100 ∪ 证据包宇宙 · "
    "无行 = 未采 · 不是榜外 · 写方 src/fetch/em_hot_rank.py 17:16'",
    "COMMENT ON COLUMN hot_rank_em_daily.hot_rank IS '东财人气榜当前名次 · 1 = 最热 · 榜单总数见 rank_universe(2026-10-14 为 5574)'",
    "COMMENT ON COLUMN hot_rank_em_daily.rank_universe IS '东财榜单总数 marketAllCount · 只有单票口(latest_by_symbol)有 · 榜单前 100 口为空(2026-10-14 为 5574)'",
    "COMMENT ON COLUMN hot_rank_em_daily.rank_change IS '东财 rankChange(榜单口 rc)· 较上一计算点的名次变化 · 接口原值 · 符号约定未核 · 只印不算'",
    "COMMENT ON COLUMN hot_rank_em_daily.his_rank_change IS '东财 hisRankChange(榜单口 hisRc)· 等于昨日名次减当前名次 · 正为比昨日更热 · 2026-10-14 三票核一致 · 只印不算'",
    "COMMENT ON COLUMN hot_rank_em_daily.calc_time IS '东财自己的计算时刻(单票口 calcTime · 北京时间)· 榜单前 100 口无此字段 · 取本地抓取时刻'",
    "COMMENT ON COLUMN hot_rank_em_daily.endpoint IS 'list_top100 = 榜单前 100(getAllCurrentList 第一跳) · latest_by_symbol = stock_hot_rank_latest_em 单票口(字段更全 · 同日优先) · history_by_symbol = stock_hot_rank_detail_em 一次性历史补数(只补不覆盖)'",
    "COMMENT ON COLUMN hot_rank_em_daily.source_vendor IS '写方词 · akshare_em(东财经 AKShare)· 单源例外 · DEC-230 原则 1 开口只为人气榜'",
)


def upgrade() -> None:
    op.execute(DDL_CREATE)
    op.execute(DDL_INDEX)
    for stmt in _COMMENTS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS hot_rank_em_daily")
