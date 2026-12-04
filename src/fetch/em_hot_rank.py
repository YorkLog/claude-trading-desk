"""东财个股人气榜落表 + 盘中现抓读数(DEC-287 F-3 · W2-5 · 2026-10-14 · DEC-230 单写方单源例外)

用户2026-10-13 拍板「热榜接(同花顺 / 东财人气)· 给 DEC-230 iFinD 单写方开单源例外一条 ·
只作拥挤读数进仓位与止损,不定段」。同花顺那一半早已由问财入库(`ifind_wencai.fetch_hot_rank_ifind` 17:15 ·
`hot_rank_daily` · 证据包 Q9「人气#」),**本模块只管东财这一半**,例外只为人气榜开(别的东财接口仍按 DEC-230 下线)。

## 2026-10-14 真调(北京 13:46~14:14 交易时段 · 详见 `docs/audits/receipts/W2-5-2026-10-14.md`)

- **榜单前 100**:东财 `emappdata.eastmoney.com/stockrank/getAllCurrentList`(= `ak.stock_hot_rank_em()` 的**第一跳**)
  返 `{sc: 'SZ002639', rk: 名次, rc: 名次变化, hisRc: 对昨日名次变化}`,**无日期、无计算时刻**,接口硬顶 `pageNo × pageSize ≤ 100`。
  🔴 **不走 `ak.stock_hot_rank_em()` 本体**:它的第二跳(`push2.eastmoney.com/api/qt/ulist.np/get` 补价格 / 涨跌幅 / 名字)在本机经代理
  **14:13 连续 8/8 `ProxyError`**(13:46 那一次通;09-08 记的「3/3 失败」同源),而我们不存价格(收盘行情在 `daily_quotes`)、名字取 PG `stocks.name`,
  这一跳纯属多余的脆弱点 ⇒ 只走第一跳(同一端点同一数据,8/8 通 · 0.2~0.3s)。
- `ak.stock_hot_rank_latest_em(symbol='SZ002639')`:单票 10 行 `item / value`,含 `rank`(1 ~ 5574)· `rankChange` · `hisRankChange` ·
  `marketAllCount`(榜单总数)· **`calcTime`(东财计算时刻 · 带日期 · 分钟级刷新)**;北交所 / 指数 / 无效码返全空值。
  与第一跳同一主机(`emappdata`),本机经代理稳定(hot_keywords 同主机每日在跑)。
- `ak.stock_hot_rank_detail_em(symbol)`:近 366 个自然日的日名次(含周末)+ 新晋 / 铁杆粉丝占比 —— 用于一次性历史补数。
- `hisRankChange` = **昨日名次 − 当前名次**(正 = 比昨日更热;000001 711→608 = +103 · XXXXXX 82→87 = −5 · 601091 95→96 = −1,三票核一致)。

## 设计取舍

- **独立表 `hot_rank_em_daily`**(迁移 0307)而不是 `hot_rank_daily` 加 `market='em'`:后者有四处读方不分来源(见迁移文件头)。
- 宇宙 = 榜单前 100 ∪ 证据包宇宙(`select_persona_universe`):榜外且不在宇宙的票**没有行 = 未采**,不是「榜外冷门」。
- 抓取时点 17:16 = 盘后时点榜(同花顺 17:15 之后),**不是收盘榜**;`calc_time` 记东财自己的计算时刻。
  盘后实测(10-14):15:03 的 `calcTime` 停在 15:00:00,15:35 的 `calcTime` 已是 15:32:00,**收盘后名次仍在动**(000001 584→575 · 300750 105→100 ·
  601091 91→87 · 榜首五只同一批、第 2~4 名换序)⇒ 不存在冻结的收盘榜。定 17:16 而非 15:05:证据包宇宙吃 16:20 的 `market_mainline_daily`
  (今日主线成员),15:05 取宇宙会少一天;名次漂移是个位数 ~ 十位数(全榜 5574 只),对「前 10 / 前 100」档读数影响小。
- 单票口若 `calcTime` 的日期 ≠ 交易日(接口冻结)⇒ 该行**不写**并计 `stale_n`(宁缺不留旧日冒新)。
- 失败一律如实:榜单口失败 / 全部单票失败 / 一行没写 ⇒ 返 `error`(registry 软失败告警);不换源、不静默(DEC-230:失败就报失败)。
- 单票口 / 历史口走 `ak_call`(限频 1.5s + 25s 墙钟 + 熔断 · 本仓调 akshare 的统一入口 · `hot_keywords` 同款),不裸调;
  榜单口是一次 POST(无限频需求),自带 2 次尝试 + 超时。

读方:证据包「■情绪」行与 D0 拥挤读数(并排在同花顺名次旁)· 就绪包「盘中人气 · 东财」段(现抓)。
🔴 读法:**拥挤读数 · 只进仓位与止损 · 不定段**(DEC-253 · 哲学 7);东财 / 同花顺是两套榜,名次不互换、不相减。
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, timezone
from typing import Any

import requests

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TABLE = "hot_rank_em_daily"
SOURCE_VENDOR = "akshare_em"

#: 榜单口硬顶:接口 `pageNo × pageSize ≤ 100`(2026-10-14 真调:pageSize=101 / pageNo=2×100 均返 0 行)
LIST_CAP = 100
#: 榜单口 = `ak.stock_hot_rank_em` 的第一跳(同一端点 · 同一 payload 常量);不走它的第二跳(push2 · 本机 14:13 8/8 ProxyError)
LIST_URL = "https://emappdata.eastmoney.com/stockrank/getAllCurrentList"
LIST_PAYLOAD: dict[str, Any] = {
    "appId": "appId01",
    "globalId": "786e4c21-70dc-435a-93bb-38",
    "marketType": "",
    "pageNo": 1,
    "pageSize": LIST_CAP,
}
#: 宇宙上限(= `chip_persona.UNIVERSE_HARD_CAP` 320 + 余量 · 超出的尾部不取,宇宙函数自己已 no-silent-caps 告警)
MAX_WATCH_CODES = 360
#: 单次 job 墙钟预算(秒):`ak_call` 限频 1.5s/次 ⇒ ~330 只单票口 ≈ 9~10 分钟;超预算停手如实报 `not_attempted_n` + `budget_exhausted`
JOB_BUDGET_SEC = 900.0
#: 连续失败 N 次判「接口整体不可用」停手(不对死端点硬刷)
MAX_CONSECUTIVE_FAIL = 8
#: 盘中现抓(就绪包)单票口总预算(秒):每份包 ≤ 十几只 × 1.5s
LIVE_BUDGET_SEC = 25.0

_CST = timezone(timedelta(hours=8))
_ENDPOINT_LIST = "list_top100"
_ENDPOINT_SINGLE = "latest_by_symbol"
_ENDPOINT_HISTORY = "history_by_symbol"


# ──────────────────────────── 纯函数(可单测 · 不碰 IO)────────────────────────────


def em_symbol(code: str) -> str | None:
    """6 位代码 → 东财 `SHXXXXXX` / `SZ002639`;北交所 / B 股 / 非 6 位 ⇒ None(单票口对它们返全空值 · 2026-10-14 真调)."""
    c = str(code or "").strip()[:6]
    if len(c) != 6 or not c.isdigit():
        return None
    if c[0] == "6":
        return "SH" + c
    if c[0] in "03":
        return "SZ" + c
    return None


def _int(v: Any) -> int | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return round(f)


def _code_of_prefixed(sc: Any) -> str | None:
    s = str(sc or "").strip()
    if len(s) == 8 and s[:2] in ("SH", "SZ", "BJ") and s[2:].isdigit():
        return s[2:]
    return None


def parse_list_records(
    records: Iterable[dict[str, Any]], trade_date: date, pulled_at: datetime
) -> list[dict[str, Any]]:
    """榜单口原始行 `{sc, rk, rc, hisRc}` → 表行(榜单口无计算时刻 ⇒ `calc_time` 取本地抓取时刻 · 名字落库前由 PG `stocks` 补)."""
    out: list[dict[str, Any]] = []
    for r in records or []:
        code = _code_of_prefixed(r.get("sc"))
        rank = _int(r.get("rk"))
        if code is None or rank is None or rank < 1:
            continue
        out.append(
            {
                "trade_date": trade_date,
                "code": code,
                "stock_name": None,
                "hot_rank": rank,
                "rank_universe": None,
                "rank_change": _int(r.get("rc")),
                "his_rank_change": _int(r.get("hisRc")),
                "calc_time": pulled_at,
                "endpoint": _ENDPOINT_LIST,
            }
        )
    return out


def fetch_list_raw(
    *,
    post: Callable[..., Any] | None = None,
    attempts: int = 2,
    timeout: tuple[float, float] = (5.0, 15.0),
) -> list[dict[str, Any]]:
    """榜单前 100 原始行(一次 POST · 自带 `attempts` 次尝试)· 返 `[{sc, rk, rc, hisRc}]` · 失败抛 RuntimeError(带真因)."""
    send = post or requests.post
    last: Exception | None = None
    for i in range(max(1, attempts)):
        try:
            r = send(LIST_URL, json=LIST_PAYLOAD, timeout=timeout)
            r.raise_for_status()
            body = r.json()
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, list) or not data:
                raise ValueError(f"榜单口返空 · message={str((body or {}).get('message'))[:60]}")
            return data
        except Exception as e:  # noqa: BLE001 · 重试用尽后在循环外带真因抛
            last = e
            if i + 1 < attempts:
                time.sleep(1.0)
    raise RuntimeError(
        f"东财榜单口 {attempts} 次失败 · {type(last).__name__}: {last!s:.120}"
    ) from last


def parse_calc_time(v: Any) -> datetime | None:
    """东财 `calcTime`(`2026-10-14 13:46:00` · 北京时间 · 无时区)→ aware datetime."""
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=_CST)
    except ValueError:
        return None


def parse_latest_records(
    records: Iterable[dict[str, Any]], code: str, trade_date: date
) -> tuple[str, dict[str, Any] | None]:
    """`stock_hot_rank_latest_em` 的 `item / value` 行 → (状态, 表行).

    状态:`ok` 有名次且 calcTime 是 trade_date 当天 · `none` 接口无此票名次(北交所 / 无效码 / 停牌新股 …)·
    `stale` 有名次但 calcTime 日期 ≠ trade_date(接口冻结 / 跨日 ⇒ 不写)· `bad` 名次 < 1 或非数。
    """
    m = {str(r.get("item")): r.get("value") for r in records or []}
    rank = _int(m.get("rank"))
    if rank is None:
        return "none", None
    if rank < 1:
        return "bad", None
    calc = parse_calc_time(m.get("calcTime"))
    if calc is None or calc.date() != trade_date:
        return "stale", None
    return "ok", {
        "trade_date": trade_date,
        "code": str(code)[:6],
        "stock_name": None,
        "hot_rank": rank,
        "rank_universe": _int(m.get("marketAllCount")),
        "rank_change": _int(m.get("rankChange")),
        "his_rank_change": _int(m.get("hisRankChange")),
        "calc_time": calc,
        "endpoint": _ENDPOINT_SINGLE,
    }


def parse_history_records(
    records: Iterable[dict[str, Any]],
    code: str,
    *,
    is_trading_day: Callable[[date], bool],
    since: date | None = None,
) -> list[dict[str, Any]]:
    """`stock_hot_rank_detail_em` 的日名次 → 表行(只留交易日 · 周末的名次东财也算,但同花顺侧没有,不混).

    `since`:窗口下界 —— **先按窗口筛再查交易日历**(2026-10-14 首次真跑:接口回 366 日含上一年,
    逐日查日历撞「year 2025 not loaded」整批崩;窗口外的日子本来就不要,不该去问日历)。
    """
    out: list[dict[str, Any]] = []
    for r in records or []:
        t = str(r.get("时间") or "")[:10]
        try:
            d = date.fromisoformat(t)
        except ValueError:
            continue
        if since is not None and d < since:
            continue
        rank = _int(r.get("排名"))
        if rank is None or rank < 1 or not is_trading_day(d):
            continue
        out.append(
            {
                "trade_date": d,
                "code": str(code)[-6:],
                "stock_name": None,
                "hot_rank": rank,
                "rank_universe": None,
                "rank_change": None,
                "his_rank_change": None,
                "calc_time": None,
                "endpoint": _ENDPOINT_HISTORY,
            }
        )
    return out


def merge_rows(*groups: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """按 code 合并多路表行:**后者覆盖前者**(单票口字段比榜单口全,放后面)."""
    out: dict[str, dict[str, Any]] = {}
    for g in groups:
        for r in g:
            out[str(r["code"])] = r
    return out


# ──────────────────────────── IO ────────────────────────────

_SQL_UPSERT = f"""
INSERT INTO {TABLE}
    (trade_date, code, stock_name, hot_rank, rank_universe, rank_change, his_rank_change,
     calc_time, endpoint, source_vendor)
VALUES
    (%(trade_date)s, %(code)s, %(stock_name)s, %(hot_rank)s, %(rank_universe)s, %(rank_change)s,
     %(his_rank_change)s, %(calc_time)s, %(endpoint)s, %(source_vendor)s)
ON CONFLICT (trade_date, code) DO UPDATE SET
    stock_name      = COALESCE(EXCLUDED.stock_name, {TABLE}.stock_name),
    hot_rank        = EXCLUDED.hot_rank,
    rank_universe   = COALESCE(EXCLUDED.rank_universe, {TABLE}.rank_universe),
    rank_change     = COALESCE(EXCLUDED.rank_change, {TABLE}.rank_change),
    his_rank_change = COALESCE(EXCLUDED.his_rank_change, {TABLE}.his_rank_change),
    calc_time       = COALESCE(EXCLUDED.calc_time, {TABLE}.calc_time),
    endpoint        = EXCLUDED.endpoint,
    source_vendor   = EXCLUDED.source_vendor,
    pulled_at       = now()
"""


_SQL_INSERT_IGNORE = (
    _SQL_UPSERT.split("ON CONFLICT")[0].rstrip() + " ON CONFLICT (trade_date, code) DO NOTHING"
)


def upsert_rows(rows: Iterable[dict[str, Any]], conn: Any | None = None) -> int:
    """幂等 upsert(同 trade_date × code 后写覆盖)· 返写入行数 · `conn` 给测试注入(TEMP 表)."""
    batch = [{**r, "source_vendor": SOURCE_VENDOR} for r in rows]
    if not batch:
        return 0
    if conn is not None:
        with conn.cursor() as cur:
            cur.executemany(_SQL_UPSERT, batch)
        return len(batch)
    with db_session() as c, c.cursor() as cur:
        cur.executemany(_SQL_UPSERT, batch)
    return len(batch)


def table_exists(conn: Any) -> bool:
    """`to_regclass` 探表 · 探针自己挂 ⇒ 按未建(与 `evidence_pack._table_exists` 同款)."""
    try:
        row = conn.execute("SELECT to_regclass(%s) AS t", (f"public.{TABLE}",)).fetchone()
        return bool(row and (row["t"] if isinstance(row, dict) else row[0]))
    except Exception:  # noqa: BLE001
        return False


def watch_codes(conn: Any, cap: int = MAX_WATCH_CODES) -> tuple[list[str], str]:
    """要取单票名次的宇宙:证据包宇宙(`select_persona_universe`)· 取不到退「持仓 ∪ 候选池」· 返 (码, 来源说明)."""
    try:
        from src.fetch.chip_persona import select_persona_universe

        codes = [str(u["code"])[:6] for u in select_persona_universe(conn) if u.get("code")]
        if codes:
            return list(dict.fromkeys(codes))[:cap], "persona_universe"
    except Exception as e:  # noqa: BLE001 · 宇宙函数挂了不该让整个 job 白跑
        logger.warning(
            f"em_hot_rank · 证据包宇宙取不到 · 退持仓∪候选池 · {type(e).__name__}: {e!s:.120}"
        )
        with contextlib.suppress(Exception):
            conn.rollback()
    rows = conn.execute(
        "SELECT code FROM holdings WHERE closed_at IS NULL "
        "UNION SELECT code FROM candidate_pool WHERE removed_at IS NULL"
    ).fetchall()
    codes = [str(r["code"] if isinstance(r, dict) else r[0])[:6] for r in rows]
    return sorted(set(codes))[:cap], "holdings_pool_fallback"


def stock_names(conn: Any, codes: Iterable[str]) -> dict[str, str]:
    """铁律 12:名字取 PG `stocks.name`,不凭接口附带的名字/印象."""
    cs = sorted({str(c)[:6] for c in codes if c})
    if not cs:
        return {}
    rows = conn.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (cs,)).fetchall()
    out: dict[str, str] = {}
    for r in rows:
        k, v = (r["code"], r["name"]) if isinstance(r, dict) else (r[0], r[1])
        if v:
            out[str(k)] = str(v)
    return out


def _default_call() -> Callable[..., Any]:
    from src.mcp_servers._helpers import ak_call

    return ak_call


def _records(df: Any) -> list[dict[str, Any]]:
    from src.mcp_servers._helpers import df_to_records

    return df_to_records(df)


def run_hot_rank_em(
    td: date | None = None,
    *,
    call: Callable[..., Any] | None = None,
    to_records: Callable[[Any], list[dict[str, Any]]] | None = None,
    list_fetch: Callable[[], list[dict[str, Any]]] | None = None,
    budget_sec: float = JOB_BUDGET_SEC,
) -> dict[str, Any]:
    """17:16 落一份东财人气榜快照:榜单前 100 + 证据包宇宙逐票名次 → `hot_rank_em_daily`.

    返 dict:`error` 键在「表不存在 / 榜单口失败 / 单票口全败 / 一行没写」时才有(走 registry 软失败告警);
    其余计数键(`list_rows` · `single_ok` · `none_n` · `stale_n` · `unsupported_n` · `fail_n` · `not_attempted_n` …)只供读。
    """
    d = td or today_cn()
    call = call or _default_call()
    to_records = to_records or _records
    list_fetch = list_fetch or fetch_list_raw
    started = time.monotonic()
    pulled_at = now_cn()
    res: dict[str, Any] = {"table": TABLE, "trade_date": d.isoformat(), "status": "ok"}

    with db_session() as conn:
        if not table_exists(conn):
            res.update(
                status="fail", error=f"{TABLE} 表不存在(迁移 0307 未跑 · 铁律 35 原子部署单元)"
            )
            logger.error(f"em_hot_rank · {res['error']}")
            return res
        codes, src = watch_codes(conn)
    res["watch_source"] = src
    res["watch_n"] = len(codes)

    # ① 榜单前 100(一次 POST · 只走第一跳)
    list_rows: list[dict[str, Any]] = []
    try:
        list_rows = parse_list_records(list_fetch(), d, pulled_at)
    except Exception as e:  # noqa: BLE001 · 榜单口失败 ⇒ 单票口照取,但整体要报
        res["list_failed"] = True
        res["list_error"] = f"{type(e).__name__}: {e!s:.150}"
        logger.error(f"em_hot_rank · 榜单前 100 口失败 · {res['list_error']}")
    res["list_rows"] = len(list_rows)
    in_list = {r["code"] for r in list_rows}

    # ② 宇宙逐票名次(榜单里已有名次的票不再单查)
    todo = [c for c in codes if c not in in_list]
    single_rows: list[dict[str, Any]] = []
    counts = {"ok": 0, "none": 0, "stale": 0, "bad": 0, "unsupported": 0, "fail": 0}
    consecutive_fail = 0
    first_err = ""
    not_attempted = 0
    for i, c in enumerate(todo):
        sym = em_symbol(c)
        if sym is None:
            counts["unsupported"] += 1
            continue
        if time.monotonic() - started > budget_sec:
            not_attempted = len(todo) - i
            res["budget_exhausted"] = True
            break
        if consecutive_fail >= MAX_CONSECUTIVE_FAIL:
            not_attempted = len(todo) - i
            res["aborted_consecutive_fail"] = True
            break
        try:
            st, row = parse_latest_records(
                to_records(call("stock_hot_rank_latest_em", symbol=sym)), c, d
            )
            consecutive_fail = 0
        except Exception as e:  # noqa: BLE001 · 一票失败记一笔继续
            counts["fail"] += 1
            consecutive_fail += 1
            first_err = first_err or f"{c}:{type(e).__name__}: {e!s:.100}"
            continue
        counts[st] += 1
        if row is not None:
            single_rows.append(row)

    # 榜单口无日期戳,单票口的 `calcTime` 是它唯一的旁证:单票口全是「计算时刻非今日」而一个当日的都没有 ⇒
    # 接口整体停在旧日(盘前 / 冻结),同一时刻拿到的榜单前 100 也不可信 ⇒ 一并不写(宁缺不留旧日冒新)
    if counts["stale"] and not counts["ok"] and list_rows:
        res["list_dropped_stale"] = True
        list_rows = []
    merged = merge_rows(list_rows, single_rows)
    try:
        with db_session() as conn:
            names = stock_names(conn, merged)
    except Exception as e:  # noqa: BLE001 · 名字只是便利列,查不到不该丢掉名次
        names = {}
        logger.warning(f"em_hot_rank · 名字回填失败(名次照写)· {type(e).__name__}: {e!s:.100}")
    for r in merged.values():
        r["stock_name"] = names.get(r["code"]) or r.get("stock_name")
    written = upsert_rows(merged.values())

    res.update(
        single_ok=counts["ok"],
        none_n=counts["none"],
        stale_n=counts["stale"],
        bad_n=counts["bad"],
        unsupported_n=counts["unsupported"],
        fail_n=counts["fail"],
        not_attempted_n=not_attempted,
        written=written,
        took_sec=round(time.monotonic() - started, 1),
    )
    if first_err:
        res["first_fail"] = first_err
    # 失败如实说(registry 软失败 = 带 `error` 键)
    errs: list[str] = []
    if res.get("list_failed"):
        errs.append(f"榜单前 100 口失败:{res['list_error']}")
    if todo and counts["ok"] == 0 and counts["fail"] > 0:
        errs.append(f"单票口 {counts['fail']} 只全部失败:{first_err}")
    if written == 0:
        errs.append("一行没写")
    if errs:
        res["status"] = "fail" if written == 0 else "partial"
        res["error"] = " ; ".join(errs)[:300]
    elif counts["fail"] or not_attempted:
        res["status"] = "partial"
    logger.info(f"em_hot_rank · {res}")
    return res


@scheduled_job(
    trigger="cron",
    operation="fetch_hot_rank_em",
    trading_day_only=True,
    hour=17,
    minute=16,
    day_of_week="mon-fri",
)
def job_fetch_hot_rank_em() -> dict[str, Any]:
    """每交易日 17:16 · 东财个股人气榜快照 → hot_rank_em_daily(DEC-287 F-3 · DEC-230 单源例外 · 同花顺 17:15 之后).

    拥挤读数 · 只进仓位与止损 · 不定段。读方:证据包「■情绪」与 D0 读数(并排同花顺名次)· 就绪包「盘中人气 · 东财」。
    """
    return run_hot_rank_em()


# ──────────────────────────── 一次性历史补数(迁移批准后由人决定跑不跑)────────────────────────────


def backfill_history(
    codes: Iterable[str],
    *,
    days: int = 45,
    call: Callable[..., Any] | None = None,
    to_records: Callable[[Any], list[dict[str, Any]]] | None = None,
    is_trading_day: Callable[[date], bool] | None = None,
    conn: Any | None = None,
    apply: bool = False,
) -> dict[str, Any]:
    """`stock_hot_rank_detail_em` 近 366 日名次 → 只取最近 `days` 个自然日里的交易日 · 让「近 N 日最好」第一天就有底.

    默认 `apply=False` 只数不写。口径提醒:东财日名次是它事后定稿的日值,**与 17:16 时点榜不是同一刻**
    (2026-10-15 对账:抽 60 只 0 相等 · 相对差中位 18.9% ⇒ 读方窗里含补数行时印口径),
    行标 `endpoint='history_by_symbol'`;**只补不覆盖** —— 同 (日, 码) 已有时点榜行就保留时点榜(`DO NOTHING`)。
    """
    from src.calendar import is_trading_day as _itd

    call = call or _default_call()
    to_records = to_records or _records
    itd = is_trading_day or _itd
    floor = today_cn() - timedelta(days=days)
    if is_trading_day is None:  # 手动入口(独立进程)没人替它预加载日历 ⇒ 窗口涉及的年份现加载
        from src.calendar import load_calendar_into_memory

        load_calendar_into_memory(sorted({floor.year, today_cn().year}))
    rows: list[dict[str, Any]] = []
    fail: list[str] = []
    for c in codes:
        sym = em_symbol(c)
        if sym is None:
            continue
        try:
            recs = to_records(call("stock_hot_rank_detail_em", symbol=sym))
        except Exception as e:  # noqa: BLE001
            fail.append(f"{c}:{type(e).__name__}")
            continue
        rows.extend(
            r
            for r in parse_history_records(recs, c, is_trading_day=itd, since=floor)
            if r["trade_date"] >= floor
        )
    written = 0
    if apply and rows:
        batch = [{**r, "source_vendor": SOURCE_VENDOR} for r in rows]
        if conn is not None:
            with conn.cursor() as cur:
                cur.executemany(_SQL_INSERT_IGNORE, batch)
        else:
            with db_session() as c2, c2.cursor() as cur:
                cur.executemany(_SQL_INSERT_IGNORE, batch)
        written = len(batch)
    return {
        "rows": len(rows),
        "written": written,
        "fail_n": len(fail),
        "fail": fail[:5],
        "applied": apply,
    }


# ──────────────────────────── 盘中现抓读数(就绪包「盘中人气 · 东财」)────────────────────────────

READING_NOTE = "拥挤读数:只进仓位与止损,不定段 · 与同花顺名次是两套榜,不互换"


def live_rank_lines(
    codes: Iterable[str],
    names: dict[str, str] | None = None,
    *,
    top_n: int = 10,
    budget_sec: float = LIVE_BUDGET_SEC,
    call: Callable[..., Any] | None = None,
    to_records: Callable[[Any], list[dict[str, Any]]] | None = None,
    list_fetch: Callable[[], list[dict[str, Any]]] | None = None,
    name_lookup: Callable[[list[str]], dict[str, str]] | None = None,
) -> list[str]:
    """就绪包段:东财榜单前 `top_n` + 持仓逐只名次(现抓 · 任一步失败只少那一步并如实说「没读成」).

    名字取 PG `stocks.name`(铁律 12 · 榜单口不带名字):`names` 给持仓的,榜单前 N 的由 `name_lookup` 现查。
    """
    call = call or _default_call()
    to_records = to_records or _records
    list_fetch = list_fetch or fetch_list_raw
    names = dict(names or {})
    started = time.monotonic()
    stamp = now_cn().strftime("%H:%M")
    out = [f"## 盘中人气 · 东财(AKShare 单源例外 DEC-287 F-3 · 抓取 {stamp} · {READING_NOTE})"]

    by_rank: dict[str, int] = {}
    try:
        lst = parse_list_records(list_fetch(), today_cn(), now_cn())
        by_rank = {r["code"]: r["hot_rank"] for r in lst}
        top = sorted(lst, key=lambda r: r["hot_rank"])[:top_n]
        if name_lookup is not None:
            with contextlib.suppress(Exception):  # 名字只是便利,查不到名次照印
                names.update(name_lookup([r["code"] for r in top if r["code"] not in names]))
        out.append(
            "- 前 "
            + str(top_n)
            + ":"
            + " · ".join(
                f"{r['hot_rank']}. {r['code']} {names.get(r['code'], '')}".rstrip() for r in top
            )
        )
    except Exception as e:  # noqa: BLE001
        out.append(f"- 榜单前 {top_n} 没读成({type(e).__name__})—— 不是榜外")

    cs = [str(c)[:6] for c in codes if c]
    parts: list[str] = []
    for c in cs:
        label = f"{c} {names.get(c, '')}".strip()
        if c in by_rank:
            parts.append(f"{label} 第 {by_rank[c]} 名")
            continue
        sym = em_symbol(c)
        if sym is None:
            parts.append(f"{label} 东财口不覆盖(北交所 / B 股)")
            continue
        if time.monotonic() - started > budget_sec:
            parts.append(f"{label} 未取(现抓预算 {budget_sec:.0f}s 用尽)")
            continue
        try:
            st, row = parse_latest_records(
                to_records(call("stock_hot_rank_latest_em", symbol=sym)), c, today_cn()
            )
        except Exception as e:  # noqa: BLE001
            parts.append(f"{label} 没读成({type(e).__name__})")
            continue
        if row is None:
            why = {"none": "东财无名次", "stale": "东财计算时刻非今日", "bad": "名次异常"}[st]
            parts.append(f"{label} {why}")
        else:
            tot = row.get("rank_universe")
            parts.append(f"{label} 第 {row['hot_rank']} 名" + (f"(共 {tot})" if tot else ""))
    if cs:
        out.append("- 持仓:" + " · ".join(parts))
    return out


__all__ = [
    "JOB_BUDGET_SEC",
    "LIST_CAP",
    "TABLE",
    "backfill_history",
    "em_symbol",
    "job_fetch_hot_rank_em",
    "live_rank_lines",
    "merge_rows",
    "parse_history_records",
    "parse_latest_records",
    "parse_list_records",
    "run_hot_rank_em",
    "upsert_rows",
    "watch_codes",
]


def main(argv: list[str] | None = None) -> int:
    """手动入口:`python -m src.fetch.em_hot_rank [--backfill-history [--apply]]`(默认跑一次当日快照)."""
    import argparse

    ap = argparse.ArgumentParser(description="东财人气榜落表(DEC-287 F-3)")
    ap.add_argument(
        "--backfill-history", action="store_true", help="近 N 日历史名次补数(默认只数不写)"
    )
    ap.add_argument("--days", type=int, default=45)
    ap.add_argument("--apply", action="store_true", help="历史补数真写(默认 dry-run)")
    args = ap.parse_args(argv)
    if args.backfill_history:
        with db_session() as conn:
            codes, _src = watch_codes(conn)
        print(backfill_history(codes, days=args.days, apply=args.apply))
        return 0
    print(run_hot_rank_em())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
