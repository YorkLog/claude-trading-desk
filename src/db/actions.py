"""actions 表 PG 访问层(B-3 第 3 批 · alembic 0005)

⚠️ 决策 3 钦定(2026-04-27)· UNIQUE (trade_date, stock_code, seat_id) backfill 幂等
重大变更需用户当场拍板 · 不允许凭感觉删除
处理方式:upsert 默认 ON CONFLICT DO NOTHING · force_overwrite=True 走 DO UPDATE
详见 docs/decisions/DEC-013(MCP 接口)+ src/db/migrations/versions/0005_*.py

⚠️ 决策 9 钦定(2026-04-27)· attribution_type 三档归因
- seats.is_gathering_place = True → attribution_type='system'(无法分到具体 trader)
- 找到 trader_id → attribution_type='personal'
- 否则 → attribution_type='unknown'
不允许凭感觉改归因策略 · 详见 docs/PROGRESS_TRACKER.md b3-batch3 段

模块定位:
- seed_actions_lhb_90d.py 主入口(LHB 90 天 backfill)
- refresh_tn_returns.py(t1/t5/t20 回填)
- refresh_traders_l1_profile.py(维度 3/5/7/8/10 group by 聚合)
- seed_tier2_active_pool.py(二线池 10 候选 SQL)
- src/mcp_servers/china_market_traders.py(query_actions_by_scenario / get_trader_recent_actions)已实装查询
- 跟 src/db/holdings.py / candidate_pool.py / traders.py 范式一致

设计取舍(防"凭感觉" · 防"提前抽象"):
- 单表 actions + 应用层归因 helper · 红线 2 不抽象基类
- T+N 字段(t1/t5/t20)NULL 默认 · 后台 cron refresh_tn_returns 异步补
- attribution_type 走 _classify_attribution(seat, trader_id, gathering_place) helper · 单元测试可覆盖
- _row_to_action 跟 china_market_traders.py:_row_to_action 范式一致(防双重维护)

红线 9 + 哲学层第 8 条:
- 数据 0(actions 空表)→ 返回 [] · 不抛 · 不写时段判断
- 载体不静默 · 买点与卖点同为机会(哲学 7)· helper 数据来时自激活
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session, transactional

logger = get_logger("db")


# === enum 取值(0001 migration 钦定 · 改需 RFC)===
VALID_ATTRIBUTION_TYPES_V1: tuple[str, ...] = ("personal", "system", "unknown")
VALID_STAGES_V1: tuple[str, ...] = (
    "first_board",
    "second_board",
    "high_bar",
    "busted",
    "other",
)
VALID_TN_STATUSES_V1: tuple[str, ...] = (
    "normal",
    "suspended",
    "limit_up",
    "limit_down",
    "delisted",
)


# ---------- 共享 helpers(对齐 china_market_traders.py)----------


def _to_str(v: Any) -> str:
    return str(v) if v is not None else ""


def _to_iso_date(v: Any) -> str:
    if isinstance(v, _dt.date):
        return v.isoformat()
    if v is None:
        return ""
    return str(v)[:10]


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row_to_action(row: dict) -> dict[str, Any]:
    """actions 表一行 → dict · 跟 china_market_traders.py:_row_to_action 范式一致"""
    return {
        "action_id": _to_str(row.get("action_id")),
        "trade_date": _to_iso_date(row.get("trade_date")),
        "seat_id": _to_str(row.get("seat_id")),
        "stock_code": str(row.get("stock_code") or ""),
        "stock_name": str(row.get("stock_name") or ""),
        "net_amount": _to_float(row.get("net_amount")),
        "buy_amount": _to_float(row.get("buy_amount")),
        "sell_amount": _to_float(row.get("sell_amount")),
        "trader_id": _to_str(row.get("trader_id")),
        "attribution_type": str(row.get("attribution_type") or ""),
        "stage": str(row.get("stage") or ""),
        "theme": str(row.get("theme") or ""),
        "cohort_seat_ids": [_to_str(x) for x in (row.get("cohort_seat_ids") or [])],
        "t1_return": _to_float(row.get("t1_return")),
        "t5_return": _to_float(row.get("t5_return")),
        "t20_return": _to_float(row.get("t20_return")),
        "t1_status": str(row.get("t1_status") or ""),
        "t5_status": str(row.get("t5_status") or ""),
        "t20_status": str(row.get("t20_status") or ""),
    }


# ---------- attribution 三档归因 helper(决策 9 钦定)----------


def classify_attribution(
    *,
    trader_id: str | None,
    is_gathering_place: bool,
) -> str:
    """三档归因策略(主方案 11C.5 line 2205-2210 钦定)

    - seats.is_gathering_place=True → 'system'(聚集地多 trader 共用 · 无法分到具体)
    - 否则有 trader_id → 'personal'
    - 否则 → 'unknown'(新席位 · 累计 10 次 Action 后用户补画像)
    """
    if is_gathering_place:
        return "system"
    if trader_id and trader_id.strip():
        return "personal"
    return "unknown"


# ---------- 只读查询 ----------


def list_recent_by_trader(trader_id: str, days: int = 30) -> list[dict[str, Any]]:
    """近 N 天某 trader 的所有 actions · 给 Hook_42 离场 / Skill 38/59 / D8.4 用

    days: 1-365 · 超界自动 clip
    """
    if not trader_id or not trader_id.strip():
        return []
    days = max(1, min(int(days), 365))
    cutoff = today_cn() - _dt.timedelta(days=days)
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
                SELECT
                    a.action_id, a.trade_date, a.seat_id, a.stock_code,
                    a.net_amount, a.buy_amount, a.sell_amount, a.trader_id,
                    a.attribution_type, a.stage, a.theme, a.cohort_seat_ids,
                    a.t1_return, a.t5_return, a.t20_return,
                    a.t1_status, a.t5_status, a.t20_status,
                    s.name AS stock_name
                FROM actions a
                LEFT JOIN stocks s ON a.stock_code = s.code
                WHERE a.trader_id = %s AND a.trade_date >= %s
                ORDER BY a.trade_date DESC
                """,
                (trader_id, cutoff),
            ) as cur,
        ):
            return [_row_to_action(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"actions.list_recent_by_trader failed · {type(e).__name__}: {e}")
        return []


def list_recent_by_code(code: str, days: int = 90) -> list[dict[str, Any]]:
    """近 N 天某股的所有 LHB 上榜 · 给 Skill 38 资金验证 + D8.4 用"""
    if not code:
        return []
    days = max(1, min(int(days), 365))
    cutoff = today_cn() - _dt.timedelta(days=days)
    try:
        with (
            db_session() as conn,
            conn.execute(
                """
                SELECT
                    a.action_id, a.trade_date, a.seat_id, a.stock_code,
                    a.net_amount, a.buy_amount, a.sell_amount, a.trader_id,
                    a.attribution_type, a.stage, a.theme, a.cohort_seat_ids,
                    a.t1_return, a.t5_return, a.t20_return,
                    a.t1_status, a.t5_status, a.t20_status,
                    s.name AS stock_name
                FROM actions a
                LEFT JOIN stocks s ON a.stock_code = s.code
                WHERE a.stock_code = %s AND a.trade_date >= %s
                ORDER BY a.trade_date DESC
                """,
                (code, cutoff),
            ) as cur,
        ):
            return [_row_to_action(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"actions.list_recent_by_code failed · {type(e).__name__}: {e}")
        return []


def find_unfilled_tn_pending(
    tn_field: str,
    lookback_days: int = 30,
) -> list[dict[str, Any]]:
    """T+N 待回填 actions · 给 refresh_tn_returns.py 用

    tn_field: 't1' / 't5' / 't20'(`tn_status` 列名 = `{tn_field}_status`)
    返回 list[dict] · 含 action_id / trade_date / stock_code · {tn_field}_return / {tn_field}_status NULL
    """
    if tn_field not in ("t1", "t5", "t20"):
        raise ValueError(f"tn_field 必须 in ('t1','t5','t20') · got {tn_field!r}")
    lookback_days = max(1, min(int(lookback_days), 365))
    cutoff = today_cn() - _dt.timedelta(days=lookback_days)
    return_col = f"{tn_field}_return"
    status_col = f"{tn_field}_status"
    try:
        with db_session() as conn:
            sql = f"""
                SELECT action_id, trade_date, stock_code
                FROM actions
                WHERE trade_date >= %s
                  AND ({return_col} IS NULL OR {status_col} IS NULL)
                ORDER BY trade_date DESC
            """  # noqa: S608  -- return_col/status_col 走白名单 tn_field
            with conn.execute(sql, (cutoff,)) as cur:
                return [
                    {
                        "action_id": _to_str(cast(dict, r).get("action_id")),
                        "trade_date": _to_iso_date(cast(dict, r).get("trade_date")),
                        "stock_code": str(cast(dict, r).get("stock_code") or ""),
                    }
                    for r in cur.fetchall()
                ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"actions.find_unfilled_tn_pending failed · {type(e).__name__}: {e}")
        return []


def aggregate_by_trader(trader_id: str, days: int = 90) -> dict[str, Any]:
    """近 N 天某 trader 的 profile L1 维度聚合(refresh_traders_l1_profile.py 用)

    返回 dict 含:
    - win_rate_t5: float | None(维度 3 胜率 · t5_status='normal' AND t5_return > 0 比例 · 样本 < 10 None)
    - top_sectors: list[(industry, count)](维度 5 板块偏好 top 3 · 来自 stocks.industry)
    - top_stages: list[(stage, count)](维度 7 进场时机偏好 top 1 · first/second_board/high_bar)
    - avg_position_amount: float | None(维度 8 仓位特征 · AVG(net_amount))
    - last_trade_date: str(维度 10 近期状态 · MAX(trade_date))
    - sample_size: int(总 actions 数)

    红线 9:数据 0 时返 sample_size=0 + 各字段 None/[] · 不抛
    """
    if not trader_id or not trader_id.strip():
        return _empty_aggregate()
    days = max(1, min(int(days), 365))
    cutoff = today_cn() - _dt.timedelta(days=days)

    try:
        with db_session() as conn:
            # 1. 总样本 + last_trade_date + 平均净额
            with conn.execute(
                """
                SELECT
                    COUNT(*)            AS n,
                    AVG(net_amount)     AS avg_net,
                    MAX(trade_date)     AS last_dt
                FROM actions
                WHERE trader_id = %s AND trade_date >= %s
                """,
                (trader_id, cutoff),
            ) as cur:
                row = cur.fetchone()
                if row is None:
                    return _empty_aggregate()
                sample_size = int(cast(dict, row).get("n") or 0)
                avg_net = _to_float(cast(dict, row).get("avg_net"))
                last_dt_raw = cast(dict, row).get("last_dt")
                last_trade_date = _to_iso_date(last_dt_raw)

            if sample_size == 0:
                return _empty_aggregate()

            # 2. T+5 胜率(样本 < 10 → None · 反偷懒不报小样本)
            with conn.execute(
                """
                SELECT
                    SUM(CASE WHEN t5_status = 'normal' AND t5_return > 0 THEN 1 ELSE 0 END) AS wins,
                    SUM(CASE WHEN t5_status = 'normal' AND t5_return IS NOT NULL THEN 1 ELSE 0 END) AS valid_n
                FROM actions
                WHERE trader_id = %s AND trade_date >= %s
                """,
                (trader_id, cutoff),
            ) as cur:
                row = cur.fetchone()
                d = cast(dict, row) if row else {}
                wins = int(d.get("wins") or 0)
                valid_n = int(d.get("valid_n") or 0)
                win_rate_t5 = round(wins / valid_n, 4) if valid_n >= 10 else None

            # 3. top sectors(JOIN stocks.industry)
            with conn.execute(
                """
                SELECT s.industry AS sector, COUNT(*) AS n
                FROM actions a
                LEFT JOIN stocks s ON a.stock_code = s.code
                WHERE a.trader_id = %s AND a.trade_date >= %s
                  AND s.industry IS NOT NULL AND s.industry != ''
                GROUP BY s.industry
                ORDER BY n DESC
                LIMIT 3
                """,
                (trader_id, cutoff),
            ) as cur:
                top_sectors = [
                    (
                        str(cast(dict, r).get("sector") or ""),
                        int(cast(dict, r).get("n") or 0),
                    )
                    for r in cur.fetchall()
                ]

            # 4. top stages(进场时机偏好 · 维度 7 改用 stage 替代 HOUR · 大单数据未接入前最贴近)
            with conn.execute(
                """
                SELECT stage, COUNT(*) AS n
                FROM actions
                WHERE trader_id = %s AND trade_date >= %s
                  AND stage IS NOT NULL
                GROUP BY stage
                ORDER BY n DESC
                LIMIT 3
                """,
                (trader_id, cutoff),
            ) as cur:
                top_stages = [
                    (
                        str(cast(dict, r).get("stage") or ""),
                        int(cast(dict, r).get("n") or 0),
                    )
                    for r in cur.fetchall()
                ]

            return {
                "sample_size": sample_size,
                "win_rate_t5": win_rate_t5,
                "top_sectors": top_sectors,
                "top_stages": top_stages,
                "avg_position_amount": avg_net,
                "last_trade_date": last_trade_date,
            }

    except Exception as e:  # noqa: BLE001
        logger.warning(f"actions.aggregate_by_trader failed · {type(e).__name__}: {e}")
        return _empty_aggregate()


def _empty_aggregate() -> dict[str, Any]:
    return {
        "sample_size": 0,
        "win_rate_t5": None,
        "top_sectors": [],
        "top_stages": [],
        "avg_position_amount": None,
        "last_trade_date": "",
    }


def top_seats_by_amount(
    *,
    days: int = 90,
    limit: int = 10,
    exclude_trader_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """二线池 10 候选 SQL(主方案附录 G line 3380 · 决策 7 钦定)

    近 N 天 group by seat_id · SUM(net_amount) top limit
    排除已在 b3-batch2 44 名单的 trader_id 关联席位

    返回 list[dict] 含 seat_id / seat_name / total_net_amount / action_count
    """
    days = max(1, min(int(days), 365))
    limit = max(1, min(int(limit), 100))
    cutoff = today_cn() - _dt.timedelta(days=days)
    exclude_ids = exclude_trader_ids or []
    try:
        with db_session() as conn:
            if exclude_ids:
                sql = """
                    SELECT
                        a.seat_id,
                        s.seat_name,
                        SUM(a.net_amount) AS total_net,
                        COUNT(*) AS action_n
                    FROM actions a
                    LEFT JOIN seats s ON a.seat_id = s.seat_id
                    WHERE a.trade_date >= %s
                      AND (a.trader_id IS NULL OR a.trader_id != ALL(%s))
                    GROUP BY a.seat_id, s.seat_name
                    ORDER BY total_net DESC NULLS LAST
                    LIMIT %s
                """
                params: tuple[Any, ...] = (cutoff, list(exclude_ids), limit)
            else:
                sql = """
                    SELECT
                        a.seat_id,
                        s.seat_name,
                        SUM(a.net_amount) AS total_net,
                        COUNT(*) AS action_n
                    FROM actions a
                    LEFT JOIN seats s ON a.seat_id = s.seat_id
                    WHERE a.trade_date >= %s
                    GROUP BY a.seat_id, s.seat_name
                    ORDER BY total_net DESC NULLS LAST
                    LIMIT %s
                """
                params = (cutoff, limit)
            with conn.execute(sql, params) as cur:
                return [
                    {
                        "seat_id": _to_str(cast(dict, r).get("seat_id")),
                        "seat_name": str(cast(dict, r).get("seat_name") or ""),
                        "total_net_amount": _to_float(cast(dict, r).get("total_net")),
                        "action_count": int(cast(dict, r).get("action_n") or 0),
                    }
                    for r in cur.fetchall()
                ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"actions.top_seats_by_amount failed · {type(e).__name__}: {e}")
        return []


def list_consecutive_buyer_codes(
    *,
    days: int = 30,
    min_consecutive: int = 3,
) -> list[dict[str, Any]]:
    """近 N 天连续 ≥ min_consecutive 次 LHB 上榜的股(Hook_43 新叙事爆发 + Skill 50 月度审计)

    辅助查询 · 配合 attribution_type='personal' 过滤
    返回 list[dict] 含 stock_code / cnt
    """
    days = max(1, min(int(days), 365))
    min_consec = max(1, min(int(min_consecutive), 30))
    cutoff = today_cn() - _dt.timedelta(days=days)
    try:
        with db_session() as conn:
            sql = """
                SELECT stock_code, COUNT(DISTINCT trade_date) AS cnt
                FROM actions
                WHERE trade_date >= %s
                GROUP BY stock_code
                HAVING COUNT(DISTINCT trade_date) >= %s
                ORDER BY cnt DESC
            """
            with conn.execute(sql, (cutoff, min_consec)) as cur:
                return [
                    {
                        "stock_code": str(cast(dict, r).get("stock_code") or ""),
                        "cnt": int(cast(dict, r).get("cnt") or 0),
                    }
                    for r in cur.fetchall()
                ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"actions.list_consecutive_buyer_codes failed · {type(e).__name__}: {e}")
        return []


# ---------- 写入 ----------


@transactional(operation="actions_upsert")
def upsert(
    conn: psycopg.Connection[Any],
    *,
    trade_date: _dt.date,
    stock_code: str,
    seat_id: str,
    net_amount: float,
    buy_amount: float | None = None,
    sell_amount: float | None = None,
    trader_id: str | None = None,
    attribution_type: str = "unknown",
    stage: str | None = None,
    theme: str | None = None,
    cohort_seat_ids: list[str] | None = None,
    t1_return: float | None = None,
    t5_return: float | None = None,
    t20_return: float | None = None,
    t1_status: str | None = None,
    t5_status: str | None = None,
    t20_status: str | None = None,
    force_overwrite: bool = False,
) -> str | None:
    """seed_actions_lhb_90d.py 主入口 · UPSERT actions

    幂等(决策 3):
    - force_overwrite=False · 默认 ON CONFLICT (trade_date, stock_code, seat_id) DO NOTHING
    - force_overwrite=True · ON CONFLICT DO UPDATE 覆盖归因/stage/theme/T+N 字段

    返回:action_id(UUID 字符串)· DO NOTHING 命中已存在时查现有 id 返
    """
    # 校验
    if not stock_code:
        raise ValueError("stock_code 不允许空")
    if not seat_id:
        raise ValueError("seat_id 不允许空")
    if attribution_type not in VALID_ATTRIBUTION_TYPES_V1:
        raise ValueError(
            f"attribution_type 必须 in {VALID_ATTRIBUTION_TYPES_V1} · got {attribution_type!r}"
        )
    if stage is not None and stage not in VALID_STAGES_V1:
        raise ValueError(f"stage 必须 in {VALID_STAGES_V1} · got {stage!r}")
    for tn_status, label in (
        (t1_status, "t1_status"),
        (t5_status, "t5_status"),
        (t20_status, "t20_status"),
    ):
        if tn_status is not None and tn_status not in VALID_TN_STATUSES_V1:
            raise ValueError(f"{label} 必须 in {VALID_TN_STATUSES_V1} · got {tn_status!r}")

    cohort_ids = cohort_seat_ids or []

    if force_overwrite:
        sql = """
            INSERT INTO actions (
                trade_date, stock_code, seat_id, net_amount, buy_amount, sell_amount,
                trader_id, attribution_type, stage, theme, cohort_seat_ids,
                t1_return, t5_return, t20_return, t1_status, t5_status, t20_status
            ) VALUES (
                %(trade_date)s, %(stock_code)s, %(seat_id)s, %(net_amount)s,
                %(buy_amount)s, %(sell_amount)s, %(trader_id)s,
                %(attribution_type)s, %(stage)s, %(theme)s, %(cohort_seat_ids)s,
                %(t1_return)s, %(t5_return)s, %(t20_return)s,
                %(t1_status)s, %(t5_status)s, %(t20_status)s
            )
            ON CONFLICT (trade_date, stock_code, seat_id) DO UPDATE SET
                net_amount = EXCLUDED.net_amount,
                buy_amount = COALESCE(EXCLUDED.buy_amount, actions.buy_amount),
                sell_amount = COALESCE(EXCLUDED.sell_amount, actions.sell_amount),
                trader_id = COALESCE(EXCLUDED.trader_id, actions.trader_id),
                attribution_type = EXCLUDED.attribution_type,
                stage = COALESCE(EXCLUDED.stage, actions.stage),
                theme = COALESCE(EXCLUDED.theme, actions.theme),
                cohort_seat_ids = EXCLUDED.cohort_seat_ids,
                t1_return = COALESCE(EXCLUDED.t1_return, actions.t1_return),
                t5_return = COALESCE(EXCLUDED.t5_return, actions.t5_return),
                t20_return = COALESCE(EXCLUDED.t20_return, actions.t20_return),
                t1_status = COALESCE(EXCLUDED.t1_status, actions.t1_status),
                t5_status = COALESCE(EXCLUDED.t5_status, actions.t5_status),
                t20_status = COALESCE(EXCLUDED.t20_status, actions.t20_status)
            RETURNING action_id
        """
    else:
        sql = """
            INSERT INTO actions (
                trade_date, stock_code, seat_id, net_amount, buy_amount, sell_amount,
                trader_id, attribution_type, stage, theme, cohort_seat_ids,
                t1_return, t5_return, t20_return, t1_status, t5_status, t20_status
            ) VALUES (
                %(trade_date)s, %(stock_code)s, %(seat_id)s, %(net_amount)s,
                %(buy_amount)s, %(sell_amount)s, %(trader_id)s,
                %(attribution_type)s, %(stage)s, %(theme)s, %(cohort_seat_ids)s,
                %(t1_return)s, %(t5_return)s, %(t20_return)s,
                %(t1_status)s, %(t5_status)s, %(t20_status)s
            )
            ON CONFLICT (trade_date, stock_code, seat_id) DO NOTHING
            RETURNING action_id
        """
    params = {
        "trade_date": trade_date,
        "stock_code": stock_code,
        "seat_id": seat_id,
        "net_amount": net_amount,
        "buy_amount": buy_amount,
        "sell_amount": sell_amount,
        "trader_id": trader_id,
        "attribution_type": attribution_type,
        "stage": stage,
        "theme": theme,
        "cohort_seat_ids": cohort_ids,
        "t1_return": t1_return,
        "t5_return": t5_return,
        "t20_return": t20_return,
        "t1_status": t1_status,
        "t5_status": t5_status,
        "t20_status": t20_status,
    }
    with conn.execute(sql, params) as cur:
        row = cur.fetchone()
        if row:
            return _to_str(cast(dict, row).get("action_id"))
        # ON CONFLICT DO NOTHING 命中 · 查现有 action_id
        with conn.execute(
            "SELECT action_id FROM actions WHERE trade_date = %s AND stock_code = %s AND seat_id = %s",
            (trade_date, stock_code, seat_id),
        ) as cur2:
            r2 = cur2.fetchone()
            if r2 is None:
                return None
            return _to_str(cast(dict, r2).get("action_id"))


@transactional(operation="actions_update_tn")
def update_tn_returns(
    conn: psycopg.Connection[Any],
    action_id: str,
    *,
    tn_field: str,
    tn_return: float | None,
    tn_status: str,
) -> int:
    """更新单条 actions 的 T+N 字段 · 给 refresh_tn_returns.py 用

    tn_field: 't1' / 't5' / 't20'
    tn_status: VALID_TN_STATUSES_V1 之一
    返回:UPDATE 影响行数(0 = action_id 不存在)
    """
    if tn_field not in ("t1", "t5", "t20"):
        raise ValueError(f"tn_field 必须 in ('t1','t5','t20') · got {tn_field!r}")
    if tn_status not in VALID_TN_STATUSES_V1:
        raise ValueError(f"tn_status 必须 in {VALID_TN_STATUSES_V1} · got {tn_status!r}")
    return_col = f"{tn_field}_return"
    status_col = f"{tn_field}_status"
    sql = f"""
        UPDATE actions
        SET {return_col} = %s, {status_col} = %s
        WHERE action_id = %s
    """  # noqa: S608  -- return_col/status_col 走白名单
    cur = conn.execute(sql, (tn_return, tn_status, action_id))
    return cur.rowcount


__all__ = [
    "VALID_ATTRIBUTION_TYPES_V1",
    "VALID_STAGES_V1",
    "VALID_TN_STATUSES_V1",
    "_row_to_action",
    "aggregate_by_trader",
    "classify_attribution",
    "find_unfilled_tn_pending",
    "list_consecutive_buyer_codes",
    "list_recent_by_code",
    "list_recent_by_trader",
    "top_seats_by_amount",
    "update_tn_returns",
    "upsert",
]
