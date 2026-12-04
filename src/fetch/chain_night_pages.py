"""证据包整链新页(整链 · DEC-331 · 2026-11-09 · 0-LLM · 只印读数).

`evidence_pack_render.render_pack_file` 在市场主线页 / 归属页之后调 `render_chain_pages(t)`(整块失败不毁证据包)。
每块单独 try,读失败如实印一句(读不到 ≠ 没有)。

| 块 | 约定 | 读方 |
|---|---|---|
| 全景席 · 市场状态(两层) | 1.3 | 研判场全景席 ①(同意 / 反驳 · `record_market_state_ruling`)· 只作背景(DEC-338 起不印冒头名额 / 盯盘宽度) |
| 线席读数四行 | 1.5 · W3 | 研判场线席(在榜天数档 · 龙头开板 · 新爆线 · 线内成员位置与获利盘)· 盖主线页前十(与线卡同一个数) |
| 升温线(冒头候选页) | 1.4 · W3 | 线卡的一个来源:不在前十的线自动进线席与夜版线卡(研判场点名 / 冒头预案已随夜里买单 DEC-338 退役) |
| 未来 1~5 日事件 | 1.7 | 研判场冒头名单与线判断的输入 |
| 结算扩展 | 1.6 | 全景席 ③「上一夜主攻结算」的并排读数(线判断 · 冒头查准 · 状态句) |
| 近 3 个交易日新生效的执行规则 | #1147 | 研判场 / 庭开场;同一行进作战台就绪包 |
| 持仓保护腿:没有机器可求值的条件 | #1150 · W3 回修 7 | 持仓法庭(逐条点名 · 读数不替庭改)· W4 核保护腿时接这一路 |

🪦 「在途预案的死腿 / 腿价不一致」块(#1150)买入那一半随夜里买单退(重大修复 W3 · DEC-338 · 对象是夜里武装的买单预案腿);
**持仓保护腿没有可求值条件**那一条留下(W3 回修 7 · 评审 H:W0-SPEC §3 行为表二要求保护腿在仓未了结期间不失效,
这块是少数看得见「保护腿其实求不了值」的读方)—— 只看仓还在的票、只看卖出侧的腿;腿价与剧本价比对那一半随买单退。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT / "config" / "rule_registry.yaml"
DEC_DIR = ROOT / "docs" / "decisions"
#: 线席读数四行印页上前几名的线(= 线席与夜版线卡盖的主线页前几名 · 重大修复 W3 · 原 7 行 · 设计稿 §14.6 B1)
from src.fetch.object_cards import NIGHT_LINE_PAGE_ROWS as SEAT_PAGE_ROWS  # noqa: E402

#: 未来几个交易日的事件
EVENT_AHEAD_TD = 5
#: 新生效规则回看几个交易日(#1147)
RECENT_RULE_TD = 3
#: 冒头候选查准滚动窗(结算扩展)
EMERGENT_SETTLE_DAYS = 20
_DATE_RE = re.compile(r"(20\d\d)-(\d\d)-(\d\d)")
_DEC_RE = re.compile(r"DEC-(\d{3})")


def _pct(v: Any, nd: int = 1, scale: float = 100.0) -> str:
    try:
        return f"{float(v) * scale:+.{nd}f}"
    except (TypeError, ValueError):
        return "—"


def _d(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _num(v: Any, nd: int = 2) -> str:
    try:
        return f"{float(v):.{nd}f}"
    except (TypeError, ValueError):
        return "—"


# ── 1.3 · 全景席 · 市场状态 ────────────────────────────────────────────────


# rule:state.two_layer
def render_state_block(row: Mapping[str, Any] | None) -> list[str]:
    """全景席市场状态块(纯函数)."""
    from src.fetch.market_state import LABELS, label_text

    head = "## 🧭 全景席 · 市场状态(两层 · 🔴 说的是这一段〔周 / 月级〕,不是明天 · 整链 1.3)"
    if not row:
        return [
            head,
            "- 状态表没有行(20:04 `market_state` 没跑 / 全景摘要行缺)⇒ 今晚没有状态标签可裁",
            "",
        ]
    il, sl = row.get("index_layer") or {}, row.get("short_layer") or {}
    ruling = row.get("ruling") if isinstance(row.get("ruling"), dict) else None
    basis = row.get("basis") or []
    lines = [
        head,
        f"- 数据日 {row.get('trade_date')} · 机器标签 **{label_text(row.get('machine_label'))}** · 近 10 日平滑 **{label_text(row.get('smoothed_label'))}**"
        f"(持续 {row.get('days_in_label') or '—'} 天)",
        f"- 指数层(大钱):国证价值−国证成长 20 日 {_pct(il.get('value_minus_growth_20d'))}pp · 科技−沪深300 20 日 {_pct(il.get('tech_minus_hs300_20d'))}pp · "
        f"沪深300 20 日 {_pct(il.get('hs300_20d'))}% · 宽基 ETF 20 日净申购 {_num(il.get('broad_etf_net_20d_yi'), 0)} 亿(国家队代理)· 融资 20 日 {_num(il.get('margin_20d_chg_pct'), 1)}%",
        f"- 短线层(游资 / 散户):成交额 1 年分位 {_num(sl.get('amount_pctile_1y'))} · 20/60 {_num(sl.get('amount_ratio_20_60'))} · 中证2000−沪深300 20 日 "
        f"{_pct(sl.get('zz2000_minus_hs300_20d'))}pp · 涨停池市值中位 {_num(sl.get('limit_pool_mv_median_yi'), 1)} 亿(= 自身 120 日均 × {_num(sl.get('limit_pool_mv_vs_120d'))})· "
        f"情绪五相 {sl.get('sentiment_phase') or '—'} · 昨停溢价 {_num(sl.get('premium_yesterday'))}%",
        "- 依据:" + ";".join(str(b) for b in basis[:3]),
        "- 读法:标签是背景 —— **不碰仓位(只归环境档)、不碰买不买**,盘中盯谁由当下最强的线定、不由状态定;同一读数在不同状态下读法可能相反,"
        "写依据时说明是哪种状态下的读法(群体基率只作背景 · DEC-316)。全景席 ① 写一句同意 / 反驳 ⇒ `record_market_state_ruling`"
        "(反驳带读数 · 只落你的裁定,机器标签原样留痕)。标签名:"
        + " / ".join(f"`{k}` {v}" for k, v in LABELS.items()),
    ]
    if ruling:
        lines.append(
            f"- 研判场已裁:{'同意' if ruling.get('stance') == 'agree' else '反驳 → ' + label_text(ruling.get('label'))}"
            f" · {';'.join(ruling.get('reasons') or [])[:160]}"
        )
    lines.append("")
    return lines


# ── 1.5 · 线席读数四行 ────────────────────────────────────────────────────


def render_seat_readings(
    rows: Sequence[Mapping[str, Any]],
    burst: Mapping[str, Mapping[str, Any]],
    chips: Mapping[str, Mapping[str, Any] | None],
) -> list[str]:
    """线席读数四行(纯函数 · 页上前 `SEAT_PAGE_ROWS` 名)."""
    from src.analytics.line_burst import burst_line, chip_dist_line

    out = [
        f"## 线席读数四行(整链 1.5 · 页上前 {SEAT_PAGE_ROWS} 名 · 只作研判场判断输入 · 群体基率只作背景)",
        "- 在榜档依据:连续在前五 第 1 天 / 2~3 / 4~6 / ≥7 天 ⇒ 明天仍前三 29% / 45% / 63% / 74%(代理线 · ≥7 天老线龙头溢价最低);"
        "龙头开板 0 / 1~2 / ≥3 次 ⇒ 次日龙头中位 +6.75 / +4.01 / +2.28%;新爆线 ⇒ 次日家数中位剩 31% · 龙头独活(跟风默认不买 · 写口先验)",
    ]
    for r in rows[:SEAT_PAGE_ROWS]:
        k = str(r.get("cluster_key") or "")
        b = burst.get(k)
        out.append(f"- #{r.get('rank')} {r.get('cluster_name')}(簇 {r.get('cluster_id')} · `{k}`)")
        out.append(f"  - {burst_line(b) if b else '在榜 / 龙头开板 / 新爆线:读数缺'}")
        out.append(f"  - {chip_dist_line(chips.get(k))}")
    out.append("")
    return out


# ── 1.4 · 升温线(冒头候选页 · 线卡的一个来源)───────────────────────────


def render_emergent(cands: Sequence[Mapping[str, Any]], slots: Any = None) -> list[str]:
    """冒头候选页 = 线卡的一个来源(W3):不在主线页前十的线自动进线席与夜版线卡 · `slots` 只为旧调用方签名保留(冒头名额停写)."""
    from src.fetch.emergent_candidates import EMERGENT_RANK_MIN, RADAR_MIN_MAPPED, UNSEALED_MIN

    n = EMERGENT_RANK_MIN
    out = [
        f"## 升温线(冒头候选页 · 主线页前 3 名之外:第 4~{n} 名且名次上升 ∪ 第 {n} 名之外有冒头读数 · 每条按来源印查准)",
        f"- 来源判据:`rank_rising` = 今天第 4~{n} 名且比昨天名次升(或昨天不在页上)· "
        f"`limit_plus_unsealed` = 第 {n} 名之外 ∧ 今天有归属涨停 ∧ 线内大涨不封 ≥{UNSEALED_MIN} 只 · "
        f"`research_ignition` / `radar_ignite` / `catalyst` = 研究方向成员点火 / 雷达 ignite·inflow 板块 ≥{RADAR_MIN_MAPPED} 只成员 / "
        f"强催化票 归到第 {n} 名之外的线 —— 冒头线可以在主线页上(第 4~{n} 名且上升),也可以不在。",
        "- 🔴 读法(重大修复 W3):这一页是**线卡的一个来源** —— 不在主线页前十的线自动进线席(`line_seats.py`)与夜版线卡,"
        "研判场在线席里写它的判断栏(明天怎样算强 / 怎样算坏 · 线内角色 · 一条最强反方);不再点名、不写冒头预案。"
        "冒头查准低是事实:只有「今天有涨停 ∧ 成员大涨不封 ≥3」那一格历史查准约一成,其余来源未测出查准。",
    ]
    if not cands:
        out += ["- 今天没有冒头候选(或 20:19 作业没跑)", ""]
        return out
    for c in cands:
        rd = _d(c.get("readings"))
        extra = []
        if rd.get("unsealed_codes"):
            extra.append(
                f"大涨不封 {len(rd['unsealed_codes'])} 只({', '.join(rd['unsealed_codes'][:5])})"
            )
        if rd.get("prev_rank") is not None or "rank_rising" in (c.get("sources") or []):
            extra.append(
                f"昨天名次 {rd.get('prev_rank') if rd.get('prev_rank') is not None else '页外'}"
            )
        if rd.get("research_directions"):
            extra.append("研究点火 " + ", ".join(rd["research_directions"][:3]))
        if rd.get("radar_boards"):
            extra.append("雷达 " + ", ".join(rd["radar_boards"][:3]))
        if rd.get("catalyst_codes"):
            extra.append("强催化票 " + ", ".join(rd["catalyst_codes"][:3]))
        out.append(
            f"- `{c.get('line_key')}` {c.get('line_name')} · #{rd.get('rank')} · {rd.get('n_up')} 家 · 来源 {'/'.join(c.get('sources') or [])}"
            f" · {' · '.join(extra) or '—'} · 查准:{c.get('precision_note')}"
        )
    out.append("")
    return out


# ── 1.7 · 未来 1~5 日事件 ──────────────────────────────────────────────────


def _event_tag(e: Mapping[str, Any]) -> str:
    """事件行方括号里那一格:`kind · 强弱档`;机器日程行不判强度(strength 为空)⇒ 写明来源,不印 None."""
    from src.db.event_calendar import MACHINE_WRITER

    kind, strength = e.get("kind"), e.get("strength")
    if strength:
        return f"{kind} · {strength}"
    if e.get("recorded_by") == MACHINE_WRITER:
        return f"{kind} · 机器日程 · 不判强度"
    return f"{kind}"


def render_events(events: Sequence[Mapping[str, Any]], days: list[date]) -> list[str]:
    span = f"{days[0]} ~ {days[-1]}" if days else "—"
    out = [
        f"## 未来 1~{EVENT_AHEAD_TD} 日事件(整链 1.7 · {span} · 机器日程 + 研判场写 `record_event_calendar` · 不加权)",
        "- 读法:线卡条件与线判断的输入(写依据时带来源)。行有两种来源:**机器日程**(18:27 `event_calendar_machine` · "
        "股指期货 / 期权到期日 · 新股申购日 · 财报预约披露密集日 · 指数定期调样生效日 · 机器不判强度)与**研判场当晚现查写入**的行(带强弱档);"
        "会议 · 数据发布 · 政策窗口 · 产业大会 · 海外议息 · 新闻这几类机器不产 —— **没有行 ≠ 没有事**,当晚现查后写进来。",
    ]
    if not events:
        out += ["- (日历里这几天还没有行)", ""]
        return out
    for e in events:
        sc = _d(e.get("scope"))
        tags = " · ".join(
            f"{k} {', '.join(v[:4])}" for k, v in sc.items() if isinstance(v, list) and v
        )
        out.append(
            f"- {e.get('event_date')} [{_event_tag(e)}] {e.get('title')}"
            + (f" · {tags}" if tags else "")
            + f" · 源:{e.get('source')}"
        )
    out.append("")
    return out


# ── 1.6 · 结算扩展 ───────────────────────────────────────────────────────


#: 结算还空着(次一页日的主线页终值未落 · `market_state.settle_previous` 下一次运行补)时这一条只印这句
SETTLE_PENDING = "未结算(主线页终值未落 · 次夜补)"


def _superseded_note(st: Mapping[str, Any]) -> str:
    """兜底结算(终值班当晚没跑 · 按下一页已出时的现页结算)印一句;按终值页结算 / 旧行无此键 ⇒ 空."""
    from src.fetch.market_state import SETTLED_ON_SUPERSEDED

    return (
        " · 按非终值页结算(终值班当晚没跑)" if st.get("settled_on") == SETTLED_ON_SUPERSEDED else ""
    )


def render_settlement(
    views: Sequence[Mapping[str, Any]],
    emergent_prev: Sequence[Mapping[str, Any]],
    emergent_window: Sequence[Mapping[str, Any]],
    state_prev: Mapping[str, Any] | None,
    state_now: Mapping[str, Any] | None,
    streak_calib: Mapping[str, tuple[int, int]] | None = None,
) -> list[str]:
    from src.analytics.line_burst import (
        STREAK_CALIB_MIN_N,
        STREAK_CALIB_TD,
        STREAK_TIER_BACKGROUND,
    )
    from src.fetch.emergent_candidates import SOURCES
    from src.fetch.market_state import label_text

    out = [
        "## 结算扩展(整链 1.6 · 并进全景席 ③「上一夜主攻结算」的读数 · 按当时写死的条件字面求值 · DEC-313 一处结算)",
    ]
    if views:
        for v in views:
            st = _d(v.get("line_view_settle"))
            fz = _d(v.get("line_view_falsifier"))
            head = (
                f"- 线判断 `{v.get('cluster_key')}` {v.get('cluster_name') or ''}「{v.get('line_view')}」"
                f"· 证伪 {fz.get('metric')} {fz.get('op')} {fz.get('value')}"
            )
            if not st:
                # 没结算 ≠ 掉出页:不印名次 / 家数 / 命中(印了就是编出来的数)
                out.append(f"{head} ⇒ {SETTLE_PENDING}")
                continue
            # 结算了才有「页外」:次日不在主线页 ⇒ 名次页外 · 家数 0(`market_state.OFF_PAGE_VALUES` 同口径)
            fx = st.get("falsified")
            res = (
                "证伪触发"
                if fx is True
                else "未触发"
                if fx is False
                else "判不出(证伪条件形状不对)"
            )
            out.append(
                f"{head} ⇒ 次日名次 {st.get('next_rank') if st.get('next_rank') is not None else '页外'}"
                f" · 家数 {st.get('next_n_up') if st.get('next_n_up') is not None else 0} · **{res}**"
                + _superseded_note(st)
            )
    else:
        out.append("- 线判断:上一页日没有写 line_view 的线席")
    if emergent_prev:
        done = [e for e in emergent_prev if isinstance(e.get("settle"), dict)]
        pending = len(emergent_prev) - len(done)
        if not done:
            out.append(f"- 冒头候选查准(上一页日 {len(emergent_prev)} 条):{SETTLE_PENDING}")
        else:
            hit = [e for e in done if e["settle"].get("top3")]
            out.append(
                f"- 冒头候选查准(上一页日):{len(hit)} / {len(done)} 条次日进前三"
                + (f"({', '.join(str(e.get('line_name')) for e in hit)})" if hit else "")
                + (f" · 另 {pending} 条{SETTLE_PENDING}" if pending else "")
                + max((_superseded_note(e["settle"]) for e in done), key=len)
            )
    if emergent_window:
        parts = []
        for s in SOURCES:
            rows = [
                e
                for e in emergent_window
                if s in (e.get("sources") or []) and isinstance(e.get("settle"), dict)
            ]
            if rows:
                parts.append(f"{s} {sum(1 for e in rows if e['settle'].get('top3'))}/{len(rows)}")
        if parts:
            out.append(
                f"- 冒头候选近 {EMERGENT_SETTLE_DAYS} 日分来源查准(次日进前三 / 条数):"
                + " · ".join(parts)
            )
    if state_prev and isinstance(state_prev.get("ruling"), dict):
        r = state_prev["ruling"]
        said = (
            "同意 " + label_text(state_prev.get("smoothed_label"))
            if r.get("stance") == "agree"
            else "反驳为 " + label_text(r.get("label"))
        )
        now_lab = label_text((state_now or {}).get("smoothed_label"))
        out.append(
            f"- 状态句({state_prev.get('trade_date')} 研判场 {said})⇒ 今天机器平滑标签 {now_lab}(按周回看 · 不按一天裁对错)"
        )
    if streak_calib is not None:
        parts = []
        for tier, bg in STREAK_TIER_BACKGROUND.items():
            still, n = streak_calib.get(tier, (0, 0))
            got = f"{still}/{n}={still / n:.0%}" if n else "0/0"
            parts.append(
                f"{tier} {got}(历史 {bg:.0%})" + (" ⚠样本小" if n < STREAK_CALIB_MIN_N else "")
            )
        out.append(
            f"- 延续档校准(近 {STREAK_CALIB_TD} 个页日 · 当天在前五的线按连续在前五天数分档 · 次日仍在前三 / n · 与历史背景并排 · 只印读数):"
            + " · ".join(parts)
        )
    out.append("")
    return out


# ── #1147 · 近 3 个交易日新生效的执行规则 ──────────────────────────────────


def _dec_dates(dec_dir: Path = DEC_DIR) -> dict[str, date]:
    out: dict[str, date] = {}
    for f in dec_dir.glob("DEC-*.md"):
        m = _DEC_RE.match(f.name)
        dm = _DATE_RE.search(f.name)
        if m and dm:
            out[f"DEC-{m.group(1)}"] = date(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
    return out


def recent_rules(
    rules: Iterable[Mapping[str, Any]], dec_dates: Mapping[str, date], since: date
) -> list[dict[str, Any]]:
    """在用规则里,DEC 链最新日期 ≥ since 的(纯函数)· 日期 = DEC 链文字里写的日期 ∪ 链上 DEC 档案名的日期,取最大."""
    out: list[dict[str, Any]] = []
    for r in rules:
        if str(r.get("status") or "") != "in_force":
            continue
        chain = str(r.get("dec") or "")
        ds = [date(int(a), int(b), int(c)) for a, b, c in _DATE_RE.findall(chain)]
        decs = [f"DEC-{n}" for n in _DEC_RE.findall(chain)]
        ds += [dec_dates[x] for x in decs if x in dec_dates]
        if not ds:
            continue
        last = max(ds)
        if last >= since:
            latest_dec = next(
                (x for x in reversed(decs) if dec_dates.get(x) == last), decs[-1] if decs else ""
            )
            out.append(
                {"key": r.get("key"), "title": r.get("title"), "date": last, "dec": latest_dec}
            )
    return sorted(out, key=lambda x: (x["date"], str(x["key"])), reverse=True)


def recent_rules_lines(today: date, *, conn: Any | None = None) -> list[str]:
    """「近 3 个交易日新生效的执行规则」一行(证据包 + 作战台就绪包同一个函数 · 读失败如实印)."""
    import yaml

    try:
        since = today - timedelta(days=7)
        if conn is not None:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT trade_date FROM trade_calendar WHERE trade_date <= %s AND is_trading_day "
                    "ORDER BY trade_date DESC LIMIT %s",
                    (today, RECENT_RULE_TD),
                )
                tds = [r["trade_date"] for r in cur.fetchall()]
            if tds:
                since = min(tds)
        data = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8")) or {}
        rows = recent_rules(data.get("rules") or [], _dec_dates(), since)
    except Exception as e:  # noqa: BLE001
        return [
            f"- 近 {RECENT_RULE_TD} 个交易日新生效的执行规则:读失败({type(e).__name__})· 现查 `docs/generated/RULES.md`"
        ]
    if not rows:
        return [f"- 近 {RECENT_RULE_TD} 个交易日新生效的执行规则({since} 起):无"]
    body = " · ".join(f"`{x['key']}` {x['title']}({x['dec']} {x['date']:%m-%d})" for x in rows[:12])
    more = f" · 另 {len(rows) - 12} 条见 `docs/generated/RULES.md`" if len(rows) > 12 else ""
    return [
        f"- 🔴 **近 {RECENT_RULE_TD} 个交易日新生效的执行规则**({since} 起 · {len(rows)} 条 · 按今天的规则判,别按前几天的行为当缺陷):{body}{more}"
    ]


# ── #1150 · 持仓保护腿没有可求值的条件(W3 回修 7 · 买入那一半已随夜里买单退)───────────────

#: 卖出侧(保护 / 离场)腿名 —— trigger_ledger 腿名闭集(`ck_trigger_ledger_leg` · 迁移 0290)里不是入场的那几种 + `kill_N`
PROTECTIVE_LEG_NAMES: frozenset[str] = frozenset(
    {
        "tail_exit",
        "overnight_stop",
        "intraday_stop",
        "conditional_exit",
        "strength_exit",
        "relay_exit",
        "profit_guard",
    }
)
_KILL_LEG_RE = re.compile(r"^kill_[1-9][0-9]*$")
#: 卖出侧预案(整张单的腿都算保护 / 离场腿)
_SELL_PLAN_SIDES = frozenset({"sell", "reduce"})
#: 还在场的预案状态(executed = 买腿已成交、保护腿还挂着)
PROTECT_PLAN_STATUSES: tuple[str, ...] = ("born", "armed", "triggered", "executed")


def leg_has_checks(leg: Mapping[str, Any]) -> bool:
    """这条腿机器能不能求值(纯函数):有 trigger_id(台账腿)或 mechanical_checks 里有 all / any 条件列表."""
    if leg.get("trigger_id") is not None:
        return True
    mc = _d(leg.get("mechanical_checks"))
    for k in ("all", "any"):
        v = mc.get(k)
        if isinstance(v, list) and v and all(isinstance(x, dict) and x.get("metric") for x in v):
            return True
    return False


def leg_is_protective(plan_side: Any, leg: Mapping[str, Any]) -> bool:
    """这条腿是不是卖出侧(保护 / 离场)的腿(纯函数):卖出侧预案的腿全算;否则有动作文案 ⇒ 按台账幂等键同一判据
    (`trigger_ledger.arm_side_of`)定方向;没有动作文案 ⇒ 按腿名(保护腿名闭集 · `kill_N`)."""
    if str(plan_side or "") in _SELL_PLAN_SIDES:
        return True
    act = leg.get("action_on_fire")
    if act:
        from src.db.trigger_ledger import arm_side_of

        return arm_side_of(act) == "sell"
    name = str(leg.get("leg") or leg.get("kind") or "")
    return name in PROTECTIVE_LEG_NAMES or bool(_KILL_LEG_RE.match(name))


def protective_leg_findings(
    plans: Sequence[Mapping[str, Any]], held_codes: Iterable[str]
) -> list[str]:
    """逐条点名(纯函数):仓还在的票上、卖出侧的腿没有机器可求值的条件(或上一次求值报条件形状坏)."""
    held = {str(c) for c in held_codes}
    out: list[str] = []
    for p in plans:
        code, pid = str(p.get("code")), str(p.get("plan_id"))[:8]
        if code not in held or str(p.get("status") or "") not in PROTECT_PLAN_STATUSES:
            continue
        for leg in p.get("legs") or []:
            if not isinstance(leg, dict) or not leg_is_protective(p.get("side"), leg):
                continue
            lc = _d(leg.get("last_check"))
            if leg_has_checks(leg) and "bad_checks_shape" not in str(lc.get("result") or ""):
                continue
            name = str(leg.get("leg") or leg.get("kind") or "?")
            keys = ", ".join(sorted(_d(leg.get("mechanical_checks")).keys())) or "空"
            out.append(
                f"- 🔴 {code}(持仓)预案 {pid} 的保护腿 `{name}` 没有机器可求值的条件(只有 {keys})"
                f"⇒ 剧本「{str(leg.get('note') or '')[:40]}」机器执行不了 · 今晚持仓法庭重写这条腿或换一条可求值的"
            )
    return out


def _load_protect_inputs(cur: Any, t: date) -> tuple[list[dict[str, Any]], set[str]]:
    cur.execute("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL")
    held = {str(r["code"]) for r in cur.fetchall()}
    if not held:
        return [], held
    cur.execute(
        "SELECT plan_id::text AS plan_id, code, side, status, legs FROM trade_plans "
        "WHERE status = ANY(%s) AND code = ANY(%s) AND updated_at >= %s::date - 10 "
        "AND jsonb_typeof(legs) = 'array'",
        (list(PROTECT_PLAN_STATUSES), sorted(held), t),
    )
    return [dict(r) for r in cur.fetchall()], held


# ── 汇总 ────────────────────────────────────────────────────────────────


def render_chain_pages(t: date) -> list[str]:
    """整链新页全部块(每块单独 try · 读失败如实印一句)."""
    lines: list[str] = []
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:

        def _blk(name: str, fn: Any) -> None:
            try:
                with conn.transaction():
                    lines.extend(fn())
            except Exception as e:  # noqa: BLE001
                logger.warning(f"chain_night_pages · {name} 失败 · {type(e).__name__}: {e!s:.120}")
                lines.extend([f"## {name}:渲染失败({type(e).__name__})· 读不到 ≠ 没有", ""])

        cur.execute(
            "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %s", (t,)
        )
        page_day = (cur.fetchone() or {}).get("d")

        def _rules() -> list[str]:
            return [
                "## 近 3 个交易日新生效的执行规则(#1147)",
                *recent_rules_lines(t, conn=conn),
                "",
            ]

        def _state() -> list[str]:
            cur.execute(
                "SELECT * FROM market_state_daily WHERE trade_date <= %s ORDER BY trade_date DESC LIMIT 1",
                (t,),
            )
            return render_state_block(cur.fetchone())

        def _seats() -> list[str]:
            from src.analytics.line_burst import load_line_burst, load_line_chip_dist

            if page_day is None:
                return ["## 线席读数四行:没有主线页", ""]
            cur.execute(
                "SELECT rank, cluster_id, cluster_key, cluster_name, n_up, max_board, leader_code, leader_open_times, "
                "hit_codes, surge_codes FROM market_mainline_daily WHERE trade_date = %s ORDER BY rank LIMIT %s",
                (page_day, SEAT_PAGE_ROWS),
            )
            rows = [dict(r) for r in cur.fetchall()]
            burst = load_line_burst(cur, page_day, rows=rows)
            members: dict[str, set[str]] = {}
            for r in rows:
                mem = {
                    str(h.get("code"))
                    for h in r.get("hit_codes") or []
                    if isinstance(h, dict) and not h.get("member_only")
                }
                mem |= {
                    str((x or {}).get("code"))
                    for x in r.get("surge_codes") or []
                    if (x or {}).get("code")
                }
                members[str(r["cluster_key"])] = mem
            chips = load_line_chip_dist(cur, page_day, members)
            return render_seat_readings(rows, burst, chips)

        def _emergent() -> list[str]:
            from src.fetch.emergent_candidates import load_candidates

            return render_emergent(load_candidates(cur, t))

        def _events() -> list[str]:
            from src.db.event_calendar import read_events

            cur.execute(
                "SELECT trade_date FROM trade_calendar WHERE trade_date > %s AND is_trading_day ORDER BY trade_date LIMIT %s",
                (t, EVENT_AHEAD_TD),
            )
            days = [r["trade_date"] for r in cur.fetchall()]
            if not days:
                return render_events([], [])
            return render_events(read_events(cur, start=t + timedelta(days=1), end=days[-1]), days)

        def _settle() -> list[str]:
            cur.execute(
                "SELECT max(trade_date) AS p FROM market_mainline_daily WHERE trade_date < %s",
                (page_day or t,),
            )
            p = (cur.fetchone() or {}).get("p")
            views: list[dict[str, Any]] = []
            eprev: list[dict[str, Any]] = []
            ewin: list[dict[str, Any]] = []
            if p is not None:
                cur.execute(
                    "SELECT cluster_key, cluster_name, line_view, line_view_falsifier, line_view_settle FROM line_leader_ruling "
                    "WHERE trade_date = %s AND line_view IS NOT NULL ORDER BY cluster_key",
                    (p,),
                )
                views = [dict(r) for r in cur.fetchall()]
                cur.execute(
                    "SELECT line_key, line_name, sources, settle FROM emergent_candidates_daily WHERE trade_date = %s",
                    (p,),
                )
                eprev = [dict(r) for r in cur.fetchall()]
                cur.execute(
                    "SELECT sources, settle FROM emergent_candidates_daily WHERE trade_date <= %s AND trade_date > %s::date - %s "
                    "AND settle IS NOT NULL",
                    (p, p, EMERGENT_SETTLE_DAYS * 2),
                )
                ewin = [dict(r) for r in cur.fetchall()]
            cur.execute(
                "SELECT * FROM market_state_daily WHERE trade_date <= %s ORDER BY trade_date DESC LIMIT 2",
                (t,),
            )
            st = [dict(r) for r in cur.fetchall()]
            from src.analytics.line_burst import (
                KEY_REGIME_START,
                STREAK_CALIB_TD,
                streak_calibration,
            )

            cur.execute(
                "SELECT trade_date, cluster_key, rank FROM market_mainline_daily WHERE trade_date <= %s "
                "AND trade_date >= %s AND trade_date IN (SELECT DISTINCT trade_date FROM market_mainline_daily "
                "WHERE trade_date <= %s ORDER BY trade_date DESC LIMIT %s)",
                (page_day or t, KEY_REGIME_START, page_day or t, STREAK_CALIB_TD * 2 + 1),
            )
            calib = streak_calibration(
                [(r["trade_date"], str(r["cluster_key"]), r["rank"]) for r in cur.fetchall()]
            )
            return render_settlement(
                views,
                eprev,
                ewin,
                st[1] if len(st) > 1 else None,
                st[0] if st else None,
                calib,
            )

        _blk("近 3 个交易日新生效的执行规则", _rules)
        _blk("全景席 · 市场状态", _state)
        _blk("线席读数四行", _seats)
        _blk("升温线(冒头候选页)", _emergent)
        _blk("未来 1~5 日事件", _events)

        def _protect() -> list[str]:
            plans, held = _load_protect_inputs(cur, t)
            found = protective_leg_findings(plans, held)
            head = (
                "## 持仓保护腿:没有机器可求值的条件(#1150 · 逐条点名给今晚持仓法庭 · 读数不替庭改)"
            )
            if not held:
                return [head, "- 当前没有持仓", ""]
            return [
                head,
                *(found or ["- 无(仓还在的票上,卖出侧的腿都有机器可求值的条件)"]),
                "",
            ]

        _blk("结算扩展", _settle)
        _blk("持仓保护腿", _protect)
    return lines


__all__ = [
    "EVENT_AHEAD_TD",
    "PROTECTIVE_LEG_NAMES",
    "PROTECT_PLAN_STATUSES",
    "RECENT_RULE_TD",
    "SEAT_PAGE_ROWS",
    "leg_has_checks",
    "leg_is_protective",
    "protective_leg_findings",
    "recent_rules",
    "recent_rules_lines",
    "render_chain_pages",
    "render_emergent",
    "render_events",
    "render_seat_readings",
    "render_settlement",
    "render_state_block",
]
