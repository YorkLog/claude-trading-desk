"""daily_quotes 表 PG 访问层(B-3 第 3 批 · 0001 migration ship · 本批 helper 补)

模块定位:
- T+N 回填(refresh_tn_returns.py · 算 actions.t1/t5/t20_return + status)
- Hook_14 连续弱势(L-B2-24 解 · daily_quotes 真接入)
- 历史 seed 脚本 seed_daily_quotes_90d.py 已 archive · 现每日更新走 src/fetch/intel_jobs.py 15:30 cron
- 跟 src/db/holdings.py / candidate_pool.py / traders.py / actions.py 范式一致

设计取舍(防"凭感觉" · 防"提前抽象"):
- 单表 daily_quotes(0001 ship · 复合 PK code+trade_date)· 红线 2 不抽象
- T+N status 算法独立实装(不调 classify_stage · 后者是连板阶段语义)
- 涨跌停阈值走 `src/core/board_rules.py` 单一真相(PLAN 1.14 · 主板/创业/科创/北交所四档
  + ST + 新股窗口)· 本模块与 `china_market_traders.classify_stage` 读同一个函数,不再各写一份

红线落实:
- 红线 9 · 数据 0 helper 返 None / [] · 不抛 · 不写时段判断
- 红线 7 · 无 anthropic / openai · 纯 SQL
- 红线 2 · 不抽象 · 直接 SQL + helper
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, cast

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session

logger = get_logger("db")


# T+N 回填状态(对齐 actions.tn_status_enum · 0001 钦定)
TN_STATUS_NORMAL = "normal"
TN_STATUS_SUSPENDED = "suspended"
TN_STATUS_LIMIT_UP = "limit_up"
TN_STATUS_LIMIT_DOWN = "limit_down"
TN_STATUS_DELISTED = "delisted"


# ---------- 共享 helpers ----------


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row_to_quote(row: dict) -> dict[str, Any]:
    """daily_quotes 表一行 → dict

    ⚠️ DEC-080 钦定(2026-05-24)· pe 列重命名 pe_static · 新加 pe_ttm/mcap_yi/total_shares
    pe_static = em "市盈率-动态" = 总市值 ÷ (最新报告期净利 × 年化系数)· DEC-173 批2 实测定案
                (⚠️ **不是上年净利**推 —— 旧注释写错 · 高增长股跟 ttm 差 2-5x · 峰值季年化=假便宜)
    pe_ttm = trailing 12 月真 PE(get_realtime_quote_extended 真核字段)
    mcap_yi = 总市值(亿)· total_shares = 总股本(股)
    ⚠️ DEC-117 钦定(2026-06-05)· mcap_yi/total_shares 口径治本 = 总市值/总股本(主口径)·
       写方 = `ifind_eod` 单写(DEC-230 · 原腾讯 enrich + tushare 兜底两条写路径已删)· 旧码腾讯 vals[44]=流通误标的教训仍有效。
       EOD 稳定底座/估值分位走 daily_basic_daily(同一写方 · total_mv_yi 总 + circ_mv_yi 流通)。
    防回归:任何"看似冗余"字段删除前必先 grep DEC-080/DEC-117 + 读决策档案
    详见 docs/decisions/DEC-080-mcap-pe-ttm-verify-treatment-2026-05-24.md
    """
    return {
        "code": str(row.get("code") or ""),
        "trade_date": row.get("trade_date"),
        "open": _to_float(row.get("open")),
        "high": _to_float(row.get("high")),
        "low": _to_float(row.get("low")),
        "close": _to_float(row.get("close")),
        "volume": (int(v) if (v := row.get("volume")) is not None else None),
        "amount": _to_float(row.get("amount")),
        "pe_static": _to_float(row.get("pe_static")),
        "pb": _to_float(row.get("pb")),
        "turnover_rate": _to_float(row.get("turnover_rate")),
        "pe_ttm": _to_float(row.get("pe_ttm")),
        "mcap_yi": _to_float(row.get("mcap_yi")),
        "total_shares": _to_float(row.get("total_shares")),
    }


def _is_high_limit_board(code: str) -> bool:
    """判断股是否**不是** ±10% 主板(PLAN 1.14:板别与阈值走 `core.board_rules` 单一真相)。

    ⚠️ 保留本函数只为兼容既有调用点;新代码直接用 `board_rules.limit_detect_pct`。
    ⚠️ 原实现把北交所也算进「±20% 板」按那一档判 —— 北交所真值是 **±30%**,
    近 60 天单日 |涨跌| >20% 出现 86 次 ⇒ 那 86 次里有一批被误判成涨跌停。
    """
    from src.core.board_rules import limit_pct

    lim = limit_pct(code)
    return lim is not None and lim > 0.10


# ---------- 只读查询 ----------


def get(code: str, trade_date: _dt.date) -> dict[str, Any] | None:
    """单股单日查询 · None = 不存在(停牌 / 退市 / 未到日 / 全表空)"""
    if not code:
        return None
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT * FROM daily_quotes WHERE code = %s AND trade_date = %s",
                (code, trade_date),
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _row_to_quote(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"daily_quotes.get({code},{trade_date}) failed · {type(e).__name__}: {e}")
        return None


def get_close(code: str, trade_date: _dt.date) -> float | None:
    """单股单日收盘价(给 T+N 回填快速查)"""
    if not code:
        return None
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT close FROM daily_quotes WHERE code = %s AND trade_date = %s",
                (code, trade_date),
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _to_float(cast(dict, row).get("close"))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"daily_quotes.get_close({code},{trade_date}) failed · {e}")
        return None


def list_recent_by_code(code: str, days: int = 30) -> list[dict[str, Any]]:
    """近 N 天某股 daily_quotes(给 Hook_14 连续弱势 + 集成测试用)

    DEC-080(2026-05-24)· SELECT 加 pe_static/pe_ttm/mcap_yi/total_shares
    """
    if not code:
        return []
    days = max(1, min(int(days), 365))
    cutoff = today_cn() - _dt.timedelta(days=days)
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
                SELECT code, trade_date, open, high, low, close, volume, amount,
                       pe_static, pb, turnover_rate, pe_ttm, mcap_yi, total_shares
                FROM daily_quotes
                WHERE code = %s AND trade_date >= %s
                ORDER BY trade_date DESC
                """,
                (code, cutoff),
            ) as cur,
        ):
            return [_row_to_quote(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"daily_quotes.list_recent_by_code({code}) failed · {type(e).__name__}: {e}")
        return []


def get_tn_return_and_status(
    code: str,
    base_date: _dt.date,
    n_trading_days: int,
) -> tuple[float | None, str]:
    """T+N 回填核心 helper

    算法:
    1. 找 base_date 上的 close(base_close)· 不存在 → ('', 'suspended')
    2. 按 trade_date 从 base_date 往后取第 N 个真有交易日的 daily_quotes 行(target_row)
    3. 不够 N 个交易日 → (None, 'suspended')(还没到 T+N 时间)
    4. target_close 计算 return = (target_close - base_close) / base_close * 100
    5. 涨跌停判定:|return| 与 `board_rules.limit_detect_pct(code)` 比
       (四档按板 · 新股窗口返 inf ⇒ 那几天不判涨跌停)· 超上界 → 'limit_up' / 下界 → 'limit_down'

    🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3 · lane-L5 F-03)· **改读 `daily_quotes_qfq`**

    本函数的产物是 `decisions.t1/t5/t20_return` → alpha → `winrate_strata` / 校准 ——
    **系统学习自己下注结果的那把尺子**。不复权时窗口内除权 = −30% 被记成真实回撤:
    ISSUE-6220 已记 XXXXXX 一例,而 XXXXXX/XXXXXX 这类送转票正是 core 埋伏的高发群体
    ⇒ 尺子系统性低估自己最看重那一类的收益。第 5 步的涨跌停判定同样受益:
    除权日不再被误判成 'limit_down'。

    因子缺位(回填未覆盖到该日)⇒ 复权价 NULL ⇒ 如实返 (None, 'suspended')**而不是
    退回原价现算**:'suspended' 在本函数里就是「现在算不出」那一格,且
    `find_unfilled_tn_pending` 按 return IS NULL 选行 ⇒ 因子补上后**下一次重跑自愈**
    (与 alpha 解耦回填同一套自愈语义)。退回原价则会把一个错数字**永久钉进档案**。

    红线 9:base_date 在未来 / 数据没到 → return None + 'suspended' · 不抛

    返回:(t_n_return, status)
    - t_n_return: float (% · -100 ~ 100) | None(未到日)
    - status: 'normal' / 'suspended' / 'limit_up' / 'limit_down' / 'delisted'
    """
    if not code or n_trading_days <= 0:
        return (None, TN_STATUS_SUSPENDED)
    try:
        with db_session() as conn:
            # 1. base_close(前复权 · 与下面 target_close 同坐标系)
            with conn.execute(
                "SELECT close, close_raw FROM daily_quotes_qfq WHERE code = %s AND trade_date = %s",
                (code, base_date),
            ) as cur:
                row = cur.fetchone()
                if row is None:
                    return (None, TN_STATUS_SUSPENDED)
                base_close = _to_float(cast(dict, row).get("close"))
                if base_close is None or base_close <= 0:
                    if _to_float(cast(dict, row).get("close_raw")) is not None:
                        # 行在、原价在,只是**因子还没回填** —— 与「停牌无行」区分开印,
                        # 否则回填缺口会伪装成停牌,没人会去看 adj_factor 覆盖率
                        logger.info(
                            f"daily_quotes.get_tn_return_and_status({code},{base_date}) · "
                            "复权因子未覆盖 base 日 · 本轮如实 suspended(因子补上后重跑自愈)"
                        )
                    return (None, TN_STATUS_SUSPENDED)

            # 2. 检查 stocks.delist_date(若 ≤ base_date+n 估算 → delisted)
            with conn.execute(
                "SELECT delist_date FROM stocks WHERE code = %s",
                (code,),
            ) as cur:
                stocks_row = cur.fetchone()
                if stocks_row is not None:
                    delist_date = cast(dict, stocks_row).get("delist_date")
                    # 估算 base_date + n_trading_days 自然日(放宽:n*1.5 防节假日影响)
                    est_target = base_date + _dt.timedelta(days=int(n_trading_days * 1.5) + 5)
                    if delist_date is not None and delist_date <= est_target:
                        return (None, TN_STATUS_DELISTED)

            # 3. 取 base_date 后第 N 个交易日的 close
            with conn.execute(
                """
                SELECT close, close_raw, trade_date
                FROM daily_quotes_qfq
                WHERE code = %s AND trade_date > %s
                ORDER BY trade_date ASC
                LIMIT 1 OFFSET %s
                """,
                (code, base_date, n_trading_days - 1),
            ) as cur:
                row = cur.fetchone()
                if row is None:
                    # 不够 N 个交易日 · 还没到 T+N 时间
                    return (None, TN_STATUS_SUSPENDED)
                target_close = _to_float(cast(dict, row).get("close"))
                if target_close is None or target_close <= 0:
                    if _to_float(cast(dict, row).get("close_raw")) is not None:
                        logger.info(
                            f"daily_quotes.get_tn_return_and_status({code},{base_date}) · "
                            "复权因子未覆盖 T+N 日 · 本轮如实 suspended(因子补上后重跑自愈)"
                        )
                    return (None, TN_STATUS_SUSPENDED)

            # 4. 算 return
            ret_pct = (target_close - base_close) / base_close * 100.0

            # 5. 涨跌停判定(PLAN 1.14 · 阈值走 `core.board_rules` 单一真相 ·
            #    认不出板 ⇒ 退回主板阈值并如实按 normal 判,不猜一个更宽的档)
            from src.core.board_rules import MAIN_BOARD_DETECT_PCT, limit_detect_pct

            threshold = limit_detect_pct(code) or MAIN_BOARD_DETECT_PCT
            if ret_pct >= threshold:
                return (round(ret_pct, 4), TN_STATUS_LIMIT_UP)
            if ret_pct <= -threshold:
                return (round(ret_pct, 4), TN_STATUS_LIMIT_DOWN)
            return (round(ret_pct, 4), TN_STATUS_NORMAL)

    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"daily_quotes.get_tn_return_and_status({code},{base_date},{n_trading_days}) "
            f"failed · {type(e).__name__}: {e}"
        )
        return (None, TN_STATUS_SUSPENDED)


def list_consecutive_weakness_codes(
    days: int = 5,
    min_drop_pct: float = -1.0,
    min_consecutive_days: int = 3,
) -> list[dict[str, Any]]:
    """L-B2-24 解 · Hook_14 连续弱势数据源真 SQL

    主方案钦定"连续 N 日跌幅 < X%" · 默认 N=3 · X=-1%
    SQL 算法:
    - 取近 days 天每股 daily_quotes
    - 按 stock_code 算每日 (close - prev_close) / prev_close * 100
    - 连续 ≥ min_consecutive_days 天跌幅 < min_drop_pct 的 → 命中

    简化版 SQL · 不严格"连续"(跟 actions.list_consecutive_buyer_codes 范式一致)

    返回 list[dict] 含 stock_code / weak_days / latest_drop_pct
    红线 9:数据 0 时返 [] · 不抛

    🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3):逐日跌幅改读 `daily_quotes_qfq`
    —— 不复权时一只除权股会凭空多出一个 −30% 的「弱势日」,被这条 SQL 数进 weak_days。
    因子缺位 ⇒ 该日 ret_pct 为 NULL ⇒ 既有 `CASE WHEN prev_close IS NULL` 分支如实不计。
    """
    days = max(1, min(int(days), 30))
    min_consec = max(1, min(int(min_consecutive_days), days))
    cutoff = today_cn() - _dt.timedelta(days=days * 2)  # 多取一倍防 LAG
    try:
        with db_session() as conn:
            sql = """
                WITH ranked AS (
                    SELECT
                        code,
                        trade_date,
                        close,
                        LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close
                    FROM daily_quotes_qfq
                    WHERE trade_date >= %s
                ),
                returns AS (
                    SELECT
                        code,
                        trade_date,
                        CASE WHEN prev_close IS NULL OR prev_close <= 0 THEN NULL
                             ELSE (close - prev_close) / prev_close * 100.0
                        END AS ret_pct
                    FROM ranked
                )
                SELECT
                    code AS stock_code,
                    SUM(CASE WHEN ret_pct < %s THEN 1 ELSE 0 END) AS weak_days,
                    MIN(ret_pct) AS min_drop_pct
                FROM returns
                WHERE trade_date >= (CURRENT_DATE - INTERVAL '1 day' * %s)
                GROUP BY code
                HAVING SUM(CASE WHEN ret_pct < %s THEN 1 ELSE 0 END) >= %s
                ORDER BY weak_days DESC
            """
            with conn.execute(
                sql, (cutoff, float(min_drop_pct), days, float(min_drop_pct), min_consec)
            ) as cur:
                return [
                    {
                        "stock_code": str(cast(dict, r).get("stock_code") or ""),
                        "weak_days": int(cast(dict, r).get("weak_days") or 0),
                        "min_drop_pct": _to_float(cast(dict, r).get("min_drop_pct")),
                    }
                    for r in cur.fetchall()
                ]
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"daily_quotes.list_consecutive_weakness_codes failed · {type(e).__name__}: {e}"
        )
        return []


def count_total() -> int:
    """daily_quotes 总行数(给 seed dry-run + 运维查询用)"""
    try:
        with (
            db_session() as conn,
            conn.execute("SELECT COUNT(*) AS n FROM daily_quotes") as cur,
        ):
            row = cur.fetchone()
            return int(cast(dict, row).get("n") or 0) if row else 0
    except Exception as e:  # noqa: BLE001
        logger.warning(f"daily_quotes.count_total failed · {type(e).__name__}: {e}")
        return 0


# ---------- 写入 ----------


# DEC-230 D1(2026-09-17)· `upsert` / `backfill_null_mcap_from_total_shares` 已删:
#   写方收口为 `src/fetch/ifind_eod.py`(iFinD 单写 · 一次调用写齐市值与股本,不再有「腾讯补估值失败 ⇒ 市值 NULL ⇒ 用旧股本回算」这条补丁链)。


__all__ = [
    "TN_STATUS_DELISTED",
    "TN_STATUS_LIMIT_DOWN",
    "TN_STATUS_LIMIT_UP",
    "TN_STATUS_NORMAL",
    "TN_STATUS_SUSPENDED",
    "_row_to_quote",
    "count_total",
    "get",
    "get_close",
    "get_tn_return_and_status",
    "list_consecutive_weakness_codes",
    "list_recent_by_code",
]
