"""研究选票回踩窗 · 候选面第七源(DEC-257 ① · 2026-09-29用户拍板(略))· 0-LLM · 只读

## 病(DEC-257 §1 · 回测 `docs/audits/evidence/2026-09-29-council-vs-research/`)

「方向内点火榜」只列**当天**点火的研究选票 ⇒ 庭看到一只研究票,几乎总在它点火的次日(那一档庭裁了 37%),
而点火次日买是最差的一档(研究选票 5 日 −1.2% · 10 日 −3.2%);点火后第 4~11 天(首次回踩)才转正
(第 4~6 天挂前收 −3% 回踩单 10 日 +2.6% · 第 7~11 天开盘买 5 日 +1.6%、大跌率 1.7%)—— 那几天票已下榜,
庭只裁了 8%~11%。09-02 全系统审计早有同向读数(距点火 0~3 日 t5 −5.4 · 4~10 日 +5.3 / win 75%),
「0~3 日要不要排除」挂进 PREREG-D5 后随 DEC-226 取消预注册无人带回拍板。

## 定义(单一真相 · 预裁 / 庭后覆盖核 / 证据包三处都调这里)

active 方向 `key_stocks` 里**本轮有点火**(60 个交易日内有驱动源点火 · `src.db.ignition` · DEC-257 #779)、
已过点火当日(距本轮首次点火 ≥ `WINDOW_MIN_TD`)的票都上桌。点火当日(0)已在「方向内点火榜」上,不重复。
🔴 DEC-314 A-1(2026-10-29用户(略)· 随 DEC-298):原准入的「≤10 个交易日 ∧ 价未离开点火位」两条撤 ——
距点火天数与离点火位是庭必答读数(证据不设闸 · DEC-227),照印在行上,不再决定上不上桌。

每只印:方向 / 方向和市场线的关系(DEC-313 · 方向一级不判段位)· 距点火(本轮首次 · 最近一次 · 本轮几次)· 离点火位 · **回踩限价**(前收 ×(1 − `PULLBACK_LIMIT_PCT`)·
DEC-257 ② 默认买腿)· **回踩量能读数**(当日量 ÷ 前 5 日均量 分三档 · DEC-257 读数 · 标明人群)· 流通盘。

🔴 **只摆读数 · 不判断 · 不武装任何腿**(红线 8):「上不上庭」由本源机械定,「买不买」归庭。
"""

from __future__ import annotations

import math
from datetime import date as date_type
from datetime import datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.stage_words import relations_text
from src.core.time_utils import today_cn
from src.db.ignition import load_entry_contexts
from src.db.pending_rulings import VERDICT_FALSIFIED_FIRST_HIT_SQL, verdict_falsified_where_sql
from src.fetch.game_state_lines import game_window_cells

logger = get_logger("fetch")

#: 准入下沿(交易日 · 本轮首次点火起算):1 = 点火次日起(点火当日走点火榜)· 不设上沿(DEC-314 A-1)
WINDOW_MIN_TD = 1
#: 🔴 DEC-257 ②(用户2026-09-29 拍板):研究选票默认买腿 = 前收 −3% 回踩限价 · 当日有效 · 条件还在次日按新前收重挂
#:    依据:「方向拉升早段 + 势能在」的研究选票里,回踩 −3% 比开盘买 +3.1pp(5 日 · 区间 +0.7~+5.0)、
#:    比「收盘站上确认价后买」+2.3pp(5 日 · +0.9~+3.1)/ +2.9pp(10 日 · +1.5~+4.2)· n = 91 / 33 · 按日分簇自助。
PULLBACK_LIMIT_PCT = 0.03
#: 回踩量能三档(当日量 ÷ 前 5 日均量):缩量 < 0.6 · 放量 ≥ 1.0 · 中间 = 常量(DEC-256 §4 读数表同一组边界)
VOL_SHRINK_MAX = 0.6
VOL_EXPAND_MIN = 1.0
#: 读数出处(印进卡面的那句 · 人群写明 · 不是本票的预测)—— 数字随 `bt_lps.py` 重跑更新
#: 🔴 2026-10-09:基率人群 = 点火日收盘 ±3% 以内(`bt_lps.py` 的「仍在点火位」);而本页的窗只管上沿(没涨离一个板幅),
#:   跌离点火位 −10% ~ −20% 的票也在窗里(10-08 五只)—— 对它们这条基率不适用,句子里写明人群,免得被读成通用基率。
VOL_BASE_RATE_NOTE = (
    "基率(主板首板后 3~8 日仍在点火位 · 人群 = 点火日收盘 ±3% 以内 · 2024-01~2026-09 · 5 日超额):"
    "缩量 +0.77%(n=916)· 放量 −0.72%(n=3,011);缩量的正超额只在流通 <100 亿 · ≥100 亿无正向基率;"
    "**离点火位已跌超 −3% 的行不在这个人群里,这条基率对它们不适用**"
    "(`docs/audits/evidence/2026-09-28-first-trading-day-council-strictness/bt_lps.py`)"
)
FLOAT_MV_BIG_YI = 100.0

_SQL_LAST_TRADING_DAY = """
SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s
"""

#: 名称以 PG `stocks.name` 为准(铁律 12 · 方向图 JSON 里的名字是研究席写的文本,只在 PG 缺行时兜底)
_SQL_KEY_STOCKS = """
SELECT ad.direction_key, ad.line_relations AS dir_relations, ad.relations_as_of AS dir_rel_as_of,
       ad.tier AS dir_tier, ad.weight,
       ks->>'code' AS code, COALESCE(s.name, ks->>'name') AS name, ks->>'link_role' AS link_role
  FROM active_directions ad
  CROSS JOIN LATERAL jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks
  LEFT JOIN stocks s ON s.code = ks->>'code'
 WHERE ad.status = 'active' AND ad.retired_at IS NULL
   AND COALESCE(ks->>'code', '') <> ''
"""

#: 最近 6 根量(当日 + 前 5 日)· 与 `daily_quotes_qfq` 同源
_SQL_VOLUMES = """
SELECT code, trade_date, volume
  FROM (SELECT code, trade_date, volume,
               ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
          FROM daily_quotes_qfq
         WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s) t
 WHERE rn <= 6
 ORDER BY code, trade_date DESC
"""

_SQL_FLOAT_MV = """
SELECT DISTINCT ON (code) code, circ_mv_yi
  FROM daily_basic_daily
 WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date > %(d)s::date - 20
 ORDER BY code, trade_date DESC
"""  # 2026-10-09(长假普查):10 → 20 自然日(春节相邻交易日隔 11 天 · 仍取最新一行)


def _rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def data_day_on_or_before(conn: Any, d: date_type) -> date_type | None:
    """庭日 → 读数日(≤ 庭日的最近交易日 · 周日夜 / 长假末夜读节前最后一个交易日)."""
    r = _rows(conn, _SQL_LAST_TRADING_DAY, {"d": d})
    v = r[0].get("d") if r else None
    return v if isinstance(v, date_type) else None


def vol_band(ratio: float | None) -> str | None:
    """当日量 ÷ 前 5 日均量 → 缩量 / 常量 / 放量(读不到 None · 不猜)."""
    if ratio is None or math.isnan(ratio):
        return None
    if ratio < VOL_SHRINK_MAX:
        return "缩量"
    if ratio >= VOL_EXPAND_MIN:
        return "放量"
    return "常量"


def pullback_limit(close_raw: float | None, support: float | None = None) -> float | None:
    """回踩限价(原价坐标 · 两位小数)· 🔴 DEC-262 C5 ③(2026-10-02用户拍板):**支撑方列最近一档优先**,
    读数缺位(None / 不在现价之下)才退前收 ×(1 − 3%)—— 是缺位降级不是并存两套。

    支撑 = `stock_game_state_daily.pullback_support`(下方筹码峰 / MA5 / MA10 / MA20 / VWAP−1σ / 融资强平带 / 强手带上沿里
    离现价最近的一档 · 批 3 后半 0281)。它比固定 −3% 好在:回踩会落到谁的买区(量化反转区 / 强平带)是读数不是假设。
    """
    if close_raw is None or close_raw <= 0:
        return None
    if support is not None and 0 < support < close_raw:
        return round(float(support), 2)
    return round(close_raw * (1.0 - PULLBACK_LIMIT_PCT), 2)


def left_ignition_seat(pvi_pct: float | None, limit_pct: float | None) -> bool | None:
    """价是否已离开点火位(现价 > 点火日收盘 ×(1+板幅))· 判不出 None(与 `chase_level` 第三条同一把尺)."""
    if pvi_pct is None or limit_pct is None or limit_pct == float("inf"):
        return None
    return pvi_pct > limit_pct * 100.0


# rule:bclass.ignition_distance_climax
# rule:face.research_window
def load_research_window(conn: Any, as_of: date_type) -> dict[str, dict[str, Any]]:
    """研究选票回踩窗全员 · `{code: 读数}` · as_of = 读数日(调用方用 `data_day_on_or_before` 定).

    DB 错**传播**(调用方各自按「少一源 ≠ 空」处置 · 与 `court_prerank.load_face` 其余来源同规)。
    """
    members = _rows(conn, _SQL_KEY_STOCKS, {})
    by_code: dict[str, dict[str, Any]] = {}
    for m in sorted(members, key=lambda x: -(float(x.get("weight") or 0.0))):
        by_code.setdefault(str(m["code"]), m)  # 一票多方向 ⇒ 留权重最大的方向
    if not by_code:
        return {}
    codes = sorted(by_code)
    ctxs = load_entry_contexts(conn, [(c, as_of) for c in codes])
    vols: dict[str, list[float]] = {}
    for r in _rows(conn, _SQL_VOLUMES, {"codes": codes, "d": as_of}):
        v = r.get("volume")
        if r.get("trade_date") is not None and v is not None:
            vols.setdefault(str(r["code"]), []).append(float(v))
    try:
        fmv = {
            str(r["code"]): float(r["circ_mv_yi"])
            for r in _rows(conn, _SQL_FLOAT_MV, {"codes": codes, "d": as_of})
            if r.get("circ_mv_yi") is not None
        }
    except Exception as e:  # noqa: BLE001 · 流通盘只影响一句基率注记,读不到印「—」
        logger.warning(f"research_window · 流通盘读取失败 · {type(e).__name__}: {e!s:.100}")
        fmv = {}
    out: dict[str, dict[str, Any]] = {}
    for code in codes:
        ctx = ctxs.get((code, as_of))
        if ctx is None:
            continue
        dist = ctx.dist_ignition_td
        # DEC-314 A-1:只要本轮有点火且已过点火当日;距点火 / 离点火位只印(`left_ignition_seat` 列)
        if dist is None or dist < WINDOW_MIN_TD:
            continue
        vs = vols.get(code) or []
        ratio: float | None = None
        if len(vs) >= 6 and all(x > 0 for x in vs[1:6]):
            ratio = vs[0] / (sum(vs[1:6]) / 5.0)
        m = by_code[code]
        ig = ctx.ignition
        out[code] = {
            "code": code,
            "name": m.get("name") or "",
            "direction_key": m.get("direction_key"),
            "dir_relations": m.get("dir_relations") or [],
            "dir_rel_as_of": m.get("dir_rel_as_of"),
            "dir_tier": m.get("dir_tier"),
            "link_role": m.get("link_role"),
            "dist_td": dist,
            "ignition_date": ig.ignition_date.isoformat() if ig.ignition_date else None,
            "ignition_source": ig.source,
            "latest_dist_td": ig.latest_dist_td,
            "run_n": ig.run_n,
            "price_vs_ignition_pct": (
                None if ctx.price_vs_ignition_pct is None else round(ctx.price_vs_ignition_pct, 2)
            ),
            "close_raw": ctx.close_raw,
            # DEC-314 A-1:离开点火位只是读数(印在「离点火位」列),不再挡上桌
            "left_ignition_seat": left_ignition_seat(ctx.price_vs_ignition_pct, ctx.limit_pct),
            # DEC-262 C5 ③:支撑方优先(ctx 已带博弈行两格)· 缺位退 −3% · 用了哪档印在页上
            "pullback_limit": pullback_limit(ctx.close_raw, ctx.pullback_support),
            "pullback_limit_basis": (
                f"support:{ctx.pullback_support_kind}"
                if (
                    ctx.pullback_support is not None
                    and ctx.close_raw
                    and 0 < ctx.pullback_support < ctx.close_raw
                )
                else "prev_close_-3pct"
            ),
            "vol_ratio": None if ratio is None else round(ratio, 2),
            "vol_band": vol_band(ratio),
            "float_mv_yi": fmv.get(code),
        }
    return out


def render_lines(
    win: dict[str, dict[str, Any]] | None,
    *,
    as_of: date_type | None,
    err: str | None = None,
    game: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """证据包「研究选票回踩窗」页(DEC-257 ① · 候选面第七源 · 许可面 · DEC-327 A-2)."""
    head = "## 研究选票回踩窗(DEC-257 ① · 候选面 · 许可面:可裁、不必答 · DEC-327)"
    if win is None:
        return [
            head,
            f"- 🔴 读取失败({err or '未知'})—— **不是「今晚没有回踩窗的研究票」**;"
            "候选面少这一源,`court_face_check` 如实标未核",
            "",
        ]
    lines = [
        head,
        "- 定义:active 方向 key_stocks 里**本轮有点火**(60 个交易日内有驱动源点火)、已过点火当日的票都上桌"
        "(点火当日在「方向内点火榜」)· 🔴 **距点火天数与离点火位是你必答的读数,不是挡板**(DEC-298 · DEC-314 A-1)· 读数日 "
        f"{as_of.isoformat() if as_of else '—'} · 共 **{len(win)}** 只",
        f"- **回踩限价** = 回踩支撑方最近一档〔筹码峰 / MA / VWAP−1σ / 强平带 / 强手带上沿〕· 支撑缺位才退前收 ×{1 - PULLBACK_LIMIT_PCT:.2f}(DEC-262 C5 ③)—— "
        "只作入场参考读数:夜里不武装买入腿,买不买、何时、何价、哪种买法由执行官盘中按五行当场定(DEC-338);"
        "「收盘站上确认价」与方向图观察腿只作提醒",
        f"- 回踩量能:{VOL_BASE_RATE_NOTE}",
        "- 博弈两格(DEC-261 批 3 后半 · `stock_game_state_daily` 读数日行):支撑 = 回踩支撑方最近一档(筹码峰 / MA / VWAP−1σ / 强平带 / 强手带上沿 · C5 ③ 将由它定回踩限价,缺位才退 −3%)· "
        "量化 0~100(高 = 盘中噪声是量化的 ⇒ 盘中腿只作提醒)· 上方 = 现价 +5% 内筹码 %(C5 突破否决初值 ≤15%)· 签名 派发 / 建仓 ✔✘?(? = 可算 <3 条)· 「—」= 当日无博弈行",
        "",
    ]
    if not win:
        lines += ["(今晚无)", ""]
        return lines
    lines += [
        "| 代码 | 名称 | 方向 | 方向和市场线 | 距点火(本轮首次/最近/次数) | 来源 | 离点火位 | 回踩限价 | 量比 · 档 | 流通(亿) | 支撑 · 量化 · 上方筹码 | 签名 · 身份 · 弱手 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in sorted(win.values(), key=lambda x: (x["dist_td"], x["code"])):
        fm = r.get("float_mv_yi")
        big = fm is not None and fm >= FLOAT_MV_BIG_YI
        band = r.get("vol_band") or "—"
        _gc = game_window_cells((game or {}).get(str(r["code"])))
        if band == "缩量" and big:
            band += "(≥100 亿 · 无正向基率)"
        lines.append(
            f"| {r['code']} | {r['name']} | {r['direction_key']} "
            f"| {relations_text(r.get('dir_relations'), r.get('dir_rel_as_of'), as_of or today_cn(), max_rows=2)} "
            f"| {r['dist_td']} / {r.get('latest_dist_td') if r.get('latest_dist_td') is not None else '—'} / {r.get('run_n') or '—'} "
            f"| {r.get('ignition_source') or '—'} "
            f"| {'—' if r.get('price_vs_ignition_pct') is None else format(r['price_vs_ignition_pct'], '+.1f') + '%'}"
            f"{'(已离开点火位)' if r.get('left_ignition_seat') else ''} "
            f"| {r.get('pullback_limit') if r.get('pullback_limit') is not None else '—'}"
            f"{'' if str(r.get('pullback_limit_basis') or '').startswith('support') else ('ᵖ' if r.get('pullback_limit') is not None else '')} "
            f"| {'—' if r.get('vol_ratio') is None else r['vol_ratio']} · {band} "
            f"| {'—' if fm is None else format(fm, '.0f')} | {_gc[0]} | {_gc[1]} |"
        )
    lines.append("")
    return lines


# ── DEC-257 unknown 出口 · 证据包「昨庭 unknown 解判读数」页 ─────────────────────

_SQL_LAST_COURT_UNKNOWN = """
SELECT DISTINCT ON (d.stock_code) d.stock_code AS code, d.decision_id::text AS decision_id,
       d.created_at, s.name,
       (SELECT e->>'resolver' FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
         WHERE e->>'audit' = 'dec257_unknown_resolver' LIMIT 1) AS resolver
  FROM decisions d LEFT JOIN stocks s ON s.code = d.stock_code
 WHERE d.task_id = 'daily_council' AND d.decision_class = 'candidate_verdict' AND d.domain = 'stocks'
   AND d.voided_at IS NULL AND d.cycle_phase = 'unknown'
   AND d.created_at >= %(lo)s AND d.created_at < %(hi)s
 ORDER BY d.stock_code, d.created_at DESC
"""

_SQL_TWO_CLOSES = """
SELECT code, trade_date, close_raw FROM daily_quotes_qfq
 WHERE code = ANY(%(codes)s) AND trade_date IN (%(d0)s, %(d1)s)
"""


_SQL_LAST_COURT_OBSERVE = (
    """
SELECT DISTINCT ON (d.stock_code) d.stock_code AS code, d.decision_id::text AS decision_id, d.action_type,
       d.cycle_phase, d.created_at, s.name, d.observe_resolver, d.verdict_falsifier, d.reasons[1] AS first_reason,
       (SELECT jsonb_build_object('verdict', m.verdict, 'judge', m.detail->>'judge',
                                  -- DEC-327 A-4:与必办队列同一「首次命中」口径
                                  'first_hit', """
    + VERDICT_FALSIFIED_FIRST_HIT_SQL
    + """)
          FROM mechanical_precheck_daily m
         WHERE m.scope = 'verdict_falsifier' AND m.item_key = left(d.decision_id::text, 8)
         ORDER BY m.trade_date DESC LIMIT 1) AS falsifier_check
  FROM decisions d LEFT JOIN stocks s ON s.code = d.stock_code
 WHERE d.task_id = 'daily_council' AND d.decision_class = 'candidate_verdict' AND d.domain = 'stocks'
   AND d.voided_at IS NULL AND d.action_type IN ('observe', 'reject')
   AND d.created_at >= %(lo)s AND d.created_at < %(hi)s
 ORDER BY d.stock_code, d.created_at DESC
"""
)

_SQL_VOL_RATIO = """
SELECT code, volume_ratio FROM daily_basic_daily WHERE code = ANY(%(codes)s) AND trade_date = %(d)s
"""


def prev_court_window(t: date_type) -> tuple[date_type, datetime, datetime] | None:
    """「昨庭」= `t` 之前最近的开庭夜 · 那夜庭行的写入窗 [18:00, +18h)· 日历读不到 ⇒ None(复核页与候选面核同一把尺)."""
    from zoneinfo import ZoneInfo

    from src.core.time_utils import prev_council_night

    prev = prev_council_night(t)
    if prev is None:
        return None
    lo = datetime.combine(prev, time(18), tzinfo=ZoneInfo("Asia/Shanghai"))
    return prev, lo, lo + timedelta(hours=18)


_SQL_COURT_SAT = """
SELECT EXISTS (SELECT 1 FROM decisions
                WHERE task_id = 'daily_council' AND domain = 'stocks' AND voided_at IS NULL
                  AND created_at >= %(lo)s AND created_at < %(hi)s) AS sat
"""

#: 日历上的上一开庭夜没有庭行时,最多再往回找几夜(超出 ⇒ 退回日历那一夜并说破)
PREV_HELD_COURT_MAX_SKIP = 5


def prev_held_court_window(
    conn: Any, t: date_type
) -> tuple[date_type, datetime, datetime, list[date_type]] | None:
    """「昨庭」= `t` 之前最近一个**真开过庭**的夜 · 返回 (那夜, 写入窗起, 窗止, 跳过的日历开庭夜) · 日历读不到 ⇒ None.

    🔴 `#1104 ②`(2026-11-06):原来只按日历(`prev_council_night`)推上一开庭夜 ⇒ 11-03 夜主干没开庭(库里 0 行庭行),
    11-04 庭的复核页锚到 11-03 ⇒「observe / reject 0 只」,而 11-02 那一庭的 43 行观察 / 否一行没复核。
    现在:日历那一夜没有任何庭行 ⇒ 再往回一个日历开庭夜,最多 `PREV_HELD_COURT_MAX_SKIP` 夜;都空 ⇒ 退回日历那一夜。
    复核页与候选面核(`court_face_check` 复核格通道)同一把尺。
    """
    w = prev_court_window(t)
    if w is None:
        return None
    skipped: list[date_type] = []
    cur = w
    for _ in range(PREV_HELD_COURT_MAX_SKIP + 1):
        prev, lo, hi = cur
        row = (_rows(conn, _SQL_COURT_SAT, {"lo": lo, "hi": hi}) or [{}])[0]
        if row.get("sat"):
            return prev, lo, hi, skipped
        skipped.append(prev)
        nxt = prev_court_window(prev)
        if nxt is None:
            break
        cur = nxt
    prev, lo, hi = w
    return prev, lo, hi, []


def prev_court_review_codes(conn: Any, t: date_type) -> set[str] | None:
    """「昨庭 observe / reject 复核」页上的票(DEC-262 C1 · 与 `render_observe_recheck` 同 SQL 同窗口)· 判不出 ⇒ None.

    候选面核(`court_face_check`)用它认「复核页答复」这条 spec 通道:庭按复核格写的非买入新行不带 parent,
    10-13 夜 9 只因此被判「越出候选面」(复核格 spec 只要求写新行,不要求指回昨晚那条)。
    """
    w = prev_held_court_window(conn, t)
    if w is None:
        return None
    _prev, lo, hi, _skipped = w
    return {str(r["code"]) for r in _rows(conn, _SQL_LAST_COURT_OBSERVE, {"lo": lo, "hi": hi})}


#: DEC-262 C1 · 「放量」线(量比 · 与 `BREAKOUT_VOL_RATIO_MIN` 不是一把尺:这里只问「今天是不是明显放量」,不定点火)
OBSERVE_RECHECK_VOL_RATIO_MIN = 1.5


#: 🔴 DEC-327 A-4 · 上行证伪汇总表的行 = 必办队列 `verdict_falsified` 同一口径(`verdict_falsified_where_sql` 一个函数:
#:   最近一班命中 ∧ 近 3 天 ∧ 首次命中 ∧ 未办 · #1106 补齐后两条)——
#:   不限上一开庭夜:近 10 个交易日里任何一夜的观察 / 否被打穿都进表(评审 ② · 原只看上一夜,与队列范围不一致)
_SQL_FALSIFIED_DIGEST = (
    """
SELECT m.code, m.item_key, m.detail->>'action' AS action, m.detail->>'court_day' AS court_day, s.name,
       d.reasons[1] AS first_reason, d.verdict_falsifier
  FROM mechanical_precheck_daily m
  LEFT JOIN stocks s ON s.code = m.code
  LEFT JOIN LATERAL (
      SELECT x.reasons, x.verdict_falsifier FROM decisions x
       WHERE left(x.decision_id::text, 8) = m.item_key AND x.stock_code = m.code
       LIMIT 1) d ON TRUE
 WHERE """
    + verdict_falsified_where_sql("%(t)s::date")
    + """
 ORDER BY m.code
"""
)

_SQL_CLOSES_ON = """
SELECT code, trade_date, close_raw, adj_factor FROM daily_quotes_qfq
 WHERE code = ANY(%(codes)s) AND trade_date = ANY(%(ds)s)
"""


#: DEC-330 A8 · 汇总表扣的基准(与 `verdict_falsifier_eval.EXCESS_BENCH_CODE` 同一只 · 中证1000)
_SQL_BENCH_ON = """
SELECT trade_date, close FROM benchmark_quotes WHERE code = '000852' AND trade_date = ANY(%(ds)s)
"""


#: 2026-11-12(规格通读 CN-D):庭日之后**第一个交易日**的开盘 / 最高 / 最低(不复权价 + 复权因子)·
#:   中证1000 同日开盘 —— 「按次日开盘价买到今天」那一格扣的是同期(次日开盘 → 今日收盘)。
#:   🔴 低项 N1(2026-11-12 · 台账 #1165):两格按**前复权**口径比 —— 价 × 当天 `adj_factor` ÷ 次日 `adj_factor`
#:   (同一张表的复权因子 · 除权日因子跳变 · 现查 301393 11-10 除权 1.0223 → 1.0252),跳空 / 持有窗里有除权也不失真
_SQL_NEXT_OPEN = """
SELECT DISTINCT ON (code) code, trade_date, open_raw, high_raw, low_raw, adj_factor
  FROM daily_quotes_qfq
 WHERE code = ANY(%(codes)s) AND trade_date > %(d0)s AND trade_date <= %(d1)s
 ORDER BY code, trade_date
"""
_SQL_BENCH_OPEN_ON = """
SELECT trade_date, open FROM benchmark_quotes WHERE code = '000852' AND trade_date = ANY(%(ds)s)
"""
#: 复权因子缺时才用:窗口里有没有除权除息(`dividend_events.ex_date` 是 'YYYYMMDD' 文本)· 有而拿不到复权价 ⇒ 那一格印「—(除权 · 未复权)」
_SQL_EX_DATES = """
SELECT code, to_date(ex_date, 'YYYYMMDD') AS exd FROM dividend_events
 WHERE code = ANY(%(codes)s) AND ex_date ~ '^[0-9]{8}$'
   AND to_date(ex_date, 'YYYYMMDD') > %(lo)s AND to_date(ex_date, 'YYYYMMDD') <= %(hi)s
"""
#: 除权而拿不到复权价的那一格(不印失真数 · 不进任何均值与 n)
EX_UNADJUSTED_CELL = "—(除权 · 未复权)"


def _fnum(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def open_buy_cells(
    *,
    prev_close: float | None,
    nxt_open: float | None,
    nxt_high: float | None,
    nxt_low: float | None,
    today_close: float | None,
    bench_open: float | None,
    bench_close: float | None,
    limit_detect_pct: float | None,
    gap_unadjusted: bool = False,
    hold_unadjusted: bool = False,
) -> tuple[str, str]:
    """上行证伪汇总表新增两格(纯函数 · CN-D):① 次日开盘相对庭日收盘的跳空 ② 按次日开盘价买到今天收盘(扣中证1000 同期).

    价一律按前复权口径传进来(调用方按复权因子折到次日那一天 · 低项 N1);
    次日开盘即涨停 ⇒ ① 标「开盘即涨停」、一字(开 = 高 = 低)标「一字 · 买不到」,② 印「开盘价买不到」(涨在跳空里 = 看对了但买不到);
    缺数据印「—」不猜。`gap_unadjusted`(庭日 → 次日之间有除权而拿不到复权价)⇒ 两格都印「—(除权 · 未复权)」(跳空判不了,
    开盘即涨停也判不了);`hold_unadjusted`(次日 → 今天之间有除权而拿不到复权价)⇒ 第 ② 格印「—(除权 · 未复权)」。
    """
    if gap_unadjusted:
        return EX_UNADJUSTED_CELL, EX_UNADJUSTED_CELL
    if not (prev_close and nxt_open):
        return "—", "—"
    gap = (nxt_open / prev_close - 1) * 100
    at_limit = limit_detect_pct is not None and gap >= limit_detect_pct
    one_word = (
        at_limit
        and nxt_high is not None
        and nxt_low is not None
        and nxt_high == nxt_low == nxt_open
    )
    if one_word:
        return f"{gap:+.2f}%(一字 · 买不到)", "一字 · 买不到"
    if at_limit:
        return f"{gap:+.2f}%(开盘即涨停)", "开盘即涨停 · 开盘价买不到"
    gap_cell = f"{gap:+.2f}%"
    if hold_unadjusted:
        return gap_cell, EX_UNADJUSTED_CELL
    if not today_close:
        return gap_cell, "—"
    own = today_close / nxt_open - 1
    if bench_open and bench_close:
        return (
            gap_cell,
            f"{(own - (bench_close / bench_open - 1)) * 100:+.2f}%(本票 {own * 100:+.2f}%)",
        )
    return gap_cell, f"—(本票 {own * 100:+.2f}% · 中证1000 缺)"


def fold_price(
    price: float | None,
    af_from: float | None,
    af_to: float | None,
    *,
    ex_dates: list[date_type],
    lo: date_type | None,
    hi: date_type | None,
) -> tuple[float | None, bool]:
    """把 `price`(当天复权因子 `af_from`)折到 `af_to` 那一天的口径(纯函数 · 低项 N1 · 前复权)⇒ (折后价, 未复权).

    两个因子都有 ⇒ 价 × af_from ÷ af_to;**两个因子相等直接原样**(不做乘除 · 没有除权的行与改前逐位一致,不冒 −0.00%);
    缺因子 ⇒ 看 (lo, hi] 里有没有除权除息(`ex_dates`):有 ⇒ 未复权(调用方印「—(除权 · 未复权)」· 不印失真数);
    没有 ⇒ 不复权价照用(没有除权,不复权价就是对的)。"""
    if price is None:
        return None, False
    if af_from and af_to:
        return (price if af_from == af_to else price * af_from / af_to), False
    if lo and hi and any(lo < x <= hi for x in ex_dates):
        return price, True
    return price, False


def adjust_to_next_day(
    *,
    prev_close: float | None,
    today_close: float | None,
    af_prev: float | None,
    af_next: float | None,
    af_today: float | None,
    ex_dates: list[date_type],
    d0: date_type | None,
    nd: date_type | None,
    d1: date_type | None,
) -> tuple[float | None, float | None, bool, bool]:
    """「按次日开盘买」两格的价折到次日那一天(纯函数 · 低项 N1 · 前复权口径)⇒ (庭日收盘, 今日收盘, 跳空段未复权, 持有段未复权).

    同一把尺 `fold_price`:庭日收盘按 (庭日, 次日] 折、今日收盘按 (次日, 今天] 折(次日开 / 高 / 低原样)。"""
    prev_adj, gap_unadj = fold_price(prev_close, af_prev, af_next, ex_dates=ex_dates, lo=d0, hi=nd)
    today_adj, hold_unadj = fold_price(
        today_close, af_today, af_next, ex_dates=ex_dates, lo=nd, hi=d1
    )
    return prev_adj, today_adj, gap_unadj, hold_unadj


def load_ex_dates(
    conn: Any, codes: list[str], lo: date_type | None, hi: date_type | None
) -> dict[str, list[date_type]]:
    """(lo, hi] 里的除权除息日 {码: [日]}(`dividend_events`)· 查询失败(如库里出现非法日期)⇒ 空表 + warning(不让整块渲染失败)."""
    if not (codes and lo and hi):
        return {}
    out: dict[str, list[date_type]] = {}
    try:
        with conn.transaction():
            for er in _rows(conn, _SQL_EX_DATES, {"codes": codes, "lo": lo, "hi": hi}):
                if er.get("exd"):
                    out.setdefault(str(er["code"]), []).append(er["exd"])
    except Exception as e:  # noqa: BLE001 · 除权日读不到 ⇒ 缺因子的行按「没有除权」算(有因子的行照常复权)
        logger.warning(
            f"research_window · 除权日读失败(本轮按无除权处理)· {type(e).__name__}: {e!s:.120}"
        )
        return {}
    return out


def _falsifier_text(f: Any) -> str:
    if not f:
        return "—(旧行无结构化子句)"
    # 2026-11-16 R6:读法单一出处 `plan_falsifier.falsifier_brief`(簇型带家数与方向 · 原拼法丢了 min_n_up、分不出上行型)
    from src.db.plan_falsifier import falsifier_brief

    return f"`{falsifier_brief(f) or f.get('kind')}`"


# rule:court.falsified_digest
def render_falsified_digest(conn: Any, t: date_type) -> list[str]:
    """🔴 DEC-327 A-4 · 上行证伪汇总表(票 · 当初怎么判 · 证伪线 · 之后涨了多少)· 与必办队列同口径 · 庭终稿答两问."""
    head = "### 上行证伪汇总表(终稿 `## 上行证伪汇总` 答两问:① 这批有没有共同的错法 ② 有没有哪只今天仍值得买)"
    rows = _rows(conn, _SQL_FALSIFIED_DIGEST, {"t": t})
    if not rows:
        return [head, "", "(今晚无首次证伪命中 ⇒ 汇总节写「无命中」即可)", ""]
    d1 = data_day_on_or_before(conn, t)
    d0_of: dict[str, date_type | None] = {}
    for r in rows:
        cd = r.get("court_day")
        if cd and cd not in d0_of:
            try:
                d0_of[cd] = data_day_on_or_before(conn, date_type.fromisoformat(cd))
            except ValueError:
                d0_of[cd] = None
    ds = sorted({d for d in d0_of.values() if d} | ({d1} if d1 else set()))
    px: dict[tuple[str, date_type], float] = {}
    afs: dict[tuple[str, date_type], float] = {}
    if ds:
        for r in _rows(conn, _SQL_CLOSES_ON, {"codes": [str(x["code"]) for x in rows], "ds": ds}):
            if r.get("close_raw") is not None:
                px[(str(r["code"]), r["trade_date"])] = float(r["close_raw"])
            if _fnum(r.get("adj_factor")):
                afs[(str(r["code"]), r["trade_date"])] = float(r["adj_factor"])
    out = [
        head,
        f"- 首次证伪命中 **{len(rows)}** 只(近 10 个交易日里任何一夜庭的观察 / 否 · 与必办队列 `verdict_falsified` 同口径 · 收盘读数日 {d1})",
        "",
        "- 🔴 价格线按**超额口径**判(DEC-330 A8):本票自庭日收盘的涨幅 − 中证1000 同期涨幅 vs 证伪线相对庭日收盘的幅度;"
        "下表「之后涨了多少」照印原始涨幅,「扣中证1000 超额」是扣大盘后的超额(普涨日先看这一列)",
        "- 🔴 **先看买得到的那一格**(最后一列 · 按次日开盘价买到今天收盘 · 扣中证1000 同期):涨在跳空里的(次日开盘即涨停 / 一字)"
        "是**看对了但买不到**,不算该买没买;答「共同的错法」时把这两种分开说(2026-11-12)",
        "",
        "| 代码 | 名称 | 当初怎么判(庭日 · 动作 · 首条理由) | 证伪线 | 之后涨了多少(庭日收盘 → 今日收盘) | 扣中证1000 超额 "
        "| 次日跳空(次日开盘 vs 庭日收盘) | 按次日开盘价买到今天(扣中证1000 同期) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    bench: dict[date_type, float] = {}
    if ds:
        for br in _rows(conn, _SQL_BENCH_ON, {"ds": ds}):
            if br.get("close") is not None:
                bench[br["trade_date"]] = float(br["close"])
    # 次日开盘(每个庭日各取它之后的第一个交易日)· 读不到 ⇒ 两格印「—」
    nxt: dict[tuple[str, date_type], dict[str, Any]] = {}
    if d1:
        for d0x in sorted({d for d in d0_of.values() if d}):
            codes_x = [str(r["code"]) for r in rows if d0_of.get(r.get("court_day") or "") == d0x]
            for nr in _rows(conn, _SQL_NEXT_OPEN, {"codes": codes_x, "d0": d0x, "d1": d1}):
                nxt[(str(nr["code"]), d0x)] = nr
    bench_open: dict[date_type, float] = {}
    nds = sorted({v["trade_date"] for v in nxt.values()})
    if nds:
        for br in _rows(conn, _SQL_BENCH_OPEN_ON, {"ds": nds}):
            if br.get("open") is not None:
                bench_open[br["trade_date"]] = float(br["open"])
    # 低项 N1:复权因子缺的才查除权日(有因子就按因子折算,不用再看)
    ex_dates = load_ex_dates(
        conn,
        [str(x["code"]) for x in rows],
        min((d for d in d0_of.values() if d), default=None),
        d1,
    )
    from src.core.board_rules import limit_detect_pct

    for r in rows:
        code = str(r["code"])
        d0 = d0_of.get(r.get("court_day") or "")
        a = px.get((code, d0)) if d0 else None
        b = px.get((code, d1)) if d1 else None
        ba, bb = (bench.get(d0) if d0 else None), (bench.get(d1) if d1 else None)
        # 低项 N1 随改:「之后涨了多少」「扣中证1000 超额」两列同一把尺(庭日收盘折到今天的因子 · 拿不到复权价 ⇒ 不印失真数)
        a_fold, chg_unadj = fold_price(
            a,
            afs.get((code, d0)) if d0 else None,
            afs.get((code, d1)) if d1 else None,
            ex_dates=ex_dates.get(code, []),
            lo=d0,
            hi=d1,
        )
        if chg_unadj:
            chg = exc = EX_UNADJUSTED_CELL
        else:
            # 🔴 台账 #1190 ④(2026-11-12 傍晚批 R6):价对与百分比同一把尺 —— 印折后的庭日收盘(原价另注),
            #   不再「原价对 + 复权百分比」并排(除权票会读成 20.0 → 11.0 却 +10%)
            folded = a_fold is not None and a is not None and a_fold != a
            base_px = round(a_fold, 2) if (folded and a_fold is not None) else a
            mark = f" · 复权 · 原价 {a}" if folded else ""
            chg = (
                f"{base_px} → {b}({(b / a_fold - 1) * 100:+.2f}%{mark})" if (a_fold and b) else "—"
            )
            exc = (
                f"{((b / a_fold) - (bb / ba)) * 100:+.2f}%" if (a_fold and b and ba and bb) else "—"
            )
        nx = nxt.get((code, d0)) if d0 else None
        nd = nx.get("trade_date") if nx else None
        prev_adj, today_adj, gap_unadj, hold_unadj = adjust_to_next_day(
            prev_close=a,
            today_close=b,
            af_prev=afs.get((code, d0)) if d0 else None,
            af_next=_fnum(nx.get("adj_factor")) if nx else None,
            af_today=afs.get((code, d1)) if d1 else None,
            ex_dates=ex_dates.get(code, []),
            d0=d0,
            nd=nd,
            d1=d1,
        )
        gap_cell, buy_cell = open_buy_cells(
            prev_close=prev_adj,
            nxt_open=_fnum(nx.get("open_raw")) if nx else None,
            nxt_high=_fnum(nx.get("high_raw")) if nx else None,
            nxt_low=_fnum(nx.get("low_raw")) if nx else None,
            today_close=today_adj,
            bench_open=bench_open.get(nd) if nd else None,
            bench_close=bb,
            limit_detect_pct=limit_detect_pct(code, r.get("name"), nd) if nd else None,
            gap_unadjusted=gap_unadj,
            hold_unadjusted=hold_unadj,
        )
        why = (r.get("first_reason") or "—").replace("|", "/")
        out.append(
            f"| {code} | {r.get('name') or ''} | {r.get('court_day') or '?'} · {r.get('action') or '?'} · {why[:60]} "
            f"| {_falsifier_text(r.get('verdict_falsifier'))} | {chg} | {exc} | {gap_cell} | {buy_cell} |"
        )
    out.append("")
    return out


def render_observe_recheck(conn: Any, t: date_type) -> list[str]:
    """🔴 DEC-262 C1(2026-10-02)· 昨庭(上一开庭夜)全部 observe / reject 候选 + 它自己写的解判读数 + 结构化证伪的机械判定 +
    今日价变 / 量比。

    🔴 DEC-327 A-4(2026-11-05用户拍板(略)):原「价升 / 放量 / 证伪命中 ⇒ 🔴 逐行必答」撤 —— 11-05 晨续跑庭
    29 行逐行同一模板,没有一行回答「这批为什么都错了」。现在页首一张**上行证伪汇总表**(证伪命中的票 · 当初怎么判 ·
    证伪线 · 之后涨了多少),庭终稿 `## 上行证伪汇总` 只答两问(共同错法 · 哪只今天仍值得买);其余行照印、只作读数。
    机器不替庭判「该不该改」。
    """
    head = "## 昨庭 observe / reject 复核(DEC-262 C1 读数 · DEC-327 A-4:证伪命中进页首汇总表,终稿答两问)"
    w = prev_held_court_window(conn, t)
    if w is None:
        return [head, "- 🔴 交易日历读不到 ⇒ 上一开庭夜判不出(不是「昨庭无 observe」)", ""]
    prev, lo, hi, skipped = w
    rows = _rows(conn, _SQL_LAST_COURT_OBSERVE, {"lo": lo, "hi": hi})
    d1 = data_day_on_or_before(conn, t)
    d0 = data_day_on_or_before(conn, prev)
    lines = [
        head,
        "",
        *render_falsified_digest(conn, t),
        "### 上一开庭夜全部观察 / 否(只作读数 · 不必逐行答)",
        f"- 上一开庭夜 {prev.isoformat()} · observe / reject **{len(rows)}** 只 · 读数日 {d0} → {d1} · "
        f"放量线 量比 ≥{OBSERVE_RECHECK_VOL_RATIO_MIN:.1f} · 证伪判定来自 20:14 `verdict_falsifier_eval`(⚪ = 旧行无结构化子句或无数据)",
        *(
            [
                f"- ⚠️ 日历上的开庭夜 {'、'.join(d.isoformat() for d in skipped)} 没有庭行(那夜没开庭)"
                f" ⇒ 复核的是上一个真开过庭的夜 {prev.isoformat()}"
            ]
            if skipped
            else []
        ),
        "",
    ]
    if not rows:
        lines += ["(无)", ""]
        return lines
    codes = [str(r["code"]) for r in rows]
    px: dict[tuple[str, date_type], float] = {}
    if d0 and d1:
        for r in _rows(conn, _SQL_TWO_CLOSES, {"codes": codes, "d0": d0, "d1": d1}):
            if r.get("close_raw") is not None:
                px[(str(r["code"]), r["trade_date"])] = float(r["close_raw"])
    vr: dict[str, float] = {}
    if d1:
        try:
            vr = {
                str(r["code"]): float(r["volume_ratio"])
                for r in _rows(conn, _SQL_VOL_RATIO, {"codes": codes, "d": d1})
                if r.get("volume_ratio") is not None
            }
        except Exception as e:  # noqa: BLE001 · 量比缺只少一列
            logger.warning(
                f"render_observe_recheck · 量比读取失败 · {type(e).__name__}: {e!s:.100}"
            )
    icon = {"hit": "🔴证伪命中", "clear": "✅未命中", "no_data": "⚪无数据"}
    detail = [
        "| 标 | 代码 | 名称 | 昨判 | 段 | 收盘变化 | 量比 | 证伪子句 → 机械判定 | 解判读数 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    n_must = 0
    for r in rows:
        code = str(r["code"])
        a, b = px.get((code, d0)) if d0 else None, px.get((code, d1)) if d1 else None
        chg_pct = (b / a - 1) * 100 if (a and b) else None
        chg = f"{a} → {b}({chg_pct:+.2f}%)" if chg_pct is not None else "—"
        v = vr.get(code)
        fc = r.get("falsifier_check") or {}
        f = r.get("verdict_falsifier") or {}
        f_txt = _falsifier_text(f)
        judge = icon.get(str(fc.get("verdict")), "⚪未求值") if fc else "⚪未求值"
        if fc.get("verdict") == "hit" and fc.get("first_hit") is False:
            judge += "(前已命中 · 已进过汇总)"
        must = (
            (chg_pct is not None and chg_pct > 0)
            or (v is not None and v >= OBSERVE_RECHECK_VOL_RATIO_MIN)
            or fc.get("verdict") == "hit"
        )
        n_must += int(must)
        res = (r.get("observe_resolver") or "—").replace("|", "/")
        detail.append(
            f"| {'🔴' if must else '—'} | {code} | {r.get('name') or ''} | {r.get('action_type')} | {r.get('cycle_phase') or '—'} "
            f"| {chg} | {'—' if v is None else f'{v:.2f}'} | {f_txt} → {judge} | {res[:90]} |"
        )
    lines += [
        f"🔴 = 价升 / 放量 / 证伪命中 {n_must} 只(只作读数)",
        "",
        *detail,
        "",
    ]
    return lines


def render_unknown_resolvers(conn: Any, t: date_type) -> list[str]:
    """昨庭(上一开庭夜)写成 unknown 的候选 + 它自己写的解判读数 + 今天的机械读数 —— 庭先核「解开了没有」.

    解判读数是庭自己写的散文(闸门 20c · ≥15 字),机器不替它判到没到:只把价格变化与回踩窗状态摆在旁边。
    """
    head = "## 昨庭 unknown 解判读数(DEC-257 · 先核这一页:解开了就改判,没解开照旧 observe)"
    held = prev_held_court_window(conn, t)  # 与 observe / reject 复核页同一把尺(#1104 ②)
    if held is None:
        return [head, "- 🔴 交易日历读不到 ⇒ 上一开庭夜判不出(不是「昨庭无 unknown」)", ""]
    prev, lo, hi, skipped = held
    rows = _rows(conn, _SQL_LAST_COURT_UNKNOWN, {"lo": lo, "hi": hi})
    skip_note = (
        f"(日历上的 {'、'.join(d.isoformat() for d in skipped)} 没开庭 ⇒ 取上一个真开过庭的夜)"
        if skipped
        else ""
    )
    lines = [
        head,
        f"- 上一开庭夜 {prev.isoformat()}{skip_note} · unknown 候选 **{len(rows)}** 只",
        "",
    ]
    if not rows:
        lines += ["(无)", ""]
        return lines
    d1 = data_day_on_or_before(conn, t)
    d0 = data_day_on_or_before(conn, prev)
    codes = [str(r["code"]) for r in rows]
    px: dict[tuple[str, date_type], float] = {}
    if d0 and d1:
        for r in _rows(conn, _SQL_TWO_CLOSES, {"codes": codes, "d0": d0, "d1": d1}):
            if r.get("close_raw") is not None:
                px[(str(r["code"]), r["trade_date"])] = float(r["close_raw"])
    try:
        win = load_research_window(conn, d1) if d1 else {}
    except Exception as e:  # noqa: BLE001 · 回踩窗读失败只少一列
        logger.warning(
            f"render_unknown_resolvers · 回踩窗读取失败 · {type(e).__name__}: {e!s:.100}"
        )
        win = {}
    lines += [
        f"| 代码 | 名称 | 庭自己写的解判读数 | 收盘 {d0} → {d1} | 回踩窗 |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        code = str(r["code"])
        a, b = px.get((code, d0)) if d0 else None, px.get((code, d1)) if d1 else None
        chg = f"{a} → {b}({(b / a - 1) * 100:+.2f}%)" if a and b else "—"
        w = win.get(code)
        ws = f"第 {w['dist_td']} 天 · 回踩限价 {w['pullback_limit']}" if w else "不在窗"
        res = (r.get("resolver") or "⚠️ 未写(闸门 20c 前的旧行)").replace("|", "/")
        lines.append(f"| {code} | {r.get('name') or ''} | {res} | {chg} | {ws} |")
    lines.append("")
    return lines
