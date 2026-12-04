"""环境档盘中实时版(DEC-283 R1 快闸 · R2 冰点次日)· 0-LLM · 读数与 `market_panorama` 收盘口径同一定义.

## 同一把尺(交接件 S0 · 报告 06 #22)

| 读数 | 收盘口径(`market_panorama.compute_frame`) | 盘中 / 竞价版(本模块) |
|---|---|---|
| 跌停家数 | `limit_list_daily` D 行数 | 全 A 快照 现价 ≤ 交易所跌停价(`ifind_realtime.limit_state='down_sealed'`) |
| 上涨占比 | 复权日涨跌 > 0 的占比 | 快照 `change_pct` > 0 的占比(交易所口径涨跌幅 · 除权已调) |
| 昨停溢价 | 昨日 U 行今日复权涨跌均值(%) | 昨日 U 行今日 `change_pct` 均值(%)· 竞价时 = 开盘价相对昨收 |
| 高位大面数 | 昨日 ≥3 板的票今日 ≤ −半个板幅 只数(2026-10-30 · 原固定 −7%) | 同(用 `change_pct`) |
| 昨龙头今日% | 昨日最高板(≥3)那几只今日涨跌均值 | 同 |
| 炸板率 | Z ÷ (U + Z)(问财池 · 供应商口径) | 最新 `intraday_limit_watch` 槽 n_z ÷ (n_up + n_z)(同一问财池 · 同口径) |
| 涨停家数 | U 行数 | 快照 `limit_state='up_sealed'` 家数(只作读数 · 快闸不用) |

市场亏钱闸只看亏钱信号(DEC-312 起五个 · `env_gear.LOSS_SIGNALS`)· 读数缺 ⇒ 该信号 None(不计入命中 · 不猜);**当天任一拍 ≥3 个 ⇒ 盘中锁存**
(`env_gear_store.upsert_intraday`)· 🔴 2026-11-16 R1(`env.loss_gate`):锁着时相邻两拍亏钱信号 0 个且读数无缺由读数作业机器放
(开盘锁与盘中锁一起 · `desk_act.loss_gate_tick`);锁上与放开都推卡叫醒执行官。竞价不放行,竞价全景只印读数。

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.analytics import env_gear as eg
from src.core.logging import get_logger

logger = get_logger("fetch")

#: 与 `market_panorama.LEADER_MIN_BOARDS` 同值(测试钉住)· 大面线 = `market_panorama.big_loss_line`(半个板幅 · 2026-10-30)
LEADER_MIN_BOARDS = 3


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _pcts(snap: dict[str, dict[str, Any]], codes: Any) -> list[float]:
    """指定码的今日涨跌幅(%)· 缺行情的码不计(不当 0)."""
    out: list[float] = []
    for c in codes:
        p = _f((snap.get(c) or {}).get("change_pct"))
        if p is not None:
            out.append(p)
    return out


def _big_loss_count(
    snap: dict[str, dict[str, Any]], codes: list[str], names: dict[str, str] | None
) -> int:
    """昨日高位票里今日跌到 ≤ −半个板幅的只数(纯函数 · 与收盘口径 `market_panorama.big_loss_line` 同一把尺 · 板幅认不出不计)."""
    from src.fetch.market_panorama import big_loss_line

    n = 0
    for c in codes:
        p = _f((snap.get(c) or {}).get("change_pct"))
        line = big_loss_line(c, (names or {}).get(c))
        if p is not None and line is not None and p <= line * 100.0:
            n += 1
    return n


def prev_limit_up_names(conn: Any, d: date) -> dict[str, str]:
    """d 之前最近一个有涨停池的交易日:{code: 简称}(认 ST 板幅 · `prev_limit_up` 同一日)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, stock_name FROM limit_list_daily WHERE limit_status = 'U' "
            "AND trade_date = (SELECT max(trade_date) FROM limit_list_daily WHERE trade_date < %s AND limit_status = 'U')",
            (d,),
        )
        return {str(r["code"]): str(r.get("stock_name") or "") for r in cur.fetchall()}


def prev_limit_up(conn: Any, d: date) -> dict[str, int]:
    """d 之前最近一个有涨停池的交易日:{code: 连板数}(U 行)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, COALESCE(limit_times, 1)::int AS lt FROM limit_list_daily WHERE limit_status = 'U' "
            "AND trade_date = (SELECT max(trade_date) FROM limit_list_daily WHERE trade_date < %s AND limit_status = 'U')",
            (d,),
        )
        return {str(r["code"]): int(r["lt"] or 1) for r in cur.fetchall()}


def latest_blowup_rate(conn: Any, d: date) -> float | None:
    """当日最新涨停池槽的炸板率(问财池 · 与收盘 Z 行同一供应商口径)· 无槽 / 分母 0 ⇒ None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT analysis_layer FROM intraday_analysis WHERE date = %s AND task_id = 'intraday_limit_watch' "
            "ORDER BY id DESC LIMIT 1",
            (d,),
        )
        row = cur.fetchone()
    lay = (row or {}).get("analysis_layer") or {}
    u, z = _f(lay.get("n_up")), _f(lay.get("n_z"))
    if u is None or z is None or (u + z) <= 0:
        return None
    return z / (u + z)


def realtime_readings(
    snap: dict[str, dict[str, Any]],
    prev_lu: dict[str, int],
    *,
    blowup_rate: float | None,
    prev_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """全 A 快照 → 环境档读数(纯函数 · 键 = `env_gear.READING_KEYS` 子集 + 计数)· `prev_names` = 昨停票简称(认 ST 板幅 · 缺 ⇒ 按代码定板幅)."""
    from src.fetch.ifind_realtime import limit_state

    up = down = valid = limit_down = limit_up = 0
    sealed_up: set[str] = set()
    for code, q in snap.items():
        st = limit_state(q)
        if st == "down_sealed":
            limit_down += 1
        elif st == "up_sealed":
            limit_up += 1
            sealed_up.add(str(code))
        pct = _f(q.get("change_pct"))
        if pct is None or (q.get("trade_status") and q.get("trade_status") != "交易"):
            continue
        valid += 1
        if pct > 0:
            up += 1
        elif pct < 0:
            down += 1
    out: dict[str, Any] = {
        eg.K_LIMIT_DOWN: limit_down if snap else None,
        eg.K_LIMIT_UP: limit_up if snap else None,
        eg.K_UP_RATIO: (up / valid) if valid else None,
        eg.K_BLOWUP: blowup_rate,
        "up_cnt": up if valid else None,
        "down_cnt": down if valid else None,
        "valid_n": valid,
    }
    prem = _pcts(snap, prev_lu)
    out[eg.K_PREMIUM] = (sum(prem) / len(prem)) if prem else None
    out["premium_n"] = len(prem)
    # DEC-312 · 横截面 sd(白天线状态 M 类显著性用 · 与夜里主线页 market_premium_sd 同口径 · 样本 sd)
    if len(prem) > 1:
        _m = sum(prem) / len(prem)
        out[eg.K_PREMIUM_SD] = (sum((x - _m) ** 2 for x in prem) / (len(prem) - 1)) ** 0.5
    else:
        out[eg.K_PREMIUM_SD] = None
    top = max(prev_lu.values()) if prev_lu else 0
    if top >= LEADER_MIN_BOARDS:
        lead = _pcts(snap, [c for c, n in prev_lu.items() if n == top])
        out[eg.K_LEADER] = (sum(lead) / len(lead)) if lead else None
        high = _pcts(snap, [c for c, n in prev_lu.items() if n >= LEADER_MIN_BOARDS])
        high_codes = [c for c, n in prev_lu.items() if n >= LEADER_MIN_BOARDS]
        out[eg.K_BIG_LOSS] = float(_big_loss_count(snap, high_codes, prev_names)) if high else None
        out[eg.K_HIGH_TODAY] = (sum(high) / len(high)) if high else None  # DEC-312 · 并入高位亏钱
    else:
        # 昨日没有 ≥3 板的龙头 ⇒ 两个读数「缺」(收盘口径同样不出值 · 不当 0)
        out[eg.K_LEADER] = None
        out[eg.K_BIG_LOSS] = None
        out[eg.K_HIGH_TODAY] = None
    # 🔴 `pending_work #918`(2026-10-14):最高板 / 1→2 晋级率此前盘中**不算**(10-13 13:20 三格 null · 梯队已 3 板),
    #    快闸信号里这两条盘中永远不响。两格只要「昨日连板数 + 今日封板」就能按收盘口径同定义现算:
    #    今日板数 = 昨日连板数 + 1(昨未上榜 = 首板)· 晋级率 = 昨首板票今日封板 ÷ 昨首板票数(分母 0 ⇒ None 不猜)。
    #    成交额 20/60 是整日口径,盘中半天的额与 20 / 60 日均不可比 ⇒ 仍 None(如实缺 · 不按时间比例猜)。
    if snap:
        boards_today = [int(prev_lu.get(c, 0)) + 1 for c in sealed_up]
        out[eg.K_TOP_BOARD] = float(max(boards_today)) if boards_today else 0.0
        out[eg.K_HIGH_N] = float(sum(1 for b in boards_today if b >= 4))  # DEC-312 · ≥4 板家数
        first_yday = [c for c, n in prev_lu.items() if int(n) == 1]
        out[eg.K_PROMOTE] = (
            (sum(1 for c in first_yday if c in sealed_up) / len(first_yday)) if first_yday else None
        )
    else:
        out[eg.K_TOP_BOARD] = None
        out[eg.K_HIGH_N] = None
        out[eg.K_PROMOTE] = None
    out[eg.K_AMOUNT_RATIO] = None
    return out


# rule:env.loss_gate
# rule:meta.rolling_thresholds
def evaluate_live(
    conn: Any, d: date, snap: dict[str, dict[str, Any]], *, now: datetime | None = None
) -> tuple[eg.SignalResult, dict[str, Any]]:
    """盘中求值 · 派工单 E2-4:给了 `now` ⇒ 亏钱闸门槛取滚动值(同一时刻自己的分布 · 近 20 日够 15 个样本先用 · 否则近 60 日够 40 个 ·
    再不够 ⇒ 写死值 · `rolling_thresholds.loss_thresholds` · `_LOSS_WIN`);判法不变。没给 `now` ⇒ 写死值(老调用照旧)."""
    rd = realtime_readings(
        snap,
        prev_limit_up(conn, d),
        blowup_rate=latest_blowup_rate(conn, d),
        prev_names=prev_limit_up_names(conn, d),
    )
    if now is None:
        return eg.evaluate(rd), rd
    from src.analytics.rolling_thresholds import loss_thresholds

    return eg.evaluate(rd, thresholds=loss_thresholds(conn, now)), rd


# rule:env.loss_gate
def update_quick_gate(
    conn: Any, now: datetime, snap: dict[str, dict[str, Any]], *, latch: bool = True
) -> dict[str, Any]:
    """盘中一次:求值 + 锁存写库 · 返 {loss_n, hits, quick_gate_hit, hit_before, readings}(失败由调用方兜).

    `latch=False`(DEC-303 S2 的 09:31 / 09:33 开盘轮 · 收尾审阅 C11):只求值、不写锁存 —— 盘中锁照旧从 09:35 那一拍起才可能锁
    (开盘头几分钟的昨停溢价 / 上涨占比读数偏噪,S2 拍板的是(略),不是「提前锁」);锁态读当天现值。
    🔴 2026-11-16 R1:`hit_before` = 本拍写库之前盘中锁存亮没亮 —— 读数作业据此判「本拍是不是刚锁上」(锁上要推卡 · `env.loss_gate`)。
    """
    from src.db.env_gear_store import intraday_state, upsert_intraday
    from src.db.market_snapshot import dominant_source

    res, rd = evaluate_live(conn, now.date(), snap, now=now)
    cur = intraday_state(conn, now.date()) or {}
    hit_before = bool(cur.get("quick_gate_hit"))
    if not latch:
        return {
            "loss_n": res.loss_n,
            "quick_gate_hit": hit_before,
            "hit_before": hit_before,
            "readings": rd,
            "hits": dict(res.loss_hits),
            "line": eg.describe(res),
            "thresholds": dict(res.thresholds),
            "latched": False,
        }
    # 收尾 A ⑬(M038 后半):这一拍快照的主来源记进 last_readings ⇒ 应急口那一拍市场卡读数格标出来
    st = upsert_intraday(conn, now.date(), res, at=now, quote_source=dominant_source(snap))
    return {
        "loss_n": res.loss_n,
        "quick_gate_hit": bool(st.get("quick_gate_hit")),
        "hit_before": hit_before,
        "readings": rd,
        "hits": dict(res.loss_hits),
        "line": eg.describe(res),
        "thresholds": dict(res.thresholds),
    }


# rule:env.loss_gate
def auction_summary(conn: Any, d: date, snap: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """09:25 竞价全景的市场段(纯读 + 计算)· 🔴 2026-11-16 R1(`env.loss_gate`):竞价**不放行** —— 只印读数,开盘锁着写明最早 09:40 放."""
    from src.db.env_gear_store import latest_daily
    from src.fetch.ifind_realtime import limit_state

    plu = prev_limit_up(conn, d)
    prem = _pcts(snap, plu)
    ld = sum(1 for q in snap.values() if limit_state(q) == "down_sealed") if snap else None
    lu = sum(1 for q in snap.values() if limit_state(q) == "up_sealed") if snap else None
    envd = latest_daily(conn, for_trade_date=d, strict=True) or {}  # 开盘锁只认今天服务的那一行
    prev_close_ld = (envd.get("readings") or {}).get(eg.K_LIMIT_DOWN)
    locked = bool(envd.get("quick_gate_close"))
    note = (
        f"开盘锁着(昨收亏钱信号 {envd.get('loss_n')} 个)· 竞价不放行 · "
        f"09:35 起相邻两拍亏钱信号都是 0 个且五项读数都读到 ⇒ 机器自动放 · 最早 09:40 放"
        if locked
        else ("开盘没锁(昨收亏钱信号 < 3)" if envd else "开盘锁读不准(服务今天的机器锚缺)")
    )
    return {
        "prev_limit_up_auction_premium_pct": round(sum(prem) / len(prem), 3) if prem else None,
        "prev_limit_up_n": len(plu),
        "prev_limit_up_quoted_n": len(prem),
        "auction_limit_down_n": ld,
        "auction_limit_up_n": lu,
        "prev_close_limit_down_n": prev_close_ld,
        "ice_lock_active": locked,
        "loss_gate_note": note,
    }


__all__ = [
    "prev_limit_up_names",
    "LEADER_MIN_BOARDS",
    "auction_summary",
    "evaluate_live",
    "latest_blowup_rate",
    "prev_limit_up",
    "realtime_readings",
    "update_quick_gate",
]
