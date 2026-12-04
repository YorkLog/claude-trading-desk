"""futures-market-mcp · 期货市场 MCP Server(Top-Tier-Audit v3 钦定 2026-05-05 + DEC-058 钦定 2026-05-07)

⚠️ DEC-058 钦定(2026-05-07)· 商品期货扩展 12+ 新工具
   重大变更需用户当场拍板 · 详见 docs/decisions/DEC-058-commodity-futures-extension.md

16 业务工具(+ health_ping):

老 4 工具(Top-Tier-Audit v3 · 2026-07-19 MCP-03 拍板⑪ 修语义):
| 工具 | 数据源 | 用途 |
|---|---|---|
| get_index_futures_basis | **PG futures_basis_daily(商品)+ PG index_futures_basis_daily(期指 · 2026-08-18 新建)** | 期现基差 · 商品 54 品种 + **股指 IF/IH/IC/IM 近月年化贴水** |
| get_futures_main_quotes | AKShare futures_main_sina(symbol 主连)+ futures_display_main_sina 目录 | 主力连续合约日线(有界) |
| get_treasury_futures | AKShare futures_zh_daily_sina | 国债期货(TS/TF/T · 有界) |
| get_basis_anomaly_check | **PG futures_basis_daily(EOD)** | 升贴水异常筛选(空=真无异常 · 数据缺=ToolError) |

⚠️ MCP-03 审计定案(2026-07-19 · verify_g5_mcp_contract_probe.md):旧版 futures_main_sina
无参调用 = akshare 默认单一合约('V0')2009 至今全史日线(423KB · 无 symbol 列)· 期指前缀
过滤恒 [] · 两基差工具自 ship 起永空。拍板⑪ 定 PG-first:基差改直读 PG futures_basis_daily
转发(EOD 语义如实标)· 空结果显式区分「数据缺(ToolError)」vs「无异常([])」。

新 12 工具(DEC-058 商品期货扩展):
| 工具 | 数据源 | 用途 |
|---|---|---|
| get_swine_spot_prices | AKShare spot_hog_soozhu / spot_hog_year_trend_soozhu / 等 | 生猪现货价(全国/分省) |
| get_hog_inventory | AKShare futures_hog_inventory_em | 生猪库存 |
| get_dce_position_rank | **tushare fut_holding(exchange=DCE)**(2026-09-26 段四换源 · akshare DCE 文件 09-08 起 36 连败 · DEC-251) | 大商所持仓榜(LH/M/C/I 等 · 每合约各榜前 20 席位) |
| get_czce_position_rank | AKShare get_czce_rank_table | 郑商所持仓榜(CF/SR/TA 等) |
| get_shfe_position_rank | AKShare get_shfe_rank_table | 上期所持仓榜(cu/al/rb/au 等) |
| get_position_rank_sum | **tushare fut_holding(DCE / SHFE / CZCE / GFEX)按合约汇总**(2026-09-26 段四换源 · akshare get_rank_sum BadZipFile 36 连败 · DEC-251) | 持仓榜汇总(榜内席位合计 · net = long − short) |
| get_futures_inventory | AKShare futures_inventory_em / futures_inventory_99 | 期货品种库存 |
| get_cftc_cot | AKShare macro_usa_cftc_* | CFTC 持仓报告(美方机构) |
| get_futures_minute_quotes | AKShare futures_zh_minute_sina | 期货分钟级行情 |
| get_futures_news_archive | PG futures_news_archive(Phase 3 表) | 期货新闻历史归档读取 |
| get_futures_quotes_archive | PG futures_quotes_archive(Phase 3 表) | 期货行情归档读取 |
| get_swine_spot_archive | PG swine_spot_archive(Phase 3 表) | 生猪现货价归档读取 |

哲学层第 8 条钦定:
- IF/IH/IC 期指深度贴水 = 机构空头 · IM 中证 1000 期指 = 小盘风险信号
- 国债期货收益率 = 货币政策预期(王亚伟 timing 模型)
- 商品期货 LH = 生猪 · m = 豆粕 · c = 玉米 · cu = 铜 · au = 黄金

跟 Hook_3(期指基差异常)+ Hook_206(生猪推送)+ Skill 89/104/105/106 配套
"""

from __future__ import annotations

import datetime as _dt
from datetime import timedelta
from typing import Any

# pandas 模块顶 eager import 保留(DEC-101 · FastMCP worker thread 首次 import C 扩展死锁 ·
# 本模块 server startup 主线程先 import 即免疫 · 2026-07-19 CZCE concat 移除后仍钉住不删)
import pandas as pd  # noqa: F401
import psycopg
from mcp.server.fastmcp import FastMCP

from src.core.exceptions import DatabaseError, DataSourceError, MCPServerError
from src.core.logging import get_logger

# 2026-07-19 TZ3-4 ⑥ + EXTRA-1 · rank 工具默认日期改「最近已收盘交易日」(北京口径 · DEC-047)
from src.core.time_utils import now_cn, today_cn
from src.db.archive_writer_status import archive_result, writer_status
from src.mcp_servers._helpers import (
    ak_call,
    df_to_records,
)
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")


def _to_float(v: Any) -> float | None:
    """单值 → float · None / NaN / 失败返 None"""
    if v is None or v == "":
        return None
    try:
        f = float(v)
        if f != f:  # NaN check
            return None
        return f
    except (TypeError, ValueError):
        return None


_INDEX_FUTURES = {
    "IF": ("沪深 300 期指", "sh000300"),
    "IH": ("上证 50 期指", "sh000016"),
    "IC": ("中证 500 期指", "sh000905"),
    "IM": ("中证 1000 期指", "sh000852"),
}

# DEC-058 · 商品期货 LH 真核合约(2021-01-08 上市 · 大商所)
_COMMODITY_EXCHANGES = {
    "DCE": [
        "LH",
        "m",
        "c",
        "i",
        "j",
        "jm",
        "p",
        "y",
        "a",
    ],  # 大商所 · LH 生猪/m 豆粕/c 玉米/i 铁矿/j 焦炭等
    "CZCE": ["CF", "SR", "TA", "MA", "FG", "RM", "ZC"],  # 郑商所 · CF 棉花/SR 白糖/TA PTA 等
    "SHFE": [
        "cu",
        "al",
        "rb",
        "ag",
        "au",
        "zn",
        "ni",
        "fu",
        "bu",
    ],  # 上期所 · cu 铜/al 铝/rb 螺纹/au 黄金等
}


# 三大所持仓榜 EOD 发布约 16:30-18:30 · 北京 19:00 前默认取上一交易日(防盘中/发布前探空)
_RANK_PUBLISH_HOUR = 19

# 有界输出上限(2026-07-19 MCP-03/05 · DEC-154 有界扫描在直连工具族的补全 · <50KB/工具)
_RANK_ROW_CAP = 200
_MAIN_QUOTES_DAYS_CAP = 120
_CFTC_ROW_CAP = 104  # 周度 COT · ~2 年
_INVENTORY_ROW_CAP = 500


def continuous_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """全球期货表 → 每个品种的连续合约(纯函数):代码 `…00Y` ∨ 名称含「连续」∨ LME「综合」系列(无逐月行).

    🔴 2026-10-14 实测:620 行里 56 行是连续 / 综合,其余是同一品种的逐月合约(小麦 2907 / 2905 …)——
    分析要的是「每个品种现在怎么走」,逐月合约按 keyword 单查。按代码认而不只按名字:COMEX 白银等连续合约名字里没有「连续」二字。
    """
    out = []
    for r in records:
        code, name = str(r.get("代码") or ""), str(r.get("名称") or "")
        if code.endswith("00Y") or "连续" in name or name.startswith("综合"):
            out.append(r)
    return out


def cap_rows(
    records: list[dict[str, Any]], *, hint: str, cap: int = _RANK_ROW_CAP
) -> list[dict[str, Any]]:
    """有界输出 + **截了就说**(纯函数):超过 `cap` ⇒ 前 `cap` 行 + 末尾一行 `_meta`(共几行 · 截了几行 · 怎么查全).

    🔴 2026-10-14 实证:`get_global_futures_spot` 供应商表从 07-19 加封顶时的 88 行涨到 600+ 行,空 keyword 只返前 200 行
    且**不说截了** ⇒ A50(第 595~601 行)盘中读不到,调用方以为「表里没有 A50」。封顶的初衷(<50KB/工具 · 防撑爆上下文)不变,
    只是不许静默 —— 与 `get_realtime_quote_extended` 空结果自述(ISSUE-0813E)同一纪律。
    """
    if len(records) <= cap:
        return records
    return [
        *records[:cap],
        {
            "_meta": "truncated",
            "total_rows": len(records),
            "returned_rows": cap,
            "warning": f"⚠️ 共 {len(records)} 行,只返前 {cap} 行(有界输出 · 防撑爆上下文)—— {hint}",
        },
    ]


_MINUTE_ROW_CAP = 500
#: #920③(2026-10-14):默认只返最近 120 根(500 根 60 分钟线一次 5.45 万字符溢出)· `limit` 入参可到 `_MINUTE_ROW_CAP`
_MINUTE_ROW_DEFAULT = 120
#: 期货交易所分钟 bar 的时间戳是 bar **起点**;进行中那根的成交量 / 收盘价不可信 ⇒ 标 `bar_in_progress`
_BJ_TZ = _dt.timezone(_dt.timedelta(hours=8))


def _flag_in_progress_bar(
    records: list[dict[str, Any]], period_min: int, now_bj: _dt.datetime | None = None
) -> list[dict[str, Any]]:
    """最后一根 bar 若还没走完(起点 + 周期 > 现在)⇒ 标 `bar_in_progress=True`(纯函数 · 解析不了时间就不标 · #920③)."""
    if not records:
        return records
    raw = str(records[-1].get("datetime") or records[-1].get("date") or "")
    try:
        start = _dt.datetime.fromisoformat(raw.replace("/", "-"))
    except ValueError:
        return records
    now = (now_bj or _dt.datetime.now(_BJ_TZ)).replace(tzinfo=None)
    if start + _dt.timedelta(minutes=max(1, period_min)) > now:
        records[-1] = {**records[-1], "bar_in_progress": True}
    return records


_TREASURY_TAIL_ROWS = 30  # 每合约最近 30 交易日
_BASIS_ROW_CAP = 600

#: `spot_stale_days` 派生 CTE(`pending_work #408` · **派生不落列** · 两个调用面共用一份)
#: 语义 = **现货价已经连续几天没动**。窗口跑**全史**而不是 days_back 之内 ——
#: 只看最近几天会把「已经静态两周」的行算成 0 天。
#:
#: 🔴 **`#408` 首版把「刚变过」算成了「已静态 N 天」(2026-09-08 当夜自查修正)**:
#: 首版只写了「今天 − 上一个价格不同的日子」。价格**今天刚变**时,那个式子返回的是
#: **到上一次观测的间隔** —— 周一(隔周末)= 3 天,而正确答案是 **0**(它今天刚动过)。
#: 判据是 `>= 2` ⇒ **每个周一与节后首日、只要现货真的动了,都会被判成「假极端」并降一档**,
#: 恰好与本判据的意图相反。整合测试 `test_anchor_filter_and_severity` 当场逮到
#: (seed 用 01-16 / 01-19 两天,现货 13900 → 14000 **真变了**,却算出 3 天)。
#: ⇒ 现在先看**紧邻的上一条观测**:价不同 ⇒ 0(它刚动过);相同才去数这一段静态有多长。
#: ⚠️ 首条观测(无前值)也判 0 —— 「不知道」不许喊狼来了。
_BASIS_STALE_CTE = """
                    WITH _b AS (
                        SELECT *, (
                            CASE WHEN (
                                SELECT b3.spot_price FROM futures_basis_daily b3
                                WHERE b3.symbol = b.symbol
                                  AND b3.snapshot_date < b.snapshot_date
                                ORDER BY b3.snapshot_date DESC LIMIT 1
                            ) IS DISTINCT FROM b.spot_price THEN 0
                            ELSE snapshot_date - COALESCE((
                                SELECT max(b2.snapshot_date) FROM futures_basis_daily b2
                                WHERE b2.symbol = b.symbol
                                  AND b2.snapshot_date < b.snapshot_date
                                  AND b2.spot_price IS DISTINCT FROM b.spot_price
                            ), b.snapshot_date) END
                        ) AS spot_stale_days
                        FROM futures_basis_daily b
                    )
"""

#: 两个调用面的尾巴(唯一差别 = 带不带 variety 过滤)· 与上面的 CTE 拼成完整语句
_BASIS_TAIL = """
                    SELECT snapshot_date, symbol, variety, spot_price, futures_price,
                           basis, basis_rate, spot_stale_days
                    FROM _b
                    WHERE snapshot_date IN (
                        SELECT DISTINCT snapshot_date FROM futures_basis_daily
                        ORDER BY snapshot_date DESC LIMIT %s
                    )"""


def _latest_closed_rank_date(now: Any | None = None) -> str:
    """2026-07-19 TZ3-4 ⑥ + EXTRA-1 · 持仓榜默认日期 = 最近已收盘交易日(YYYYMMDD)

    治三处失真:DCE/CZCE 旧默认 = akshare 源码固定历史日('20230706'/'20251103')·
    SHFE 默认 = 机器本地 today(UTC+11 后北京 21:00 起 = 「明日」→ 非交易日 warning → 空 {})。
    北京 19:00 前取上一交易日(EOD 榜约 16:30-18:30 发布);日历缓存不可用时退化只跳周末。
    """
    d = today_cn()
    # 🔴 `now` 可注入(`pending_work#279`):19:00 这条分界决定返今天还是上一交易日 ⇒
    #    任何测它的用例在北京 19:00 前后跑会得到不同答案,而两边都「对」。
    _n = now or now_cn()
    if _n.hour < _RANK_PUBLISH_HOUR:
        d -= timedelta(days=1)
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory

        load_calendar_into_memory()
        for _ in range(20):
            if is_trading_day(d):
                return d.strftime("%Y%m%d")
            d -= timedelta(days=1)
    except Exception as e:  # noqa: BLE001 · 日历缓存缺失属可预期降级 · 不阻断工具
        logger.warning(f"rank 默认日期日历降级(只跳周末): {type(e).__name__}: {e!s:.120}")
        for _ in range(10):
            if d.isoweekday() <= 5:
                return d.strftime("%Y%m%d")
            d -= timedelta(days=1)
    return d.strftime("%Y%m%d")


def _flatten_rank_result(raw: Any, variety: str) -> list[dict[str, Any]]:
    """rank 接口返回统一展平:dict[symbol→DataFrame] 或 DataFrame → list[dict]

    variety 非空时按 var/variety/symbol 前缀过滤(大小写不敏感)· 输出 _RANK_ROW_CAP 封顶。
    """
    records: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        for _sym, _df in raw.items():
            if _df is not None and len(_df) > 0:
                records.extend(_df.to_dict("records"))
    else:
        records = df_to_records(raw)
    if variety:
        v = variety.upper()
        records = [
            r
            for r in records
            if str(r.get("var") or r.get("variety") or r.get("symbol") or "").upper().startswith(v)
        ]
    return cap_rows(records, hint="传 variety 只看一个品种")


# ── tushare fut_holding(2026-09-26 段四 · DEC-251)· DCE 榜与四所汇总的源 ─────────────
#: 商品四所 · INE / CFFEX 榜当日真调 0 行(2026-09-24),不进汇总
_TS_FUT_EXCHANGES = ("DCE", "SHFE", "CZCE", "GFEX")


def _ts_fut_holding(trade_date: str, exchange: str) -> list[dict[str, Any]]:
    """tushare `fut_holding`(交易所公布的会员持仓榜 · 每合约成交 / 多头 / 空头各榜前 20 席位并成一行)→ list[dict].

    字段:trade_date / symbol / broker / vol / vol_chg / long_hld / long_chg / short_hld / short_chg(+ exchange / source)。
    失败抛 DataSourceError(不吞成 [])· 2026-09-24 真调 DCE 2,970 / SHFE 2,507 / CZCE 3,837 / GFEX 292 行。
    """
    try:
        from src.fetch.tushare_supplement import _ensure_pro

        df = _ensure_pro().fut_holding(trade_date=trade_date, exchange=exchange)
    except Exception as e:  # noqa: BLE001 · tushare SDK 异常统一转源故障(DEC-008 三字段)
        raise DataSourceError(
            component="mcp/futures-market",
            operation=f"fut_holding:{exchange}",
            root_cause=f"tushare fut_holding({exchange} {trade_date}) 失败 · {type(e).__name__}: {e!s:.150}",
        ) from e
    rows = df_to_records(df) if df is not None else []
    for r in rows:
        r["exchange"] = exchange
        r["source"] = "tushare_fut_holding"
    return rows


def _variety_of(symbol: Any) -> str:
    """合约码的字母前缀 = 品种码('M2611' → 'M' · 'lc2511' → 'LC' · 'PTA605' → 'PTA')· 大写."""
    t = str(symbol or "")
    i = 0
    while i < len(t) and t[i].isalpha():
        i += 1
    return t[:i].upper()


def _filter_variety_ts(rows: list[dict[str, Any]], variety: str) -> list[dict[str, Any]]:
    """按品种码**整词**过滤(不是前缀:'C' 不许吃到 'CS')· 空 variety 不过滤 · 行数封顶."""
    v = (variety or "").strip().upper()
    if not v:
        return cap_rows(rows, hint="传 variety 只看一个品种")
    return cap_rows(
        [r for r in rows if _variety_of(r.get("symbol")) == v], hint="单品种也超上限 · 按合约再过滤"
    )


def _rank_sum_aggregate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 (exchange, symbol) 汇总榜内席位:vol / long_hld / short_hld 及其增减合计 · net = long − short · 席位数(并集).

    tushare 把三张榜按席位并成一行(不在某榜的席位该列为空)⇒ 合计 = 各榜各自前 20 的合计,不是全市场持仓。
    按 vol_top20 降序 · 行数封顶。
    """
    agg: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        key = (str(r.get("exchange") or ""), str(r.get("symbol") or ""))
        a = agg.setdefault(
            key,
            {
                "exchange": key[0],
                "symbol": key[1],
                "variety": _variety_of(key[1]),
                "brokers": 0,
                "vol_top20": 0.0,
                "long_top20": 0.0,
                "short_top20": 0.0,
                "long_chg_top20": 0.0,
                "short_chg_top20": 0.0,
            },
        )
        a["brokers"] += 1
        for k_src, k_dst in (
            ("vol", "vol_top20"),
            ("long_hld", "long_top20"),
            ("short_hld", "short_top20"),
            ("long_chg", "long_chg_top20"),
            ("short_chg", "short_chg_top20"),
        ):
            v = r.get(k_src)
            try:
                if v is not None and v == v:  # NaN 不算
                    a[k_dst] += float(v)
            except (TypeError, ValueError):
                pass
    out: list[dict[str, Any]] = []
    for a in agg.values():
        a["net_top20"] = a["long_top20"] - a["short_top20"]
        a["source"] = "tushare_fut_holding"
        out.append(a)
    out.sort(key=lambda x: -float(x["vol_top20"]))
    return cap_rows(out, hint="已按成交量降序 · 截掉的是成交量最小的合约")


def _query_pg_index_basis(variety: str, days_back: int) -> list[dict[str, Any]]:
    """股指期货近月基差(PG `index_futures_basis_daily` · 2026-08-18 建).

    与商品那张表**字段名刻意不同**(`trade_date` vs `snapshot_date` · `basis_pct` 百分数
    vs `basis_rate` 小数)—— 不强行对齐,因为两者语义本来就不同:
    商品现货腿是现货价,期指现货腿是指数,而且只有期指有到期日与年化。
    对齐字段名会让调用方误以为可以混着用。
    """
    from src.db.pool import db_session

    n = max(1, min(int(days_back), 30))
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT trade_date, variety, contract, expiry_date, days_to_expiry, spot_code,
                   spot_close, futures_close, basis, basis_pct, annualized_pct
            FROM index_futures_basis_daily
            WHERE variety = %s
              AND trade_date >= (SELECT max(trade_date) FROM index_futures_basis_daily)
                                - make_interval(days => %s)
            ORDER BY trade_date DESC
            LIMIT %s
            """,
            (variety, n * 2, _BASIS_ROW_CAP),
        )
        out = [dict(r) for r in cur.fetchall()]
    for r in out:
        r["data_source"] = "PG index_futures_basis_daily(EOD 16:10 · 近月合约 · 非主力)"
    return out


def _query_pg_basis(variety: str, days_back: int) -> list[dict[str, Any]]:
    """2026-07-19 MCP-03 拍板⑪ PG-first · 直读 PG futures_basis_daily(EOD)转发

    表真核(2026-07-19 只读探针):snapshot_date/symbol/variety/spot_price/futures_price/
    basis/basis_rate · 54 商品品种(现货腿=现货价)· **无 IF/IH/IC/IM 期指行**(期指现货腿=
    指数 · fetch 侧未产出)。DEC-070 建表 · 每日 06:35 灌前一交易日。
    """
    from src.db.pool import db_session

    days_back = max(1, min(int(days_back), 30))
    rows: list[dict[str, Any]] = []
    try:
        with db_session() as conn, conn.cursor() as cur:
            if variety:
                cur.execute(
                    _BASIS_STALE_CTE
                    + _BASIS_TAIL
                    + " AND variety = %s ORDER BY snapshot_date DESC, variety LIMIT %s",
                    (days_back, variety.upper(), _BASIS_ROW_CAP),
                )
            else:
                cur.execute(
                    _BASIS_STALE_CTE
                    + _BASIS_TAIL
                    + " ORDER BY snapshot_date DESC, variety LIMIT %s",
                    (days_back, _BASIS_ROW_CAP),
                )
            for row in cur.fetchall():
                rows.append(
                    {
                        "snapshot_date": str(row.get("snapshot_date")),
                        "symbol": row.get("symbol"),
                        "variety": row.get("variety"),
                        "spot_price": _to_float(row.get("spot_price")),
                        "futures_price": _to_float(row.get("futures_price")),
                        "basis": _to_float(row.get("basis")),
                        "basis_rate": _to_float(row.get("basis_rate")),
                        # 🔴 `#408`:现货价连续几天没变。**极端基差多半是静态现货造的假极端** ——
                        #    实测 |basis_rate|>0.15 的 447 行里,≥3 日静态占 **29.1%**、≥2 日占 **37.6%**
                        #    (品种级最高:A 78.6% / PX 58.1% / SI 57.3% / JM 56.4% / FG 54.7% / J 53.8%)。
                        #    ⚠️ 这组数 2026-09-08 当夜按修正后的 `_BASIS_STALE_CTE` 重算过 ——
                        #    首版口径把「周一刚变过」算成「已静态 3 天」,把这一族整体高估了 10~30pp。
                        "spot_stale_days": int(row.get("spot_stale_days") or 0),
                        "spot_stale": int(row.get("spot_stale_days") or 0) >= 2,
                        "data_source": "pg_futures_basis_daily",
                        "freshness": "EOD",
                    }
                )
    except (psycopg.Error, DatabaseError) as e:
        raise MCPServerError(
            component="mcp/futures-market",
            operation="query_pg_basis",
            root_cause=f"SELECT futures_basis_daily failed: {e}",
        ) from e
    return rows


_INDEX_FUTURES_VARIETIES = frozenset({"IF", "IH", "IC", "IM"})


def register_futures_market_tools(server: FastMCP) -> None:

    # ============= 老 4 工具(Top-Tier-Audit v3) =============

    @server.tool(
        name="get_index_futures_basis",
        description=(
            "期现基差查询(PG-first · 两张表两种语义)。"
            " ⭐ **2026-08-18 起期指可查**(`pending_work#192` 收官):variety ∈ IF/IH/IC/IM 走"
            " `index_futures_basis_daily`,返 **近月合约**基差 + **年化贴水率**;"
            " 其余品种走 `futures_basis_daily`(商品期现 54 品种)。"
            " ⚠️ 语义如实标:①两表都是 EOD(期指 16:10 日更 · 商品每日 06:35 灌前一交易日)· 非盘中实时;"
            "②🔴 **期指用的是近月合约不是主力合约** —— 主力在换月前后跳到下季,"
            "实测主连上『换月假跳』与『真实基差剧变』分不开(2025-04-07 关税崩盘 −3.03% 与"
            " 2026-06-11 换月 −2.19pp 在主连上长得一样);近月序列上前者保留、后者消失;"
            "③🔴 **到期日当天 annualized_pct 为 NULL** —— 那天 days_to_expiry=0,该量无定义,"
            "**不是缺数,不许插值**;④负 = 贴水(A 股常态 · 全样本年化均值 IH −6.0% / IF −9.1% /"
            " IC −12.3% / IM −14.0%,小盘贴水更深 = 对冲需求集中)。"
            " variety 品种代码(可选 · 'IF'/'IH'/'IC'/'IM' 或 'LH'/'CU'/'M' · 空=全商品品种)。"
            " days_back 最近 N 个交易日(默认 1 · 上限 30)。"
            " 期指返:trade_date/variety/contract/expiry_date/days_to_expiry/spot_code/spot_close/"
            "futures_close/basis/basis_pct(百分数 · -0.70=-0.70%)/annualized_pct/data_source。"
            " 商品返:snapshot_date/symbol/variety/spot_price/futures_price/basis/basis_rate(小数)。"
            " 有界 ≤600 行 · 数据缺 = ToolError(非『无异常』)。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_index_futures_basis")
    def get_index_futures_basis(variety: str = "", days_back: int = 1) -> list[dict[str, Any]]:
        # 2026-07-19 MCP-03 拍板⑪ · PG-first(反爬精神 · DEC-070 query_futures_basis 主路同向)
        v = variety.strip().upper()
        if v in _INDEX_FUTURES_VARIETIES:
            # ⭐ 2026-08-18(`pending_work#192` 收官)· 这里原来抛「数据源当前缺位」的诚实回执,
            #    现在真有数据了。⚠️ 换掉回执时**同批**改了 description 里那句「当前无期指行」——
            #    两处不同步 = LLM 照旧 description 判定「查不到」而根本不来调(铁律 40.1 镜像对)。
            rows = _query_pg_index_basis(v, days_back)
            if not rows:
                raise DataSourceError(
                    component="mcp/futures-market",
                    operation="get_index_futures_basis",
                    root_cause=(
                        f"index_futures_basis_daily 无 {v} 近 {days_back} 日行 · "
                        "非『无贴水』· 查 index_futures_basis_eod(16:10)是否断供"
                    ),
                )
            return rows
        rows = _query_pg_basis(v, days_back)
        if not rows:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_index_futures_basis",
                root_cause=(
                    f"futures_basis_daily 无行(variety={v or '全品种'})· 数据缺/品种代码不在表内"
                    "(54 商品品种)· 非『无异常』· 检查 fetch 断供或品种拼写"
                ),
            )
        return rows

    @server.tool(
        name="get_futures_main_quotes",
        description=(
            "期货主力连续合约日线(新浪主连口径 · AKShare futures_main_sina · 有界输出)。 ①symbol 传主力连续代码(如 "
            "'IF0'/'IH0'/'IC0'/'IM0'/'LH0'/'CU0')→ 返该主连最近 days 个交易日日线 · 字段 "
            "日期/开盘价/最高价/最低价/收盘价/成交量/持仓量/动态结算价 + symbol(注入);②symbol 留空 → 返 futures_display_main_sina "
            "主力合约目录(symbol/exchange/name · 小几十行)供选码。 days 默认 30 · 上限 120(DEC-154 有界)。 ⚠️ "
            "主连有换月跳空,跨换月日比价先剔换月日。(语义修订史见 2026-07-19 MCP-03 审计)"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_futures_main_quotes")
    def get_futures_main_quotes(symbol: str = "", days: int = 30) -> list[dict[str, Any]]:
        # 2026-07-19 MCP-03 · 修 akshare futures_main_sina 无参误用 + 有界输出(<50KB)
        days = max(1, min(int(days), _MAIN_QUOTES_DAYS_CAP))
        if not symbol.strip():
            df = ak_call("futures_display_main_sina")
            return cap_rows(df_to_records(df), hint="传 symbol 只看一个主力合约")
        df = ak_call("futures_main_sina", symbol=symbol.strip())
        records = df_to_records(df)[-days:]
        for r in records:
            r["symbol"] = symbol.strip()
        return records

    @server.tool(
        name="get_treasury_futures",
        description=(
            "国债期货日线 · **主力连续**(TS0 2 年 / TF0 5 年 / T0 10 年 / TL0 30 年 · sina 口径 · AKShare "
            "futures_zh_daily_sina)· 无参数。 返回 list[dict] · 四合约各取最近 30 个交易日,中文键按 sina 日线原样 + 注入 "
            "`contract_code`(TS0/TF0/T0/TL0)与 `maturity_years`(2/5/10/30)。 ⚠️ **连续合约有换月跳空** —— "
            "跨换月日比价会出现一个不是行情的缺口,算价差 / 收益率变化时要么剔除换月日,要么明说没剔。 用途:期限利差(10Y−2Y)等长短端读数。(改主力连续、补 TL0 的缘由见 "
            "pending_work #409)"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_treasury_futures")
    def get_treasury_futures() -> list[dict[str, Any]]:
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        # 2026-07-19 MCP-05 · 有界输出:每合约取最近 N 交易日 + 注入 contract_code
        # 🔴 #409(2026-09-08):写死合约月 ⇒ 必然过期。主力连续由上游维护换月,不会腐烂。
        out: list[dict[str, Any]] = []
        for contract, years in (("TS0", 2), ("TF0", 5), ("T0", 10), ("TL0", 30)):
            recs = df_to_records(ak_call("futures_zh_daily_sina", symbol=contract))
            recs = recs[-_TREASURY_TAIL_ROWS:]
            for r in recs:
                r["contract_code"] = contract
                r["maturity_years"] = years
            out.extend(recs)
        return out

    @server.tool(
        name="get_basis_anomaly_check",
        description=(
            "升贴水异常筛选(2026-07-19 MCP-03 拍板⑪ PG-first 重实现 · 读 PG futures_basis_daily"
            " 最新快照日 · EOD 语义)· |basis_rate| > threshold 的品种清单(商品 54 品种 ·"
            " ⚠️ 表无 IF/IH/IC/IM 期指行 · 见 get_index_futures_basis)。"
            " threshold 默认 0.02(=2% · 小数)。⚠️ 口径:basis = spot − futures(表真核 ·"
            " 商品基差惯例)· basis_rate>0 = 现货升水/期货贴水 · basis_rate<0 = 期货升水。"
            " direction 'all'/'up'(basis_rate>0 现货升水)/'down'(basis_rate<0 期货升水)。"
            " 返回 list[dict] · snapshot_date/symbol/variety/spot_price/futures_price/basis/"
            " basis_rate/severity('低'/'中'/'高'/'极端')/interpretation/data_source/freshness"
            "/**spot_stale_days**/**spot_stale**。"
            " 🔴 **先看 `spot_stale_days` 再看 `basis_rate`(`pending_work #408` · 2026-09-08 治本)**:"
            "该表的现货价常常**连日不更新**,而期货天天动 ⇒ 基差被撑出一个看起来很极端的数,"
            "**那是数据陷阱不是期现背离**。实测 |basis_rate|>0.15 的 447 行里 **≥2 日静态占 37.6%**"
            "(≥3 日 29.1%);品种级静态率 **A 78.6% / PX 58.1% / SI 57.3% / JM 56.4% / FG 54.7% / J 53.8%**;"
            "2026-09-04 当日最极端的 4 行里 **3 行是静态**(SH rate −1.84 静态 **7 天** · JD +0.20 静态 4 天)。"
            " ⚠️ **静态行不会被剔掉** —— 剔了你会看到一张干净的表,而那与「今天真的没有极端基差」"
            "长得一模一样(本仓反复发作的那一族)。现在的做法是:**行照留、`severity` 降一档、"
            "`interpretation` 里点名说它可能是假极端**。⇒ 引用任何极端基差前先答一句「现货几天没动了」。"
            " 🔴 **`basis_rate` 是小数不是百分数**(p50 = 0.011 = 1.1% · 全表范围 −2.54 ~ +0.52)——"
            "skill 底表里写的「>15%」对应这里的 **0.15**,别按 15 传。"
            " ⚠️ 空结果语义(MCP-03 治『静默空不可分辨』):[] = 有数据且无异常;"
            " 数据缺(表空/断供)= ToolError 明确报错。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_basis_anomaly_check")
    def get_basis_anomaly_check(
        threshold: float = 0.02, direction: str = "all"
    ) -> list[dict[str, Any]]:
        if threshold <= 0 or threshold > 0.5:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_basis_anomaly_check",
                root_cause=f"threshold {threshold} 不在 (0, 0.5] 范围",
            )
        if direction not in ("all", "up", "down"):
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_basis_anomaly_check",
                root_cause=f"direction {direction!r} 必须是 'all'/'up'/'down'",
            )
        # 2026-07-19 MCP-03 拍板⑪ · PG-first(最新快照日 · EOD)· 旧 sina 路径永空已废
        rows = _query_pg_basis("", 1)
        if not rows:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_basis_anomaly_check",
                root_cause=(
                    "futures_basis_daily 空/断供 · 无法判定升贴水异常(数据缺 ≠ 无异常)·"
                    " 检查 fetch backfill_dec070_p1234 --sub futures_basis"
                ),
            )
        filtered = []
        for r in rows:
            basis_rate = r.get("basis_rate")
            if basis_rate is None:
                continue
            if abs(basis_rate) <= threshold:
                continue
            if direction == "up" and basis_rate < 0:
                continue
            if direction == "down" and basis_rate > 0:
                continue
            severity = "低"
            if abs(basis_rate) > 0.10:
                severity = "极端"
            elif abs(basis_rate) > 0.05:
                severity = "高"
            elif abs(basis_rate) > 0.03:
                severity = "中"
            # 口径:basis = spot − futures(表真核)· <0 = 期货升水(多头拥挤/乐观定价)·
            # >0 = 期货贴水(现货升水 · 交割回归/套利空间)
            interpretation = (
                "期货深度升水(多头拥挤 / 极度乐观定价)"
                if basis_rate < -0.03
                else "期货贴水 · 现货升水(交割回归动力 / Citadel 套利空间)"
                if basis_rate > 0.03
                else "轻度基差偏离"
            )
            # 🔴 `#408`(2026-09-08)· **不静默剔除,给行加上「它可能是假极端」** ——
            #    剔掉它会让读的人看到一张干净的表,而那与「今天真的没有极端基差」长得一模一样
            #    (本仓反复发作的那一族)。⇒ 保留行 + 降档 + 在判读里点名。
            stale_d = int(r.get("spot_stale_days") or 0)
            if stale_d >= 2:
                interpretation = (
                    f"⚠️ **现货价已连续 {stale_d} 天未更新** —— 这个基差多半是"
                    f"「现货没动而期货独走」造出来的**假极端**,不是期现背离。"
                    f"实测 |basis_rate|>0.15 的行里 ≥2 日静态占 37.6%(≥3 日 29.1%);"
                    f"品种级静态率 A 78.6% / PX 58.1% / SI 57.3% / JM 56.4%。"
                    f"⇒ 先核现货源再谈套利。原判读:{interpretation}"
                )
                # 降一档:静态现货撑出来的「极端」不配占最高档(但**不清零**——事实照摆)
                severity = {"极端": "高", "高": "中", "中": "低"}.get(severity, severity)
            r["severity"] = severity
            r["interpretation"] = interpretation
            filtered.append(r)
        return filtered

    # ============= DEC-058 新 12 工具 =============

    @server.tool(
        name="get_swine_spot_prices",
        description=(
            "DEC-058 · 生猪现货价(全国/分省/批发市场)· 跟 commodity-futures-comprehensive livestock-track 强联动。 类型 "
            "'national'(全国均价 · 默认)/ 'province'(分省 · ak.spot_hog_year_trend_soozhu) / "
            "'wholesale'(批发市场 · ak.spot_hog_zhuzhi_jingxi 等)。 days 默认 30 · 拉最近 N 天数据。 返回 list[dict] ·"
            " 字段 date / price(元/公斤)/ region / source。 用途:commodity-futures-comprehensive 阶段 6 现货价跟踪 "
            "+ commodity-futures-comprehensive D1 供需基本面。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_swine_spot_prices")
    def get_swine_spot_prices(category: str = "national", days: int = 30) -> list[dict[str, Any]]:
        if category not in ("national", "province", "wholesale"):
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_swine_spot_prices",
                root_cause=f"category {category!r} 必须是 'national'/'province'/'wholesale'",
            )
        if days <= 0 or days > 365:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_swine_spot_prices",
                root_cause=f"days {days} 不在 (0, 365] 范围",
            )
        # DEC-058 P0-1 修(2026-05-07 真核审计): spot_hog_zhuzhi_jingxi 不存在 · 删
        # P1-6 修(2026-05-07): type 变量名遮蔽 builtin · 真改 category(此处 ruff format 残留 type · 真治本)
        # 真核接口映射(akshare 真接口 · BUG 9 防 stderr 死锁)
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        if category in ("national", "province"):
            df = ak_call("spot_hog_year_trend_soozhu")
        else:
            # wholesale 兜底用 spot_hog_soozhu(分省 28 行 today · spot_hog_zhuzhi_jingxi 不存在)
            df = ak_call("spot_hog_soozhu")
        records = df_to_records(df)
        return records[-days:] if records else []

    @server.tool(
        name="get_hog_inventory",
        description=(
            "🔴 **它返的是大商所 LH 生猪期货的『交易所仓单库存』,不是存栏**(`pending_work #403`)。 返回 list[dict] · **真实字段(中文键)= "
            "`日期` / `库存` / `增减`** ——旧描述写的 `total_hog(总存栏)/ sow_inventory(能繁母猪)/ yoy_pct / "
            "source('农业农村部')`**一个都不存在**,而按那些名字读会把**仓单**当成**存栏**用,两者在猪周期里的含义几乎相反(仓单是交割库存,存栏是供给端产能)。 🔴 "
            "**能繁母猪存栏不在本工具里**:走 **`query_hog_inventory`**(PG `hog_inventory_monthly.sow_inventory_10k"
            "` · 月度 · 源 `ak.futures_hog_supply` · `pending_work #427`)。 ⚠️ 但它**滞后约 10 个月** ⇒ "
            "当期能繁母猪(如 2026 Q2 末 3,780 万头)仍须现查统计局 / 农业农村部并**标 as_of 与单源**;库内那条是**慢变量背景与历史序列**,两者不许混引。 "
            "用途:LH 合约的仓单变化(交割压力 / 近月挤仓背景),**不是猪周期阶段判断的输入**。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_hog_inventory")
    def get_hog_inventory() -> list[dict[str, Any]]:
        # DEC-058 P0-1 修(2026-05-07): futures_hog_inventory_em 不存在 → futures_inventory_em(传 symbol='生猪')
        # 真核接口返 dataframe(54 行 · 字段:日期/库存/变化)· 无 symbol 列
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        df = ak_call("futures_inventory_em", symbol="生猪")
        return df_to_records(df)

    @server.tool(
        name="get_dce_position_rank",
        description=(
            "大商所(DCE)持仓榜 · **tushare fut_holding**(2026-09-26 换源 · DEC-251:akshare 交易所文件 09-08 起 36 连败)。 "
            "variety 品种码(M 豆粕 / C 玉米 / I 铁矿 / LH 生猪 / EB / PG …;大小写不敏感 · 整词匹配 · 传合约码只取前缀)· "
            "trade_date 'YYYY-MM-DD'/'YYYYMMDD'(默认最近已收盘交易日 · 榜单约 16:30~18:30 发布)。 "
            "返回 list[dict](≤200 行)· 字段 **trade_date / symbol(合约)/ broker(席位)/ vol / vol_chg / long_hld / long_chg / "
            "short_hld / short_chg / exchange / source** —— 交易所三张榜(成交 / 多头 / 空头 各前 20)按席位并成一行,不在某榜的席位该列为空。 "
            "⚠️ 字段与 get_shfe/czce_position_rank(仍 akshare)不同,别跨所并表。 品种不在当日榜内 / 源未发布 都抛 ToolError 并印合法值,不返空。 "
            "广期所(si / lc / ps)在 get_position_rank_sum 汇总里有;历史序列走 get_position_rank_history。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_dce_position_rank")
    def get_dce_position_rank(variety: str, trade_date: str = "") -> list[dict[str, Any]]:
        if variety.upper() not in {v.upper() for v in _COMMODITY_EXCHANGES["DCE"]}:
            logger.warning(f"variety {variety} 不在 DCE 已知列表 · 仍按当日榜现取品种核")
        # 🔴 2026-09-26 段四(DEC-251):akshare `futures_dce_position_rank` / `get_dce_rank_table` 两条路
        #    自 09-08 起 36 连败从未 ok(交易所文件 / 页面变 · #402),换 tushare `fut_holding(exchange='DCE')`
        #    (付费源本就在仓 · 2026-09-24 真调 2,970 行)。字段随源改(见 description);
        #    SHFE / CZCE 两榜仍是 akshare(照常可用 · 碰到哪张改哪张,不顺手换)。
        # 2026-07-19 TZ3-4 ⑥/EXTRA-1 · 默认日期治本(旧默认=库源固定 '20230706' 历史日)照旧
        eff_date = (trade_date or _latest_closed_rank_date()).replace("-", "")
        rows = _ts_fut_holding(eff_date, "DCE")
        if not rows:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_dce_position_rank",
                root_cause=(
                    f"tushare fut_holding DCE {eff_date} 返 0 行 —— 榜单约 16:30~18:30 发布;"
                    "传 trade_date 指定已发布的交易日,或这一天不是交易日。"
                    "**这是源未发布 / 非交易日,不是「今天没有席位数据」**"
                ),
            )
        out = _filter_variety_ts(rows, variety)
        if not out:
            have = sorted({_variety_of(r.get("symbol")) for r in rows})
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_dce_position_rank",
                root_cause=(
                    f"variety {variety!r} 不在 DCE {eff_date} 榜内 · 当日有榜的品种:{have}"
                    "(清单从当日榜现取 · 品种码大小写不敏感 · 传合约码请只传品种前缀)"
                ),
            )
        return out

    @server.tool(
        name="get_czce_position_rank",
        description=(
            "郑商所(CZCE)持仓榜 · CF 棉花 / SR 白糖 / TA PTA / MA 甲醇 等。 variety 品种代码 · trade_date "
            "'YYYY-MM-DD'/'YYYYMMDD'(默认最近已收盘交易日)。 返回 list[dict](≤200 行 · 按 variety 过滤)· 字段同 "
            "get_dce_position_rank。 每日 18:30 后更新 · 历史序列走 get_position_rank_history。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_czce_position_rank")
    def get_czce_position_rank(variety: str, trade_date: str = "") -> list[dict[str, Any]]:
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        # DEC-058 P0-1 修(2026-05-07): akshare 真名 get_rank_table_czce(不是 get_czce_rank_table)
        # 真返 dict[symbol -> DataFrame] · 2026-07-19 · 默认日期治本 + 统一 _flatten_rank_result
        # (variety 前缀过滤 · 旧 d[variety] 精确 key 几乎永不命中 → 全量 concat 无界)
        eff_date = (trade_date or _latest_closed_rank_date()).replace("-", "")
        raw = ak_call("get_rank_table_czce", date=eff_date)
        return _flatten_rank_result(raw, variety)

    @server.tool(
        name="get_shfe_position_rank",
        description=(
            "上期所(SHFE)持仓榜 · cu 铜 / al 铝 / rb 螺纹 / au 黄金 等。 variety 品种代码 · trade_date "
            "'YYYY-MM-DD'/'YYYYMMDD'(默认最近已收盘北京交易日)。 返回 list[dict](≤200 行 · 按 variety 过滤)· 字段同 "
            "get_dce_position_rank。 每日 18:30 后更新 · 历史序列走 get_position_rank_history。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_shfe_position_rank")
    def get_shfe_position_rank(variety: str, trade_date: str = "") -> list[dict[str, Any]]:
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        # 2026-07-19 TZ3-4 ⑥ · 默认日期治本(旧默认 None → 库源机器本地 today)
        eff_date = (trade_date or _latest_closed_rank_date()).replace("-", "")
        raw = ak_call("get_shfe_rank_table", date=eff_date)
        return _flatten_rank_result(raw, variety)

    @server.tool(
        name="get_position_rank_history",
        description=(
            "**持仓榜历史存档**(PG futures_position_rank_archive · 🔴 **写方已停用 · 只有历史**:返回 `writer_status` 写明表里最新日,"
            "趋势窗口〔近 days_back 天〕读不到是因为停写 · DEC-173)。 symbol "
            "合约代码必填(如 'LH2509' / 'CU2510' · 先用 list_symbols=True 确认写法)· exchange "
            "'DCE'/'CZCE'/'SHFE'(可选)· on_date 'YYYY-MM-DD' 锁定单日(可选)· days_back 趋势窗口默认 20 · limit "
            "明细上限默认 200。 返回 {symbol, detail[](席位级:member_rank/member_name/long_position/long_change/s"
            "hort_position/short_change/net_position), daily_trend[](逐日多空总量与增减), notes[]}。 ⭐ **与 "
            "get_dce/czce/shfe_position_rank 的分工**:那三个走 akshare **只给当日**;本工具给**历史序列** —— 「这三天谁在持续加空单」"
            "「多空比走到什么分位」这类问题只有历史答得了,而 akshare 拿不回过去的日子(存档停一天 = 那天永久丢失)。 list_symbols=True → 改返近 30 "
            "天有存档的合约清单(exchange/symbol/last_date/days · 返回 dict {symbols, writer_status})。 空 detail = 该合约窗口内无存档"
            "(非故障 · notes 会给出近期有档的合约示例;写方已停时 notes 与 `writer_status` 会说停写与最新日 · 趋势空是因为停写)。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_position_rank_history")
    def get_position_rank_history(
        symbol: str = "",
        exchange: str = "",
        on_date: str = "",
        days_back: int = 20,
        limit: int = 200,
        list_symbols: bool = False,
    ) -> dict[str, Any]:
        from src.db import futures_rank_archive as fra

        if list_symbols:
            return fra.list_symbols_with_status(days_back=max(days_back, 30))
        return fra.query_position_rank_history(
            symbol=symbol,
            exchange=exchange or None,
            on_date=on_date or None,
            days_back=days_back,
            limit=limit,
        )

    @server.tool(
        name="get_position_rank_sum",
        description=(
            "四所(DCE / SHFE / CZCE / GFEX)持仓榜**按合约汇总**(tushare fut_holding · 2026-09-26 换源 · DEC-251:"
            "akshare get_rank_sum BadZipFile 36 连败)。 trade_date 'YYYY-MM-DD'/'YYYYMMDD'(默认最近已收盘交易日)。 "
            "返回 list[dict](≤200 行 · 按 vol_top20 降序)· 字段 exchange / symbol / variety / brokers(席位并集数)/ vol_top20 / "
            "long_top20 / short_top20 / long_chg_top20 / short_chg_top20 / net_top20(= long − short)/ source。 "
            "⚠️ 合计 = 各榜各自前 20 席位的合计,不是全市场持仓;INE / CFFEX 榜当日常空,不进汇总。 "
            "用途:commodity-futures-comprehensive 跨品种汇总 + D10 持仓结构。 四所全空抛 ToolError(带各所原因)。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_position_rank_sum")
    def get_position_rank_sum(trade_date: str = "") -> list[dict[str, Any]]:
        # 2026-09-26 段四(DEC-251):akshare `get_rank_sum` 全品种循环拉交易所 zip · 09-08 起 BadZipFile 36 连败 ⇒
        #    换 tushare fut_holding 四所并按合约汇总(纯函数 `_rank_sum_aggregate` · 守卫钉)
        eff_date = (trade_date or _latest_closed_rank_date()).replace("-", "")
        rows: list[dict[str, Any]] = []
        why: list[str] = []
        for ex in _TS_FUT_EXCHANGES:
            try:
                rows.extend(_ts_fut_holding(eff_date, ex))
            except DataSourceError as e:
                why.append(str(getattr(e, "root_cause", e))[:90])
        if not rows:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_position_rank_sum",
                root_cause=(
                    f"四所 fut_holding {eff_date} 全空(榜单约 16:30~18:30 发布 · 非交易日也空)· "
                    + (" · ".join(why) or "无异常,只是没行")
                ),
            )
        return _rank_sum_aggregate(rows)

    @server.tool(
        name="get_futures_inventory",
        description=(
            "交易所**仓单库存**日序列(东财聚合 AKShare futures_inventory_em · 日更)。 variety 必填,中文名或品种代码皆可(生猪/LH · "
            "豆粕/M · 铁矿石/I · 沪铜/CU …;代码大小写不敏感)· 留空或传错抛 ToolError,错误里带上游列出的合法值(上游从东财现取活字典,本工具不维护第二份名单)。"
            " 返回 list[dict] · 字段(中文键)日期 / 库存 / 增减 + 回带的 variety。 🔴 **这是仓单不是产量/存栏** —— 仓单是交割库存(交割压力 / "
            "近月挤仓背景);产能类问题(如能繁母猪存栏)走 query-intraday.query_hog_inventory。(修订史见 pending_work #405)"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_futures_inventory")
    def get_futures_inventory(variety: str = "") -> list[dict[str, Any]]:
        # 🔴 #405:上游 `futures_inventory_em(symbol=…)` 的 `symbol` 是**必填**的,
        #    且返回列是 `日期 / 库存 / 增减` —— **没有 `品种` 列**,所以旧的过滤永远不命中
        #    (旧实现:不传 symbol + 按 `品种` 列过滤 ⇒ 传任何品种都返空,而空不报错)。
        #    ⚠️ **这里刻意不做代码↔中文的映射** —— akshare 函数体里自己从东财**现取**
        #    `TRADE_TYPE → TRADE_CODE` 活字典,且中文名与代码**两种都收**。
        #    我们再维护一份就是第二份会漂的名单,而它漂的方向是「把合法品种拒掉」。
        #    (模块级导出的 `futures_inventory_em_symbol_dict` 是**静态旧字典**,与函数实际
        #    用的活字典不是一回事 —— 施工时先按它做映射,当场把「豆粕」判成非法,如实记。)
        v = (variety or "").strip()
        if not v:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_futures_inventory",
                root_cause=(
                    "variety 必填 —— 上游按品种取数,**没有「拉全部」这个口径**(旧描述那句是错的)· "
                    "传中文名(生猪 / 豆粕 / 铁矿石 …)或品种代码(LH / M / I …)皆可;"
                    "传错时上游会把当前合法值列在错误里"
                ),
            )
        # 代码形态上游只认**小写**(`m` / `lh`),中文名原样 ⇒ 原样先试,失败再试小写。
        # 只做大小写这一层归一(不是另一份名单),失败时把上游的合法值原样冒泡上去。
        try:
            df = ak_call("futures_inventory_em", symbol=v)
        except DataSourceError:
            if v.lower() == v:
                raise
            df = ak_call("futures_inventory_em", symbol=v.lower())
        records = df_to_records(df)
        for r in records:
            r["variety"] = v
        # 2026-07-19 MCP-05 · 有界输出封顶(最新在尾 · 保留时序)
        return records[-_INVENTORY_ROW_CAP:]

    @server.tool(
        name="get_cftc_cot",
        description=(
            "CFTC 持仓报告(COT)· 商品与外汇两张表,**按 variety 路由**(AKShare macro_usa_cftc_c_holding / "
            "macro_usa_cftc_nc_holding · 周度 · 最近约 2 年)。 variety 传中文品种名(传错会列出当前真有的值): 商品 12 个 = 纽约原油 "
            "/ 纽约天然气 / 黄金 / 白银 / 铂金 / 钯金 / 大豆 / 豆油 / 豆粕 / 玉米 / 棉花 / 原糖; 外汇 9 个 = 美元 / 欧元 / 日元 / 英镑 / "
            "澳元 / 纽元 / 加元 / 瑞郎 / 墨西哥比索。 传具体品种返 date / variety / long / short / net 五列窄表;"
            "variety='all' 返商品宽表原样(每品种三列「<品种>-多头仓位 / -空头仓位 / -净仓位」)。 ⚠️ **本表没有瘦肉猪(lean hogs)"
            "**,猪的国际对照走 get_usda_nass_data。(路由修订史见 pending_work #404)"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_cftc_cot")
    def get_cftc_cot(variety: str = "all") -> list[dict[str, Any]]:
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        # 2026-07-19 MCP-05 · 有界输出:周度序列取最近 ~2 年(全史无界防 token 炸弹)
        # 🔴 #404:商品与外汇是**两张不同的表**,品种是**列前缀**不是行维度。
        v = (variety or "all").strip()
        if v in ("", "all"):
            df = ak_call("macro_usa_cftc_c_holding")  # 默认给商品(国际联动问的基本都是商品)
            return df_to_records(df)[-_CFTC_ROW_CAP:]
        goods = ak_call("macro_usa_cftc_c_holding")
        fx = ak_call("macro_usa_cftc_nc_holding")

        def _varieties(df: Any) -> set[str]:
            return {str(c).split("-")[0] for c in df.columns if "-" in str(c)}

        src = goods if v in _varieties(goods) else (fx if v in _varieties(fx) else None)
        if src is None:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_cftc_cot",
                root_cause=(
                    f"variety {v!r} 不在 CFTC 源里 · 商品:{sorted(_varieties(goods))} ·"
                    f" 外汇:{sorted(_varieties(fx))}(清单从源表列名现取,不是写死的)"
                ),
            )
        date_col = src.columns[0]
        out: list[dict[str, Any]] = []
        for rec in df_to_records(src)[-_CFTC_ROW_CAP:]:
            out.append(
                {
                    "date": rec.get(date_col),
                    "variety": v,
                    "long": rec.get(f"{v}-多头仓位"),
                    "short": rec.get(f"{v}-空头仓位"),
                    "net": rec.get(f"{v}-净仓位"),
                }
            )
        return out

    @server.tool(
        name="get_futures_minute_quotes",
        description=(
            "DEC-058 · 期货分钟级行情(交易时段 1 min 实时 · 联网现取;原配套的 5 分钟存档作业已于 2026-11-16 删除,存档表 futures_quotes_archive 冻结在 10-13)。 symbol "
            "合约代码(如 'LH2509' / 'cu2510' / 'IF2509')· period '1'/'5'/'15'/'30'/'60' 分钟 · limit 最近几根(默认 120 · 上限 500 · #920③ 2026-10-14:500 根 60 分钟线一次 5.45 万字符溢出)。 返回 list[dict] "
            "· 字段 datetime / open / high / low / close / volume / open_interest · 最后一根若还没走完带 bar_in_progress=true(那根的 volume / close 不可信 · 别拿它判放量)。 "
            "用途:commodity-futures-comprehensive D6 技术面 + 1 min 交易时段实时。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_futures_minute_quotes")
    def get_futures_minute_quotes(
        symbol: str, period: str = "5", limit: int = _MINUTE_ROW_DEFAULT
    ) -> list[dict[str, Any]]:
        if not symbol:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_futures_minute_quotes",
                root_cause="symbol 不能为空",
            )
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        # 2026-07-19 MCP-05 · 有界输出:取最近 N 根(最新在尾 · 保留时序)
        df = ak_call("futures_zh_minute_sina", symbol=symbol, period=period)
        n = max(1, min(int(limit or _MINUTE_ROW_DEFAULT), _MINUTE_ROW_CAP))
        try:
            period_min = int(period)
        except (TypeError, ValueError):
            period_min = 5
        return _flag_in_progress_bar(df_to_records(df)[-n:], period_min)

    # ============= 真核 P0 (2026-05-07 22:50 真核审计真发现) =============
    # 真核 akshare futures_global_spot_em 真已 ship 88 国际期货实时 · DEC-058 RFC 漏 ship · 真补
    # 跟 yfinance 真核对比 · akshare 真稳定 + 真合规 + 0 新依赖 + D7 主线品种全覆盖

    @server.tool(
        name="get_global_futures_spot",
        description=(
            "国际期货实时行情(东财 · AKShare futures_global_spot_em)。 🔴 **默认(不传 keyword)= 每个品种的连续合约一行**"
            "(代码 `…00Y` / 名称含「连续」/ LME「综合」系列 · 2026-10-14 实测 56 行 · 全品种都在 · 含「A50期指当月连续」)—— "
            "供应商表已从 88 行扩到 600+ 行(同一品种逐月合约),整表返回会撑爆上下文。 keyword 中文关键词模糊匹配名称(如 'A50' / "
            "'玉米' / '原油' / '铜' / '黄金')⇒ 返该品种**全部月份合约**;all_contracts=true ⇒ 全表(超 200 行截断并在末尾 `_meta` 行写明)。 "
            "返回 list[dict] · 字段(中文键)序号 / 代码 / 名称 / 最新价 / 涨跌额 / 涨跌幅 / 今开 / 最高 / 最低 / 昨结 / 成交量 / 买盘 / 卖盘 / 持仓量"
            "(涨跌幅相对昨结 · 远月合约无成交时最新价为 null)。 覆盖:NYMEX 原油 / 天然气 / 铂金 / 钯金 · COMEX 黄金 / 白银 / 铜 · "
            "CBOT 玉米 / 大豆 / 豆粕 / 小麦 · LME 综合铜 / 铝 / 锌 / 铅 / 锡 / 镍 · 美债 2 / 5 / 10 / 30 年 · A50 期指 · 日金 / 日橡胶等。 "
            "⚠️ 不含 CME LE 瘦肉猪实时(akshare 无);猪的国际对照走 get_usda_nass_data(月度 HOGS)。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_global_futures_spot")
    def get_global_futures_spot(
        keyword: str = "", all_contracts: bool = False
    ) -> list[dict[str, Any]]:
        """国际期货实时行情 · 默认每品种连续合约一行(2026-10-14 · 表 600+ 行后不再整表返)."""
        # 批 4 P1-2/P1-3(2026-05-30):删吞错 · AKShareError 冒泡 → ToolError(不伪造空)
        df = ak_call("futures_global_spot_em")
        records = df_to_records(df)
        if keyword:
            records = [r for r in records if keyword in str(r.get("名称", ""))]
        elif not all_contracts:
            records = continuous_rows(records)
        # 2026-07-19 MCP-05 · 有界输出封顶(当时 88 行 · 防撑爆上下文)· 2026-10-14 截了就说
        return cap_rows(
            records, hint="查单品种带 keyword(如 keyword='A50')· 默认已只返各品种连续合约"
        )

    # ============= Phase 3 PG archive 读(待表创建后真生效) =============

    @server.tool(
        name="get_futures_news_archive",
        description=(
            "央视《新闻联播》归档按期货品种检索 · PG futures_news_archive(源 akshare news_cctv · 🔴 **写方已停用 · 只有历史**:"
            "返回 `writer_status` 写明表里最新日,默认窗口〔近 days 天〕读不到是因为停写,不是这段时间新闻联播没提)。 variety 传品种代码(如 "
            "cu / au / LH / c · 走 matched_codes · 54 个品种)或 matched_keywords 里的词 —— ⚠️ "
            "后者只装生猪链词表(生猪/母猪/出栏/屠宰…),传「铜」「玉米」这类中文品种词返 [],**中文只对生猪链有效**。 🔑 两列刻意不合并:matched_codes "
            "是品种标注、matched_keywords 是生猪链事件词,合进一列就分不出「这条讲的是铜」和「这条讲的是屠宰量」。 days 默认 7。 返回 publish_ts / "
            "title / content / source / matched_keywords / matched_codes。 🔴 "
            "**这张表不是期货快讯源,是新闻联播全文档**:实测 2026-09-08 1,182 行里标题含品种词 0 行(命中全在正文),按 54 个品种标注后命中 53 行 = "
            "4.5% —— 这就是该语料该有的量级,不是标注坏了。 ⇒ 传品种返 [] 的正确读法是「这段时间新闻联播没提这个品种」,不是「数据缺失」;要单品种期货快讯请走 "
            "get_cls_telegraph / WebSearch。 返回 dict:`rows`(上述各列)· `row_count` · `writer_status`(写方已停时给 "
            "`latest_in_table` / `message` / `suggest_days`;活着为 null)· 窗口内没有行且写方已停时另有 `empty_reason` 说停写。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_futures_news_archive")
    # 🔴 **`INTERVAL %s` 是无效 SQL**(2026-08-18 · `mcp_tool_probe` 首跑抓到)
    #
    # `INTERVAL` 是**类型关键字**,后面只接字面量 ⇒ 参数化成 `INTERVAL $1` 时 PG 直接
    # `syntax error at or near "$1"`。本文件里同款写法有 **5 处 / 3 个工具**
    # (`get_futures_news_archive` / `get_futures_quotes_archive` / `get_swine_spot_archive`),
    # ⇒ 这三个工具**自 ship 起就 100% 抛错,一次都没成功过**。
    #
    # 🔑 为什么一直没被发现:① 契约单测 monkeypatch 掉 DB ⇒ 测的是我们的分页/降级逻辑,
    # 不是这条 SQL;② `health_ping` 只测 server 起没起;③ 三个工具的消费方是
    # **disabled 的期货任务** ⇒ 没有活人调过。**测试全绿 + 告警零响 + 无人调用 = 永久隐形。**
    # 这正是 `pending_work#217` 立项要治的那一格(#213 同型)。
    #
    # ⚠️ 本仓正确写法是 `make_interval(days => %s)`(参数传 int,不是 "7 days" 字符串)。
    def get_futures_news_archive(variety: str = "", days: int = 7) -> dict[str, Any]:
        if days <= 0 or days > 365:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_futures_news_archive",
                root_cause=f"days {days} 不在 (0, 365] 范围",
            )
        # 批 4 P1-2/P1-3(2026-05-30 · 黄金范式 query_intraday PG-fail→raise):PG 故障
        # (连接挂 / 表缺 / 查询错)抛 MCPServerError → ToolError · 不吞成 [] 伪造"无期货新闻"
        # (哲学第 7)。表自 alembic 0009 已建 · 可达无记录 → 自然返 []( contract ②)。
        from src.db.pool import db_session

        records: list[dict[str, Any]] = []
        try:
            with db_session() as conn, conn.cursor() as cur:
                if variety:
                    # 🔴 `pending_work #407`(2026-09-08):原判据是 `%s = ANY(matched_keywords)`,
                    #    而 description 写的入参是**品种代码** —— 代码永远不在中文词表里
                    #    ⇒ 传 cu / c / LH 结构上恒返 []。两列各管一半,过滤必须同时问两列。
                    cur.execute(
                        """
                        SELECT publish_ts, title, content, source, matched_keywords, matched_codes
                        FROM futures_news_archive
                        WHERE publish_ts >= NOW() - make_interval(days => %s)
                          AND (%s = ANY(matched_codes) OR %s = ANY(matched_keywords))
                        ORDER BY publish_ts DESC
                        LIMIT 100
                        """,
                        (days, variety, variety),
                    )
                else:
                    cur.execute(
                        """
                        SELECT publish_ts, title, content, source, matched_keywords, matched_codes
                        FROM futures_news_archive
                        WHERE publish_ts >= NOW() - make_interval(days => %s)
                        ORDER BY publish_ts DESC
                        LIMIT 100
                        """,
                        (days,),
                    )
                for row in cur.fetchall():
                    records.append(
                        {
                            "publish_ts": str(row.get("publish_ts")),
                            "title": row.get("title"),
                            "content": (row.get("content") or "")[:300],
                            "source": row.get("source"),
                            "matched_keywords": row.get("matched_keywords") or [],
                            # 少了它,读的人看不出这条为什么被匹配上(#407 · 2026-09-08)
                            "matched_codes": row.get("matched_codes") or [],
                        }
                    )
                status = writer_status(cur, "futures_news_archive")
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/futures-market",
                operation="get_futures_news_archive",
                root_cause=f"SELECT futures_news_archive failed: {e}",
            ) from e
        return archive_result(records, status, days)

    @server.tool(
        name="get_futures_quotes_archive",
        description=(
            "DEC-058 · 期货行情历史归档读取 · 从 PG futures_quotes_archive 表(Phase 3 ship)· 🔴 **写方已停用 · 只有历史**"
            "(返回 `writer_status` 写明表里最新日;默认窗口〔近 days 天〕读不到是因为停写,不是行情为零)。 symbol 合约代码 · days "
            "默认 7。 返回 dict:`rows`(每行 timestamp / open / high / low / close / volume / open_interest)· `row_count` · "
            "`writer_status`(写方已停时给 `latest_in_table` / `message` / `suggest_days`;活着为 null)· 窗口内没有行且写方已停时另有 `empty_reason`。"
            " 用途:commodity-futures-comprehensive D6 技术面历史回看(只能回看停写前的那一段)。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_futures_quotes_archive")
    def get_futures_quotes_archive(symbol: str, days: int = 7) -> dict[str, Any]:
        if not symbol:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_futures_quotes_archive",
                root_cause="symbol 不能为空",
            )
        # 批 4 P1-2/P1-3(2026-05-30 · 黄金范式 query_intraday PG-fail→raise):PG 故障抛
        # MCPServerError → ToolError · 不吞成 [] 伪造"无行情归档"。表自 0009 已建 · 可达无记录 → []。
        from src.db.pool import db_session

        records: list[dict[str, Any]] = []
        try:
            with db_session() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT timestamp, open, high, low, close, volume, open_interest
                    FROM futures_quotes_archive
                    WHERE symbol = %s
                      AND timestamp >= NOW() - make_interval(days => %s)
                    ORDER BY timestamp DESC
                    LIMIT 1000
                    """,
                    (symbol, days),
                )
                for row in cur.fetchall():
                    records.append(
                        {
                            "timestamp": str(row.get("timestamp")),
                            "open": _to_float(row.get("open")),
                            "high": _to_float(row.get("high")),
                            "low": _to_float(row.get("low")),
                            "close": _to_float(row.get("close")),
                            "volume": row.get("volume"),
                            "open_interest": row.get("open_interest"),
                        }
                    )
                status = writer_status(cur, "futures_quotes_archive")
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/futures-market",
                operation="get_futures_quotes_archive",
                root_cause=f"SELECT futures_quotes_archive failed: {e}",
            ) from e
        return archive_result(records, status, days)

    @server.tool(
        name="get_swine_spot_archive",
        description=(
            "DEC-058 · 生猪现货价历史归档读取 · 从 PG swine_spot_archive 表(Phase 3 ship)· 🔴 **写方已停用 · 只有历史**"
            "(返回 `writer_status` 写明表里最新日;默认窗口〔近 days 天〕读不到是因为停写,不是现货价没动)。 indicator '全国均价' / "
            "'北京' / '河南' / '广州' 等 · days 默认 30。 返回 dict:`rows`(每行 date / source / indicator / "
            "price 元/公斤)· `row_count` · `writer_status`(写方已停时给 `latest_in_table` / `message` / `suggest_days`;活着为 null)· "
            "窗口内没有行且写方已停时另有 `empty_reason`。 当日现货价走 get_swine_spot_prices。 用途:commodity-futures-comprehensive "
            "阶段 6 现货价历史回看 · D1 供需基本面(只能回看停写前的那一段)。"
        ),
    )
    @wrap_data_source_error(component="mcp/futures-market", operation="get_swine_spot_archive")
    def get_swine_spot_archive(indicator: str = "", days: int = 30) -> dict[str, Any]:
        if days <= 0 or days > 365:
            raise DataSourceError(
                component="mcp/futures-market",
                operation="get_swine_spot_archive",
                root_cause=f"days {days} 不在 (0, 365] 范围",
            )
        # 批 4 P1-2/P1-3(2026-05-30 · 黄金范式 query_intraday PG-fail→raise):PG 故障抛
        # MCPServerError → ToolError · 不吞成 [] 伪造"无现货归档"。表自 0009 已建 · 可达无记录 → []。
        from src.db.pool import db_session

        records: list[dict[str, Any]] = []
        try:
            with db_session() as conn, conn.cursor() as cur:
                if indicator:
                    cur.execute(
                        """
                        SELECT date, source, indicator, price
                        FROM swine_spot_archive
                        WHERE date >= CURRENT_DATE - make_interval(days => %s)
                          AND indicator = %s
                        ORDER BY date DESC
                        LIMIT 365
                        """,
                        (days, indicator),
                    )
                else:
                    cur.execute(
                        """
                        SELECT date, source, indicator, price
                        FROM swine_spot_archive
                        WHERE date >= CURRENT_DATE - make_interval(days => %s)
                        ORDER BY date DESC
                        LIMIT 365
                        """,
                        (days,),
                    )
                for row in cur.fetchall():
                    records.append(
                        {
                            "date": str(row.get("date")),
                            "source": row.get("source"),
                            "indicator": row.get("indicator"),
                            "price": _to_float(row.get("price")),
                        }
                    )
                status = writer_status(cur, "swine_spot_archive")
        except (psycopg.Error, DatabaseError) as e:
            raise MCPServerError(
                component="mcp/futures-market",
                operation="get_swine_spot_archive",
                root_cause=f"SELECT swine_spot_archive failed: {e}",
            ) from e
        return archive_result(records, status, days)


def build_futures_market_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_futures_market_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="futures-market-mcp",
        instructions=(
            "期货市场 MCP · IF/IH/IC/IM 期指基差 + 国债期货 + 主力合约 + 商品期货扩展(DEC-058)。 数据源 AKShare "
            "futures_main_sina / futures_zh_daily_sina / futures_hog_* / spot_hog_* / "
            "get_czce/shfe_rank_table / futures_inventory_em / macro_usa_cftc_* / "
            "futures_zh_minute_sina + Phase 3 PG archive 表;DCE 持仓榜与四所榜汇总 = tushare fut_holding(2026-09-26 换源 · DEC-251)。"
        ),
    )
    register_futures_market_tools(server)
    return server


__all__ = ["register_futures_market_tools", "build_futures_market_server"]
