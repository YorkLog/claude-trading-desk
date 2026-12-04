"""腾讯 3 秒成交窗 —— iFinD 行情池烧穿(-4302)时主动大单 / 大单档的应急源(2026-10-15 夜 ·用户(略))

## 它是什么(10-15 夜真调 · 不是照搬文档)

tushare 爬虫口 `realtime_tick(src='tx')` 背后是腾讯 `stock.gtimg.cn/data/index.php?appn=detail` ——
**每行 = 交易所 Level-1 一次 3 秒快照之间的成交**(`XXXXXX` 10-15:`09:30:00 / 09:30:03 / 09:30:06 …`),
字段 `序号 / 时刻 / 价 / 价变 / 量(手)/ 额(元)/ 性质 B 买盘 · S 卖盘 · M 中性`。
⇒ 与系统大单口径(`IfindAdapter.fetch_large_orders` = iFinD `snap_shot` 3 秒档差分 · DEC-026 50 万 / N 股)
**同一个颗粒度**,差别只在主动方向:

| | iFinD 3 秒档 | 腾讯 3 秒窗 |
|---|---|---|
| 方向 | 外盘 / 内盘累计量之差 ⇒ 一档里**两侧分开计** | 整窗**一个**性质(B / S / M)⇒ 整窗额归一侧 |
| 09:25 集合竞价撮合 | 两侧都 0 ⇒ neutral | 腾讯标 B/S ⇒ **本模块强制按 neutral**(撮合不是主动成交)|

## 为什么不直接调 tushare `realtime_tick`

它从第 0 页翻到底、每页 `sleep(0.5)`:整日一票 70 页 ≈ 59 秒(10-15 夜实测)。腾讯另有 `action=timeline`
一次返全部页的时段边界 ⇒ 知道页数就能并发取,且**进程内按页缓存**:同一票当天第二次起只重取最后一页与新页
(盘中每 5 分钟 ≈ 1~2 页)。来源与 tushare 爬虫口相同,只是翻页方式不同。

## 主动大单分档(应急口径 · 如实标)

按**窗成交额**分档(与 tushare `moneyflow` 的单笔分档同线:特大 ≥100 万 · 大 20 万~100 万):
`large_net` = 特大档 B 额 − S 额 · `big_net` = 大档 B − S · 主力 = 两档之和(系统「超大 + 大」口径)。
⚠️ iFinD 实时的 `largeNetInflow` / `bigNetInflow` 是**委托单**分档(同花顺还原),本模块是**成交窗**分档 ——
拆单在 3 秒内成交会并进一窗、跨窗的看不出来 ⇒ 两者方向一般一致、绝对额不可直接比。

只给**最近一个交易日**:腾讯不分日期返最近一个交易日 ⇒ 时段表首字段的日期 ≠ 请求日 ⇒ 抛错(不拿别日的窗冒充请求日)。
默认请求日 = 今天;2026-11-06 起盘后「主动买卖差」尾盘那一半的**开盘前补跑**(`large_orders_job.job_large_orders_tail_preopen`)
传 `day=上一交易日` —— 下一交易日开盘前腾讯的「最近一个交易日」仍是它;开盘后就换成新的一天,请求日对不上照抛错(过了就补不回)。
🔴 2026-11-09(台账 #1148):开盘前补跑对 iFinD「有成交而 buyVolume / sellVolume 全空」「返 0 行」的非北交所票**直接退腾讯**
(不等烧穿 · 11-09 08:30 深市 10 只全败 · 08:33 实测 `windows('002436', day=11-06)` 给 4,741 窗带方向)· 行标 `SOURCE_TX_PREOPEN`。
🔴 **不覆盖北交所**(920 / 8xx / 4xx · 腾讯分笔不给 · 10-16 / 10-23 / 10-29 / 10-30 / 11-06 五个烧穿日北交所全 0 只)⇒
调用方要先把北交所分出去如实写「缺 · 腾讯不覆盖」(`is_bj` · `ifind_adapter` 两条应急路),不要等它报「最近交易日 空」。
"""

from __future__ import annotations

import ast
import datetime as _dt
import threading
import time as _time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.core.time_utils import is_intraday_cn, today_cn

logger = get_logger("fetch")

_URL = "https://stock.gtimg.cn/data/index.php"
_HEADERS = {"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
_TIMEOUT_S = 6
_WORKERS = 3
#: 同一票两次调用间隔小于它 ⇒ 直接用缓存(MCP 连问 / 同一轮多读方)
FRESH_S = 15
SOURCE_TX = "tx_tick_emergency"
#: 开盘前补跑退腾讯的行标(不是烧穿应急:iFinD 那只票上一交易日方向全空 / 返 0 行 · 台账 #1148 · `large_orders_job.run_tail_preopen`)
SOURCE_TX_PREOPEN = "tx_tick_preopen"
#: 窗成交额分档(元)· 与 tushare `moneyflow` 单笔分档同线
SUPER_AMOUNT = 1_000_000
BIG_AMOUNT = 200_000
AUCTION_TIME = "09:25:00"
#: 连续竞价收盘截止(与 iFinD 大单窗 `09:24~15:01` 同)· 之后是创业板 / 科创板盘后定价成交,不计
CLOSE_CUT = "15:01:00"
CALIBER = (
    "腾讯 3 秒成交窗(与 tushare realtime_tick(src='tx') 同源)· 整窗按 B/S 性质归一侧 · 09:25 撮合按中性 · "
    "特大 = 窗额 ≥100 万 · 大 = 20~100 万 —— iFinD 行情池本周烧穿的应急口径,与 iFinD 委托分档不可直接比额"
)


@dataclass(frozen=True)
class Window:
    """一个 3 秒成交窗."""

    time: str  # HH:MM:SS
    price: float
    shares: int
    amount: float
    side: str  # buy / sell / neutral


def is_bj(code: str) -> bool:
    """北交所码(920 / 8xx / 4xx · 带不带后缀都认)· 腾讯分笔不覆盖它们(纯函数)."""
    c = code.strip().upper()
    raw, _, mkt = c.partition(".")
    if mkt:
        return mkt == "BJ"
    return raw.startswith(("4", "8", "92"))


def tx_symbol(code: str) -> str:
    """6 位码 / 带后缀码 → 腾讯 `szXXXXXX`(纯函数)."""
    c = code.strip().upper()
    raw, _, mkt = c.partition(".")
    if not mkt:
        mkt = (
            "SH"
            if raw.startswith(("5", "6", "9")) and not raw.startswith("92")
            else ("BJ" if raw.startswith(("4", "8", "92")) else "SZ")
        )
    return f"{mkt.lower()}{raw}"


def parse_page(text: str) -> list[Window]:
    """一页 `action=data` 响应 → 窗(纯函数)· 行形如 `0/09:25:00/314.98/4.98/5623/177113254/B`."""
    i = text.find("[")
    if i < 0:
        return []
    arr = ast.literal_eval(text[i:].rstrip().rstrip(";"))
    if len(arr) < 2 or not arr[1]:
        return []
    out: list[Window] = []
    for item in str(arr[1]).split("|"):
        f = item.split("/")
        if len(f) < 7:
            continue
        t = f[1]
        if t > CLOSE_CUT:
            continue
        side = {"B": "buy", "S": "sell"}.get(f[6].strip(), "neutral")
        if t <= AUCTION_TIME:
            side = "neutral"
        try:
            out.append(Window(t, float(f[2]), int(f[4]) * 100, float(f[5]), side))
        except ValueError:
            continue
    return out


def parse_timeline(text: str) -> tuple[str, int]:
    """`action=timeline` 响应 → (yyyymmdd, 页数)(纯函数)."""
    i = text.find("[")
    if i < 0:
        return "", 0
    arr = ast.literal_eval(text[i:].rstrip().rstrip(";"))
    day = str(arr[0]) if arr else ""
    spans = str(arr[1]) if len(arr) > 1 else ""
    return day, (len(spans.split("|")) if spans else 0)


_LOCAL = threading.local()


def _get(params: dict[str, Any]) -> str:
    """每线程一个 Session(复用连接)· 失败重试一次.

    10-15 夜实测:本机经代理,每页新建连接并发 6 路 ⇒ TLS 握手超时;复用连接顺序取 5 页 0.6 秒。
    """
    import requests

    sess = getattr(_LOCAL, "sess", None)
    if sess is None:
        sess = _LOCAL.sess = requests.Session()
    err: Exception | None = None
    for _ in range(2):
        try:
            r = sess.get(_URL, params=params, headers=_HEADERS, timeout=_TIMEOUT_S)
            r.raise_for_status()
            return r.text
        except Exception as e:  # noqa: BLE001 · 重试一次再抛
            err = e
    assert err is not None
    raise err


#: `{(symbol, yyyymmdd): (取数时刻, {页号: [窗]})}` · 按最近使用保留 `_CACHE_MAX` 只
#: (收盘后分钟线归档一次过 ~450 只 · 全留约 200MB ⇒ 只留最近要过的,盘中持仓 / 读数票自然常驻)
_CACHE: dict[tuple[str, str], tuple[float, dict[int, list[Window]]]] = {}
_CACHE_MAX = 200
#: 被挤出的那只距上次取数不到这么久 ⇒ 上限小于工作集(刚用过就被挤 = 下一轮必整日重取)
_THRASH_S = 600.0
_last_thrash_warn = 0.0


def reset() -> None:
    _CACHE.clear()


def _warn_if_thrashing(evicted: tuple[str, str], evicted_t: float, now: float) -> bool:
    """盘中刚用过的票被挤出 ⇒ 告警(每分钟最多一条)· 返回是否判为来回挤.

    只在连续竞价时段判:收盘后分钟线归档顺序过 ~450 只、每只只用一次,挤出它们是正常淘汰不是来回挤。
    """
    global _last_thrash_warn
    if now - evicted_t >= _THRASH_S or not is_intraday_cn():
        return False
    if now - _last_thrash_warn >= 60:
        _last_thrash_warn = now
        logger.warning(
            f"tx_tick · 缓存来回挤:{evicted[0]} {now - evicted_t:.0f}s 前刚用过就被挤出 · "
            f"上限 {_CACHE_MAX} < 工作集 ⇒ 下一轮整日重取(取页随时刻线性涨)· 调大 `_CACHE_MAX`"
        )
    return True


def windows(code: str, now: float | None = None, day: _dt.date | None = None) -> list[Window]:
    """请求日(默认今天)全部 3 秒成交窗(按时刻升序)· 进程内按页增量缓存 · 源日期 ≠ 请求日 ⇒ 抛 `DataSourceError`.

    `day` 只在「开盘前补上一交易日」时传(腾讯只给最近一个交易日 ⇒ 请求日必须恰是它)。
    """
    sym = tx_symbol(code)
    today = today_cn().strftime("%Y%m%d")
    want = day.strftime("%Y%m%d") if day is not None else today
    t = now if now is not None else _time.time()
    key = (sym, want)
    hit = _CACHE.get(key)
    if hit and t - hit[0] < FRESH_S:
        return [w for p in sorted(hit[1]) for w in hit[1][p]]
    try:
        src_day, n_pages = parse_timeline(_get({"appn": "detail", "action": "timeline", "c": sym}))
    except Exception as e:
        raise DataSourceError(
            component="fetch/tx_tick",
            operation="timeline",
            root_cause=f"腾讯分笔时段表取不到 · {sym} · {type(e).__name__}: {e!s:.100}",
        ) from e
    if src_day != want:
        what = f"今天 {today}" if want == today else f"请求日 {want}"
        raise DataSourceError(
            component="fetch/tx_tick",
            operation="timeline",
            root_cause=(
                f"腾讯分笔最近交易日 {src_day or '空'} ≠ {what} · 盘前 / 停牌 / 已开新一天 / 北交所 ⇒ "
                "不拿别日的窗冒充请求日"
            ),
        )
    pages = dict(hit[1]) if hit else {}
    # 已缓存的最后一页可能还没满 ⇒ 连同新页一起重取
    start = max(pages) if pages else 0
    todo = list(range(start, n_pages))

    def _one(p: int) -> tuple[int, list[Window]]:
        return p, parse_page(_get({"appn": "detail", "action": "data", "c": sym, "p": p}))

    with ThreadPoolExecutor(max_workers=_WORKERS) as ex:
        for p, ws in ex.map(_one, todo):
            pages[p] = ws
    _CACHE.pop(key, None)
    _CACHE[key] = (t, pages)
    while len(_CACHE) > _CACHE_MAX:
        old_key = next(iter(_CACHE))
        old_t, _old_pages = _CACHE.pop(old_key)
        _warn_if_thrashing(old_key, old_t, t)
    logger.info(f"tx_tick · {sym} {want} · 共 {n_pages} 页 · 本次取 {len(todo)} 页")
    return [w for p in sorted(pages) for w in pages[p]]


def large_orders(
    code: str,
    min_amount: int = 500_000,
    min_shares: int = 5_000,
    now: float | None = None,
    day: _dt.date | None = None,
    source: str = SOURCE_TX,
) -> list[dict[str, Any]]:
    """请求日(默认今天)大单窗(DEC-026 阈值 · 与 `IfindAdapter.fetch_large_orders` 同形:datetime / price / shares / amount / side …).

    每行带 `source`(默认 `SOURCE_TX` · 落库时照它写供数源 · 2026-11-06 B3:烧穿日腾讯数曾被一律标成 ifind);
    开盘前补跑退腾讯传 `SOURCE_TX_PREOPEN`(#1148 · 行标照实:那天 iFinD 没烧穿,是这只票 iFinD 方向全空 / 返 0 行)。
    """
    raw = code.strip().upper().split(".")[0]
    d = (day or today_cn()).isoformat()
    out: list[dict[str, Any]] = []
    for w in windows(code, now=now, day=day):
        if w.amount < min_amount and w.shares < min_shares:
            continue
        out.append(
            {
                "datetime": f"{d} {w.time}",
                "code": raw,
                "price": w.price,
                "shares": w.shares,
                "amount": w.amount,
                "side": w.side,
                "buy_shares": w.shares if w.side == "buy" else 0,
                "sell_shares": w.shares if w.side == "sell" else 0,
                "source": source,
            }
        )
    return out


def _label(t: str) -> str | None:
    """3 秒窗时刻 → iFinD 1 分钟 bar 标签 `HH:MM`(纯函数 · 标签 = 分钟末).

    10-15 对 PG `intraday_bars_daily`(iFinD 写)XXXXXX 逐根核出的规则:09:25 撮合 ⇒ 09:30 那根;
    `HH:MM:ss` ⇒ 下一分钟(09:30:00 的窗进 09:31);11:30 / 15:00 收口(收盘集合竞价 15:00:00 ⇒ 15:00)。
    """
    try:
        h, m = int(t[:2]), int(t[3:5])
    except ValueError:
        return None
    if (h, m) < (9, 30):
        return "09:30"
    m += 1
    if m == 60:
        h, m = h + 1, 0
    lab = f"{h:02d}:{m:02d}"
    if "11:30" < lab <= "13:00":
        return "11:30" if lab <= "11:31" else None
    if lab > "15:00":
        return "15:00"
    return lab


def _session_labels() -> list[str]:
    out = ["09:30"]
    for h, m0, m1 in ((9, 31, 59), (10, 0, 59), (11, 0, 30), (13, 1, 59), (14, 0, 59)):
        out += [f"{h:02d}:{m:02d}" for m in range(m0, m1 + 1)]
    return [*out, "15:00"]


SESSION_LABELS = _session_labels()


def minute_rows(ws: list[Window], day_iso: str) -> list[dict[str, Any]]:
    """3 秒窗 → 1 分钟 bar(`ths_ds` 行形状 · `time` = `YYYY-MM-DD HH:MM` · 量股 · 额元)(纯函数).

    没有成交的分钟出平价零量 bar(= iFinD 口径 · 10-15 XXXXXX 14:58 / 14:59 收盘竞价前两根量 0)·
    只补到最后一个有窗的分钟为止(不往未来补)。高低价取窗末价 ⇒ 窗内一闪而过的极值看不到(如实:与 iFinD 可差一两个价位)。
    """
    buckets: dict[str, list[Window]] = {}
    for w in ws:
        lab = _label(w.time)
        if lab:
            buckets.setdefault(lab, []).append(w)
    if not buckets:
        return []
    last = max(buckets)
    out: list[dict[str, Any]] = []
    prev_close: float | None = None
    for lab in SESSION_LABELS:
        if lab > last:
            break
        b = buckets.get(lab)
        if b:
            px = [w.price for w in b]
            row = {
                "open": px[0],
                "high": max(px),
                "low": min(px),
                "close": px[-1],
                "volume": sum(w.shares for w in b),
                "amount": round(sum(w.amount for w in b), 2),
            }
            prev_close = px[-1]
        elif prev_close is not None:
            row = {
                "open": prev_close,
                "high": prev_close,
                "low": prev_close,
                "close": prev_close,
                "volume": 0,
                "amount": 0.0,
            }
        else:
            continue
        out.append({"time": f"{day_iso} {lab}", **row, "_source": SOURCE_TX})
    return out


def active_flow(ws: list[Window]) -> dict[str, Any]:
    """3 秒窗 → 当日主动资金聚合(纯函数 · 单位 元 / 股)."""
    agg = dict.fromkeys(
        (
            "active_buy_amount",
            "active_sell_amount",
            "active_buy_volume",
            "active_sell_volume",
            "super_buy",
            "super_sell",
            "big_buy",
            "big_sell",
        ),
        0.0,
    )
    for w in ws:
        if w.side == "neutral":
            continue
        s = "buy" if w.side == "buy" else "sell"
        agg[f"active_{s}_amount"] += w.amount
        agg[f"active_{s}_volume"] += w.shares
        if w.amount >= SUPER_AMOUNT:
            agg[f"super_{s}"] += w.amount
        elif w.amount >= BIG_AMOUNT:
            agg[f"big_{s}"] += w.amount
    last = ws[-1] if ws else None
    return {
        **{k: round(v, 2) for k, v in agg.items()},
        "large_net_inflow": round(agg["super_buy"] - agg["super_sell"], 2),
        "big_net_inflow": round(agg["big_buy"] - agg["big_sell"], 2),
        "latest": last.price if last else None,
        "time": last.time if last else None,
        "n_windows": len(ws),
    }


__all__ = [
    "BIG_AMOUNT",
    "CALIBER",
    "SOURCE_TX",
    "SOURCE_TX_PREOPEN",
    "SUPER_AMOUNT",
    "Window",
    "active_flow",
    "is_bj",
    "large_orders",
    "minute_rows",
    "parse_page",
    "parse_timeline",
    "reset",
    "tx_symbol",
    "windows",
]
