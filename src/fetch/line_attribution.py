"""归属总表 —— 每晚该分清「市场按哪条线交易」的票,机器认到哪、哪些待裁(DEC-306 一票一源 v2 · 2026-10-26 · 0-LLM · 只读).

## 为什么有它

「这只票归哪条线」是判断(用户 10-26:(略)·
「强势票或者其他研究的票是不是也要提前分清楚」)。机器(`home_line.home_of`)对任何票都按同一份落库说法认;
拿不准的(`Home.pending`)列在本表「待裁」,研判场市场主线席第 7 格逐只裁(`record_line_ruling`)—— 裁了就是全系统的标准。

## 范围(每晚 · 不只涨停票)

持仓 ∪ 当前作战计划清单 ∪ 庭前预裁候选面(含大涨不封板 / 研究选票回踩窗 / 研判场建议)∪ active 研究方向关键票 ∪
主线页前 `PAGE_TOP_N` 条线出现的票 ∪ 每条线的龙头。近 10 个数据日没有任何说法的研究票 ⇒「未入线」(市场还没在交易它 · 不硬归 · 不进待裁)。

## 🔴 候选面里「未入线」的一部分改列待裁(DEC-333 · 2026-11-11 用户选(略))

B3 复审(台账 #1142):5 个庭日候选面 372 行未入线,研究源(方向内点火榜 / 回踩窗 / 研判场建议)248 行当日涨幅中位 +1.6% ——
设计内的「市场还没在交易它」;而来自主线页成员 / 龙头留席 / 大涨不封板的 124 行中位 +7.5%,逐只判 68% 该归某线或拿不准,
它们没涨停原因(20cm 涨 7~13% 不封板)、主驱动晚一夜(只读数据日之前那行)、或驱动名与线名是近义不同写,机器认不出、又不进待裁 ⇒ 没人看。
⇒ `unlined_review`:**归属不改**(一票一源照旧按 `home_of` · 全系统读同一份),只把这一类的去向从「未入线」改成「待裁」交研判场归属席逐只裁,
裁了就是档 −1 裁定、全系统照用。回看窗 `HOME_EVIDENCE_LOOKBACK_TD` 与证据档都不动。

## 出口

- 证据包「🧭 归属页」(`render_attribution_page` · 20:08 建包 · 研判场收工后重建)
- MCP `query_line_attribution`(同一函数 · 研判场 / 周会 / 对话现查)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 主线页前几条线的票进总表(与主线页成员读数 / 强候选同一个 TOP_N)
PAGE_TOP_N = 12
#: 每只待裁票印几条说法(新 → 旧)
EVIDENCE_PRINT = 3

#: 🔴 DEC-333 判据五件(`constant_registry` `line_attribution.UNLINED_REVIEW_MIN_DAY_PCT`)
#:   ① 定义:候选面里机器「未入线」的票,来源含主线页成员 / 龙头留席 / 大涨不封板(`UNLINED_REVIEW_SOURCES`)时,
#:      数据日当日涨幅 ≥ 本值(百分数)⇒ 改列待裁交研判场归属席裁(不改归属 · 只改去向)
#:   ② 口径:`daily_quotes` 数据日收盘 ÷ 上一行收盘 − 1(与 `board_movers` 大涨不封板同一把尺 · 不复权 · 百分数)·
#:      只套在「来源」那一支;「当天主驱动已对上页上某条线」那一支不看涨幅
#:   ③ 初值来源:B3 复审(台账 #1142 · 2026-11-11 · 庭日 11-04 / 11-05 / 11-08 / 11-09 / 11-10 五晚候选面 372 行未入线逐只判):
#:      这条规则命中 128 行,判 76 该归某线 + 19 拿不准;未命中 244 行里 212 行判无线合理(研究源中位 +1.6% · 主线源中位 +7.5%)· 非回测定值
#:   ④ 修正触发:周会念归属页附表 —— 「市场源当夜裁定」里个股行情占比连续 2 周 >50%(门太松),或市场源未入线裁完仍 >10% 且其中有研判场 / 庭标出的错归(门太紧)⇒ 复审
#:   ⑤ 变更日志 `constant_registry`
UNLINED_REVIEW_MIN_DAY_PCT = 3.0
#: 候选面来源(`court_prerank` 预裁行 `face_sources`)里「市场已在交易它」的那几类:主线页成员(含簇外 / 页外高标)· 主线龙头留席 · 强概念大涨不封板
UNLINED_REVIEW_SOURCES = frozenset({"mainline", "seats", "board_movers"})
#: 待裁原因的标签(读方 / 周会按它数这一类)
UNLINED_REVIEW_TAG = "市场在交易 · 机器没认出(DEC-333)"

#: 🪦 W5j(2026-11-23 · 重大修复「夜里不再出买单」):来源 `'plan'`(最新作战清单 `items`)那一支删 —— 清单停写;
#:    `_ROLE_CN['plan']` 照留(只是人话名 · 不再有行产生它)
_SQL_SCOPE = """
SELECT DISTINCT x AS code, k AS role FROM (
  SELECT code AS x, 'holding' AS k FROM holdings WHERE closed_at IS NULL
  UNION ALL
  SELECT stock_code, 'face' FROM decisions
   WHERE task_id = 'court_prerank' AND source = 'mechanical' AND decision_date >= %(d)s AND voided_at IS NULL
  UNION ALL
  SELECT ks->>'code', 'research' FROM active_directions a,
         jsonb_array_elements(CASE WHEN jsonb_typeof(a.key_stocks) = 'array' THEN a.key_stocks ELSE '[]'::jsonb END) ks
   WHERE a.status = 'active'
) u WHERE x IS NOT NULL AND x ~ '^[0-9]{6}$'
"""

_ROLE_CN = {
    "holding": "持仓",
    "plan": "作战计划",
    "face": "候选面",
    "research": "研究",
    "page": "主线页",
    "leader": "龙头",
    "repeat": "昨日有线 · 今日原因未变",
}

REPEAT_UNLINED_TAG = "今日原因未变 · 今日未归上"
_SQL_PREV_PAGE_DAY = (
    "SELECT max(trade_date) AS p FROM market_mainline_daily WHERE trade_date < %(d)s"
)
#: 今天(U / Z)涨停原因与前一数据日一字未变的票
_SQL_REPEAT_REASON = """
SELECT t.code, t.reason FROM limit_list_daily t
JOIN limit_list_daily y ON y.code = t.code AND y.trade_date = %(p)s AND y.reason = t.reason
WHERE t.trade_date = %(d)s AND t.limit_status IN ('U', 'Z') AND y.limit_status IN ('U', 'Z')
  AND t.reason IS NOT NULL AND t.reason <> ''
"""
_SQL_PAGE_ROWS = "SELECT * FROM market_mainline_daily WHERE trade_date = %(p)s ORDER BY rank"
#: 昨日归属依据 → 读数里的说法
_REPEAT_HOW = {
    "ruled": "裁定",
    "reason": "原因词",
    "flash": "快讯",
    "news": "公告 / 快讯",
    "driver": "主驱动",
}


def repeat_unlined_text(prev_home: Any, prev_day: date_type) -> str:
    """待裁读数一句(纯函数):昨日归属 <线>(来自 <快讯 / 原因词 / 裁定>)· 今日原因未变 · 今日未归上."""
    how = _REPEAT_HOW.get(str(prev_home.basis), str(prev_home.basis))
    if prev_home.basis == "ruled":
        src = f"{prev_home.ruled_by or '模型'}裁定"
    elif prev_home.word:
        src = f"{how}「{prev_home.word}」"
    else:
        src = how
    name = prev_home.cluster_name or prev_home.cluster_key
    return f"昨日({prev_day:%m-%d})归属「{name}」(来自 {src})· {REPEAT_UNLINED_TAG}"


def load_repeat_unlined(cur: Any, d: date_type) -> dict[str, str]:
    """{码: 待裁读数}:前一数据日有归属线 ∧ 今天涨停原因与那天一字未变(读库 · 今天归没归上由 `build_sheet` 按今天的线判)."""
    from src.fetch.home_line import _fetch, load_homes
    from src.fetch.market_theme import as_theme_rows

    got = _fetch(cur, _SQL_PREV_PAGE_DAY, {"d": d})
    p = (got[0] if got else {}).get("p")
    if p is None:
        return {}
    codes = sorted({str(r["code"]) for r in _fetch(cur, _SQL_REPEAT_REASON, {"d": d, "p": p})})
    if not codes:
        return {}
    prev_rows = as_theme_rows(_fetch(cur, _SQL_PAGE_ROWS, {"p": p}))
    homes = load_homes(cur, prev_rows, codes, p)
    return {
        c: repeat_unlined_text(h, p)
        for c, h in homes.items()
        if c in codes and h is not None and h.cluster_key
    }


def page_codes(rows: Sequence[Mapping[str, Any]]) -> dict[str, set[str]]:
    """主线页里该进总表的票(纯函数):前 `PAGE_TOP_N` 条线出现的票(角色「主线页」)∪ 每条线的龙头(角色「龙头」)."""
    from src.fetch.home_line import row_codes

    out: dict[str, set[str]] = {}
    for r in sorted(rows, key=lambda x: int(x.get("rank") or 10**6))[:PAGE_TOP_N]:
        for c in row_codes(r):
            out.setdefault(c, set()).add("page")
    for r in rows:
        ld = r.get("leader_code") or (r.get("leader") or {}).get("code")
        if ld:
            out.setdefault(str(ld), set()).add("leader")
    return out


def evidence_text(e: Any) -> str:
    """一条说法印成一句(纯函数):〔原因 10-23〕A+B / 〔快讯 10-26 10:21〕标题 / 〔公告 10-23〕标题 / 〔裁定 10-25 研判场〕…"""
    from src.fetch.home_line import CN_TZ, TIER_FLASH, TIER_NEWS, TIER_REASON, TIER_RULING

    day = e.day.strftime("%m-%d") if e.day and e.day.year > 1 else "?"
    hm = ""
    if getattr(e, "ts", None) is not None and e.tier in (TIER_FLASH, TIER_NEWS):
        t = e.ts.astimezone(CN_TZ) if e.ts.tzinfo else e.ts
        day, hm = (
            t.strftime("%m-%d"),
            f" {t.strftime('%H:%M')}",
        )  # 印发布时刻(收盘后发的归下一场 · 日期照实印)
    if e.tier == TIER_RULING:
        what = "个股行情" if e.ruled_none else f"「{e.ruled_name or e.ruled_key}」"
        return f"〔裁定 {day} {e.ruled_by or ''}〕{what}"
    if e.tier == TIER_REASON:
        return f"〔原因 {day}〕{'+'.join(e.words)[:60]}"
    tag = "快讯" if e.tier == TIER_FLASH else "公告 / 快讯"
    return f"〔{tag} {day}{hm}〕{str(e.text or '')[:60]}"


_SOURCE_CN = {"mainline": "主线页成员", "seats": "龙头留席", "board_movers": "大涨不封板"}


# rule:line.one_stock_one_source
def unlined_review(lines: Sequence[Mapping[str, Any]], facts: Mapping[str, Any]) -> str | None:
    """候选面里机器「未入线」的票要不要改列待裁(纯函数 · DEC-333)· 返待裁原因(None = 照旧未入线).

    规则(人话一句):候选面里未入线的票,**来源含主线页成员 / 龙头留席 / 大涨不封板且数据日当日涨幅 ≥ +3%**(涨幅门只套在这一支),
    **或当天(数据日那一行)的主驱动已对上页上某条线**(同 `home_line` 第 2 步那把尺:簇码 / 近义集 / 驱动名按说法词认 · 线 = 主线页的线 ∪ 强概念)
    ⇒ 改列待裁交研判场归属席逐只裁。**当天主驱动只决定「要不要交人裁」、不改归属** —— 归属照旧读数据日之前那行
    (DEC-306:16:20 建页 / 夜里各读方 / 次日快核读同一份),研判场裁了才是档 −1 裁定、全系统照用。

    `facts`:`face_sources`(预裁行来源 · 空 = 不是候选面 ⇒ 不改列)· `day_pct`(数据日当日涨幅 · 百分数 · None = 行情缺)·
    `driver_today`(数据日那一行主驱动 · `stock_main_driver_daily` 行形态 · 缺 = None)· `last_said`(窗外最近一次说法一句 · 可缺)·
    `listed`(挂名的页上线名 · 可缺)。待裁原因一行带齐归属席能裁的证据(来源 · 当日涨幅 · 当天主驱动 · 最近一次说法与日期 · 挂名线)。"""
    from src.fetch.home_line import _driver_home

    srcs = [str(s) for s in facts.get("face_sources") or []]
    if not srcs:
        return None
    hit_src = [s for s in srcs if s in UNLINED_REVIEW_SOURCES]
    pct = facts.get("day_pct")
    by_src = bool(hit_src) and pct is not None and float(pct) >= UNLINED_REVIEW_MIN_DAY_PCT
    drv = facts.get("driver_today")
    drv_home = _driver_home(lines, drv) if drv else None
    if not by_src and drv_home is None:
        return None
    src_txt = " / ".join(dict.fromkeys(_SOURCE_CN.get(s, s) for s in srcs))
    pct_txt = f"{float(pct):+.1f}%" if pct is not None else "—(行情缺)"
    if drv_home is not None:
        drv_txt = (
            f"当天主驱动「{(drv or {}).get('driver_name') or (drv or {}).get('driver_code')}」对上「{drv_home.cluster_name or drv_home.cluster_key}」"
            "(只决定交人裁 · 不改归属)"
        )
    elif drv and drv.get("has_driver"):
        drv_txt = f"当天主驱动「{drv.get('driver_name') or drv.get('driver_code')}」对不上页上的线"
    else:
        drv_txt = "当天主驱动 —(无行 / 无驱动)"
    listed = [str(x) for x in facts.get("listed") or [] if x]
    parts = [
        f"{UNLINED_REVIEW_TAG}:候选来源 {src_txt}",
        f"当日 {pct_txt}",
        drv_txt,
        f"最近一次说法 {facts.get('last_said') or '—(近 60 个数据日没有)'}",
        "挂名「" + "」「".join(listed[:4]) + "」" if listed else "挂名 —",
    ]
    return " · ".join(parts)


# rule:line.one_stock_one_source
def build_sheet(
    lines: Sequence[Mapping[str, Any]],
    roles: Mapping[str, set[str]],
    evidence: Mapping[str, list[Any]],
    drivers: Mapping[str, Mapping[str, Any]],
    names: Mapping[str, str],
    review: Mapping[str, Mapping[str, Any]] | None = None,
    repeat: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """纯函数:每只票一行 {code, name, roles, home, pending, status, evidence[], driver}.

    `status`:`pending` 待裁 · `ruled` 裁过 · `certain` 确定 · `unlined` 未入线(近 10 日没有任何说法 · 也没有主驱动)。
    `review`(DEC-333 · {码: `unlined_review` 的 facts})给了 ⇒ 候选面里未入线且命中那条规则的改列 `pending`(行上多一个 `review` 键 = 依据;
    归属 `home` 不变)。
    `repeat`(台账 #1250 D · {码: 读数} · `load_repeat_unlined`)给了 ⇒ 前一数据日有归属线、今天原因一字未变、今天没归上
    (无线 · 不是今天裁的个股行情)⇒ 改列 `pending`(行上多一个 `repeat` 键 · 归属 `home` 照 DEC-306 不变)。"""
    from src.fetch.home_line import BASIS_NONE, BASIS_RULED, home_of

    out: list[dict[str, Any]] = []
    for c in sorted(roles):
        evs = list(evidence.get(c) or [])
        h = home_of(lines, evs, drivers.get(c))
        evs_sorted = sorted(
            evs,
            key=lambda e: (
                -e.day.toordinal(),
                e.tier,
                -(e.ts.timestamp() if e.ts is not None else 0.0),
            ),
        )
        why_review: str | None = None
        if h.basis == BASIS_RULED:
            status = "ruled"
        elif h.pending:
            status = "pending"
        elif h.basis == BASIS_NONE and not h.word:
            status = "unlined"
            if review is not None and "face" in roles[c] and c in review:
                facts = dict(review[c])
                if (
                    evs_sorted
                ):  # 窗内有对不上线的说法(快讯 / 公告)⇒ 最近一次说法就是它;没有才用窗外那句
                    facts["last_said"] = evidence_text(evs_sorted[0])
                why_review = unlined_review(lines, facts)
                if why_review is not None:
                    status = "pending"
        else:
            status = "certain"
        why_repeat: str | None = None
        if repeat and c in repeat and h.cluster_key is None and h.basis != BASIS_RULED:
            why_repeat = repeat[c]
            status = "pending"
        d = drivers.get(c) or {}
        pend = " · ".join(x for x in (why_review or h.pending, why_repeat) if x) or None
        out.append(
            {
                "code": c,
                "name": names.get(c, ""),
                "roles": sorted(roles[c]),
                "home": h,
                "home_text": h.text(),
                "cluster_key": h.cluster_key,
                "cluster_id": h.cluster_id,
                "cluster_name": h.cluster_name,
                "basis": h.basis,
                "pending": pend if status == "pending" else None,
                "status": status,
                "evidence": [evidence_text(e) for e in evs_sorted[:EVIDENCE_PRINT]],
                "driver": (str(d.get("driver_name") or "") or None)
                if d.get("has_driver")
                else None,
                **({"review": True} if why_review is not None else {}),
                **({"repeat": True} if why_repeat is not None else {}),
            }
        )
    return out


#: DEC-333 · 候选面每只票最近一行预裁(未作废)的来源与庭日(`face_court_day` 给了 ⇒ 只取那个庭日的行 · 回放 / 测试用)
_SQL_REVIEW_FACE = """
SELECT DISTINCT ON (stock_code) stock_code AS code, update_log->-1->>'court_day' AS court_day,
       update_log->-1->'face_sources' AS src
FROM decisions
WHERE task_id = 'court_prerank' AND source = 'mechanical' AND voided_at IS NULL
  AND decision_date >= %(d)s AND stock_code = ANY(%(codes)s)
  AND (%(cd)s::text IS NULL OR update_log->-1->>'court_day' = %(cd)s::text)
ORDER BY stock_code, decision_date DESC
"""
#: 数据日当日涨幅(%)· 与 `board_movers._SQL_MOVERS` 同一把尺(收盘 ÷ 上一行收盘 − 1 · 不复权)
_SQL_REVIEW_DAY_PCT = """
SELECT q.code, (q.close / p.close - 1) * 100 AS pct FROM daily_quotes q
JOIN LATERAL (SELECT close FROM daily_quotes p WHERE p.code = q.code AND p.trade_date < q.trade_date
              ORDER BY p.trade_date DESC LIMIT 1) p ON true
WHERE q.trade_date = %(d)s AND q.code = ANY(%(codes)s) AND p.close > 0 AND q.close > 0
"""
#: 数据日**那一行**主驱动(只决定交不交人裁 · 不进 `home_of` —— 归属照旧读数据日之前那行)
_SQL_REVIEW_DRIVER_TODAY = """
SELECT DISTINCT ON (code) code, has_driver, driver_code, driver_name, inputs_presence, trade_date
FROM stock_main_driver_daily WHERE code = ANY(%(codes)s) AND trade_date = %(d)s
ORDER BY code, trade_date DESC
"""
#: 窗外最近一次涨停 / 炸板原因(回看窗之前 · 至多 90 个自然日)
_SQL_REVIEW_OLD_REASON = """
SELECT DISTINCT ON (code) code, trade_date, reason FROM limit_list_daily
WHERE code = ANY(%(codes)s) AND limit_status IN ('U', 'Z') AND reason IS NOT NULL AND reason <> ''
  AND trade_date < %(w)s AND trade_date >= %(w)s::date - 90
ORDER BY code, trade_date DESC
"""
_SQL_REVIEW_OLD_RULING = """
SELECT DISTINCT ON (code) code, trade_date, cluster_name, cluster_key, is_none, source_task FROM stock_line_ruling
WHERE code = ANY(%(codes)s) AND trade_date < %(w)s AND trade_date >= %(w)s::date - 90
ORDER BY code, trade_date DESC, created_at DESC
"""


def review_face(rows: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """{码: 预裁来源}(纯函数):每码最近一行里**庭日最新**的那批才算当晚候选面 —— 20:08 建包时今夜预裁还没跑,读到的是昨夜那批;
    23:35 研判场前重建时今夜那批已落 ⇒ 只认今夜的(昨夜在、今夜不在的票不算候选面)."""
    days = [str(r.get("court_day") or "") for r in rows if r.get("court_day")]
    if not days:
        return {}
    top = max(days)
    out: dict[str, list[str]] = {}
    for r in rows:
        if str(r.get("court_day") or "") != top:
            continue
        src = r.get("src") or []
        out[str(r["code"])] = [str(s) for s in src] if isinstance(src, list) else []
    return out


def load_review_facts(
    cur: Any,
    d: date_type,
    codes: Iterable[str],
    page: Sequence[Mapping[str, Any]],
    *,
    face_court_day: date_type | None = None,
) -> dict[str, dict[str, Any]]:
    """DEC-333 · 候选面票的 `unlined_review` facts(读库 · 读失败照抛由调用方处置)· 只回当晚候选面里的票(预裁行在)."""
    from src.fetch.home_line import _SQL_WINDOW_START, HOME_EVIDENCE_LOOKBACK_TD, _fetch, row_codes

    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    face = review_face(
        _fetch(
            cur,
            _SQL_REVIEW_FACE,
            {"d": d, "codes": cs, "cd": face_court_day.isoformat() if face_court_day else None},
        )
    )
    fc = sorted(face)
    if not fc:
        return {}
    pct = {
        str(r["code"]): float(r["pct"])
        for r in _fetch(cur, _SQL_REVIEW_DAY_PCT, {"d": d, "codes": fc})
        if r.get("pct") is not None
    }
    drv = {str(r["code"]): r for r in _fetch(cur, _SQL_REVIEW_DRIVER_TODAY, {"d": d, "codes": fc})}
    w_rows = _fetch(cur, _SQL_WINDOW_START, {"d": d, "n": HOME_EVIDENCE_LOOKBACK_TD})
    w = (w_rows[0] if w_rows else {}).get("w") or d
    old: dict[str, tuple[date_type, str]] = {}
    for r in _fetch(cur, _SQL_REVIEW_OLD_REASON, {"w": w, "codes": fc}):
        old[str(r["code"])] = (
            r["trade_date"],
            f"〔原因 {r['trade_date'].strftime('%m-%d')} · 过窗〕{str(r['reason'])[:40]}",
        )
    from src.fetch.home_line import _has_ruling_table

    if _has_ruling_table(cur):
        for r in _fetch(cur, _SQL_REVIEW_OLD_RULING, {"w": w, "codes": fc}):
            c = str(r["code"])
            if c in old and old[c][0] >= r["trade_date"]:
                continue
            what = (
                "个股行情"
                if r.get("is_none")
                else f"「{r.get('cluster_name') or r.get('cluster_key')}」"
            )
            old[c] = (r["trade_date"], f"〔裁定 {r['trade_date'].strftime('%m-%d')} · 过窗〕{what}")
    listed: dict[str, list[str]] = {}
    for p in sorted(page, key=lambda x: int(x.get("rank") or 10**6)):
        nm = str(p.get("cluster_name") or p.get("cluster_key") or "")
        for c in row_codes(p):
            if c in face and nm and nm not in listed.setdefault(c, []):
                listed[c].append(nm)
    return {
        c: {
            "face_sources": face[c],
            "day_pct": pct.get(c),
            "driver_today": drv.get(c),
            "last_said": old[c][1] if c in old else None,
            "listed": listed.get(c, []),
        }
        for c in fc
    }


def load_sheet(
    cur: Any,
    d: date_type,
    rows: Sequence[Mapping[str, Any]],
    *,
    extra: Iterable[str] = (),
    notes: list[str] | None = None,
) -> list[dict[str, Any]]:
    """读库版(数据日 `d` · `rows` = 那天主线页行):范围 → 说法 / 主驱动 / 名字 → `build_sheet`.

    DEC-333 · 候选面票另读 `load_review_facts`(保存点隔离 · 读失败 ⇒ 这一类照旧按未入线 · 原因写进 `notes` 由页面如实印)."""
    from src.fetch.home_line import _fetch, _savepoint, line_rows, load_drivers, load_evidence

    roles: dict[str, set[str]] = {c: set(v) for c, v in page_codes(rows).items()}
    for r in _fetch(cur, _SQL_SCOPE, {"d": d}):
        roles.setdefault(str(r["code"]), set()).add(str(r["role"]))
    for c in extra:
        roles.setdefault(str(c), set()).add("face")
    # 台账 #1250 D:前一数据日有线、今天原因一字未变的票一并进总表(今天没归上 ⇒ 待裁 · `build_sheet`)
    repeat: dict[str, str] = {}
    try:
        with _savepoint(cur):
            repeat = load_repeat_unlined(cur, d)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 这一类本次不进待裁(如实印 · 不拖垮归属页)
        why = (
            f"昨日有线 · 今日原因未变的票读数失败 ⇒ 本次不另列待裁 · {type(e).__name__}: {e!s:.100}"
        )
        logger.warning(f"line_attribution · {why}")
        if notes is not None:
            notes.append(why)
    for c in repeat:
        roles.setdefault(c, set()).add("repeat")
    cs = sorted(roles)
    names = {
        str(r["code"]): str(r["name"] or "")
        for r in _fetch(cur, "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": cs})
    }
    review: dict[str, dict[str, Any]] | None = None
    try:
        with _savepoint(cur):
            review = load_review_facts(cur, d, [c for c in cs if "face" in roles[c]], rows)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 这一类照旧未入线(如实印 · 不拖垮归属页)
        why = f"候选面未入线改列待裁(DEC-333)读数失败 ⇒ 这一类本次照旧按未入线 · {type(e).__name__}: {e!s:.100}"
        logger.warning(f"line_attribution · {why}")
        if notes is not None:
            notes.append(why)
    return build_sheet(
        line_rows(cur, rows, d),
        roles,
        load_evidence(cur, cs, d),
        load_drivers(cur, cs, d),
        names,
        review,
        repeat,
    )


def summary_counts(sheet: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    out = {"pending": 0, "ruled": 0, "certain": 0, "unlined": 0}
    for r in sheet:
        out[str(r["status"])] = out.get(str(r["status"]), 0) + 1
    return out


#: 候选面来源里的研究源(方向内点火榜 / 研究选票回踩窗 / 研判场建议)—— 周会「候选面未入线占比」分两行念用(DEC-333)
RESEARCH_FACE_SOURCES = frozenset({"board", "pullback_window", "suggest_ft"})
#: 周会那张表念几个庭日
FACE_SHARE_DAYS = 7

_SQL_FACE_SHARE = """
SELECT ul->>'court_day' AS court_day, ul->>'data_date' AS data_date, ul->'readings'->>'home' AS home,
       ul->'face_sources' AS src
FROM (SELECT x.update_log->-1 AS ul FROM decisions x
      WHERE x.task_id = 'court_prerank' AND x.source = 'mechanical' AND x.voided_at IS NULL
        AND x.decision_date >= %(t0)s AND x.decision_date < %(t1)s) y
WHERE ul->>'court_day' IS NOT NULL
"""


def face_group(src: Iterable[Any]) -> str:
    """一只候选票归哪一组(纯函数):`market` 市场源(主线页成员 / 龙头留席 / 大涨不封板 · 与 `UNLINED_REVIEW_SOURCES` 同一组)·
    `research` 研究源(方向内点火榜 / 回踩窗 / 研判场建议)· `other` 其它(两类都不沾 · 如冒头线前排)."""
    s = {str(x) for x in src or []}
    if s & UNLINED_REVIEW_SOURCES:
        return "market"
    if s & RESEARCH_FACE_SOURCES:
        return "research"
    return "other"


def face_unlined_share(
    rows: Sequence[Mapping[str, Any]], n_days: int = FACE_SHARE_DAYS
) -> list[dict[str, Any]]:
    """周会「候选面未入线占比」(纯函数 · DEC-333 · 铁律 51 量真候选面):每庭日最后一班预裁行(未作废)按来源分组数未入线 / 无线.

    `rows` = 预裁行 {court_day, data_date, home(预裁行印的所属线), src(face_sources)};返近 `n_days` 个庭日(新 → 旧)
    {court_day, data_date, n, unlined, noline, groups: {market|research|other: [未入线, 候选]},
    market_ruled: [当夜裁成某条线, 当夜裁成个股行情]}(市场源里所属线印「…裁定 @数据日」的 —— 研判场当夜裁的去向读数 ·
    含这一类以外的待裁 · 只作读数)。"""
    by: dict[str, dict[str, Any]] = {}
    for r in rows:
        cd = str(r.get("court_day") or "")
        if not cd:
            continue
        dd = str(r.get("data_date") or "")
        e = by.setdefault(
            cd,
            {
                "court_day": cd,
                "data_date": dd,
                "n": 0,
                "unlined": 0,
                "noline": 0,
                "groups": {"market": [0, 0], "research": [0, 0], "other": [0, 0]},
                "market_ruled": [0, 0],
            },
        )
        home = str(r.get("home") or "")
        grp = face_group(r.get("src") or [])
        g = e["groups"][grp]
        e["n"] += 1
        g[1] += 1
        if home.startswith("未入线"):
            e["unlined"] += 1
            g[0] += 1
        elif home.startswith("无线"):
            e["noline"] += 1
        if grp == "market" and dd and "裁定" in home and f"@{dd}" in home:
            e["market_ruled"][1 if home.startswith("无线") else 0] += 1
    return [by[k] for k in sorted(by, reverse=True)[:n_days]]


def render_face_share(share: Sequence[Mapping[str, Any]]) -> list[str]:
    """归属页附表(纯函数):候选面未入线占比 · 市场源 / 研究源两行念(周会读这张 · 不读归属页全表比例)."""
    if not share:
        return ["### 候选面未入线占比:近期没有预裁行(未建)", ""]

    def cell(g: Sequence[int]) -> str:
        return f"{g[0]} / {g[1]}({g[0] / g[1]:.0%})" if g[1] else "0 / 0"

    out = [
        f"### 候选面未入线占比(近 {len(share)} 个庭日 · 每庭日最后一班预裁行 · 未作废 · DEC-333 · 周会念这张)",
        "",
        "读法:分母 = 当晚候选面(不是归属页全表 —— 全表还含研究关键票 / 主线页成员 / 龙头);研究源的未入线是设计内的「市场还没在交易它」;"
        "市场源未入线里命中 DEC-333 那条的已改列待裁,研判场裁过的预裁重跑后不再算未入线 ⇒ 这一行念的是裁完还剩多少;"
        "「市场源当夜裁定」= 市场源里所属线印「研判场 / 作战台裁定 @数据日」的,裁成某条线 / 个股行情各几只(含别的待裁类 · 只作读数)。",
        "",
        "| 庭日 | 数据日 | 市场源(主线页成员 / 龙头留席 / 大涨不封板)未入线 / 候选 | 研究源(点火榜 / 回踩窗 / 研判场建议)未入线 / 候选 | 其它源 | 合计未入线 | (另)无线 | 市场源当夜裁定:线 / 个股行情 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for e in share:
        gs = e["groups"]
        tot = f"{e['unlined']} / {e['n']}({e['unlined'] / e['n']:.0%})" if e["n"] else "0 / 0"
        mr = e.get("market_ruled") or [0, 0]
        out.append(
            f"| {e['court_day']} | {e['data_date']} | {cell(gs['market'])} | {cell(gs['research'])} | "
            f"{cell(gs['other'])} | {tot} | {e['noline']} | {mr[0]} / {mr[1]} |"
        )
    out.append("")
    return out


def render_sheet(
    d: date_type, sheet: Sequence[Mapping[str, Any]], notes: Sequence[str] = ()
) -> list[str]:
    """证据包「🧭 归属页」(纯函数)."""
    n = summary_counts(sheet)
    n_review = sum(1 for r in sheet if r.get("review"))
    n_repeat = sum(1 for r in sheet if r.get("repeat"))
    out = [
        f"## 🧭 归属页(一票一源 · DEC-306 · 数据日 {d.isoformat()} · 机械产 · 市场主线席第 7 格逐只裁待裁)",
        "",
        "读法:每只票只归**一条**线 = 市场把它当什么标的交易。机器按落库说法认(模型裁定 > 涨停原因 > 板块异动快讯(自家快讯 / 公告只作旁证 · 单独不定线 · DEC-310) · "
        "最新一场的说法定线 · 都没有再看主驱动),拿不准的列在「待裁」。裁定写 `record_line_ruling(trade_date=数据日, code, "
        "cluster_id | cluster_key | none=true, evidence=[带来源标], falsifier)`;线只能从页上的线 / 强概念里选。"
        f"待裁原因以「{UNLINED_REVIEW_TAG}」打头的,是候选面里机器未入线、但市场已在交易的票(DEC-333 · 机器暂认照旧「未入线」):"
        "裁某条线 / 个股行情(`none=true`)/ 认不出写缺什么。"
        f"待裁原因含「{REPEAT_UNLINED_TAG}」的,是昨日有线、今天涨停原因一字未变、今天这一场对不上任何线的票(台账 #1250 · 归属照旧无线):"
        "昨天那条线还在交易它就裁回去,不是就裁个股行情;白天执行官看到归错可当场 `record_line_ruling`。",
        f"- 待裁 **{n['pending']}**(其中候选面未入线改列 {n_review} · 昨日有线今日原因未变 {n_repeat})· 裁过 {n['ruled']} · 确定 {n['certain']} · 未入线 {n['unlined']}(近 10 日没有任何说法 · 市场还没在交易它)",
        *[f"- ⚠️ {x}" for x in notes],
        "",
    ]
    pend = [r for r in sheet if r["status"] == "pending"]
    if pend:
        out += [
            "### 待裁(逐只必答:归哪条线 / 个股行情 / 认不出写缺什么)",
            "",
            "| 票 | 角色 | 机器暂认 | 为什么待裁 | 说法(新 → 旧) |",
            "|---|---|---|---|---|",
        ]
        for r in pend:
            ev = " ‖ ".join(r["evidence"]) or "—"
            if r.get("driver"):
                ev += f" ‖ 〔主驱动〕{r['driver']}"
            cid = (
                f" · 簇 id {r['cluster_id']}"
                if r.get("cluster_id")
                else (f" · {r['cluster_key']}" if r.get("cluster_key") else "")
            )
            out.append(
                f"| {r['code']} {r['name']} | {'/'.join(_ROLE_CN.get(x, x) for x in r['roles'])} | "
                f"{r['home_text']}{cid} | {r['pending']} | {ev} |"
            )
        out.append("")
    by_line: dict[str, list[str]] = {}
    for r in sheet:
        if r["status"] in ("certain", "ruled") and r.get("cluster_key"):
            key = f"「{r['cluster_name'] or r['cluster_key']}」" + (
                f"(簇 id {r['cluster_id']})" if r.get("cluster_id") else "(强概念)"
            )
            tag = "裁" if r["status"] == "ruled" else ""
            by_line.setdefault(key, []).append(f"{r['code']}{r['name']}{tag}")
    if by_line:
        out.append("### 确定 / 裁过(按线 · 看着不对也可以改裁)")
        out.append("")
        for k, v in sorted(by_line.items(), key=lambda x: -len(x[1])):
            out.append(f"- {k} {len(v)} 只:{' · '.join(v[:30])}{' …' if len(v) > 30 else ''}")
        out.append("")
    nones = [
        f"{r['code']}{r['name']}"
        for r in sheet
        if r["status"] in ("certain", "ruled") and not r.get("cluster_key")
    ]
    if nones:
        out += [f"- 个股行情(不归任何线){len(nones)} 只:{' · '.join(nones[:40])}", ""]
    return out


def render_attribution_page(t: date_type) -> list[str]:
    """证据包入口(自开连接 · 失败照抛由调用方印「渲染失败」)· 数据日 = ≤ t 最近一个主线页日."""
    from psycopg.rows import dict_row

    from src.db.pool import db_session

    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %(t)s",
            {"t": t},
        )
        r = cur.fetchone()
        d = (r or {}).get("d")
        if d is None:
            return ["## 🧭 归属页:主线页无 ≤ 本包日的行 · 未建", ""]
        cur.execute("SELECT * FROM market_mainline_daily WHERE trade_date = %(d)s", {"d": d})
        rows = [dict(x) for x in cur.fetchall()]
        notes: list[str] = []
        sheet = load_sheet(cur, d, rows, notes=notes)
        try:
            from src.fetch.home_line import _fetch, _savepoint

            with _savepoint(cur):
                share = face_unlined_share(
                    _fetch(
                        cur,
                        _SQL_FACE_SHARE,
                        {"t0": t - timedelta(days=21), "t1": t + timedelta(days=2)},
                    )
                )
            tail = render_face_share(share)
        except Exception as e:  # noqa: BLE001 · 附表读不到只少这一张(如实印)
            tail = [f"### 候选面未入线占比:读取失败 · {type(e).__name__}: {e!s:.100}", ""]
    return render_sheet(d, sheet, notes) + tail


__all__ = [
    "EVIDENCE_PRINT",
    "FACE_SHARE_DAYS",
    "PAGE_TOP_N",
    "RESEARCH_FACE_SOURCES",
    "UNLINED_REVIEW_MIN_DAY_PCT",
    "UNLINED_REVIEW_SOURCES",
    "UNLINED_REVIEW_TAG",
    "RULING_VERDICTS",
    "build_sheet",
    "evidence_text",
    "face_group",
    "face_unlined_share",
    "load_review_facts",
    "load_sheet",
    "page_codes",
    "query_ruling_review",
    "query_sheet",
    "render_attribution_page",
    "render_face_share",
    "render_sheet",
    "review_face",
    "ruling_review",
    "ruling_verdict",
    "summary_counts",
    "unlined_review",
]


def query_sheet(
    *,
    trade_date: date_type | None = None,
    codes: Iterable[str] | None = None,
    only_pending: bool = False,
) -> dict[str, Any]:
    """MCP 读口(`query_line_attribution`):数据日(缺 ⇒ 最新主线页日)的归属总表 · `codes` 给了 ⇒ 只这些票(不在总表范围的也现算)."""
    from psycopg.rows import dict_row

    from src.db.pool import db_session

    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        if trade_date is None:
            cur.execute("SELECT max(trade_date) AS d FROM market_mainline_daily")
        else:
            cur.execute(
                "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %(t)s",
                {"t": trade_date},
            )
        d = (cur.fetchone() or {}).get("d")
        if d is None:
            return {"data_day": None, "counts": {}, "rows": [], "note": "主线页无行"}
        cur.execute("SELECT * FROM market_mainline_daily WHERE trade_date = %(d)s", {"d": d})
        rows = [dict(x) for x in cur.fetchall()]
        want = {str(c) for c in codes or [] if c}
        notes: list[str] = []
        sheet = load_sheet(cur, d, rows, extra=want, notes=notes)
    if want:
        sheet = [r for r in sheet if r["code"] in want]
    counts = summary_counts(sheet)
    n_review = sum(1 for r in sheet if r.get("review"))
    if only_pending:
        sheet = [r for r in sheet if r["status"] == "pending"]
    return {
        "data_day": d.isoformat(),
        "counts": counts,
        # DEC-333 · 待裁里「候选面未入线改列」的那一类有几只(行上 `review: true` · 待裁原因以 UNLINED_REVIEW_TAG 打头)
        "pending_review": n_review,
        **({"notes": notes} if notes else {}),
        "rows": [{k: v for k, v in r.items() if k != "home"} for r in sheet],
    }


# ══ 台账 #1136 ④ · 归属裁定「被下一场说法推翻」正式读口(2026-11-11)══════════════════════════════════════════
#
# 周会 spec 的读数「被下一场说法推翻 k(下一场涨停原因 / 快讯落在别的线)」此前没有读口,周会用 adhoc 按**题材名**比 ——
# 近义题材名(同一条线的并入名 / 别名)被代理计成推翻(11-08 周会 28/38)。判据不可操作。
# 正式口径(本读口 · 0-LLM · 只读):
# - 下一场 = 裁定数据日之后**第一个主线页日**;下一场说法 = 那一天的涨停原因(档 0)与板块异动快讯(档 1)——
#   自家消息 / 公告不定线(DEC-310)、裁定本身不算说法。
# - 下一场说法按**同一把尺**(`home_line.home_of` · 那一天的线)认到一条线;与裁到的线比**线身份**
#   (簇 id 跨日不变 · DEC-307;没有簇 id 的强概念比簇码)—— 近义名并在同一条线里的不算推翻。
# - 五态:`held` 同线 · `overturned` 落在别的线(裁「个股行情」而下一场落在某条线也算)· `off_line` 有说法但不在任何线上 ·
#   `no_statement` 下一场没有说法 · `no_next` 还没有下一场。推翻率 = overturned ÷(held + overturned + off_line)。
RULING_VERDICTS = ("held", "overturned", "off_line", "no_statement", "no_next")

_SQL_RULINGS = """
SELECT trade_date, code, source_task, cluster_key, cluster_id, cluster_name, is_none, prev_cluster_key, created_at
FROM stock_line_ruling
WHERE trade_date BETWEEN %(a)s AND %(b)s
ORDER BY trade_date, code, source_task
"""
_SQL_PAGE_DAYS = (
    "SELECT DISTINCT trade_date AS d FROM market_mainline_daily WHERE trade_date > %(a)s ORDER BY 1"
)


def ruling_verdict(ruled: Mapping[str, Any], next_home: Any, has_statement: bool) -> str:
    """一条裁定 × 下一场说法认到的线 ⇒ 五态之一(纯函数 · `next_home` = `home_line.Home` 或 None = 还没有下一场)."""
    if next_home is None:
        return "no_next"
    if not has_statement:
        return "no_statement"
    nk = getattr(next_home, "cluster_key", None)
    if ruled.get("is_none"):
        return "overturned" if nk else "held"
    if not nk:
        return "off_line"
    rid, nid = ruled.get("cluster_id"), getattr(next_home, "cluster_id", None)
    if rid is not None and nid is not None:
        return "held" if int(rid) == int(nid) else "overturned"
    return "held" if str(ruled.get("cluster_key")) == str(nk) else "overturned"


def ruling_review(cur: Any, since: date_type, until: date_type) -> dict[str, Any]:
    """读库版:[since, until] 的全部裁定 ⇒ 逐条五态 + 计数(裁 n · 改了机器 m · 个股行情 x · 推翻 k …)."""
    from src.fetch.home_line import (
        NONE_HOME,
        TIER_FLASH,
        TIER_REASON,
        _fetch,
        _has_ruling_table,
        home_of,
        line_rows,
        load_evidence,
    )

    if not _has_ruling_table(cur):
        return {
            "since": since.isoformat(),
            "until": until.isoformat(),
            "counts": {},
            "rows": [],
            "note": "stock_line_ruling 表不在(迁移 0316 前)",
        }
    rulings = _fetch(cur, _SQL_RULINGS, {"a": since, "b": until})
    page_days = [r["d"] for r in _fetch(cur, _SQL_PAGE_DAYS, {"a": since})]

    def _next(d: date_type) -> date_type | None:
        return next((x for x in page_days if x > d), None)

    by_next: dict[date_type, list[dict[str, Any]]] = {}
    out_rows: list[dict[str, Any]] = []
    for r in rulings:
        nd = _next(r["trade_date"])
        row = {
            "trade_date": r["trade_date"].isoformat(),
            "code": str(r["code"]),
            "source_task": r.get("source_task"),
            "ruled": "个股行情"
            if r.get("is_none")
            else (r.get("cluster_name") or r.get("cluster_key")),
            "ruled_cluster_id": r.get("cluster_id"),
            "changed_machine": (r.get("prev_cluster_key") or None)
            != (r.get("cluster_key") or None),
            "is_none": bool(r.get("is_none")),
            "next_day": nd.isoformat() if nd else None,
            "_r": r,
        }
        out_rows.append(row)
        if nd is not None:
            by_next.setdefault(nd, []).append(row)
    for nd, rows in by_next.items():
        page = _fetch(
            cur, "SELECT * FROM market_mainline_daily WHERE trade_date = %(d)s", {"d": nd}
        )
        lines = line_rows(cur, page, nd)
        evid = load_evidence(cur, sorted({x["code"] for x in rows}), nd)
        for x in rows:
            evs = [
                e
                for e in evid.get(x["code"]) or []
                if e.day == nd and e.tier in (TIER_REASON, TIER_FLASH)
            ]
            h = home_of(lines, evs) if evs else NONE_HOME
            x["next_line"] = (h.cluster_name or h.cluster_key) if h.cluster_key else None
            x["next_cluster_id"] = h.cluster_id
            x["next_evidence"] = [evidence_text(e) for e in evs[:EVIDENCE_PRINT]]
            x["verdict"] = ruling_verdict(x["_r"], h, bool(evs))
    counts: dict[str, int] = {"ruled": len(out_rows), "changed_machine": 0, "stock_only": 0}
    for v in RULING_VERDICTS:
        counts[v] = 0
    for x in out_rows:
        x.setdefault("verdict", "no_next")
        x.pop("_r", None)
        counts[x["verdict"]] += 1
        counts["changed_machine"] += int(bool(x["changed_machine"]))
        counts["stock_only"] += int(x["is_none"])
    judged = counts["held"] + counts["overturned"] + counts["off_line"]
    return {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "counts": counts,
        "overturn_rate": round(counts["overturned"] / judged, 3) if judged else None,
        "rows": out_rows,
        "note": (
            "推翻 = 下一场(裁定日后第一个主线页日)的涨停原因 / 板块异动快讯按同一把尺认到**另一条线**(比簇 id · 无簇 id 比簇码 ·"
            " 近义名并在同一条线里不算)· 推翻率分母 = held + overturned + off_line(没有说法 / 还没有下一场的不进分母)"
        ),
    }


def query_ruling_review(*, days_back: int = 7, until: date_type | None = None) -> dict[str, Any]:
    """MCP 读口(`query_line_attribution(ruling_review_days=…)`)· 近 `days_back` 个自然日的裁定复核."""
    from datetime import timedelta

    from psycopg.rows import dict_row

    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    b = until or today_cn()
    a = b - timedelta(days=max(1, min(int(days_back), 60)))
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        return ruling_review(cur, a, b)
