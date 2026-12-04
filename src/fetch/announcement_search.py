"""公告搜索的编排:iFinD 单票直查 + PG 覆盖面(`#626` / `#629` / `#643` 治本 · DEC-230 单源)

## 病(三条台账同一个根)

`search_announcement` 原主路是 akshare `stock_zh_a_disclosure_report_cninfo`,它自 2026-09 起
**每调必 `JSONDecodeError`**;东财当日列表 fallback 只覆盖「今天」。于是夜链 11 席 7 席「公告面不可核」。
而 PG `company_announcement`(iFinD `report_query` · 每交易日 17:15 · 宇宙 = 持仓 ∪ 候选池)**一直在**,
读口却没有接它。

## DEC-230(2026-09-17):外部腿只剩 iFinD

巨潮直取 / akshare 巨潮 / 东财当日列表三条免费腿下线(原则 3)。编排变成两段:

1. **iFinD `report_query` 单票直查**答整窗 ⇒ 与 PG 行合并去重返回。
   ⚠️ 单票窗口内无公告返 **-4001**(与「接口不存在 / 参数错」同码)⇒ 读成「真无」的前提是
   **同一接口在 PG 灌库 job 里新鲜成功过**(job = 金丝雀);金丝雀不在 ⇒ 当源故障。
2. iFinD 挂了 ⇒ PG:
   - PG 能答**整窗**(在宇宙内 ∧ 灌库新鲜 ∧ 覆盖起点不晚于窗口起点)⇒ 回执 `_meta='coverage'`(写明 `covered_through`);
   - PG 只答得了**后半段**(新入池票:入池之后)⇒ 回执 `_meta='coverage'`(`partial=pg_since_<日>`);
   - 都不行 ⇒ 抛 `AnnouncementLookupError(kind='source_failure')`,root_cause 带 iFinD 那条腿的错误原文。

## 返回体 = `[窗口回执, *公告行]` —— 回执永远在首行(`finalize_window` · ISSUE-0819C2)

回执一行答「这次到底查全了没有」:`clean_judgment_allowed`(iFinD 答了整窗 ∧ 没截断 才是 true)·
`total_matched` · `earliest_date_covered` · `answered_by` · 截断 / 降级时的 `warning`。
截断(数据行上限 `MAX_ROWS`)也在这里做,不在 MCP 层另做一次(ISSUE-0809B)。

## 窗口上界 = 下一交易日(`#869` · 2026-10-12)

交易所对**盘后 / 周末 / 节假日**发布的公告把公告日(`ann_date` / iFinD `reportDate`)记到**下一交易日**
(上交所盘后件甚至记到次一自然日):002733 雄韬股份异动公告 **10-11(周日)15:31 发布、reportDate=10-12**。
旧窗口 `[today − days, today]` 在 10-11 查 ⇒ iFinD 按 reportDate 过滤把它挡在窗外 ⇒ `total_matched=0` 且
`clean_judgment_allowed=true` —— **周一哨兵只信回执就会判 clean**。⇒ 上界放到「下一交易日」(含)
(`window_end` · 调用方按交易日历给);日历读不到 ⇒ 调用方按周历近似给上界并传 `window_end_gap`,
回执 **`clean_judgment_allowed=false`** + warning(节假日可能没覆盖 · 不许判 clean)。
`search_announcements` 不传 `window_end` = 旧口径(上界 today · 只留给纯编排单测);唯一生产调用方
MCP `search_announcement` 必传(`tests/unit/test_gapfill_data_869_announcement_window.py` 钉住)。

⚠️ 本模块**不写库**(读口不写 · 灌库归 `announcement_job`)· 不产判断(红线 8)。
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from src.core.logging import get_logger

logger = get_logger("fetch")

_CN_TZ = ZoneInfo("Asia/Shanghai")


class AnnouncementSourceError(Exception):
    """一条外部腿的**源故障**(≠ 无命中)· detail 带错误原文."""

    def __init__(self, leg: str, detail: str) -> None:
        super().__init__(f"{leg}: {detail}")
        self.leg = leg
        self.detail = detail


class AnnouncementLookupError(Exception):
    """编排层终态错误 · `kind` = 'source_failure'(机器可辨)."""

    def __init__(self, kind: str, root_cause: str) -> None:
        super().__init__(f"{kind}: {root_cause}")
        self.kind = kind
        self.root_cause = root_cause


# ── PG 覆盖面 ──────────────────────────────────────────────────────────────
@dataclass
class PgCoverage:
    """`company_announcement` 对这只票、这个窗口能不能当权威."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    in_universe: bool = False  # 现在在 持仓 ∪ 候选池,且入池早于最近一次灌库
    last_fetch: _dt.datetime | None = None  # job 最近一次成功写(全表 max(fetched_at))
    fresh: bool = False  # 最近一次灌库不早于「此刻应当已跑过的那个交易日」(交易日历判 · 不按自然日)
    #: 这只票在 PG 里从哪天起有完整公告面(= max(入宇宙日, 表首灌日 − 回看窗))· None = 不知道
    covered_from: _dt.date | None = None
    #: 本次请求的窗口起点(= today − days)· None = 不按窗口判(老调用)
    window_start: _dt.date | None = None

    @property
    def authoritative(self) -> bool:
        """PG 能答**整个请求窗口**:在宇宙内 ∧ 新鲜 ∧ 覆盖起点不晚于窗口起点."""
        if not (self.in_universe and self.fresh):
            return False
        if self.window_start is None:
            return True
        return self.covered_from is not None and self.covered_from <= self.window_start

    @property
    def partial(self) -> bool:
        """PG 只能答窗口的**后半段**(新入池的票:覆盖起点晚于窗口起点)."""
        return (
            self.in_universe
            and self.fresh
            and self.covered_from is not None
            and not self.authoritative
        )


#: 17:15 灌库 job 跑完的保守时刻(北京)—— 早于它时「今天」还不该有灌库
PG_RUN_DONE_AT = _dt.time(17, 45)

_SQL_PG_ROWS = """
SELECT seq, code, ann_date, published_at, title, sec_name, source_vendor
FROM company_announcement
WHERE code = %(code)s AND ann_date BETWEEN %(start)s AND %(end)s
ORDER BY ann_date DESC, published_at DESC NULLS LAST
"""
_SQL_PG_FETCH_SPAN = (
    "SELECT min(fetched_at) AS first_fetch, max(fetched_at) AS last_fetch FROM company_announcement"
)
#: 这只票**当前连续**在宇宙里的起点(持仓按本周期开仓 · 候选池按入池 · 两者取早)
_SQL_ENTERED = """
SELECT min(t) AS entered FROM (
    SELECT COALESCE(cycle_opened_at, first_added_at) AS t
      FROM holdings WHERE code = %(code)s AND closed_at IS NULL
    UNION ALL
    SELECT added_at FROM candidate_pool WHERE code = %(code)s AND removed_at IS NULL
) u
"""
#: 此刻「应当已经灌过库」的最近交易日(今天 17:45 之后才算今天)
_SQL_EXPECTED_RUN_DAY = """
SELECT max(trade_date) AS d FROM trade_calendar
WHERE is_trading_day AND (trade_date < %(today)s OR (trade_date = %(today)s AND %(after_run)s))
"""
#: 严格晚于 today 的第一个交易日(`#869` · 窗口上界)
_SQL_NEXT_TRADING_DAY = """
SELECT min(trade_date) AS d FROM trade_calendar
WHERE is_trading_day AND trade_date > %(today)s
"""
#: PG 行取到 today 之后多少天(上界在编排层按 `window_end` 再截一次 · 这里只保证「下一交易日」的行能被取到)
_PG_FUTURE_SLACK_DAYS = 15


def weekday_after(today: _dt.date) -> _dt.date:
    """周历近似的「下一交易日」:today 之后第一个周一~周五(不识节假日 · 只在交易日历读不到时用)."""
    n = today + _dt.timedelta(days=1)
    while n.weekday() >= 5:
        n += _dt.timedelta(days=1)
    return n


def resolve_window_end(
    today: _dt.date,
    *,
    calendar_next: Callable[[_dt.date], _dt.date | None],
) -> tuple[_dt.date, str | None]:
    """窗口上界 = 严格晚于 today 的下一交易日(`#869`)· 返回 `(上界, 缺口原因 | None)`.

    `calendar_next` 读交易日历(yaml / PG 由调用方注入)· 返回 None 或抛 ⇒ 退周历近似并给出缺口原因 ——
    近似不识节假日(长假前最后一个交易日盘后的公告 reportDate 会落到节后),**回执据此不许判 clean**。
    """
    try:
        nxt = calendar_next(today)
    except Exception as e:  # noqa: BLE001 · 日历读不到不阻塞查询,只降级 clean 判定
        nxt = None
        why = f"交易日历读取失败({type(e).__name__}: {e!s:.80})"
    else:
        why = "交易日历无 today 之后的交易日"
    if nxt is not None and nxt > today:
        return nxt, None
    approx = weekday_after(today)
    return approx, (
        f"{why} ⇒ 窗口上界按周历近似到 {approx.isoformat()}(不识节假日)· "
        "盘后 / 周末 / 节前发布、公告日记到下一交易日的公告可能不在窗内 ⇒ 不许判 clean(#869)"
    )


def next_trading_day_pg(conn: Any, today: _dt.date) -> _dt.date | None:
    """PG `trade_calendar` 里严格晚于 today 的第一个交易日(读不到 ⇒ None)."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_NEXT_TRADING_DAY, {"today": today})
        row = cur.fetchone() or {}
    d = row.get("d")
    return d if isinstance(d, _dt.date) else None


def load_pg_coverage(
    conn: Any, code: str, *, window_start: _dt.date, now: _dt.datetime
) -> PgCoverage:
    """读 PG 判「`company_announcement` 能不能替这只票答这个窗口」(纯读 · 三件事分开判).

    - **新鲜**:全表 `max(fetched_at)`(北京日)≥ 此刻应当已跑过的那个交易日 —— 按**交易日历**判,
      周一早上读到上周五 17:15 的灌库也是新鲜的(按自然日 2 天判会把每个周一都判成不新鲜)。
    - **在宇宙内**:现在在 持仓 ∪ 候选池,且入池早于最近一次灌库(晚于它 = 灌库时还没拉这只)。
    - **覆盖起点**:max(入宇宙日, 表首灌日 − 回看窗)—— 新入池的票 PG 只有入池后的公告面,
      请求窗口更早的那段 PG 答不了(`partial`),不许当成「窗口内真无」。
    """
    from psycopg.rows import dict_row

    from src.fetch.announcement_job import LOOKBACK_DAYS

    now_bj = now.astimezone(_CN_TZ) if now.tzinfo else now.replace(tzinfo=_CN_TZ)
    today = now_bj.date()
    with conn.cursor(row_factory=dict_row) as cur:
        # `#869`:盘后 / 周末公告的 ann_date 记在下一交易日(> today)⇒ 上界放宽,窗口上界由编排层按 `window_end` 截
        cur.execute(
            _SQL_PG_ROWS,
            {
                "code": code,
                "start": window_start,
                "end": today + _dt.timedelta(days=_PG_FUTURE_SLACK_DAYS),
            },
        )
        rows = [dict(r) for r in cur.fetchall()]
        cur.execute(_SQL_PG_FETCH_SPAN)
        span = cur.fetchone() or {}
        cur.execute(_SQL_ENTERED, {"code": code})
        ent = (cur.fetchone() or {}).get("entered")
        cur.execute(
            _SQL_EXPECTED_RUN_DAY,
            {"today": today, "after_run": now_bj.time() >= PG_RUN_DONE_AT},
        )
        expected_day = (cur.fetchone() or {}).get("d")
    first_fetch = span.get("first_fetch")
    last_fetch = span.get("last_fetch")
    fresh = bool(
        last_fetch is not None
        and expected_day is not None
        and last_fetch.astimezone(_CN_TZ).date() >= expected_day
    )
    in_universe = bool(ent is not None and last_fetch is not None and ent <= last_fetch)
    covered_from: _dt.date | None = None
    if in_universe and ent is not None and first_fetch is not None:
        table_from = first_fetch.astimezone(_CN_TZ).date() - _dt.timedelta(days=LOOKBACK_DAYS)
        covered_from = max(ent.astimezone(_CN_TZ).date(), table_from)
    return PgCoverage(
        rows=rows,
        in_universe=in_universe,
        last_fetch=last_fetch,
        fresh=fresh,
        covered_from=covered_from,
        window_start=window_start,
    )


def ifind_live_leg(
    code: str,
    *,
    pg: PgCoverage,
    report_query: Callable[[list[str], str, str], list[dict[str, Any]]] | None = None,
) -> FullWindowLeg:
    """iFinD `report_query` 单票直查(全窗腿 · DEC-216 ① 主).

    🔴 **-4001 是歧义码**(单票窗口内无公告 / 参数错 / 接口不在 同一个码)⇒ 只有灌库 job
    **新鲜**(同一接口、同一参数形态最近成功过 = 金丝雀活着)时才读成「窗口内真无」;
    金丝雀不在 ⇒ 当源故障,交给下一条腿。
    """
    from src.fetch.code_normalize import normalize_to_tushare

    def _leg(start: _dt.date, end: _dt.date) -> list[dict[str, Any]]:
        if report_query is not None:
            rq = report_query
        else:
            from src.fetch.ifind_http import ths_report_query

            rq = ths_report_query
        ths = normalize_to_tushare(code)
        try:
            rows = rq([ths], start.isoformat(), end.isoformat())
        except Exception as e:  # noqa: BLE001 · iFinD 任何失败都先分 -4001 与其余
            if "errorcode=-4001" in str(e):
                if pg.fresh:
                    return []
                raise AnnouncementSourceError(
                    "ifind_live",
                    "-4001(歧义:无公告 / 参数错 / 接口不在)且灌库金丝雀不新鲜 ⇒ 不能读成「无公告」",
                ) from e
            raise AnnouncementSourceError("ifind_live", f"{type(e).__name__}: {e!s:.200}") from e
        out: list[dict[str, Any]] = []
        for r in rows:
            if str(r.get("thscode") or ths).split(".")[0] != code:
                continue
            row = ifind_row_to_out(code, r)
            d = row.get("publish_date") or ""
            if d and start.isoformat() <= d <= end.isoformat():
                out.append(row)
        return out

    return ("ifind_live", _leg)


def pg_row_to_out(code: str, r: dict[str, Any]) -> dict[str, Any]:
    d = r.get("ann_date")
    return {
        "code": code,
        "name": str(r.get("sec_name") or ""),
        "title": str(r.get("title") or ""),
        "announcement_type": "",
        "publish_date": getattr(d, "isoformat", lambda: str(d or "")[:10])(),
        "url": "",
        "seq": r.get("seq"),
        "published_at": (r["published_at"].isoformat() if r.get("published_at") else None),
        "data_source": f"pg_company_announcement({r.get('source_vendor') or 'ifind'})",
    }


def ifind_row_to_out(code: str, r: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": code,
        "name": str(r.get("secName") or ""),
        "title": str(r.get("reportTitle") or ""),
        "announcement_type": "",
        "publish_date": str(r.get("reportDate") or "")[:10],
        "url": "",  # pdfURL 是带 token 的短时效签名链接,不外传(同 `announcement_job` 不落库的理由)
        "seq": r.get("seq"),
        "published_at": r.get("ctime"),
        "data_source": "ifind_report_query_live",
    }


# ── 编排 ───────────────────────────────────────────────────────────────────
FullWindowLeg = tuple[str, Callable[[_dt.date, _dt.date], list[dict[str, Any]]]]


def _norm_title(t: Any) -> str:
    return "".join(str(t or "").replace("<em>", "").replace("</em>", "").split())


def _dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一条公告在 iFinD 直查与 PG 各来一份:`seq` 相同或(去空白标题, 日)相同即重复,先到先留."""
    seen: set[tuple[str, ...]] = set()
    out: list[dict[str, Any]] = []
    for r in rows:
        keys: set[tuple[str, ...]] = {
            ("td", _norm_title(r.get("title")), str(r.get("publish_date") or ""))
        }
        if r.get("seq"):
            keys.add(("seq", str(r["seq"])))
        if keys & seen:
            continue
        seen |= keys
        out.append(r)
    return out


def _kw(rows: list[dict[str, Any]], keyword: str) -> list[dict[str, Any]]:
    if not keyword:
        return rows
    return [r for r in rows if keyword in str(r.get("title") or "")]


def _by_date_desc(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda r: str(r.get("publish_date") or ""), reverse=True)


#: 公告数据行上限(DEC-154 有界输出精神 · 防高公告量票 365 天窗撑爆 LLM token)
MAX_ROWS = 100


def finalize_window(
    rows: list[dict[str, Any]],
    *,
    days: int,
    window_start: _dt.date,
    answered_by: str,
    max_rows: int = MAX_ROWS,
    coverage: dict[str, Any] | None = None,
    window_end: _dt.date | None = None,
    window_end_gap: str | None = None,
) -> list[dict[str, Any]]:
    """公告行(已按 publish_date 倒序)→ `[窗口回执, *公告行(≤ max_rows)]`(纯函数 · 单测直测).

    ## 为什么截断必须说出来(ISSUE-0809B · 2026-08-11)

    原实现 `return out[:cap]` 是**静默截断**:调用方无法区分「这段时间真没公告」与
    「被截断了没看到」—— 而治理维的黑天鹅逐项 clean 判定正建立在这个窗口上
    (300776 实测:要 200 天,实际只回溯到 2026-03-13)。

    ## 为什么回执永远在**首行**、而且永远在(ISSUE-0819C2 · 2026-09-18)

    0809B 的回执原来**只在截断时出现、追加在最后一行** —— XXXXXX 实测 F 路据此报「31 条、无 truncated」,
    G 路复核是 `total_matched 157 / earliest_date_covered 2026-01-28`,窗口确被截断,差点漏判
    实控人减持。**纪律靠读的人自觉,同一晚两条路一条守了一条没守。** ⇒
    ① 回执提到首行(先读它才读得到公告);② 带机器可读的 `clean_judgment_allowed`;
    ③ 不截断也出回执 —— 否则「判 clean 前回贴 `total_matched` / `earliest_date_covered`」在最常见的
    未截断窗口上无数可贴,只能退回「没看到回执 = 查全了」那个读法。

    `clean_judgment_allowed` 只答**窗口完整性**:外部源答了整窗(`coverage is None`)∧ 没截断
    ∧ 上界覆盖到下一交易日(`window_end_gap is None` · `#869`)。
    PG 库存档作答(`coverage` · 灌库之后的新公告本次未核)或截断或上界缺口 ⇒ false。
    `earliest_date_covered` = 本次真正检索到的最早日期:截断取最后一条保留行的日期;
    PG 只答后半段取 `covered_from`;其余取窗口起点。`window_end` = 本次检索的上界(含 · 下一交易日)。
    """
    truncated = len(rows) > max_rows
    kept = rows[:max_rows]
    cov = dict(coverage or {})
    if truncated:
        earliest = kept[-1].get("publish_date") if kept else None
    elif cov.get("partial") and cov.get("covered_from"):
        earliest = cov["covered_from"]
    else:
        earliest = window_start.isoformat()
    warnings: list[str] = []
    if cov.get("warning"):
        warnings.append(str(cov.pop("warning")))
    if truncated:
        warnings.append(
            f"⚠️ 结果被截断:要求 {days} 天,命中 {len(rows)} 条只返回最新 {max_rows} 条,"
            f"最早覆盖到 {earliest}。**该日期之前的公告未被检索** —— "
            "不得据此下「无违规/无减持」等 clean 结论(ISSUE-0809B)。"
            "需要完整窗口请缩小 days 分段查询。"
        )
    if window_end_gap:
        warnings.append(f"⚠️ 窗口上界缺口:{window_end_gap}")
    receipt: dict[str, Any] = {
        "_meta": "coverage" if coverage is not None else ("truncated" if truncated else "complete"),
        "clean_judgment_allowed": coverage is None and not truncated and not window_end_gap,
        "answered_by": answered_by,
        "requested_days": days,
        "window_start": window_start.isoformat(),
        "window_end": (window_end.isoformat() if window_end else None),
        "total_matched": len(rows),
        "returned_rows": len(kept),
        "truncated": truncated,
        "earliest_date_covered": earliest,
        **cov,
    }
    if warnings:
        receipt["warning"] = " | ".join(warnings)
    return [receipt, *kept]


def search_announcements(
    code: str,
    keyword: str,
    days: int,
    *,
    today: _dt.date,
    pg: PgCoverage,
    full_window_legs: list[FullWindowLeg],
    max_rows: int = MAX_ROWS,
    window_end: _dt.date | None = None,
    window_end_gap: str | None = None,
) -> list[dict[str, Any]]:
    """纯编排(可注入 · 单测钉终态)· 返回 `[窗口回执, *公告行]` —— 回执永远在首行(`finalize_window`).

    `window_end`(`#869`)= 窗口上界(含)· 生产传「下一交易日」(盘后 / 周末公告的公告日记在那天);
    `window_end_gap` = 上界没能按交易日历定(周历近似)的原因 ⇒ 回执不许判 clean。
    """
    cutoff = today - _dt.timedelta(days=days)
    upper = window_end if window_end is not None and window_end > today else today
    upper_iso = upper.isoformat()
    pg_rows = [
        r
        for r in _kw([pg_row_to_out(code, r) for r in pg.rows], keyword)
        if str(r.get("publish_date") or "") <= upper_iso
    ]
    trace: list[str] = []

    for leg_name, fn in full_window_legs:
        try:
            ext = _kw(fn(cutoff, upper), keyword)
        except AnnouncementSourceError as e:
            trace.append(f"{e.leg}: {e.detail}")
            continue
        except Exception as e:  # noqa: BLE001 · 任何腿的意外异常都只是「这条腿失败」
            trace.append(f"{leg_name}: {type(e).__name__}: {e!s:.200}")
            continue
        return finalize_window(
            _by_date_desc(_dedupe([*ext, *pg_rows])),
            days=days,
            window_start=cutoff,
            answered_by=leg_name,
            max_rows=max_rows,
            window_end=upper,
            window_end_gap=window_end_gap,
        )

    covered = pg.last_fetch.isoformat() if pg.last_fetch else None
    if pg.authoritative:
        return finalize_window(
            _by_date_desc(pg_rows),
            days=days,
            window_start=cutoff,
            answered_by="pg_company_announcement",
            max_rows=max_rows,
            window_end=upper,
            window_end_gap=window_end_gap,
            coverage={
                "covered_through": covered,
                "external_legs_failed": trace,
                "warning": (
                    f"⚠️ 本次只由 PG `company_announcement` 作答(该票在 持仓∪候选池 宇宙内 · 每交易日 17:15 灌库):"
                    f"**{covered} 之前**的公告面完整,之后(今晚新发)的本次未核 ⇒ 只能写「截至该时刻未见」,不许判 clean。"
                    f"iFinD 直查本次故障:{' | '.join(trace) or '—'}"
                ),
            },
        )

    if not pg.partial:
        raise AnnouncementLookupError(
            "source_failure",
            f"iFinD 直查故障且 PG 答不了这个窗口,无法区分「真无公告」与「取不到」· 逐腿:{' | '.join(trace) or '(无外部腿)'} · "
            f"PG 覆盖:in_universe={pg.in_universe} fresh={pg.fresh} covered_from={pg.covered_from} "
            f"last_fetch={pg.last_fetch}",
        )
    return finalize_window(
        _by_date_desc(pg_rows),
        days=days,
        window_start=cutoff,
        answered_by="pg_company_announcement",
        max_rows=max_rows,
        window_end=upper,
        window_end_gap=window_end_gap,
        coverage={
            "partial": f"pg_since_{pg.covered_from}",
            "covered_from": pg.covered_from.isoformat() if pg.covered_from else None,
            "covered_through": covered,
            "external_legs_failed": trace,
            "warning": (
                f"⚠️ 本次只答了窗口的一部分:PG 覆盖 {pg.covered_from} 起到 {covered}(该票入池较晚,之前未灌)"
                f" —— 近 {days} 天其余日子未核,不得据此下「窗口内无公告」结论"
            ),
        },
    )


__all__ = [
    "MAX_ROWS",
    "AnnouncementLookupError",
    "AnnouncementSourceError",
    "PgCoverage",
    "finalize_window",
    "ifind_live_leg",
    "ifind_row_to_out",
    "load_pg_coverage",
    "next_trading_day_pg",
    "pg_row_to_out",
    "resolve_window_end",
    "search_announcements",
    "weekday_after",
]
