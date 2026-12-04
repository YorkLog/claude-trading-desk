"""主驱动板块状态的读口(DEC-292 · 2026-10-16)· 票 → 主驱动板块 → 双轴状态 · 只读 · 永不向调用方抛.

写方 = `src/fetch/driver_board_lifecycle_job.py`(交易日 20:03 · `driver_board_lifecycle_daily`);
票 → 主驱动走 `stock_main_driver_daily`(W1 · 20:05 / 开庭夜 21:15)。四处读方共用本模块:
证据包主驱动行(`analytics.main_driver.render_main_driver_lines`)· 快审(`desk_quick_review`)·
推翻协议留痕(`record_decision` 写 `override_basis` 时附机器读数)· 环节谱小样本环节的成员行。

🔑 「板块态没读成」≠「板块不弱」:表未建 / 无行 / 读失败一律如实标出,读方不许把缺读数当成通过。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.analytics.segment_lifecycle import board_state_phrase, board_weak
from src.core.logging import get_logger
from src.db.trigger_ledger import court_down_leg_live_pred

logger = get_logger("db")

#: 读最近一行时最多往回看几个自然日(周末 + 长假 · 与 `main_driver.STORED_LOOKBACK_DAYS` 同值同理由)
LOOKBACK_DAYS = 10

_SQL_STATES = """
SELECT DISTINCT ON (board_code) board_code, trade_date, board_name, board_kind, member_n, wide,
       emotion_state, trend_state, display_state, state_pending, weak, pct_5d
FROM driver_board_lifecycle_daily
WHERE board_code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - %(back)s::int
ORDER BY board_code, trade_date DESC
"""
_SQL_DRIVERS = """
SELECT DISTINCT ON (code) code, trade_date, has_driver, driver_code, driver_name, rho
FROM stock_main_driver_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - %(back)s::int
ORDER BY code, trade_date DESC
"""


def _real(conn: Any) -> Any:
    return getattr(conn, "connection", conn)


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    real = _real(conn)
    with real.transaction(), real.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def board_states(conn: Any, as_of: date, board_codes: Sequence[str]) -> dict[str, dict[str, Any]]:
    """板块码 → 最近一行状态(≤ as_of · 回看 `LOOKBACK_DAYS` 自然日)· 读失败 ⇒ {}(调用方按「没读成」印)."""
    cs = sorted({str(c) for c in board_codes if c})
    if not cs:
        return {}
    try:
        rows = _rows(conn, _SQL_STATES, {"codes": cs, "d": as_of, "back": LOOKBACK_DAYS})
    except Exception as e:  # noqa: BLE001 · 读方页不许被一块读数打塌
        logger.warning(f"board_lifecycle · 板块态读取失败 · {type(e).__name__}: {e!s:.120}")
        return {}
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        r["stale"] = r["trade_date"] != as_of
        out[str(r["board_code"])] = r
    return out


def stock_board_states(conn: Any, as_of: date, codes: Sequence[str]) -> dict[str, dict[str, Any]]:
    """票 → {has_driver, driver_code, driver_name, rho, board(状态行或 None), weak(None = 没读成)}.

    无明确驱动(`has_driver=false`)⇒ `board=None`、`weak=None`、`individual=True`(个股行情 · 没有板块可依)。
    """
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    try:
        drv = _rows(conn, _SQL_DRIVERS, {"codes": cs, "d": as_of, "back": LOOKBACK_DAYS})
    except Exception as e:  # noqa: BLE001
        logger.warning(f"board_lifecycle · 主驱动读取失败 · {type(e).__name__}: {e!s:.120}")
        return {}
    by_code = {str(r["code"]): r for r in drv}
    boards = board_states(
        conn,
        as_of,
        [str(r["driver_code"]) for r in drv if r.get("has_driver") and r.get("driver_code")],
    )
    out: dict[str, dict[str, Any]] = {}
    for c in cs:
        r = by_code.get(c)
        if r is None:
            out[c] = {"has_driver": None, "board": None, "weak": None, "individual": False}
            continue
        if not r.get("has_driver"):
            out[c] = {
                "has_driver": False,
                "driver_name": r.get("driver_name"),
                "rho": r.get("rho"),
                "board": None,
                "weak": None,
                "individual": True,
            }
            continue
        b = boards.get(str(r.get("driver_code") or ""))
        out[c] = {
            "has_driver": True,
            "driver_code": r.get("driver_code"),
            "driver_name": r.get("driver_name"),
            "rho": r.get("rho"),
            "board": b,
            "weak": None
            if b is None
            else bool(
                b.get("weak")
                if b.get("weak") is not None
                else board_weak(
                    b.get("trend_state"), b.get("emotion_state"), b.get("display_state")
                )
            ),
            "individual": False,
        }
    return out


def stock_board_phrase(s: Mapping[str, Any] | None) -> str:
    """票的「主驱动 X · 板块态 Y」一句(纯函数 · 读 `stock_board_states` 的一项)."""
    if not s or s.get("has_driver") is None:
        return "主驱动没读成"
    if s.get("individual"):
        return "无明确驱动(个股行情 · 无板块态)"
    b = s.get("board")
    head = f"主驱动 {s.get('driver_name') or s.get('driver_code')}"
    if b is None:
        return f"{head} · 板块态没读成"
    td = b.get("trade_date")
    old = f" · {td.isoformat() if isinstance(td, date) else td} 读数" if b.get("stale") else ""
    return f"{head} · {board_state_phrase(b)}{old}"


# ════════════════════════════════════════════════════════════════
# 推翻协议留痕:缝合主线 / 主驱动板块在不在退潮(DEC-289 P6 门槛的机器读数 · DEC-292)
# ════════════════════════════════════════════════════════════════

#: 簇相位人话(与 `src.fetch.market_mainline_daily.PHASE_LABELS` 同词 · 守卫测试钉相等 · 不 import 那个重模块进写口路径)
MAINLINE_PHASE_CN: dict[str, str] = {
    "launch": "启动",
    "ferment": "发酵",
    "climax": "高潮",
    "diverge": "分歧",
    "ebb": "退潮",
    "unknown": "unknown",
}

#: `cs` = 本票 ∪ 作战计划同线票(`plan_line_peers`)· `via` = 本簇命中了其中哪几只(区分「本票自己在簇里」与「经同线票」)·
#: 🔴 DEC-306 一票一源(评审 L4):只认**归属本线**的成员(`hit_codes[].home` = 本行 `cluster_key`)—— 挂名(归别线 / 无线)
#: 不再让一只票同时读到好几条概念簇的段位;旧行(DEC-306 前 · 项上没有 `home` 键)⇒ 退回名单(旧口径)
_HOME_MEMBER_SQL = "(NOT (e ? 'home') OR e->>'home' = m.cluster_key)"
_SQL_MAINLINE = f"""
SELECT m.trade_date, m.cluster_id, m.cluster_name, m.phase_reading,
       ARRAY(SELECT DISTINCT COALESCE(e->>'code', e #>> '{{}}')
               FROM jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb)) e
              WHERE COALESCE(e->>'code', e #>> '{{}}') = ANY(%(cs)s) AND {_HOME_MEMBER_SQL}) AS via
FROM market_mainline_daily m
WHERE m.trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s)
  AND m.trade_date >= %(d)s::date - %(back)s::int
  AND EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb)) e
              WHERE COALESCE(e->>'code', e #>> '{{}}') = ANY(%(cs)s) AND {_HOME_MEMBER_SQL})
ORDER BY m.cluster_id
LIMIT 6
"""
_SQL_PLAN = "SELECT items, lines FROM battle_plan_daily WHERE plan_date = %(d)s"


def plan_line_peers(items: Any, lines: Any, code: str) -> tuple[list[str], str | None]:
    """纯函数:当日作战计划里与 `code` 同一条机器线(落库时 `line_key` 相同)的其它票 + 线名.

    DEC-338 之前(清单与梯队已退役)计划落库时每只清单票 / 梯队票都带机器 `line_key`(`line_key.lines_for` · 缝合主线 ∪ 主驱动 ∪ 庭写同主攻线 · DEC-289 P2),
    快核按它数同一线额度。线态读数若只拿这一只票去找簇,同线却自己没涨停的票(20cm 板涨 16% 未封 · 10-20 688836 宇树科技:
    机器人线梯队「core」· 研判场该线最强票)会被读成「不在缝合主线簇里 · 主驱动板块弱 ⇒ 退潮」,而同线 603197 / 002164
    所在的机器人 / 飞行汽车 / 人形机器人簇全在发酵 ⇒ 与作战计划「同一线」口径打架。
    主攻线外可转正组(`off_main` · 已随 DEC-338 退役)是额度组不是线:组员按各自 `line_key` 找同线,组名不当线名。
    """
    c0 = str(code)
    members: list[tuple[str, str, str | None]] = []
    for it in items or []:
        if isinstance(it, Mapping) and it.get("code") and it.get("line_key"):
            members.append((str(it["code"]), str(it["line_key"]), it.get("main_line") or None))
    for ln in lines or []:
        if not isinstance(ln, Mapping):
            continue
        nm = None if ln.get("off_main") else (ln.get("name") or None)
        for b in ln.get("bench") or []:
            if isinstance(b, Mapping) and b.get("code") and b.get("line_key"):
                members.append((str(b["code"]), str(b["line_key"]), nm))
    keys = {k for c, k, _ in members if c == c0}
    if not keys:
        return [], None
    peers = sorted({c for c, k, _ in members if k in keys and c != c0})
    names = sorted({str(n) for c, k, n in members if k in keys and n})
    return peers, (" / ".join(names) or None)


def line_verdict(mainline_phases: Sequence[str], board_weak_flag: bool | None) -> str:
    """推翻协议线状态判法(纯函数 · DEC-292):

    - 在场缝合主线簇里有一个相位 ≠ 退潮 **或** 主驱动板块不弱 ⇒ `not_fading`(门槛「主驱动 / 缝合主线不在退潮」是「或」)
    - 否则主驱动板块弱 **或** 在场的簇全是退潮 ⇒ `fading`
    - 两头都读不到(不在簇里 ∧ 板块态缺 / 个股行情无板块)⇒ `unknown`(不猜)
    """
    line_alive = any(p != "ebb" for p in mainline_phases)
    line_ebb = bool(mainline_phases) and not line_alive
    if line_alive or board_weak_flag is False:
        return "not_fading"
    if board_weak_flag is True or line_ebb:
        return "fading"
    return "unknown"


def _iso_day(x: Any) -> str | None:
    if x is None:
        return None
    return x.isoformat()[:10] if hasattr(x, "isoformat") else str(x)[:10]


# rule:desk.stop_one_effective
def line_state_reading(conn: Any, as_of: date, code: str) -> dict[str, Any]:
    """推翻协议「主驱动板块 / 缝合主线不在退潮」的机器读数(只读 · 永不抛).

    判法(DEC-292):在场的缝合主线簇相位 ≠ 退潮 **或** 主驱动板块不弱 ⇒ `not_fading`;
    两头都没有活的(主驱动板块弱 · 或簇只剩退潮)⇒ `fading`;两头都读不到 ⇒ `unknown`(不猜)。
    返 {verdict, text, as_of(真实数据日 · W1b 2026-11-23 起), as_of_requested(请求日), data_dates, mainline: [...], driver: {...},
    plan_peers, plan_line} —— 写口把它存进 `override_basis.machine_line_state`。

    「线」与作战计划同口径(2026-10-20):本票在当日计划里(清单 / 梯队)⇒ 簇按「本票 ∪ 计划同线票」找(`plan_line_peers`);
    不在计划里 ⇒ 只看本票(与原来一致)。主驱动板块仍是本票自己的(它回答「这只票的板块」,不随同线票换)。
    """
    c0 = str(code)
    peers: list[str] = []
    plan_line: str | None = None
    try:
        prow = _rows(conn, _SQL_PLAN, {"d": as_of})
        if prow:
            peers, plan_line = plan_line_peers(prow[0].get("items"), prow[0].get("lines"), c0)
    except Exception as e:  # noqa: BLE001 · 计划读不到 = 只看本票(原口径)
        logger.warning(f"board_lifecycle · 作战计划同线读取失败 · {type(e).__name__}: {e!s:.120}")
    mls: list[dict[str, Any]] = []
    try:
        mls = _rows(conn, _SQL_MAINLINE, {"d": as_of, "back": LOOKBACK_DAYS, "cs": [c0, *peers]})
    except Exception as e:  # noqa: BLE001
        logger.warning(f"board_lifecycle · 缝合主线读取失败 · {type(e).__name__}: {e!s:.120}")
    # 本票自己在的簇排前面
    mls.sort(
        key=lambda m: (c0 not in [str(v) for v in (m.get("via") or [])], m.get("cluster_id") or 0)
    )
    own = [m for m in mls if c0 in [str(v) for v in (m.get("via") or [])]]
    s = stock_board_states(conn, as_of, [c0]).get(c0)
    weak = (s or {}).get("weak")
    verdict = line_verdict([str(m.get("phase_reading") or "") for m in mls], weak)
    if mls:
        ml_txt = "缝合主线 " + " / ".join(
            f"{m.get('cluster_name')}({MAINLINE_PHASE_CN.get(str(m.get('phase_reading')), m.get('phase_reading'))})"
            for m in mls
        )
        via_peers = sorted({str(v) for m in mls for v in (m.get("via") or []) if str(v) != c0})
        if via_peers and len(own) < len(mls):
            ml_txt += (
                f"({'本票不在簇的归属成员里 · ' if not own else ''}经作战计划同线"
                f"{'「' + plan_line + '」' if plan_line else ''} {' / '.join(via_peers)})"
            )
    else:
        ml_txt = "不归当日任何一条缝合主线" + (
            f"(作战计划同线 {' / '.join(peers)} 也不在)" if peers else ""
        )
    word = {"not_fading": "不在退潮", "fading": "退潮 / 板块弱", "unknown": "读不到"}[verdict]
    # 🔴 W1b(2026-11-23 · 口径变更):`as_of` 原为请求日,改成这份读数**真实的数据日** = 主线页日与主驱动板块态日里较旧的那个
    #    (读数只有它最旧的那一半那么新);两头都没读到 ⇒ None。请求日照旧给,改住 `as_of_requested`。
    #    读方现查:机器侧只有 record_decision 把整份存进 override_basis.machine_line_state(周会只读 verdict)⇒ 2026-11-23 之前落库的行
    #    `as_of` 是请求日、之后是数据日。
    data_dates = {
        "mainline": _iso_day(mls[0].get("trade_date")) if mls else None,
        "driver_board": _iso_day(((s or {}).get("board") or {}).get("trade_date")),
    }
    present = sorted(v for v in data_dates.values() if v)
    return {
        "verdict": verdict,
        "text": f"{ml_txt} · {stock_board_phrase(s)} ⇒ 机器读数:{word}",
        "as_of": present[0] if present else None,
        "as_of_requested": as_of.isoformat(),
        "data_dates": data_dates,
        "plan_peers": peers,
        "plan_line": plan_line,
        "mainline": [
            {
                "cluster_id": m.get("cluster_id"),
                "name": m.get("cluster_name"),
                "phase": m.get("phase_reading"),
                "via": [str(v) for v in (m.get("via") or [])],
            }
            for m in mls
        ],
        "driver": {
            "has_driver": (s or {}).get("has_driver"),
            "driver_name": (s or {}).get("driver_name"),
            "display_state": ((s or {}).get("board") or {}).get("display_state"),
            "weak": weak,
        },
    }


# ════════════════════════════════════════════════════════════════
# 持仓法庭必办项:主驱动板块弱 ∧ 票连续 2 日收盘破关键位(设计稿 §11 S3 · DEC-292)
# ════════════════════════════════════════════════════════════════

#: `pending_rulings.LEDGER_CHECKS['driver_weak_break']` 的 SQL 单一真相(queue=True · 进庭必办队列)
#: 关键位 = 闸门 19 同一口径(`record_decision._SQL_GATE19_GUARD` · `#755` 两层取序):先取庭裁的 executable 下行腿
#: (非 position_guard · **在场**的腿 = `trigger_ledger.court_down_leg_live_pred` · `#1104 ①` 起被新腿接替的旧 fired
#: 腿不再算)· 缺才退 position_guard 棘轮;两者皆缺 ⇒ 前复权 MA20(满 20 根才算)。
#: 破位 = **最近 2 个交易日收盘都在关键位之下**(原价对保护位 · 前复权对 MA20 · 同闸门 19 坐标)。
#: 主驱动板块弱 = `driver_board_lifecycle_daily.weak`(`segment_lifecycle.board_weak` 单一真相)。
#: 已办 = 末根破位日收盘之后,庭对该票落过任一条未作废的裁决(hold 须写明为何仍持有 · 减 / 清)。
#: 无明确驱动的票(个股行情)不进本项 —— 它没有板块可依,靠票级段位与止损(DEC-292 如实边界)。
DRIVER_WEAK_BREAK_SQL = f"""
WITH h AS (
    SELECT code, COALESCE(cycle_opened_at, first_added_at)::date AS since
    FROM holdings
    WHERE closed_at IS NULL AND account_id = 'main' AND COALESCE(quantity_shares, 0) > 0
),
drv AS (
    SELECT DISTINCT ON (code) code, has_driver, driver_code, driver_name
    FROM stock_main_driver_daily
    WHERE code IN (SELECT code FROM h) AND trade_date >= CURRENT_DATE - 10
    ORDER BY code, trade_date DESC
),
bs AS (
    SELECT DISTINCT ON (board_code) board_code, trade_date, display_state, weak
    FROM driver_board_lifecycle_daily
    WHERE board_code IN (SELECT driver_code FROM drv WHERE has_driver) AND trade_date >= CURRENT_DATE - 10
    ORDER BY board_code, trade_date DESC
),
prot AS (
    SELECT h.code,
           COALESCE(
             (SELECT max(t.value) FROM trigger_ledger t
               WHERE {court_down_leg_live_pred("h.code", "h.since")}),
             (SELECT max(t.value) FROM trigger_ledger t
               WHERE t.code = h.code AND t.armed_by = 'position_guard' AND t.trigger_type = 'below'
                 AND t.value IS NOT NULL AND t.status <> 'disarmed'
                 AND (h.since IS NULL OR t.armed_at >= h.since))
           ) AS guard,
           -- 🔴 派工单 C 组 C1(台账 #1310):收盘只从**保护位生效那天**起算 —— 庭裁腿取最紧那条的生效日(当天买入成交挂的腿
           --    = 次一交易日 · 历史行生效日空 ⇒ 武装日),缺才退本周期建仓日;生效之前的收盘(买入之前那两天)不拿来比
           GREATEST(
             h.since,
             (SELECT COALESCE(t.effective_from, (t.armed_at AT TIME ZONE 'Asia/Shanghai')::date)
                FROM trigger_ledger t
               WHERE {court_down_leg_live_pred("h.code", "h.since")}
               ORDER BY t.value DESC LIMIT 1)
           ) AS guard_from
    FROM h
),
px AS (
    SELECT code, trade_date, close_raw, close, ma20, ma20_n FROM (
        SELECT code, trade_date, close_raw, close,
               avg(close) OVER w AS ma20, count(close) OVER w AS ma20_n,
               row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
        FROM daily_quotes_qfq
        WHERE code IN (SELECT code FROM h) AND trade_date >= CURRENT_DATE - 120
        WINDOW w AS (PARTITION BY code ORDER BY trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW)
    ) x WHERE rn <= 2
),
brk AS (
    SELECT p.code, g.guard, count(*) AS n, max(p.trade_date) AS last_d,
           bool_and(CASE WHEN g.guard IS NOT NULL THEN p.close_raw < g.guard
                         ELSE (p.ma20_n >= 20 AND p.close < p.ma20) END) AS broke2,
           string_agg(CASE WHEN g.guard IS NOT NULL THEN round(p.close_raw::numeric, 2)::text
                           ELSE round(p.close::numeric, 2)::text END, '/' ORDER BY p.trade_date) AS closes,
           string_agg(round(p.ma20::numeric, 2)::text, '/' ORDER BY p.trade_date) AS ma20s
    FROM px p JOIN prot g USING (code)
    WHERE g.guard_from IS NULL OR p.trade_date >= g.guard_from
    GROUP BY p.code, g.guard
)
SELECT h.code AS code,
       '主驱动 ' || drv.driver_name || ' 板块态 ' || bs.display_state || '(弱 · ' || bs.trade_date || ')· 近 2 日收盘 '
         || brk.closes || ' 破'
         || CASE WHEN brk.guard IS NOT NULL THEN '保护位 ' || round(brk.guard::numeric, 2)::text
                 ELSE 'MA20 ' || brk.ma20s END
         || ' ⇒ 必出终态(hold 写明为何仍持有 · 或减 / 清)' AS details
FROM h
JOIN drv ON drv.code = h.code AND drv.has_driver
JOIN bs ON bs.board_code = drv.driver_code AND bs.weak
JOIN brk ON brk.code = h.code AND brk.n = 2 AND brk.broke2
WHERE NOT EXISTS (
    SELECT 1 FROM decisions d
     WHERE d.stock_code = h.code AND d.domain = 'stocks' AND d.task_id = 'daily_council'
       AND d.voided_at IS NULL
       AND d.created_at > ((brk.last_d + time '15:00') AT TIME ZONE 'Asia/Shanghai')
)
ORDER BY h.code
"""


__all__ = [
    "DRIVER_WEAK_BREAK_SQL",
    "LOOKBACK_DAYS",
    "board_states",
    "line_state_reading",
    "line_verdict",
    "plan_line_peers",
    "stock_board_phrase",
    "stock_board_states",
]
