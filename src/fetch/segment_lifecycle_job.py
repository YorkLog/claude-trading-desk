"""环节双轴生命周期 · 夜里 job + 读侧渲染(DEC-289 W5 · 2026-10-16)· 0-LLM · 只印读数.

纯判据在 `src/analytics/segment_lifecycle.py`(闭集 · 判据五件 · 状态机 · 迁移句);本模块只做三件事:
取数装面板 → 调纯函数 → UPSERT 进 `direction_segment_lifecycle_daily`(迁移 0308 · 接缝契约),
外加证据包「环节谱」块的读侧函数 `render_segment_spectrum_lines`(总控接线 · 本模块不碰证据包文件)。

## 时刻与接缝(`docs/generated/JOBS.md` 现查 @2026-10-16)

| 上游 | 时刻 | 读什么 |
|---|---|---|
| `fetch_daily_quotes_eod`(`ifind_eod`)| 15:30(17:20 / 19:20 兜底)| `daily_quotes` 收盘 × `adj_factor` · 成交额 |
| `fetch_ifind_limit_pool`(+ 重试 · 19:45 tushare 兜底)| 16:05 ~ 19:45 | `limit_list_daily` U / D / Z · `limit_times` |
| `fetch_ifind_boards` | 17:10 | `ths_concept_daily.pct_change`(只作板块指数旁证) |
| `fetch_ifind_capflow` | 19:30 | `ifind_individual_capital_flow_daily` 主力 = 超大 + 大(含东财补位 `dc_fill`)|
| 研判场(前一夜) | — | `active_directions.parallel_sectors` / `key_stocks`(今晚研判场在 20:08 之后才改) |

**本 job 20:05 写完**(实测全量数秒)⇒ **证据包 20:08 `evidence_pack_build` 读**(方向信号页「环节谱」块 · 总控接线)。
行情没就绪(当日 `daily_quotes` < `QUOTES_READY_MIN` 行)⇒ 软失败(返 `error`)不写;涨跌停池没落 ⇒ 照写、情绪沿用确认态并标 ⚠;
资金没落 ⇒ 照写、趋势少一票并标「资金缺」。表未建(0308 未跑)⇒ 软失败(返 `error`)。

## 幂等 · 保存点

同一天重跑:先删「当天、不在本次结果里」的行,再逐行 UPSERT(主键 `(trade_date, direction_key, segment_key)`),
每行一个保存点 —— 一行坏(如某格 jsonb 序列化异常)只少这一行、记进返回体 `row_errors`,不毁整批。
状态链不读昨天的行(纯函数每次回看 `STATE_LOOKBACK_TD` 日重算)⇒ 重跑结果只取决于数据。

## 手跑

    uv run python -m src.fetch.segment_lifecycle_job --date 2026-10-15 --dry-run   # 只读算一遍 + 印环节谱
    uv run python -m src.fetch.segment_lifecycle_job --date 2026-10-15             # 落库(生产只由总控 / 调度器跑)
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.analytics.segment_lifecycle import (
    DIRECTION_STATUSES,
    EMO_WINDOW_TD,
    STATE_LOOKBACK_TD,
    TREND_WINDOW_TD,
    Panel,
    Segment,
    compute_rows,
    migration_sentence,
    norm_name,
    resolve_segments,
    segment_line,
)
from src.core.capital_flow import DC_READ_VENDORS, FLOW_READ_VENDORS_SQL, MAIN_NET_INFLOW_SQL
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "segment_lifecycle"
TABLE = "direction_segment_lifecycle_daily"
#: 面板回看交易日数 = 状态链回看 + 20 日位置窗 + 两个情绪窗(前窗对照)+ 余量
PANEL_DAYS = STATE_LOOKBACK_TD + TREND_WINDOW_TD + 2 * EMO_WINDOW_TD + 5
#: 当日行情行数低于此 ⇒ 视为收盘行情未就绪(全市场约 5,570 行 · 取六成作「真的落了」的线)
QUOTES_READY_MIN = 3000
_A_SHARE_HEAD = ("0", "3", "6", "4", "8", "9")
_CODE_RE = re.compile(r"(?<![\d._])(\d{6})(?![\d._])")

# ── SQL(🔴 字符串里不写百分号 · 铁律 38 ③)──────────────────────────────
_SQL_TABLE = "SELECT to_regclass('public.direction_segment_lifecycle_daily') AS t"
_SQL_DAYS = (
    "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s "
    "ORDER BY trade_date DESC LIMIT %(n)s"
)
_SQL_QUOTES_N = (
    "SELECT count(*) AS n FROM daily_quotes WHERE trade_date = %(d)s AND close IS NOT NULL"
)
_SQL_DIRECTIONS = """
SELECT direction_key, direction_name, status, key_stocks, parallel_sectors
FROM active_directions WHERE status = ANY(%(st)s) ORDER BY direction_key
"""
_SQL_CONCEPT_MEMBERS = (
    "SELECT concept_code, code FROM ths_concept_member WHERE concept_code = ANY(%(codes)s)"
)
_SQL_VALID = "SELECT code FROM stocks WHERE code = ANY(%(codes)s)"
_SQL_QUOTES = """
SELECT code, trade_date, close, adj_factor, amount FROM daily_quotes
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(s)s AND %(e)s
"""
_SQL_FLOW = f"""
SELECT code, trade_date, {MAIN_NET_INFLOW_SQL} AS mf, source_vendor FROM ifind_individual_capital_flow_daily
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(s)s AND %(e)s AND {FLOW_READ_VENDORS_SQL}
"""
_SQL_LIMITS = """
SELECT code, trade_date, limit_status, limit_times FROM limit_list_daily
WHERE trade_date BETWEEN %(s)s AND %(e)s AND limit_status IN ('U', 'D', 'Z')
"""
_SQL_MKT_N = """
SELECT trade_date, count(*) AS n FROM daily_quotes
WHERE trade_date BETWEEN %(s)s AND %(e)s AND close IS NOT NULL GROUP BY trade_date
"""
_SQL_MKT_FLOW = f"""
SELECT f.trade_date, sum(f.mf) AS fl, sum(q.amount) AS am
FROM (SELECT code, trade_date, {MAIN_NET_INFLOW_SQL} AS mf FROM ifind_individual_capital_flow_daily
      WHERE trade_date BETWEEN %(s)s AND %(e)s AND {FLOW_READ_VENDORS_SQL}) f
JOIN daily_quotes q ON q.code = f.code AND q.trade_date = f.trade_date
WHERE f.mf IS NOT NULL AND q.amount IS NOT NULL
GROUP BY f.trade_date
"""
_SQL_INDEX = """
SELECT DISTINCT ON (ts_code, trade_date) ts_code, trade_date, pct_change FROM ths_concept_daily
WHERE ts_code = ANY(%(codes)s) AND trade_date BETWEEN %(s)s AND %(e)s
ORDER BY ts_code, trade_date, CASE source_vendor WHEN 'ifind' THEN 0 ELSE 1 END
"""
_SQL_DELETE_STALE = """
DELETE FROM direction_segment_lifecycle_daily
WHERE trade_date = %(d)s AND NOT ((direction_key || '|' || segment_key) = ANY(%(keys)s::text[]))
"""
_SQL_UPSERT = """
INSERT INTO direction_segment_lifecycle_daily
    (trade_date, direction_key, segment_key, segment_name, concept_code, member_n, synthetic,
     emotion_state, trend_state, display_state, state_pending,
     emotion_readings, trend_readings, flow_readings, pct_5d, flow_5d_yi, rank_5d, rank_5d_prev,
     inputs_presence, computed_at)
VALUES
    (%(trade_date)s, %(direction_key)s, %(segment_key)s, %(segment_name)s, %(concept_code)s, %(member_n)s,
     %(synthetic)s, %(emotion_state)s, %(trend_state)s, %(display_state)s, %(state_pending)s,
     %(emotion_readings)s, %(trend_readings)s, %(flow_readings)s, %(pct_5d)s, %(flow_5d_yi)s,
     %(rank_5d)s, %(rank_5d_prev)s, %(inputs_presence)s, now())
ON CONFLICT (trade_date, direction_key, segment_key) DO UPDATE SET
    segment_name = EXCLUDED.segment_name, concept_code = EXCLUDED.concept_code,
    member_n = EXCLUDED.member_n, synthetic = EXCLUDED.synthetic,
    emotion_state = EXCLUDED.emotion_state, trend_state = EXCLUDED.trend_state,
    display_state = EXCLUDED.display_state, state_pending = EXCLUDED.state_pending,
    emotion_readings = EXCLUDED.emotion_readings, trend_readings = EXCLUDED.trend_readings,
    flow_readings = EXCLUDED.flow_readings, pct_5d = EXCLUDED.pct_5d, flow_5d_yi = EXCLUDED.flow_5d_yi,
    rank_5d = EXCLUDED.rank_5d, rank_5d_prev = EXCLUDED.rank_5d_prev,
    inputs_presence = EXCLUDED.inputs_presence, computed_at = now()
"""


def _real(conn: Any) -> Any:
    return getattr(conn, "connection", conn)


def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """游标级 dict_row(铁律 26:MCP tuple 连接与调度器 dict_row 连接都能用)."""
    with _real(conn).cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _num(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


# ════════════════════════════════════════════════════════════════
# 链图小节 → 环节成员(无码环节的研究面合成来源之一)
# ════════════════════════════════════════════════════════════════


def chain_heading_members(text: str, anchor: str | None = None) -> dict[str, set[str]]:
    """链图成员锚节里的小节标题 → 该小节下的成员码(纯函数 · 键 = 归一后的标题).

    只认带成员锚的链图(锚节以外的码可能是排除名单);成员锚后紧跟代码块的写法(ai_compute 那种表)没有小节标题 ⇒ 返空。
    同一标题记两个键:整句与最后一个「·」之后那段(「上游 L1 · 光芯片(皇冠明珠)」⇒「光芯片」)。
    行过滤与点火榜同一套(`direction_ignition`:历史引用行 · 引用块 · 否定词行 · 文字标签开头的列表句不抽)。
    """
    from src.fetch.direction_ignition import (
        _FENCE_RE,
        _HIST_CITE,
        CHAIN_MEMBER_ANCHOR,
        _anchored_member_line,
        _anchored_section,
        _heading_mask,
        has_member_anchor,
    )

    anc = anchor or CHAIN_MEMBER_ANCHOR
    if not text or not has_member_anchor(text, anc):
        return {}
    lines = _anchored_section(text, anc).splitlines()
    hm = _heading_mask(lines)
    out: dict[str, set[str]] = {}
    cur: set[str] | None = None
    fenced = False
    for ln, is_h in zip(lines, hm, strict=True):
        if _FENCE_RE.match(ln):
            fenced = not fenced
            continue
        if is_h:
            title = re.sub(r"^#+\s*", "", ln).strip()
            names = {norm_name(title)}
            if "·" in title:
                names.add(norm_name(title.rsplit("·", 1)[-1]))
            cur = {n for n in names if n}
            continue
        if cur is None or fenced or _HIST_CITE in ln or not _anchored_member_line(ln):
            continue
        codes = {c for c in _CODE_RE.findall(ln) if c[0] in _A_SHARE_HEAD}
        if codes:
            for nm in cur:
                out.setdefault(nm, set()).update(codes)
    return out


def load_chain_members(direction_keys: list[str]) -> dict[str, dict[str, set[str]]]:
    """每条方向的链图小节成员(读不到 / 无锚 ⇒ 该方向空 · 降级不抛)."""
    from src.fetch.direction_ignition import (
        CHAIN_KEY_SCOPED_ALIASES,
        chain_path_for,
        scoped_member_anchor,
    )

    out: dict[str, dict[str, set[str]]] = {}
    for key in direction_keys:
        p = chain_path_for(key)
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except OSError as e:
            logger.warning(f"{TASK_ID} · 链图读取失败 {p} · {type(e).__name__}: {e}")
            continue
        anc = scoped_member_anchor(key) if key in CHAIN_KEY_SCOPED_ALIASES else None
        try:
            m = chain_heading_members(text, anc)
        except Exception as e:  # noqa: BLE001 · 链图写法异常只少这一条方向的链图来源
            logger.warning(f"{TASK_ID} · 链图小节解析失败 {p} · {type(e).__name__}: {e!s:.120}")
            continue
        if m:
            out[key] = m
    return out


# ════════════════════════════════════════════════════════════════
# 取数 → 面板
# ════════════════════════════════════════════════════════════════


def _optional_rows(
    conn: Any, name: str, sql: str, params: dict[str, Any], misses: list[str]
) -> list[dict[str, Any]]:
    """可选读数源(资金流 / 全市场资金 / 板块指数):各起一个保存点,读失败 ⇒ 该源整源为空 + 记缺源(不毁整批)."""
    real = _real(conn)
    try:
        with real.transaction():
            return _rows(conn, sql, params)
    except Exception as e:  # noqa: BLE001 · 可选源缺 ⇒ 纯函数按覆盖判据如实降级(资金缺 / 指数旁证缺)
        logger.warning(
            f"{TASK_ID} · 读数源 {name} 读失败(整源为空)· {type(e).__name__}: {e!s:.150}"
        )
        misses.append(name)
        return []


def _fill_factor(af: list[float | None]) -> list[float | None]:
    """复权因子缺的那天用最近一个有值的日子补(先向前、再向后)· 整段都缺 ⇒ 全 None(该票退回原价,口径自洽)."""
    out = list(af)
    last: float | None = None
    for k, v in enumerate(out):
        if v is not None:
            last = v
        elif last is not None:
            out[k] = last
    nxt: float | None = None
    for k in range(len(out) - 1, -1, -1):
        if out[k] is not None:
            nxt = out[k]
        elif nxt is not None:
            out[k] = nxt
    return out


ADJ_GAP_TOL = 0.01


def implausible_filled_days(
    code: str, series: list[float | None], observed: list[float | None], days: list[date]
) -> list[int]:
    """补因子的那些日子里,单日涨跌幅超过板幅 + `ADJ_GAP_TOL` 的第一天起、后面连着补因子的日子(纯函数).

    只查**因子是补出来的**日子(真因子的日子已正确复权);认不出板幅的票不查。
    板幅内的除权(如主板 10 送 1 ≈ −9.1%)这道核拦不住 —— 与真跌长得一样,如实写在回执的判据无法区分处。
    """
    from src.core.board_rules import limit_pct

    for k in range(1, len(series)):
        if observed[k] is not None or series[k] is None or series[k - 1] is None:
            continue
        band = limit_pct(code, None, on=days[k])
        if band is None or band >= 1.0:
            continue
        prev = series[k - 1]
        cur = series[k]
        assert prev is not None and cur is not None
        if abs(cur / prev - 1.0) > band + ADJ_GAP_TOL:
            out = [k]
            for j in range(k + 1, len(series)):
                if observed[j] is not None:
                    break
                out.append(j)
            return out
    return []


def load_panel(
    conn: Any, codes: list[str], days: list[date], misses: list[str] | None = None
) -> Panel:
    """成员宇宙 × 交易日 → `Panel` · 行情 / 涨停池是主源(读失败即抛 = 本班失败);资金 / 全市场资金是可选源(读失败整源空)."""
    miss = misses if misses is not None else []
    idx = {d: i for i, d in enumerate(days)}
    n = len(days)
    s, e = days[0], days[-1]
    close_raw: dict[str, list[float | None]] = {}
    factor: dict[str, list[float | None]] = {}
    amount: dict[str, list[float | None]] = {}
    for r in _rows(conn, _SQL_QUOTES, {"codes": codes, "s": s, "e": e}):
        i = idx.get(r["trade_date"])
        if i is None:
            continue
        c = str(r["code"])
        close = _num(r["close"])
        af = _num(r["adj_factor"])
        if close is not None and close > 0:
            close_raw.setdefault(c, [None] * n)[i] = close
            factor.setdefault(c, [None] * n)[i] = af if af and af > 0 else None
        amount.setdefault(c, [None] * n)[i] = _num(r["amount"])
    # 复权收盘 = 收盘 × 复权因子(后复权;比值 / 均线 / 新高只看相对 ⇒ 与前复权等价)· 缺因子的日子用相邻日因子补,
    # 不拿原价拼复权价(拼了会在缺因子那天造出一个假跳空)
    px: dict[str, list[float | None]] = {}
    dropped: list[str] = []
    for c, cl in close_raw.items():
        observed = factor.get(c) or [None] * n
        af_f = _fill_factor(observed)
        series = [
            None if x is None else (x * f if f is not None else x)
            for x, f in zip(cl, af_f, strict=True)
        ]
        bad = implausible_filled_days(c, series, observed, days)
        if bad:
            for k in bad:
                series[k] = None
            dropped.append(f"{c}@{days[bad[0]]}")
        px[c] = series
    if dropped:
        miss.append(f"adj_gap_drop:{len(dropped)}只({','.join(dropped[:5])})")
        logger.warning(
            f"{TASK_ID} · 复权因子缺且单日跳幅超板幅 ⇒ 当日价剔除 {len(dropped)} 只:{dropped[:10]}"
        )
    flow: dict[str, list[float | None]] = {}
    flow_dc: dict[str, list[bool]] = {}
    for r in _optional_rows(conn, "flow", _SQL_FLOW, {"codes": codes, "s": s, "e": e}, miss):
        i = idx.get(r["trade_date"])
        mf = _num(r["mf"])
        if i is None or mf is None:
            continue
        c = str(r["code"])
        flow.setdefault(c, [None] * n)[i] = mf
        flow_dc.setdefault(c, [False] * n)[i] = r["source_vendor"] in DC_READ_VENDORS
    limits: dict[str, dict[int, tuple[str, int | None]]] = defaultdict(dict)
    mkt_up = [0] * n
    mkt_down = [0] * n
    mkt_blow = [0] * n
    for r in _rows(conn, _SQL_LIMITS, {"s": s, "e": e}):
        i = idx.get(r["trade_date"])
        if i is None:
            continue
        st = str(r["limit_status"])
        lt = int(r["limit_times"]) if r["limit_times"] is not None else None
        limits[str(r["code"])][i] = (st, lt)
        if st == "U":
            mkt_up[i] += 1
        elif st == "D":
            mkt_down[i] += 1
        elif st == "Z":
            mkt_blow[i] += 1
    mkt_n = [0] * n
    for r in _rows(conn, _SQL_MKT_N, {"s": s, "e": e}):
        i = idx.get(r["trade_date"])
        if i is not None:
            mkt_n[i] = int(r["n"] or 0)
    mkt_flow: list[float | None] = [None] * n
    mkt_amt: list[float | None] = [None] * n
    for r in _optional_rows(conn, "mkt_flow", _SQL_MKT_FLOW, {"s": s, "e": e}, miss):
        i = idx.get(r["trade_date"])
        if i is not None:
            mkt_flow[i] = _num(r["fl"])
            mkt_amt[i] = _num(r["am"])
    return Panel(
        days=days,
        px=px,
        amount=amount,
        flow=flow,
        flow_dc=flow_dc,
        limits=dict(limits),
        mkt_up=mkt_up,
        mkt_down=mkt_down,
        mkt_blow=mkt_blow,
        mkt_n=mkt_n,
        mkt_flow=mkt_flow,
        mkt_flow_amount=mkt_amt,
    )


def _load_index(conn: Any, panel: Panel, codes: list[str], misses: list[str] | None = None) -> None:
    if not codes:
        return
    idx = {d: i for i, d in enumerate(panel.days)}
    out: dict[str, list[float | None]] = {}
    params = {"codes": codes, "s": panel.days[0], "e": panel.days[-1]}
    for r in _optional_rows(
        conn, "index", _SQL_INDEX, params, misses if misses is not None else []
    ):
        i = idx.get(r["trade_date"])
        if i is not None:
            out.setdefault(str(r["ts_code"]), [None] * panel.n_days)[i] = _num(r["pct_change"])
    panel.index_pct = out


def load_segments(conn: Any) -> tuple[list[Segment], list[dict[str, Any]]]:
    """active / parked 方向 → 环节(概念成分 ∪ key_stocks ∪ 链图小节 ∪ 自建成分声明 · 码核 `stocks`)."""
    dirs = _rows(conn, _SQL_DIRECTIONS, {"st": list(DIRECTION_STATUSES)})
    ccodes: set[str] = set()
    for d in dirs:
        for ps in d.get("parallel_sectors") or []:
            if isinstance(ps, dict) and ps.get("concept_code") and ps.get("radar_only") is not True:
                ccodes.add(str(ps["concept_code"]))
    concept_members: dict[str, set[str]] = defaultdict(set)
    if ccodes:
        for r in _rows(conn, _SQL_CONCEPT_MEMBERS, {"codes": sorted(ccodes)}):
            concept_members[str(r["concept_code"])].add(str(r["code"]))
    chain = load_chain_members([str(d["direction_key"]) for d in dirs])
    segs0, _ = resolve_segments(dirs, concept_members, chain, None)
    universe = sorted({c for s in segs0 for c in s.members})
    valid = (
        {str(r["code"]) for r in _rows(conn, _SQL_VALID, {"codes": universe})}
        if universe
        else set()
    )
    return resolve_segments(dirs, concept_members, chain, valid)


def compute_segment_lifecycle(conn: Any, d: date) -> dict[str, Any]:
    """一天的环节行(只读 · 不落库)· 返 {rows, skipped, …} 或 {error}(软失败语义)."""
    days_desc = [r["trade_date"] for r in _rows(conn, _SQL_DAYS, {"d": d, "n": PANEL_DAYS})]
    if not days_desc or days_desc[0] != d:
        # 调度器只在交易日拉起本 job ⇒ 走到这里 = 交易日历与调度器口径不一致(或手跑了非交易日)· 如实报
        return {
            "status": "not_trading_day",
            "as_of": str(d),
            "error": f"trade_calendar 无 {d} 这个交易日(非交易日或日历缺)· 本班不写",
        }
    days = sorted(days_desc)
    qn = int((_rows(conn, _SQL_QUOTES_N, {"d": d}) or [{"n": 0}])[0]["n"] or 0)
    if qn < QUOTES_READY_MIN:
        return {
            "status": "quotes_not_ready",
            "as_of": str(d),
            "error": f"当日 daily_quotes 仅 {qn} 行(< {QUOTES_READY_MIN})· 收盘行情未就绪,本班不写",
        }
    segs, skipped = load_segments(conn)
    universe = sorted({c for s in segs for c in s.members})
    misses: list[str] = []
    panel = load_panel(conn, universe, days, misses)
    _load_index(conn, panel, sorted({s.concept_code for s in segs if s.concept_code}), misses)
    rows = compute_rows(segs, panel, d)
    i = panel.n_days - 1
    return {
        "status": "ok",
        "as_of": str(d),
        "rows": rows,
        "skipped": skipped,
        "misses": misses,
        "n_segments": len(segs),
        "n_directions": len({s.direction_key for s in segs}),
        "universe": len(universe),
        "quotes_n": qn,
        "limit_day": panel.limit_day_present(i),
        "flow_codes_d0": sum(1 for v in panel.flow.values() if v[i] is not None),
        "mkt_up_d0": panel.mkt_up[i],
    }


# ════════════════════════════════════════════════════════════════
# 落库
# ════════════════════════════════════════════════════════════════


def _db_row(r: dict[str, Any]) -> dict[str, Any]:
    out = {k: r[k] for k in r if k != "direction_name"}
    for k in ("emotion_readings", "trend_readings", "flow_readings", "inputs_presence"):
        out[k] = Jsonb(r.get(k) or {})
    return out


def persist(conn: Any, d: date, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """先删当天不在本次结果里的行,再逐行 UPSERT(每行一个保存点)· 返 {written, deleted, row_errors}."""
    real = _real(conn)
    keys = [f"{r['direction_key']}|{r['segment_key']}" for r in rows]
    with real.cursor() as cur:
        cur.execute(_SQL_DELETE_STALE, {"d": d, "keys": keys})
        deleted = cur.rowcount
    written = 0
    errors: list[str] = []
    for r in rows:
        try:
            with real.transaction(), real.cursor() as cur:
                cur.execute(_SQL_UPSERT, _db_row(r))
            written += 1
        except Exception as e:  # noqa: BLE001 · 一行坏只少这一行
            errors.append(
                f"{r.get('direction_key')}|{r.get('segment_key')}: {type(e).__name__}: {e!s:.120}"
            )
            logger.warning(f"{TASK_ID} · 行写失败 {errors[-1]}")
    return {"written": written, "deleted": deleted, "row_errors": errors}


def _table_exists(conn: Any) -> bool:
    r = _rows(conn, _SQL_TABLE)
    return bool(r and r[0].get("t"))


def _summary(res: dict[str, Any]) -> dict[str, Any]:
    from collections import Counter

    rows = res.get("rows") or []
    return {
        "n_rows": len(rows),
        "display": dict(Counter(r["display_state"] for r in rows).most_common()),
        "pending": sum(1 for r in rows if r.get("state_pending")),
        "synthetic": sum(1 for r in rows if r.get("synthetic")),
        "skipped_segments": [
            f"{s['direction_key']}/{s['segment_name']}:{s['reason']}"
            for s in res.get("skipped") or []
        ],
    }


def run_segment_lifecycle(as_of: date | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """一次(幂等)· `dry_run` ⇒ 只读事务算一遍不写 · 表未建 / 行情未就绪 ⇒ 返 `error`(调度器记软失败)."""
    d = as_of or today_cn()
    with db_session() as conn:
        if dry_run:
            conn.execute("SET TRANSACTION READ ONLY")
        has_table = _table_exists(conn)
        if not has_table and not dry_run:
            logger.warning(f"{TASK_ID} · 表 {TABLE} 未建(0308 未跑)· 本班不写")
            return {
                "status": "table_missing",
                "as_of": str(d),
                "error": f"{TABLE} 未建(迁移 0308 未跑)",
            }
        res = compute_segment_lifecycle(conn, d)
        if res.get("status") != "ok":
            logger.warning(f"{TASK_ID} · {res}")
            return res
        stats: dict[str, Any] = {
            k: v for k, v in res.items() if k not in ("rows", "skipped")
        } | _summary(res)
        if dry_run:
            conn.rollback()
            stats["dry_run"] = True
            stats["table_exists"] = has_table
            stats["_rows"] = res["rows"]
            return stats
        if not res["rows"]:
            # 平时每夜七十余行;0 行 = 方向图空或成员全无行情 ⇒ 不拿空结果去清当天已写的行
            stats["error"] = "0 行(方向图无 active / parked 环节或成员当日全无行情)· 本班不写"
            logger.warning(f"{TASK_ID} · {stats['error']}")
            return stats
        w = persist(conn, d, res["rows"])
        conn.commit()
    stats.update(w)
    if w["row_errors"] and not w["written"]:
        stats["error"] = f"{len(w['row_errors'])} 行全部写失败 · 首条 {w['row_errors'][0]}"
    logger.info(f"{TASK_ID}: { {k: v for k, v in stats.items() if k != '_rows'} }")
    return stats


@scheduled_job(
    trigger="cron",
    operation="segment_lifecycle_daily",
    trading_day_only=True,
    hour=20,
    minute=5,
    day_of_week="mon-fri",
)
def job_segment_lifecycle() -> dict[str, Any]:
    """交易日 20:05 · 环节双轴生命周期(资金流 19:30 / 涨停池兜底 19:45 之后 · 证据包 20:08 之前)· 0-LLM · 幂等 · 只印读数."""
    return run_segment_lifecycle()


# ════════════════════════════════════════════════════════════════
# 读侧 · 证据包方向信号页「环节谱」块(总控接线)
# ════════════════════════════════════════════════════════════════

_SQL_R_DAY = (
    "SELECT max(trade_date) AS d FROM direction_segment_lifecycle_daily WHERE trade_date <= %(d)s"
)
_SQL_R_ROWS = """
SELECT * FROM direction_segment_lifecycle_daily
WHERE trade_date = %(d)s AND direction_key = ANY(%(keys)s::text[])
ORDER BY direction_key, rank_5d NULLS LAST, segment_key
"""
_SQL_R_DIRS = "SELECT direction_key, direction_name, parallel_sectors FROM active_directions WHERE direction_key = ANY(%(keys)s::text[])"

#: 渲染块头(读法一句 · 只印不判)
SPECTRUM_HEADER = (
    "【环节谱】机器读数 · 只印不判 · 情绪轴 = 5 日涨停 / 连板 / 炸板 / 跌停(密度对大盘)· "
    "趋势轴 = 5 日宽度 / 站上 MA20 / 今日 20 日新高新低 / 20 日资金相对强度(四票)· 翻转需连续 2 日 · "
    "当日涨跌另列不进判据 · 「钱从 X 迁 Y」按成员 5 日涨幅中位换位(资金只作确认)· "
    "成员不足 5 只的环节不出环节态、不进迁移排名(改印成员各自的主驱动板块态 · DEC-292)"
)


#: 小样本环节的成员行最多印几只(环节本就不足 `SMALL_N` 只 · 防异常长行)
_SMALL_MEMBERS_SHOWN = 4


def _small_segment_member_texts(
    conn: Any, trade_date: date, rows: list[dict[str, Any]]
) -> dict[tuple[str, str], str]:
    """DEC-292 · 成员 < `SMALL_N` 的环节 → 成员各自「主驱动 X · 板块态 Y」一句(读侧 · 不抛).

    成员名单随行存在 `inputs_presence.members`(只存小环节);老行没有 ⇒ 不出这一句(segment_line 印「没读成」)。
    """
    from src.analytics.segment_lifecycle import SMALL_N
    from src.db.board_lifecycle import stock_board_phrase, stock_board_states

    want: dict[tuple[str, str], list[str]] = {}
    for x in rows:
        if int(x.get("member_n") or 0) >= SMALL_N:
            continue
        ipv = x.get("inputs_presence")
        ip: dict[str, Any] = ipv if isinstance(ipv, dict) else {}
        mem = [str(c) for c in (ip.get("members") or [])][:_SMALL_MEMBERS_SHOWN]
        if mem:
            want[(str(x["direction_key"]), str(x["segment_key"]))] = mem
    if not want:
        return {}
    codes = sorted({c for v in want.values() for c in v})
    try:
        states = stock_board_states(conn, trade_date, codes)
        with _real(conn).transaction():
            names = {
                str(r["code"]): str(r["name"])
                for r in _rows(
                    conn, "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": codes}
                )
            }
    except Exception as e:  # noqa: BLE001 · 读侧永不抛
        logger.warning(f"{TASK_ID} · 小环节成员主驱动读取失败 · {type(e).__name__}: {e!s:.120}")
        return {}
    return {
        k: "成员 "
        + ";".join(f"{c} {names.get(c, '')}:{stock_board_phrase(states.get(c))}" for c in v)
        for k, v in want.items()
    }


def render_segment_spectrum_lines(
    conn: Any, trade_date: date, direction_keys: list[str]
) -> list[str]:
    """证据包「环节谱」块 · 每方向一行迁移句 + 每环节一行(显示态 · 两轴读数 · 5 日 / 当日)· 不抛.

    读 `direction_segment_lifecycle_daily` 中 ≤ `trade_date` 的最近一天;那天 ≠ `trade_date` ⇒ 行头如实标「读的是 X 的行」。
    方向图里有、表里没有的环节列成「未算」(无成员 / radar_only 映射不计成员 / 当日无行情)。
    表未建 / 无行 / 读失败 ⇒ 一行如实说明(「没读成 ≠ 没有读数」)。
    """
    keys = [str(k) for k in direction_keys or [] if k]
    if not keys:
        return []
    real = _real(conn)
    try:
        with real.transaction():
            if not _table_exists(conn):
                return [f"{SPECTRUM_HEADER}", "· 环节谱表未建(迁移 0308 未跑)· 没读成 ≠ 没有读数"]
            r = _rows(conn, _SQL_R_DAY, {"d": trade_date})
            day = r[0]["d"] if r else None
            if day is None:
                return [
                    f"{SPECTRUM_HEADER}",
                    f"· {trade_date} 及以前无环节谱行(job 未跑)· 没读成 ≠ 没有读数",
                ]
            rows = _rows(conn, _SQL_R_ROWS, {"d": day, "keys": keys})
            dirs = {str(x["direction_key"]): x for x in _rows(conn, _SQL_R_DIRS, {"keys": keys})}
    except Exception as e:  # noqa: BLE001 · 读侧永不抛
        logger.warning(f"{TASK_ID} · 环节谱读取失败 · {type(e).__name__}: {e!s:.120}")
        return [f"{SPECTRUM_HEADER}", f"· 环节谱读取失败({type(e).__name__})· 没读成 ≠ 没有读数"]
    head = SPECTRUM_HEADER + ("" if day == trade_date else f" · ⚠ 读的是 {day} 的行(当日未写)")
    out = [head]
    by_dir: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in rows:
        by_dir[str(x["direction_key"])].append(x)
    members_text = _small_segment_member_texts(conn, trade_date, rows)
    for k in keys:
        rs = by_dir.get(k, [])
        dmeta = dirs.get(k) or {}
        name = dmeta.get("direction_name") or k
        if not rs:
            out.append(f"▸ {name}({k}):{day} 无环节行(方向图无环节或成员全空)")
            continue
        mig = migration_sentence(rs) or "环节 <2 个可排名,无迁移读数"
        out.append(f"▸ {name}({k}):{mig}")
        out.extend(
            f"  {segment_line(x, members_text.get((str(x['direction_key']), str(x['segment_key']))))}"
            for x in rs
        )
        have = {str(x["segment_key"]) for x in rs}
        miss = []
        for ps in dmeta.get("parallel_sectors") or []:
            if isinstance(ps, dict) and ps.get("sector") and str(ps["sector"]).strip() not in have:
                miss.append(
                    str(ps["sector"]).strip()
                    + ("(radar_only)" if ps.get("radar_only") is True else "")
                )
        if miss:
            out.append(
                f"  · 未算:{'、'.join(miss)}(无研究面成员 / radar_only 映射不计成员 / 当日无行情)"
            )
    return out


if __name__ == "__main__":  # pragma: no cover · 手跑入口
    import argparse
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    _ap = argparse.ArgumentParser(description=f"{TABLE} · 按日 UPSERT(幂等)")
    _ap.add_argument("--date", default=None, help="数据日 YYYY-MM-DD(缺省今天)")
    _ap.add_argument("--dry-run", action="store_true", help="只读事务算一遍不写,并印环节谱")
    _a = _ap.parse_args()
    _d = date.fromisoformat(_a.date) if _a.date else None
    _res = run_segment_lifecycle(_d, dry_run=_a.dry_run)
    _rs = _res.pop("_rows", None)
    print(_res)
    if _rs:
        _by: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for _x in _rs:
            _by[_x["direction_key"]].append(_x)
        for _k, _v in _by.items():
            print(f"▸ {_k}:{migration_sentence(_v)}")
            for _x in sorted(_v, key=lambda x: x.get("rank_5d") or 99):
                print("  " + segment_line(_x))
