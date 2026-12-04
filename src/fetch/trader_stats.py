"""游资定量画像周表 job(DEC-163 批 4 · trader_stats_weekly · 2026-07-12)

模块定位:
- 每周六 10:00 对派系表(iFinD `hot_money_detail` ∪ tushare `hot_money_detail_ts` · 2026-10-08 起两家叠加 · 供应商已做席位→游资名映射)
  × daily_quotes 拍一张 **30 天滚动定量画像**(hm_name 维)· 纯 PG SQL · 零 iFinD 配额
- 画像:出手/净买次数 · 净买 T+1/T+3 溢价(成熟样本)· 一日游占比 · 题材偏好 · 联手网络
- 消费方:weekly_review / KB 游资定性目录佐证 / MCP 按需现查(原 lhb_eod_decode 已退役)
- **非入场跟随依据**(DEC-163 批 4:席位跟随入场框架退役 · 游资价值=出口确认+画像)
- traders/seats 保持身份登记表不动(yaml 干净分离钦定 · 交接 §2.5)

⚠️ DEC-163 钦定(2026-07-12)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §5 批 4
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, cast

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.lhb_pg import HM_SEAT_SQL
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_WINDOW_DAYS = 30

_HM_SEAT_SQL = HM_SEAT_SQL
# 🔴 2026-11-23(台账 #1250 第三轮 · 主会话定案):派系表**只认人**,金额取龙虎榜明细算数行(`counted_hm_rows`)——
#    派系表一席一日一行、没有榜别列(000595 @11-16 江苏路派系表 +1,899 万 = 三日累计那份 · 单日榜实为 −4,062 万 ⇒
#    旧画像把一次净卖记成净买、算进 T+1 / T+3 溢价样本)。派系表有、明细没有那一席 ⇒ 不拿派系表金额兜底 · 不进画像 · 计缺位数。
_HM_SEATS_SQL = f"""
SELECT DISTINCT ON (code, trade_date, seat) hm_name, code, trade_date, seat
FROM (
    SELECT hm_name, code, trade_date, 0 AS pri, {_HM_SEAT_SQL} AS seat
    FROM hot_money_detail WHERE trade_date >= %(cutoff)s
    UNION ALL
    SELECT hm_name, code, trade_date, 1 AS pri, {_HM_SEAT_SQL} AS seat
    FROM hot_money_detail_ts WHERE trade_date >= %(cutoff)s
) u
ORDER BY code, trade_date, seat, pri
"""
_INST_SQL = """
SELECT code, trade_date, exalter, side, buy, sell, net_buy, reason FROM lhb_inst
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(lo)s AND %(d)s
"""
#: 画像三段 SQL 读的派系事件行(会话临时表 · `counted_hm_rows` 落 · 金额 = 龙虎榜明细算数行)
_TMP = "tmp_hm_counted"
_HM_ROWS = f"(SELECT hm_name, code, trade_date, net_amount, sell_amount FROM {_TMP})"


def counted_hm_rows(
    conn: Any, cutoff: _dt.date, today: _dt.date
) -> tuple[list[dict[str, Any]], int]:
    """派系表认出的席位 ⇒ 金额取龙虎榜明细算数行(`lhb_pg.faction_seat_amounts`)· 返 (事件行, 缺位席数).

    只在不算数的榜上的席位不计(那几天已由单日榜算过);派系表有、明细没有那一席 ⇒ 不拿派系表金额兜底 · 计缺位。
    """
    from src.db.lhb_pg import faction_seat_amounts, lhb_trade_days

    seats = [
        dict(cast(dict, r)) for r in conn.execute(_HM_SEATS_SQL, {"cutoff": cutoff}).fetchall()
    ]
    if not seats:
        return [], 0
    days = lhb_trade_days(conn, cutoff, today)
    codes = sorted({str(s["code"]) for s in seats})
    inst: dict[str, list[dict[str, Any]]] = {}
    for r in conn.execute(
        _INST_SQL, {"codes": codes, "lo": days[0] if days else cutoff, "d": today}
    ).fetchall():
        d = dict(cast(dict, r))
        inst.setdefault(str(d["code"]), []).append(d)
    by_code: dict[str, list[dict[str, Any]]] = {}
    for s in seats:
        by_code.setdefault(str(s["code"]), []).append(s)
    out: list[dict[str, Any]] = []
    n_gap = 0
    for c, rows in by_code.items():
        amt, gaps = faction_seat_amounts(rows, inst.get(c, []), days, as_of=today)
        n_gap += len(gaps)
        for s in rows:
            a = amt.get((c, s["trade_date"], str(s.get("seat") or "")))
            if a is None:
                continue
            out.append(
                {
                    "hm_name": s["hm_name"],
                    "code": c,
                    "trade_date": s["trade_date"],
                    "net_amount": a["net"],
                    "sell_amount": a["sell"],
                }
            )
    return out, n_gap


def _load_tmp(conn: Any, rows: list[dict[str, Any]]) -> None:
    """事件行落会话临时表(提交即删)· 画像三段 SQL 从这里读金额."""
    conn.execute(
        f"CREATE TEMP TABLE IF NOT EXISTS {_TMP} (hm_name text, code text, trade_date date, "
        "net_amount numeric, sell_amount numeric) ON COMMIT DROP"
    )
    conn.execute(f"DELETE FROM {_TMP}")
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {_TMP} (hm_name, code, trade_date, net_amount, sell_amount) "
            "VALUES (%(hm_name)s, %(code)s, %(trade_date)s, %(net_amount)s, %(sell_amount)s)",
            rows,
        )


# 净买行 + T+1/T+3 溢价(交易日序 · daily_quotes ROW_NUMBER 对齐)+ 次日同游资同股卖出标记
_STATS_SQL = f"""
WITH hmx AS {_HM_ROWS},
-- 同派系同日同票多营业部 ⇒ 先合成一个事件(与 `scripts/skill_recompute/b10_hm_pg_ts_winrate.py` 同口径);
-- 不合的话下面两个 LEFT JOIN 按营业部数放大行数(tushare 量化基金 30 天被数成 4,413 次)
hm AS (
    SELECT hm_name, code, trade_date, SUM(net_amount) AS net_amount
    FROM hmx
    WHERE hm_name IS NOT NULL AND hm_name <> ''
    GROUP BY hm_name, code, trade_date
),
net_buys AS (
    SELECT hm_name, code, trade_date FROM hm WHERE net_amount > 0
),
q AS (
    SELECT code, trade_date, close,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date) AS rn
    FROM daily_quotes
    WHERE trade_date >= %(cutoff)s - INTERVAL '10 days'
),
prem AS (
    SELECT nb.hm_name, nb.code, nb.trade_date,
           (q1.close - q0.close) / NULLIF(q0.close, 0) * 100 AS t1_prem,
           (q3.close - q0.close) / NULLIF(q0.close, 0) * 100 AS t3_prem
    FROM net_buys nb
    JOIN q q0 ON q0.code = nb.code AND q0.trade_date = nb.trade_date
    LEFT JOIN q q1 ON q1.code = nb.code AND q1.rn = q0.rn + 1
    LEFT JOIN q q3 ON q3.code = nb.code AND q3.rn = q0.rn + 3
),
one_day AS (
    SELECT nb.hm_name, nb.code, nb.trade_date,
           EXISTS (
               SELECT 1 FROM hmx s
               WHERE s.hm_name = nb.hm_name AND s.code = nb.code
                 AND s.trade_date > nb.trade_date
                 AND s.trade_date <= nb.trade_date + 4
                 AND s.sell_amount > 0
           ) AS sold_soon
    FROM net_buys nb
)
SELECT h.hm_name,
       COUNT(*) AS appearances,
       COUNT(*) FILTER (WHERE h.net_amount > 0) AS net_buy_count,
       COUNT(p.t3_prem) AS matured_n,
       AVG(p.t1_prem) AS t1_premium,
       AVG(p.t3_prem) AS t3_premium,
       CASE WHEN COUNT(o.sold_soon) > 0
            THEN AVG(CASE WHEN o.sold_soon THEN 1.0 ELSE 0.0 END) END AS one_day_ratio
FROM hm h
LEFT JOIN prem p ON p.hm_name = h.hm_name AND p.code = h.code AND p.trade_date = h.trade_date
LEFT JOIN one_day o ON o.hm_name = h.hm_name AND o.code = h.code AND o.trade_date = h.trade_date
GROUP BY h.hm_name
"""

_THEMES_SQL = f"""
SELECT h.hm_name, s.industry, COUNT(DISTINCT (h.code, h.trade_date)) AS n
FROM {_HM_ROWS} h
JOIN stocks s ON s.code = h.code AND s.industry IS NOT NULL
WHERE h.trade_date >= %(cutoff)s AND h.net_amount > 0 AND h.hm_name IS NOT NULL
GROUP BY h.hm_name, s.industry
"""

_COOP_SQL = f"""
SELECT a.hm_name AS hm_a, b.hm_name AS hm_b, COUNT(DISTINCT (a.code, a.trade_date)) AS n
FROM {_HM_ROWS} a
JOIN {_HM_ROWS} b
  ON b.code = a.code AND b.trade_date = a.trade_date
 AND b.hm_name <> a.hm_name AND b.net_amount > 0
WHERE a.trade_date >= %(cutoff)s AND a.net_amount > 0 AND a.hm_name IS NOT NULL
GROUP BY a.hm_name, b.hm_name
"""

_UPSERT_SQL = """
INSERT INTO trader_stats_weekly (
    hm_name, week_start, window_days, appearances, net_buy_count, matured_n,
    t1_premium, t3_premium, one_day_ratio, top_themes, coop_partners, computed_at
) VALUES (
    %(hm_name)s, %(week_start)s, %(window_days)s, %(appearances)s, %(net_buy_count)s,
    %(matured_n)s, %(t1_premium)s, %(t3_premium)s, %(one_day_ratio)s,
    %(top_themes)s, %(coop_partners)s, NOW()
)
ON CONFLICT (hm_name, week_start) DO UPDATE SET
    window_days = EXCLUDED.window_days,
    appearances = EXCLUDED.appearances,
    net_buy_count = EXCLUDED.net_buy_count,
    matured_n = EXCLUDED.matured_n,
    t1_premium = EXCLUDED.t1_premium,
    t3_premium = EXCLUDED.t3_premium,
    one_day_ratio = EXCLUDED.one_day_ratio,
    top_themes = EXCLUDED.top_themes,
    coop_partners = EXCLUDED.coop_partners,
    computed_at = NOW()
"""


def _week_monday(d: _dt.date) -> _dt.date:
    return d - _dt.timedelta(days=d.weekday())


def build_trader_stats(as_of: _dt.date | None = None) -> dict[str, Any]:
    """30 天滚动游资画像 → trader_stats_weekly(ON CONFLICT 幂等 · 周六重跑安全)"""
    today = as_of if as_of is not None else today_cn()
    cutoff = today - _dt.timedelta(days=_WINDOW_DAYS)
    week_start = _week_monday(today)

    with db_session() as conn:
        # 台账 #1250 第三轮:派系表只认人 · 金额取龙虎榜明细算数行 ⇒ 先落临时表,三段 SQL 从它读
        hm_rows, n_gap = counted_hm_rows(conn, cutoff, today)
        _load_tmp(conn, hm_rows)
        if n_gap:
            logger.warning(
                f"trader_stats · 窗口 {cutoff}~{today} 派系表有、龙虎榜明细无 {n_gap} 席 ⇒ 不拿派系表金额兜底 · 这几席不进画像"
            )
        with conn.execute(_STATS_SQL, {"cutoff": cutoff}) as cur:
            stats = [dict(cast(dict, r)) for r in cur.fetchall()]
        if not stats:
            # C7 措辞:合法 skip 勿含 error/failed(hot_money_detail 窗口内空 = 数据未积累)
            logger.info(f"trader_stats · 窗口 {cutoff}~{today} hot_money_detail 无行 · skip")
            return {
                "rows": 0,
                "skipped_reason": "hot_money_detail window empty",
                "faction_seats_without_detail": n_gap,
            }

        themes: dict[str, list[dict[str, Any]]] = {}
        with conn.execute(_THEMES_SQL, {"cutoff": cutoff}) as cur:
            for r in cur.fetchall():
                d = dict(cast(dict, r))
                themes.setdefault(str(d["hm_name"]), []).append(
                    {"industry": d["industry"], "n": int(d["n"])}
                )
        coops: dict[str, list[dict[str, Any]]] = {}
        with conn.execute(_COOP_SQL, {"cutoff": cutoff}) as cur:
            for r in cur.fetchall():
                d = dict(cast(dict, r))
                coops.setdefault(str(d["hm_a"]), []).append(
                    {"hm_name": d["hm_b"], "n": int(d["n"])}
                )

        wrote = 0
        for row in stats:
            hm = str(row["hm_name"])
            top3 = sorted(themes.get(hm, []), key=lambda x: -x["n"])[:3]
            top5 = sorted(coops.get(hm, []), key=lambda x: -x["n"])[:5]
            conn.execute(
                _UPSERT_SQL,
                {
                    "hm_name": hm,
                    "week_start": week_start,
                    "window_days": _WINDOW_DAYS,
                    "appearances": int(row["appearances"] or 0),
                    "net_buy_count": int(row["net_buy_count"] or 0),
                    "matured_n": int(row["matured_n"] or 0),
                    "t1_premium": (
                        float(row["t1_premium"]) if row["t1_premium"] is not None else None
                    ),
                    "t3_premium": (
                        float(row["t3_premium"]) if row["t3_premium"] is not None else None
                    ),
                    "one_day_ratio": (
                        float(row["one_day_ratio"]) if row["one_day_ratio"] is not None else None
                    ),
                    "top_themes": Jsonb(top3),
                    "coop_partners": Jsonb(top5),
                },
            )
            wrote += 1

    logger.info(
        f"trader_stats done · week_start={week_start} window={cutoff}~{today} rows={wrote} · 明细缺位 {n_gap} 席"
    )
    return {
        "rows": wrote,
        "week_start": week_start.isoformat(),
        "faction_seats_without_detail": n_gap,
    }


@scheduled_job(
    trigger="cron",
    operation="trader_stats_weekly",
    trading_day_only=False,  # ⚠️ 必须 False(周六非交易日 · 交接 §2.5 显式提醒)
    misfire_grace_time=21600,  # 6h 宽限(周六停机回来补跑)
    day_of_week="sat",
    hour=10,
    minute=0,
)
def job_trader_stats_weekly() -> dict[str, Any]:
    """每周六 10:00 · 游资 30 天滚动定量画像(DEC-163 批 4 · 纯 PG · 零 iFinD 配额)"""
    return build_trader_stats()


__all__ = ["build_trader_stats", "job_trader_stats_weekly"]
