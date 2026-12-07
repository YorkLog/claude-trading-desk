"""盘中放量候选 · 信息卡(T1 · 0-LLM · DEC-229 ④ · `#666` 口径版 · 2026-09-16)

## 它治的病(用户 2026-09-16:(略))

点火(首板 / 放量突破 / 催化 / 锚位到价)此前全部按**日线**在收盘后判 ⇒ 点火日 D 最早 D+1 09:26 才有腿。
盘中 0-LLM 只有价格腿(`trigger_scan`)、±5% 异动卡、涨停潮 / 梯队事件 —— 「今天的成交额已经放到什么程度」
这一件没有。本 job 每 5 分钟对**方向内 key_stocks ∪ 当日候选面 ∪ 在途买腿 ∪ 持仓**取 iFinD 实时行情(DEC-230),
按 **用户的口径**(`src/analytics/volume_surge.py` · 单一算式)判「当日累计成交额 ÷ 前 20 日日均 ≥ 阈值」,
命中即推一张信息卡并落 `intraday_analysis(task_id='volume_surge_watch')`。

## 判据(改口径只改 `src/analytics/volume_surge.py`,这里不写数字)

- 分子 = iFinD 实时行情的当日累计成交额(`amount_wan` · `ths_rq amount` ÷ 1e4 · 万元 · DEC-230);分母 = `daily_quotes` 前 20 日全天日均成交额(每日一算)。
- 阈值按时段:早盘(≤11:30)≥ `SURGE_RATIO_MORNING` / 午后 ≥ `SURGE_RATIO_AFTERNOON`(午后阈值更高,
  因为「一上午就超日均」才对应「全天翻倍预期」,午后超日均是常态)。
- **前提分桶**(箱底 / 底部宽幅 / 中位 / 高位)按昨日为止的日线算,**印在每一行**,箱底排最前 —— 用户的判据是
  「底部箱体 + 放量」,不是「放量」;但信息卡**只印不拦**(截掉一只票的代价[漏]大于多印一行[噪]),非箱底行照印带桶名。

## 回测说了什么(`docs/audits/evidence/2026-09-16-volume-surge-backtest-cum-amount.md` · 卡面必印)

- 「全天翻倍」这半句成立:早盘累计 ≥1.0× ⇒ 全天 ≥2× 兑现 52%,≥1.5× ⇒ 95%。
- 「明确拉升信号」这半句**不成立**:不分前提时,各时段各阈值的 T+1 / T+5 / T+10 都**低于**同票无条件基线;
  **箱底**前提下 T+1 与基线持平(49%),T+5 / T+10 略优于同桶基线(T+10 中位 +0.95% vs +0.44% · 胜率 54% vs 53%);
  底部宽幅 / 中位 / 高位三桶全部低于或等于基线;当日剩余(事件价 → 收盘)各桶均负。
- ⇒ 本卡是「这只票今天有人在动、量已经放到 X 倍」的**事实通报**,不是买入理由;买不买在作战台裁或当晚裁决庭裁。

## 边界(红线 8 · 哲学 1 · 3)

- 不武装腿、不下单、不产判断。「到量价」执行腿(T2)是庭夜里预裁的 `breakout_entry`,与本卡是两条线。
- 追高与红旗**只印不拦**(DEC-210 E-4 同款):`🔴追高`(pre5 > 15 / pre20 > 30)与 `🚩红旗 hard` 印在行里。
- 09:35 前累计额被竞价主导,本 job 09:35 起才扫;10:00 前命中单独标「早盘」(回测:≤10:00 的箱底事件当日剩余胜率 38% · 最差桶)。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.analytics.volume_surge import (
    BOX_BUCKETS,
    SURGE_RATIO_AFTERNOON,
    SURGE_RATIO_MORNING,
    T_MORNING,
    is_surge,
    load_surge_contexts,
    surge_threshold,
)
from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.db.pool import db_session

logger = get_logger("rule_engine")

TASK_ID = "volume_surge_watch"
#: 卡面必印的历史赔率(回测件同一份数 · 改回测件同批改这里 · 单测钉住关键数字)
BACKTEST_ODDS_LINE = (
    "历史赔率(2026-09-16 回测 · 465 只观察集 · 一上午累计 ≥1.0× 前 20 日日均 · 可买事件 · 中位 / 胜率):"
    "**箱底** n=1,588 · T+1 −0.03% / 49% · T+5 +0.44% / 52% · T+10 +0.95% / 54%(同桶无条件 T+10 +0.44% / 53%);"
    "**底部宽幅** T+10 −0.42% / 48% · **中位** −0.58% / 48% · **高位** −1.58% / 45%;当日剩余各桶均负(45~47%)。"
    "全天≥2× 兑现率:早盘 ≥1.0× ⇒ 52% · ≥1.5× ⇒ 95% ⇒ **「全天翻倍」成立,「明确拉升」不成立;放量本身无 T+1 edge,箱底前提下 T+10 略优于同桶基线**"
)
SCAN_FROM = time(9, 35)
SCAN_TO = time(14, 55)
EARLY_UNTIL = time(10, 0)
_BOX_ORDER = {b: i for i, b in enumerate(BOX_BUCKETS)}

_SQL_UNIVERSE = """
SELECT 'dir' AS kind, e->>'code' AS code, ad.direction_key AS label
  FROM active_directions ad, jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) e
 WHERE ad.status = 'active' AND COALESCE(e->>'code', '') <> ''
UNION ALL
SELECT 'f0', code, NULL FROM shortlist_daily WHERE trade_date = %(d)s
UNION ALL
SELECT 'leg', code, NULL FROM trigger_ledger
 WHERE status IN ('armed', 'pending_arm') AND arm_side = 'buy'
UNION ALL
SELECT 'held', code, NULL FROM holdings WHERE closed_at IS NULL
"""


def format_hit_line(h: dict[str, Any]) -> str:
    """一行卡面(单测):码 名 · 累计额 = 日均 ×比值 · 涨幅 · 现价 · 前提桶 · 距点火 · pre5/pre20 · 归属 · 标记."""
    marks = []
    if h.get("chase"):
        marks.append("🔴追高")
    if h.get("redflag_hard"):
        marks.append("🚩红旗hard")
    if h.get("early"):
        marks.append("早盘")
    ig = h.get("dist_td")
    ig_txt = f"距点火 {ig}td({h.get('ignition_source') or '?'})" if ig is not None else "60日无点火"
    p5, p20 = h.get("pre5_pct"), h.get("pre20_pct")
    pre = (
        f"pre5 {p5:+.1f}% / pre20 {p20:+.1f}%"
        if isinstance(p5, (int, float)) and isinstance(p20, (int, float))
        else "pre5/20 未算"
    )
    where = " / ".join(h.get("tags") or []) or "—"
    amt = h.get("cum_amount_yi")
    avg = h.get("avg20_amount_yi")
    vol = (
        f"累计 {amt:.2f} 亿 = 前20日日均 {avg:.2f} 亿 × {float(h.get('cum_amt_ratio') or 0):.2f}"
        if isinstance(amt, (int, float)) and isinstance(avg, (int, float))
        else f"累计 ÷ 日均 = {float(h.get('cum_amt_ratio') or 0):.2f}"
    )
    # 2026-09-18 · 并印「vs 昨日」倍数(只是读数:回测以前一日为分母无 edge,判据分母仍是 20 日)
    pr = h.get("prev_amt_ratio")
    if isinstance(pr, (int, float)):
        vol += f"(vs昨日 ×{float(pr):.2f})"
    return (
        f"- {h.get('code')} {h.get('name') or ''} · {vol} · "
        f"{float(h.get('change_pct') or 0):+.1f}% · 现价 {h.get('price')} · 【{h.get('box') or '未算'}】 · {ig_txt} · {pre} · {where}"
        + (f" · {' '.join(marks)}" if marks else "")
    )


def _universe(conn: Any, d: date_type) -> dict[str, list[str]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_UNIVERSE, {"d": d})
        out: dict[str, list[str]] = {}
        for r in cur.fetchall():
            code = str(r["code"])
            tag = f"{r['kind']}:{r['label']}" if r.get("label") else str(r["kind"])
            out.setdefault(code, [])
            if tag not in out[code]:
                out[code].append(tag)
    return out


def _quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    from src.scheduler.trigger_scan_job import _fetch_quote_fields

    return _fetch_quote_fields(codes)


def _already_reported(conn: Any, d: date_type) -> set[str]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT data_layer FROM intraday_analysis WHERE task_id = %s AND date = %s",
            (TASK_ID, d),
        )
        seen: set[str] = set()
        for r in cur.fetchall():
            for h in (r.get("data_layer") or {}).get("hits") or []:
                if h.get("code"):
                    seen.add(str(h["code"]))
    return seen


# rule:chase.must_answer
# rule:redflag.hard_no_bet
def _enrich(conn: Any, hits: list[dict[str, Any]], d: date_type) -> None:
    """点火 / 追高 / 红旗 / 真名 —— 全部只印不拦(失败只少一列,不阻断卡)."""
    codes = [h["code"] for h in hits]
    try:
        from src.fetch.telegraph_roles import load_names

        names = load_names(conn, codes)
        for h in hits:
            h["name"] = names.get(h["code"])
    except Exception as e:  # noqa: BLE001
        logger.warning(f"volume_surge_watch · 取名失败 · {e!s:.100}")
    try:
        from src.db.ignition import (
            CHASE_HOT,
            board_limit_pct_from_code,
            chase_level,
            load_entry_contexts,
        )

        prev = _prev_trading_day(conn, d)
        if prev is None:
            raise RuntimeError("trade_calendar 读不出上一交易日")
        ctxs = load_entry_contexts(conn, [(c, prev) for c in codes])
        for h in hits:
            ctx = ctxs.get((h["code"], prev))
            if ctx is None:
                continue
            h["pre5_pct"] = ctx.pre5_pct
            h["pre20_pct"] = ctx.pre20_pct
            h["dist_td"] = ctx.ignition.dist_td
            h["ignition_source"] = ctx.ignition.source
            # 2026-09-23 · 追高按该票板幅查表(20 板 +19 / +42 · 30 板 +25 / +45),不再拿主板常量硬比
            h["chase"] = (
                chase_level(
                    pre5_pct=ctx.pre5_pct,
                    pre20_pct=ctx.pre20_pct,
                    price_vs_ignition_pct=None,
                    limit_pct=board_limit_pct_from_code(str(h["code"]), str(h.get("name") or "")),
                )[0]
                == CHASE_HOT
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"volume_surge_watch · 点火/追高读数失败(只少一列)· {e!s:.120}")
    try:
        from src.db.redflag_gate import read_redflags_bulk, redflag_verdict

        ro = read_redflags_bulk(conn, codes, today=d)
        for h in hits:
            r = ro.get(h["code"])
            if r is not None:
                h["redflag_hard"] = redflag_verdict(r).code == "hard_flag"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"volume_surge_watch · 红旗读数失败(只少一列)· {e!s:.120}")


def _prev_trading_day(conn: Any, d: date_type) -> date_type | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date < %s",
            (d,),
        )
        row = cur.fetchone()
    return row["d"] if row and row.get("d") else None


#: 卡面每次最多印几只(其余走 `query_intraday`)
CARD_MAX_HITS = 20


def render_surge_lines(hits_new: list[dict[str, Any]]) -> list[str]:
    """卡面段(纯函数 · DEC-245 D8.1 起由「盘中事实卡」宿主与本模块独立卡共用)."""
    return [format_hit_line(h) for h in hits_new[:CARD_MAX_HITS]] + (
        [f"(还有 {len(hits_new) - CARD_MAX_HITS} 只 · 见 `query_intraday(task_id='{TASK_ID}')`)"]
        if len(hits_new) > CARD_MAX_HITS
        else []
    )


def _push_card(hits_new: list[dict[str, Any]], total_today: int, now: datetime) -> str:
    from src.feishu.alerts import _safe_send
    from src.feishu.cards import CardPayload

    hhmm = now.strftime("%H:%M")
    thr = surge_threshold(now.time())
    payload = CardPayload(
        template="A",
        urgency="normal",
        title=f"📈 盘中放量候选 · {hhmm} · 新 {len(hits_new)} 只(今日累计 {total_today})",
        info_lines=render_surge_lines(hits_new),
        guidance=[
            f"1. 判据(用户口径 · #666):当日累计成交额 ÷ 前 20 日日均 ≥ {thr:.1f}"
            f"(早盘 ≤11:30 用 {SURGE_RATIO_MORNING:.1f} · 午后 {SURGE_RATIO_AFTERNOON:.1f} · 算式 `src/analytics/volume_surge.py`)· "
            f"【桶】= 昨日为止 60 日位置 × 20 日振幅的前提分桶,箱底排前 · 「vs昨日 ×k」只是并印读数"
            "(2026-09-18 回测:以前一日为分母箱底 T+10 +0.20%/51% 低于同桶基线,分母仍取 20 日 · "
            f"`docs/audits/evidence/2026-09-18-volume-surge-backtest-avg1.md`)· {BACKTEST_ODDS_LINE}",
            "2. **这是线索不是指令**:买不买由盘中执行官当场判(买入五行 · DEC-338);不武装腿、不下单",
            "3. 🔴追高 / 🚩红旗 / 非箱底桶 只印不拦(与 F0 `chase` 列同款);「距点火」按昨收日线算,今日盘中放量本身可能就是新点火",
        ],
        project_action_block=(
            "📈 **盘中放量候选**(DEC-229 ④ T1 · #666 口径 · 0-LLM · 每 5 分钟 · 同票当日只报一次)\n\n"
            f"读数:`query_intraday(task_id='{TASK_ID}')` · 阈值与分桶常量 `src/analytics/volume_surge.py`"
        ),
        freshness_grade="realtime",
    )
    return _safe_send(payload, f"volume_surge:{now.date().isoformat()}:{now.strftime('%H%M')}")


#: DEC-239 G12(2026-09-25)· 结果账 `volume_surge_daily`:一票一日一行 = **首次**命中那一刻的读数;
#: t1 / t3 / t5 以 `price_at_hit` 为 basis,由 19:10 `playbook_outcomes_backfill` 同一班回填(`backfill_volume_surge_tn` · W8 换尺后走前向收益助手)。
#: 为什么要单独一张表:每 5 分钟落的 `intraday_analysis` 行只服务当日去重与两槽读数,按 (日, 票) 量「命中后怎样」结构上不可读。
_SQL_UPSERT_FIRST_HIT = """
INSERT INTO volume_surge_daily
    (trade_date, code, name, first_hit_at, cum_amt_ratio, cum_amount_yi, avg20_amount_yi,
     price_at_hit, change_pct_at_hit, box, chase, redflag_hard, dist_td, early)
VALUES (%(d)s, %(code)s, %(name)s, %(at)s, %(ratio)s, %(cum)s, %(avg20)s,
        %(price)s, %(chg)s, %(box)s, %(chase)s, %(redflag)s, %(dist)s, %(early)s)
ON CONFLICT (trade_date, code) DO NOTHING
"""

#: 换尺日(`fill_facts.SCORE_RULER_SINCE`)之前的命中行:原算式(daily_quotes 交易日序 close ÷ basis − 1 · 百分数 · 4 位 ·
#: 未复权 · 这只票自己的行序)只补空格、历史行不重算;之后的行走 `backfill_volume_surge_tn` 里的前向收益助手(W8 第 3 组)
_SQL_BACKFILL_TN = """
WITH cal AS (
    SELECT v.trade_date, v.code, v.price_at_hit,
           ARRAY(SELECT dq.close FROM daily_quotes dq
                 WHERE dq.code = v.code AND dq.trade_date > v.trade_date
                 ORDER BY dq.trade_date LIMIT 5) AS closes
    FROM volume_surge_daily v
    WHERE v.price_at_hit IS NOT NULL AND v.price_at_hit > 0
      AND (v.t1_ret IS NULL OR v.t3_ret IS NULL OR v.t5_ret IS NULL)
      AND v.trade_date < %(ruler)s
)
UPDATE volume_surge_daily v SET
    t1_ret = COALESCE(v.t1_ret,
        CASE WHEN array_length(c.closes,1) >= 1
             THEN round((c.closes[1]/c.price_at_hit - 1) * 100, 4) END),
    t3_ret = COALESCE(v.t3_ret,
        CASE WHEN array_length(c.closes,1) >= 3
             THEN round((c.closes[3]/c.price_at_hit - 1) * 100, 4) END),
    t5_ret = COALESCE(v.t5_ret,
        CASE WHEN array_length(c.closes,1) >= 5
             THEN round((c.closes[5]/c.price_at_hit - 1) * 100, 4) END),
    backfilled_at = now()
FROM cal c WHERE c.trade_date = v.trade_date AND c.code = v.code
"""


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def persist_first_hits(conn: Any, d: date_type, new_hits: list[dict[str, Any]]) -> int:
    """首次命中落结果账(同票当日只一行 · DO NOTHING)· 返写入行数(0 = 今天都已在册,不是失败)."""
    n = 0
    with conn.cursor() as cur:
        for h in new_hits:
            cur.execute(
                _SQL_UPSERT_FIRST_HIT,
                {
                    "d": d,
                    "code": str(h["code"]),
                    "name": h.get("name"),
                    "at": str(h.get("at") or ""),
                    "ratio": _num(h.get("cum_amt_ratio")),
                    "cum": _num(h.get("cum_amount_yi")),
                    "avg20": _num(h.get("avg20_amount_yi")),
                    "price": _num(h.get("price")),
                    "chg": _num(h.get("change_pct")),
                    "box": h.get("box"),
                    "chase": h.get("chase"),
                    "redflag": h.get("redflag_hard"),
                    "dist": h.get("dist_td"),
                    "early": h.get("early"),
                },
            )
            n += cur.rowcount
    return n


#: 换尺后命中行的补算回看(日历日 · 第 5 个交易日收盘最晚 D+5 落 · 长假也盖住)
TN_LOOKBACK_DAYS = 40


def backfill_volume_surge_tn(conn: Any, today: date_type | None = None) -> int:
    """19:10 回填:结果账里 tN 缺格的行补(幂等 · 只补 NULL 格 · 已算出的不重算)· 返更新行数.

    🔴 W8 第 3 组换尺:命中日 ≥ `fill_facts.SCORE_RULER_SINCE` ⇒ 只经前向收益助手(命中那一刻的价为基 · 复权比值 ·
    「第 N 日」按交易日历数 · 停牌那一格空不顺延);之前的行照旧原算式补空格(历史行不重算)。
    """
    from src.db.fill_facts import SCORE_RULER_SINCE, after_returns

    with conn.cursor() as cur:
        cur.execute(_SQL_BACKFILL_TN, {"ruler": SCORE_RULER_SINCE})
        n = int(cur.rowcount or 0)
    hi = today or now_cn().date()
    lo = max(SCORE_RULER_SINCE, hi - timedelta(days=TN_LOOKBACK_DAYS))
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date, code, price_at_hit, t1_ret, t3_ret, t5_ret FROM volume_surge_daily "
            "WHERE price_at_hit > 0 AND trade_date >= %s AND trade_date <= %s "
            "AND (t1_ret IS NULL OR t3_ret IS NULL OR t5_ret IS NULL)",
            (lo, hi),
        )
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        fw = after_returns(conn, str(r["code"]), r["trade_date"], r["price_at_hit"])
        new = {
            k: (r[f"{k}_ret"] if r[f"{k}_ret"] is not None else fw.get(k))
            for k in ("t1", "t3", "t5")
        }
        if all(new[k] == r[f"{k}_ret"] for k in new):
            continue
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE volume_surge_daily SET t1_ret = %s, t3_ret = %s, t5_ret = %s, backfilled_at = now() "
                "WHERE trade_date = %s AND code = %s",
                (new["t1"], new["t3"], new["t5"], r["trade_date"], r["code"]),
            )
            n += int(cur.rowcount or 0)
    return n


def run_volume_surge_watch(now: datetime | None = None, *, push: bool = True) -> dict[str, Any]:
    """一次扫描:宇宙 → 行情 + 昨日为止日线前提 → 判据 → 富化 → 新命中推卡 + 落库 · 返如实计数."""
    n = now or now_cn()
    if not (SCAN_FROM <= n.time() <= SCAN_TO):
        return {"skipped": "outside_window", "at": n.isoformat(timespec="minutes")}
    d = n.date()
    with db_session() as conn:
        uni = _universe(conn, d)
        codes = sorted(uni)
        if not codes:
            return {"universe": 0, "hits": 0}
        quotes = _quotes(codes)
        ctxs = load_surge_contexts(conn, list(quotes), d)
        hits: list[dict[str, Any]] = []
        no_denominator = 0
        for c, q in quotes.items():
            ctx = ctxs.get(c)
            avg = ctx.avg20_amt if ctx else None
            if avg is None:
                no_denominator += 1
                continue
            amt_wan = q.get("amount_wan")
            cum_yuan = float(amt_wan) * 1e4 if amt_wan is not None else None
            hit, ratio = is_surge(cum_yuan, avg, n.time())
            if not hit:
                continue
            hits.append(
                {
                    "code": c,
                    "price": q.get("price"),
                    "change_pct": q.get("change_pct"),
                    "cum_amt_ratio": round(float(ratio), 3) if ratio is not None else None,
                    "cum_amount_yi": round(float(cum_yuan) / 1e8, 3) if cum_yuan else None,
                    "avg20_amount_yi": round(float(avg) / 1e8, 3),
                    # vs 昨日全天成交额(读数 · 非判据 · 2026-09-18 回测见 evidence 2026-09-18-volume-surge-backtest-avg1.md)
                    "prev_amount_yi": (
                        round(float(ctx.prev_amt) / 1e8, 3) if ctx and ctx.prev_amt else None
                    ),
                    "prev_amt_ratio": (
                        round(float(cum_yuan) / float(ctx.prev_amt), 3)
                        if ctx and ctx.prev_amt and cum_yuan
                        else None
                    ),
                    "box": ctx.box if ctx else "未算",
                    "pos60": round(ctx.pos60, 3) if ctx and ctx.pos60 is not None else None,
                    "range20": round(ctx.range20, 3) if ctx and ctx.range20 is not None else None,
                    "tags": uni.get(c) or [],
                    "at": n.strftime("%H:%M"),
                    "early": n.time() < EARLY_UNTIL,
                    "morning": n.time() <= T_MORNING,
                }
            )
        if not hits:
            return {
                "universe": len(codes),
                "quoted": len(quotes),
                "no_denominator": no_denominator,
                "hits": 0,
                "new_hits": [],
                "total_today": len(_already_reported(conn, d)),
            }
        _enrich(conn, hits, d)
        seen = _already_reported(conn, d)
    hits.sort(key=lambda h: (_BOX_ORDER.get(h.get("box") or "", 9), -(h.get("cum_amt_ratio") or 0)))
    new = [h for h in hits if h["code"] not in seen]
    # 🔴 DEC-239 G12 · 结果账:首次命中一票一行(tN 由 19:10 回填)· 落库失败要说出来,不阻断推卡
    if new:
        try:
            with db_session() as conn:
                persist_first_hits(conn, d, new)
        except Exception as e:  # noqa: BLE001
            logger.error(f"volume_surge_watch · 结果账落库失败 · {type(e).__name__}: {e!s:.150}")
    pushed = None
    total_today = len(seen | {h["code"] for h in hits})
    if new and push:
        try:
            pushed = _push_card(new, total_today, n)
        except Exception as e:  # noqa: BLE001 · 推卡失败要留痕
            logger.error(f"volume_surge_watch · 推卡失败 · {type(e).__name__}: {e!s:.150}")
            pushed = "failed"
    try:
        from src.fetch.intel_jobs import insert_local_fetch

        insert_local_fetch(
            date=d,
            task_id=TASK_ID,
            category="anomaly",  # `ck_intraday_category` 枚举无 intraday;盘中异动卡同类(首版写 intraday 每次落库都被拒 · 09-16 深夜真跑抓到)
            scope="global",
            stock_codes=[h["code"] for h in hits],
            data_layer={
                "source": "mcp_real",  # `insert_local_fetch` 契约
                "hits": hits,
                "new": [h["code"] for h in new],
                "at": n.isoformat(timespec="minutes"),
            },
            analysis_layer={
                "n_hits": len(hits),
                "n_new": len(new),
                "n_box_bottom": sum(1 for h in hits if h.get("box") == "箱底"),
                "threshold": surge_threshold(n.time()),
                "no_denominator": no_denominator,
                "pushed": pushed,
            },
            meta_layer={
                "version": "v2",
                "dec": "DEC-229 ④ T1 · #666 口径",
                "semantics": "当日累计成交额 ÷ 前 20 日日均(早盘 1.0 / 午后 1.5)· 前提分桶只印不拦 · 信息卡 · 不武装不下单",
            },
            data_freshness="L1",  # `ck_intraday_freshness` 枚举值(首版写 L1_realtime 被拒 · 与 category 同一次真跑抓到)
        )
    except Exception as e:  # noqa: BLE001 · 落库失败要说出来(去重与当晚读数都靠它)
        logger.error(f"volume_surge_watch · 落库失败 · {type(e).__name__}: {e!s:.150}")
    logger.info(
        f"volume_surge_watch · {n:%H:%M} 宇宙 {len(codes)} · 无分母 {no_denominator} · 命中 {len(hits)}"
        f"(箱底 {sum(1 for h in hits if h.get('box') == '箱底')})· 新 {len(new)} · 推卡 {pushed}"
    )
    return {
        "universe": len(codes),
        "quoted": len(quotes),
        "no_denominator": no_denominator,
        "hits": len(hits),
        "new": [h["code"] for h in new],
        "pushed": pushed,
        # DEC-245 D8.1 · 宿主「盘中事实卡」渲染本段用(new_hits 空 = 本轮无新命中)
        "new_hits": new,
        "total_today": total_today,
    }


__all__ = [
    "BACKTEST_ODDS_LINE",
    "CARD_MAX_HITS",
    "TASK_ID",
    "format_hit_line",
    "render_surge_lines",
    "run_volume_surge_watch",
]
