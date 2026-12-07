"""benchmark_quotes 表 PG 访问层(P1 学习闭环总闸 · DEC-087 · 2026-05-30)

模块定位:
- alpha 基准源(指数日线 · 沪深300 等宽基)· refresh_tn_returns 算 alpha 用
- get_benchmark_tn_return 复用 daily_quotes.get_tn_return_and_status 同款 OFFSET 交易日逻辑
- 跟 src/db/daily_quotes.py 范式一致(复合 PK code+trade_date · upsert 幂等 · helper 返 None 不抛)

设计取舍(防"凭感觉" · 防"提前抽象"):
- 独立表 benchmark_quotes(不混入 daily_quotes 污染个股语义 · 用户 2026-05-30 拍板)· 红线 2 不抽象
- 指数无退市 / 涨跌停语义 → get_benchmark_tn_return 比 daily_quotes 版精简(只算 return 百分数)
- 取价用 close(收盘点位 · 跟 daily_quotes 范式一致 · 指数无复权问题)

红线落实:
- 红线 9 · 数据 0 helper 返 None · 不抛 · 不写时段判断
- 红线 7 · 无 anthropic / openai · 纯 SQL

⚠️ DEC-087 钦定(2026-05-30)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-087-winrate-p1-tn-returns-closed-loop-2026-05-30.md
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.db.pool import db_session, transactional

logger = get_logger("db")


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------- 只读查询 ----------


def get_last_volume_before(code: str, trade_date: _dt.date) -> int | None:
    """该指数 `trade_date` **之前**最近一根有量的 bar 的 volume(股)· 量纲参照 · None = 无.

    AUDIT-2026-09-16 N2(`pending_work #648`):spot 源的「成交量」是**手**,历史日线是**股**,
    当日 bar 走 spot 补时曾以 1/100 的量纲入库(六只宽基同日实证)。写前拿前一根做参照。
    """
    if not code:
        return None
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT volume FROM benchmark_quotes WHERE code = %s AND trade_date < %s "
                "AND volume IS NOT NULL AND volume > 0 ORDER BY trade_date DESC LIMIT 1",
                (code, trade_date),
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            v = cast(dict, row).get("volume")
            return int(v) if v is not None else None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"benchmark_quotes.get_last_volume_before({code},{trade_date}) failed · {e}")
        return None


def get_close(code: str, trade_date: _dt.date) -> float | None:
    """单指数单日收盘点位 · None = 不存在"""
    if not code:
        return None
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT close FROM benchmark_quotes WHERE code = %s AND trade_date = %s",
                (code, trade_date),
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _to_float(cast(dict, row).get("close"))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"benchmark_quotes.get_close({code},{trade_date}) failed · {e}")
        return None


def get_benchmark_tn_return(
    code: str,
    base_date: _dt.date,
    n_trading_days: int,
) -> float | None:
    """指数 T+N return(alpha 基准)· 镜像 daily_quotes.get_tn_return_and_status 但精简

    算法(与个股一致 · 用 benchmark_quotes 表自身当交易日历):
    1. 找 base_date 上的 close(base_close)· 不存在 → None
    2. 按 trade_date 从 base_date 往后取第 N 个真有交易日的 close(target_close)
    3. 不够 N 个交易日(还没到 T+N)→ None
    4. return = (target_close - base_close) / base_close * 100(**百分数** · 与个股 return 同单位)

    红线 9:base_date 在未来 / 数据没到 / 指数缺数据 → None · 不抛
    指数无退市 / 涨跌停语义 → 不做 status 判定(只返 return)
    """
    if not code or n_trading_days <= 0:
        return None
    try:
        with db_session() as conn:
            # 1. base_close
            with conn.execute(
                "SELECT close FROM benchmark_quotes WHERE code = %s AND trade_date = %s",
                (code, base_date),
            ) as cur:
                row = cur.fetchone()
                if row is None:
                    return None
                base_close = _to_float(cast(dict, row).get("close"))
                if base_close is None or base_close <= 0:
                    return None

            # 2. base_date 后第 N 个交易日的 close(OFFSET n-1)
            with conn.execute(
                """
                SELECT close
                FROM benchmark_quotes
                WHERE code = %s AND trade_date > %s
                ORDER BY trade_date ASC
                LIMIT 1 OFFSET %s
                """,
                (code, base_date, n_trading_days - 1),
            ) as cur:
                row = cur.fetchone()
                if row is None:
                    return None  # 不够 N 个交易日 · 还没到 T+N
                target_close = _to_float(cast(dict, row).get("close"))
                if target_close is None or target_close <= 0:
                    return None

            return round((target_close - base_close) / base_close * 100.0, 4)

    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"benchmark_quotes.get_benchmark_tn_return({code},{base_date},{n_trading_days}) "
            f"failed · {type(e).__name__}: {e}"
        )
        return None


def get_trailing_1d_return_pct(code: str, on_date: _dt.date) -> float | None:
    """on_date 收盘 vs 前一交易日收盘的涨跌%(P3 国家队护盘背离用 · DEC-091 新增)

    用 benchmark_quotes 表自身当交易日历:on_date close + max(trade_date < on_date) close。
    红线 9:on_date 无数据 / 无前一交易日 / 数据缺 → None 不抛(非 forward-looking · 纯回看)。
    """
    if not code:
        return None
    try:
        with db_session() as conn:
            with conn.execute(
                "SELECT close FROM benchmark_quotes WHERE code = %s AND trade_date = %s",
                (code, on_date),
            ) as cur:
                row = cur.fetchone()
                if row is None:
                    return None
                cur_close = _to_float(cast(dict, row).get("close"))
            with conn.execute(
                """
                SELECT close FROM benchmark_quotes
                WHERE code = %s AND trade_date < %s
                ORDER BY trade_date DESC LIMIT 1
                """,
                (code, on_date),
            ) as cur:
                row = cur.fetchone()
                if row is None:
                    return None
                prev_close = _to_float(cast(dict, row).get("close"))
        if cur_close is None or prev_close is None or prev_close <= 0:
            return None
        return round((cur_close - prev_close) / prev_close * 100.0, 4)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"benchmark_quotes.get_trailing_1d_return_pct({code},{on_date}) "
            f"failed · {type(e).__name__}: {e}"
        )
        return None


def count_total(code: str | None = None) -> int:
    """benchmark_quotes 总行数(给 seed dry-run + 真测 verify)· code 给定则只数该指数"""
    try:
        with db_session() as conn:
            if code:
                with conn.execute(
                    "SELECT COUNT(*) AS n FROM benchmark_quotes WHERE code = %s", (code,)
                ) as cur:
                    row = cur.fetchone()
                    return int(cast(dict, row).get("n") or 0) if row else 0
            with conn.execute("SELECT COUNT(*) AS n FROM benchmark_quotes") as cur:
                row = cur.fetchone()
                return int(cast(dict, row).get("n") or 0) if row else 0
    except Exception as e:  # noqa: BLE001
        logger.warning(f"benchmark_quotes.count_total failed · {type(e).__name__}: {e}")
        return 0


# ---------- 写入 ----------


@transactional(operation="benchmark_quotes_upsert")
def upsert(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    trade_date: _dt.date,
    name: str | None = None,
    open: float | None = None,  # noqa: A002 -- 字段名跟 SQL 列对齐
    high: float | None = None,
    low: float | None = None,
    close: float | None = None,
    volume: int | None = None,
    amount: float | None = None,
) -> None:
    """指数日线 UPSERT · 幂等 ON CONFLICT (code, trade_date) DO UPDATE(seed 重跑安全)"""
    if not code:
        raise ValueError("code 不允许空")

    sql = """
        INSERT INTO benchmark_quotes (code, name, trade_date, open, high, low,
                                      close, volume, amount)
        VALUES (%(code)s, %(name)s, %(trade_date)s, %(open)s, %(high)s, %(low)s,
                %(close)s, %(volume)s, %(amount)s)
        ON CONFLICT (code, trade_date) DO UPDATE SET
            name = COALESCE(EXCLUDED.name, benchmark_quotes.name),
            open = EXCLUDED.open,
            high = EXCLUDED.high,
            low = EXCLUDED.low,
            close = EXCLUDED.close,
            volume = EXCLUDED.volume,
            amount = EXCLUDED.amount
    """
    conn.execute(
        sql,
        {
            "code": code,
            "name": name,
            "trade_date": trade_date,
            "open": open,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": amount,
        },
    )


__all__ = [
    "count_total",
    "get_benchmark_tn_return",
    "get_close",
    "get_trailing_1d_return_pct",
    "upsert",
]
