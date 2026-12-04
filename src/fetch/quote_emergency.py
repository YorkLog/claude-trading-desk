"""iFinD 行情池烧穿(-4302)时的盘中报价应急口 —— tushare 新浪实时报价(2026-10-15 夜 ·用户拍板(略))

## 为什么有这个模块

DEC-230 定「盘中报价只走 iFinD `ths_rq` · 取不到不降级」。2026-10-15 19:20 行情池周配额 1.5 亿用尽
(服务器真调返 `-4302 your usage of quote data has exceeded 150 million this week`)⇒ 到周一 00:00 重置前,
扳机 / 快核 / 执行官报价 / 竞价全景 / 保险丝全无价。用户当晚拍板:竞价撤单率 / 十档 / 逐笔委托以外,能用 tushare 兜的全部兜。

## 它做什么

- **只在 `-4302`(行情池周配额烧穿)时**接管;闩住 `RECHECK_S` 秒,到点再试一次 iFinD(周一重置 / 账户加量后自动退回)。
- 数据源:tushare SDK `realtime_quote(src='sina')`(10-15 夜真调:一次 800 只 0.5s · 当日开高低 / 最新 / 昨收 / 量额 / **买卖五档** ·
  **指数也收**)⇒ 失败再退 Pro `rt_min`(当下这一分钟 · 只有个股)。
  🔴 **`rt_min` 不是可依赖的兜底**:tushare 只给 **10 次 / 天**(10-16 实测 09:30 前已用完,之后报「频率超限(10次/天 · 10次/小时)」)
  ⇒ 新浪一旦整盘失败 / 被限频,报价实际**没有后备**;它只够偶尔补一两只新浪漏掉的码。新浪才是单点,盯它的失败计数。
  2026-11-06 起(审计 B9 · 当日空撞 187 次):进程内**日额度闩**(`RT_MIN_DAILY_CALLS` · 撞到「频率超限」即闩到北京次日)⇒ 用完不再空撞;
  分钟线那一路已不再退 `rt_min`(只剩腾讯 · 见 `ifind_adapter._emergency_minutes`)。
- **按 iFinD `ths_rq` 的原始行形状出数**(`thscode` / `latest` / `preClose` / `upperLimit` / `bid1` …)⇒ 两个调用点
  (`ifind_realtime.quotes` 单出口 · MCP `get_realtime_quote_extended`)只换数据来源,下游映射一字不改;每行带 `_source` 标口径。

## 口径差异(如实写 · 读方按 `_source` 认)

| 键 | 应急口 | 与 iFinD 差别 |
|---|---|---|
| latest / open / high / low / preClose / amount | 新浪实时 | 同为交易所 Level-1 · 同值(10-15 收盘三只持仓逐位对上)|
| volume | 新浪(股)÷ 100 ⇒ 手 | 与 iFinD 同单位(`ifind_realtime.normalize` 再 ×100 成股)· 指数不换算 |
| changeRatio / amplitude / avgPrice | 派生 | 按 latest / preClose / high / low / amount ÷ volume 算 |
| upperLimit / downLimit | 官方 | tushare `stk_limit` 当日官方价(与 iFinD 5,573 / 5,573 逐位一致)· 取不到 ⇒ 昨收 × `board_rules.limit_pct` 推算 |
| totalCapital / pe_ttm / pb | PG 上一交易日 × 现价 ÷ 昨收 | 盘中股本 / 利润不变时等比 |
| bid1..5 / ask1..5 / bidSize / askSize | 新浪五档 | iFinD 实时口只取一档;**十档(L2)无替代** |
| turnoverRatio | 派生 | 当日累计量(股)÷ PG 上一交易日 `float_share`(股)× 100(10-15 收盘 XXXXXX N vs iFinD N)|
| vol_ratio | 派生 | 当日累计量 ÷(前 5 个交易日日均量 ÷ 240 × 已开市分钟)· 09:30 前 / 源日期 ≠ 今天 ⇒ None(扳机量比项按「缺 ⇒ skip」)|
| chg_5min | 派生 | 进程内价格留样 · 取 4~7 分钟前最接近 5 分钟的那一笔 · 没有留样(进程刚起 / 首轮)⇒ None |
| committee / mv | — | None(读方本就要处理缺)|
| tradeStatus | 深市停牌 = 现价 0;**沪市停牌 = 现价 = 昨收、量额全 0**(上一交易日也 0 成交,或开盘满 5 分钟仍 0 ⇒ 停牌 · 见 `sina_to_rq_row`)· 港股 / `rt_min` 行仍按现价 > 0 | — |

## 第二批(同夜 ·用户(略))

- **港股**:`.HK` 码走 Pro `rt_hk_k`(10-15 夜真调有权限 · 必须 5 位码 `00700.HK` · 4 位返 0 行)⇒ 回填成请求时的码。
  只有当日开高低收 / 昨收 / 量额,无时点(`tradeTime` 空)。
- **同花顺板块 `.TI` 实时 = 成分合成**(`synth_board_rows`):tushare 没有任何板块实时口 —— 10-15 夜按官方文档导航逐个核:
  TDX / DC / THS / 申万四套板块行情全是**日频**(`tdx_daily` · `dc_daily` · `ths_daily` · `sw_daily`),
  `rt_sw_k` / `rt_idx_k` / `rt_idx_min` 无权限,`rt_tdx_k` / `rt_ths_k` / `rt_dc_k` 等接口名不存在
  ⇒ 板块涨幅 = 成分涨幅等权平均(= 同花顺板块口径 · 10-15 全量核差值中位 0.00pp)· 涨跌家数 / 成交额 = 成分直接数。
  系统盘中的板块强度读数(`intraday_s0` 板块排序 / 相对行业)**本来就是成分合成**,不受影响;只有 MCP 板块热度工具直取 `.TI`。
- **主动大单** → `src/fetch/tx_tick.py`(腾讯 3 秒成交窗 · 与 tushare `realtime_tick(src='tx')` 同源)。

**兜不了**:期货 / 期权实时(`rt_fut_min` 无权限)· 竞价撤单率(要 09:15~09:20 的委托量序列)· 十档(给五档)·
逐笔委托(L2)· 个股 5 分钟涨速 `chg_5min`(应急行为空 ⇒ 读方如实缺)。
"""

from __future__ import annotations

import re
import time as _time
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 行情池周配额烧穿的服务器码(`ifind_http._log_quota_reconciliation` 同口径)
QUOTA_BURNED_CODES = frozenset({-4302})
#: 闩住多久再试一次 iFinD(秒)· 每次失败的试探只花一次往返,不烧额度
RECHECK_S = 1800
#: 新浪单批码数(10-15 夜真调 800 只 0.53s · 返 797 行)
SINA_BATCH = 800
SOURCE_SINA = "tushare_sina_emergency"
SOURCE_RT_MIN = "tushare_rt_min_emergency"
SOURCE_HK = "tushare_rt_hk_k_emergency"
#: 板块 = 成分合成(不是任何一家的板块指数)
SOURCE_SYNTH_BOARD = "members_synth_emergency"
#: 读数上印的一句口径
CALIBER_NOTE = "tushare 应急口径(iFinD 行情池本周烧穿 · 新浪实时 / rt_min · 周一重置后自动退回)"

_burned_at: float | None = None


def is_quota_burned_error(e: BaseException) -> bool:
    """这个异常是不是「行情池周配额烧穿」(纯函数)."""
    return getattr(e, "errorcode", None) in QUOTA_BURNED_CODES


def mark_burned(now: float | None = None) -> None:
    global _burned_at
    first = _burned_at is None
    _burned_at = now if now is not None else _time.time()
    if first:
        logger.warning(
            f"🔴 iFinD 行情池烧穿(-4302)⇒ 盘中报价改走 {CALIBER_NOTE} · {RECHECK_S}s 后再试 iFinD"
        )


def is_burned(now: float | None = None) -> bool:
    """闩还有效吗 —— 过了 `RECHECK_S` 就放行一次 iFinD 试探(试探再失败会重新闩上)."""
    if _burned_at is None:
        return False
    return (now if now is not None else _time.time()) - _burned_at < RECHECK_S


#: tushare `rt_min` 日额度(报错原文「频率超限(10次/天)」· 10-16 实测 09:30 前用完 · 11-06 当日空撞 187 次 · 审计 B9)
RT_MIN_DAILY_CALLS = 10
#: 进程内日额度闩:{北京日 · 已发几次 · 是否已撞「频率超限」}(多进程各数各的 ⇒ 最坏多撞几次,不再是一天 187 次)
_RT_MIN_DAY: dict[str, Any] = {"day": "", "calls": 0, "exhausted": False}


class RtMinExhaustedError(RuntimeError):
    """`rt_min` 今日额度已用完 ⇒ 本进程今天不再调(调用方当作「这一路今天没有」)."""


def _rt_min_gate() -> None:
    """发一次 `rt_min` 之前过闸:换北京日即重置;已撞限 / 已发满 ⇒ 抛 `RtMinExhaustedError`(不出网)."""
    from src.core.time_utils import today_cn

    day = today_cn().isoformat()
    if _RT_MIN_DAY["day"] != day:
        _RT_MIN_DAY.update(day=day, calls=0, exhausted=False)
    if _RT_MIN_DAY["exhausted"] or _RT_MIN_DAY["calls"] >= RT_MIN_DAILY_CALLS:
        raise RtMinExhaustedError(
            f"rt_min 今日额度已用完({RT_MIN_DAILY_CALLS} 次/天 · 本进程已发 {_RT_MIN_DAY['calls']})⇒ 不再空撞,北京次日恢复"
        )
    _RT_MIN_DAY["calls"] = int(_RT_MIN_DAY["calls"]) + 1


def reset() -> None:
    """测试用 · 清闩与缓存."""
    global _burned_at
    _burned_at = None
    _RT_MIN_DAY.update(day="", calls=0, exhausted=False)
    _PX_HIST.clear()
    _PG_BASE_CACHE.clear()
    _LIMITS.clear()
    _ROW_CACHE.clear()


# ── 纯函数:新浪行 → iFinD `ths_rq` 行形状 ────────────────────────────────────


def _f(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def is_index_thscode(ths: str) -> bool:
    raw, _, mkt = ths.partition(".")
    return (mkt == "SH" and raw.startswith("000")) or (mkt == "SZ" and raw.startswith("399"))


def limit_pct(ths: str, name: str | None) -> float | None:
    """板幅 · 指数 / 未知板 / 无涨跌幅限制 ⇒ None · **单一真相 = `src.core.board_rules.limit_pct`**.

    🔴 2026-10-15 夜实证:首版自编「主板 ST 5%」是旧规则 —— 对 PG `stk_limit_daily(10-15)` 全市场核,
    5,572 只里 306 只对不上(146 只 ST 按 5% 算、真值 10% · 其余多为北交所取整与 S 股)⇒ 改为复用系统板规则模块;
    且盘中优先用 tushare 官方 `stk_limit`(`official_limits` · 与 iFinD 5,573 / 5,573 逐位一致),本函数只作兜底。
    """
    if is_index_thscode(ths):
        return None
    from src.core.board_rules import NO_LIMIT
    from src.core.board_rules import limit_pct as _board_limit_pct

    p = _board_limit_pct(ths.partition(".")[0], name)
    return None if p is None or p == NO_LIMIT else p


#: 🔴 2026-11-12 傍晚批(评审建议 · 主会话续派):成交判据与机器代卖起「口没报 8 位日期 ⇒ 按不新鲜」(`desk_fill.judge_fill` ·
#:   `quote_stale_reason`)⇒ 应急口的日期 / 时点解析不许因为一次写法变动(`20261112` ↔ `2026-11-12` · `153003` ↔ `15:30:03` ·
#:   `2026-10-15 15:00:00` ↔ `2026-10-15T15:00:00` ↔ `20261015 150000`)整天出空 —— 应急口生效那天买卖全挂、止损也不代卖。
#:   认这几种写法、统一出 `YYYY-MM-DD` / `HH:MM:SS`;别的写法仍按解析失败 = 空(下游照旧按不新鲜 · 不猜)
_DATE_RE = re.compile(r"^(\d{4})-?(\d{2})-?(\d{2})$")
_TIME_RE = re.compile(r"^(\d{2}):?(\d{2}):?(\d{2})$")
_STAMP_RE = re.compile(r"^(\d{4})-?(\d{2})-?(\d{2})[ T]?(\d{2}):?(\d{2}):?(\d{2})")


def norm_date(s: Any) -> str:
    """`YYYYMMDD` / `YYYY-MM-DD` ⇒ `YYYY-MM-DD`(纯函数)· 别的写法 ⇒ 空串."""
    m = _DATE_RE.match(str(s or "").strip())
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def norm_time(s: Any) -> str:
    """`HH:MM:SS` / `HHMMSS` ⇒ `HH:MM:SS`(纯函数)· 别的写法 ⇒ 空串."""
    m = _TIME_RE.match(str(s or "").strip())
    return f"{m.group(1)}:{m.group(2)}:{m.group(3)}" if m else ""


def split_stamp(s: Any) -> tuple[str, str]:
    """`YYYY-MM-DD HH:MM:SS`(含 `T` 分隔 · 不带横线 / 冒号的紧凑写法)⇒ (`YYYY-MM-DD`, `HH:MM:SS`)(纯函数)· 认不出 ⇒ ("", "")."""
    m = _STAMP_RE.match(str(s or "").strip())
    if not m:
        return "", ""
    y, mo, d, hh, mi, ss = m.groups()
    return f"{y}-{mo}-{d}", f"{hh}:{mi}:{ss}"


def trading_minutes(hhmmss: str) -> float | None:
    """连续竞价已开市分钟数(纯函数)· 09:30 前 ⇒ None · 午休按 120 · 15:00 后封顶 240."""
    try:
        h, m, sec = (int(x) for x in (hhmmss.split(":") + ["0", "0"])[:3])
    except ValueError:
        return None
    t = h * 60 + m + sec / 60.0
    if t < 9 * 60 + 30:
        return None
    if t <= 11 * 60 + 30:
        return t - (9 * 60 + 30)
    if t < 13 * 60:
        return 120.0
    return min(120.0 + t - 13 * 60, 240.0)


def _round_cent(x: float) -> float:
    return float(f"{x + 1e-9:.2f}")


def sina_to_rq_row(
    r: dict[str, Any],
    *,
    name: str | None = None,
    base: dict[str, Any] | None = None,
    today: str | None = None,
) -> dict[str, Any] | None:
    """一行 `realtime_quote` → `ths_rq` 原始行形状(纯函数 · 单测直测)。码不认 ⇒ None.

    `base`:PG `{close, mcap_yi, pe_ttm, pb, float_share, avg5_vol}`(上一交易日 · 前 5 日均量 · 股)·
    `today`:`YYYY-MM-DD` · 给了且源日期不是它 ⇒ 不出量比(拿昨天的累计量算今天的量比是错的)。
    """
    ths = str(r.get("TS_CODE") or "").strip().upper()
    if "." not in ths:
        return None
    price, pre = _f(r.get("PRICE")), _f(r.get("PRE_CLOSE"))
    hi, lo, op = _f(r.get("HIGH")), _f(r.get("LOW")), _f(r.get("OPEN"))
    b1, a1 = _f(r.get("B1_P")), _f(r.get("A1_P"))
    auction_indicative = bool((not price or price <= 0) and b1 and b1 > 0 and a1 == b1)
    if auction_indicative:
        price = b1
    amount = _f(r.get("AMOUNT"))
    vol_shares = _f(r.get("VOLUME"))
    idx = is_index_thscode(ths)
    vol = vol_shares if idx or vol_shares is None else vol_shares / 100.0
    td = norm_date(r.get("DATE"))  # 两种写法都认(见 `_DATE_RE` 注)· 认不出 ⇒ 空 ⇒ 下游按不新鲜
    tt = norm_time(r.get("TIME"))
    chg = (price / pre - 1.0) * 100.0 if price and pre else None
    amp = (hi - lo) / pre * 100.0 if hi is not None and lo is not None and pre else None
    avg = amount / vol_shares if amount and vol_shares else None
    pct = limit_pct(ths, name)
    up = _round_cent(pre * (1 + pct)) if pct and pre else None
    down = _round_cent(pre * (1 - pct)) if pct and pre else None
    scale = price / float(base["close"]) if base and price and _f(base.get("close")) else None
    mcap = _f((base or {}).get("mcap_yi"))
    pe, pb = _f((base or {}).get("pe_ttm")), _f((base or {}).get("pb"))
    fshare, avg5 = _f((base or {}).get("float_share")), _f((base or {}).get("avg5_vol"))
    mins = trading_minutes(tt) if not idx and (today is None or td == today) else None
    vr = vol_shares / (avg5 / 240.0 * mins) if vol_shares and avg5 and mins else None
    # 停牌判据(10-15 夜对 PG 当日 0 成交票实测):深市停牌 = 现价 0;**沪市停牌 = 现价 = 昨收、量额全 0**
    # (600825 新华传媒 / 600293 三峡新材)⇒ 量额全 0 时:上一交易日也 0 成交(持续停牌)或今天开盘满 5 分钟仍 0 ⇒ 停牌
    no_trade = not (vol_shares or 0) and not (amount or 0)
    prev_vol = _f((base or {}).get("prev_volume"))
    # 🔴 2026-10-15 夜(监控会话静态核):集合竞价 09:15~09:25 新浪常给「现价 0、买一 / 卖一 = 虚拟撮合价」,
    #    09:25 无撮合的票也可能现价 0 ⇒ 「现价 0 即停牌」会把整段竞价的全市场标成停牌,快核据此拒单(假事实)。
    #    ⇒ 现价 0 但盘口有报价 = 竞价中 / 尚无成交,不是停牌;深市真停牌现价 0 且盘口全空,判据不变。
    has_book = any((_f(r.get(f"{s}1_P")) or 0) > 0 for s in ("B", "A"))
    suspended = ((not price or price <= 0) and not has_book) or (
        not idx and no_trade and (prev_vol == 0 or (mins is not None and mins >= 5))
    )
    row: dict[str, Any] = {
        "thscode": ths,
        "latest": price,
        "open": op,
        "high": hi,
        "low": lo,
        "preClose": pre,
        "changeRatio": chg,
        "volume": vol,
        "amount": amount,
        "avgPrice": avg,
        "amplitude": amp,
        "upperLimit": up,
        "downLimit": down,
        "totalCapital": mcap * 1e8 * scale if mcap and scale else None,
        "pe_ttm": pe * scale if pe and scale else None,
        "pb": pb * scale if pb and scale else None,
        "turnoverRatio": vol_shares / fshare * 100.0 if vol_shares is not None and fshare else None,
        "vol_ratio": round(vr, 4) if vr is not None else None,
        "tradeStatus": "停牌" if suspended else "交易",
        "tradeDate": td,
        "tradeTime": tt,
        "_source": SOURCE_SINA,
    }
    if auction_indicative:
        row["_auction_indicative"] = True
    for i in range(1, 6):
        row[f"bid{i}"] = _f(r.get(f"B{i}_P"))
        row[f"bidSize{i}"] = _f(r.get(f"B{i}_V"))
        row[f"ask{i}"] = _f(r.get(f"A{i}_P"))
        row[f"askSize{i}"] = _f(r.get(f"A{i}_V"))
    return row


def rt_min_to_rq_row(r: dict[str, Any], *, pre_close: float | None) -> dict[str, Any] | None:
    """一行 Pro `rt_min`(当下这一分钟)→ `ths_rq` 行形状(纯函数)· 开高低是**这一分钟**的,不是当日的."""
    ths = str(r.get("ts_code") or "").strip().upper()
    price = _f(r.get("close"))
    if "." not in ths or price is None:
        return None
    td, tt = split_stamp(
        r.get("time")
    )  # 原写法 t[:10] / t[11:19] 只认带横线带空格那一种(见 `_STAMP_RE` 注)
    return {
        "thscode": ths,
        "latest": price,
        "preClose": pre_close,
        "changeRatio": (price / pre_close - 1.0) * 100.0 if pre_close else None,
        "high": _f(r.get("high")),
        "low": _f(r.get("low")),
        "tradeStatus": "交易" if price > 0 else "停牌",
        "tradeDate": td,
        "tradeTime": tt,
        "_source": SOURCE_RT_MIN,
    }


# ── I/O ─────────────────────────────────────────────────────────────────────


#: 前 5 日均量取数窗(日历日 · 覆盖长假后的 5 个交易日)
_AVG5_LOOKBACK_DAYS = 21
_PG_BASE_CACHE: dict[str, tuple[str, dict[str, Any]]] = {}


def _pg_base(codes6: list[str]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """PG `{code: {close, mcap_yi, pe_ttm, pb, float_share, avg5_vol}}` + `{code: name}` · 读失败返空(只少几个派生列).

    「今天」= `today_cn()`(不用 PG 的 `CURRENT_DATE`:库与本机时区不同步时会差一天)· 按日进程内缓存(盘中不变)。
    """
    if not codes6:
        return {}, {}
    from src.core.time_utils import today_cn

    d = today_cn()
    key = d.isoformat()
    miss = [c for c in codes6 if (_PG_BASE_CACHE.get(c) or ("",))[0] != key]
    try:
        if miss:
            _pg_base_fill(miss, d)
    except Exception as e:  # noqa: BLE001 · 派生列缺不阻断报价
        logger.warning(f"quote_emergency · PG 基数读取失败 · {type(e).__name__}: {e!s:.120}")
    base = {
        c: dict(_PG_BASE_CACHE[c][1])
        for c in codes6
        if c in _PG_BASE_CACHE and _PG_BASE_CACHE[c][0] == key
    }
    names = {c: str(b.pop("name", "") or "") for c, b in base.items()}
    return base, names


def _pg_base_fill(codes6: list[str], d: Any) -> None:
    from datetime import timedelta

    from src.db.pool import db_session

    key = d.isoformat()
    with db_session() as conn:
        base = {
            str(r["code"]): dict(r)
            for r in conn.execute(
                "SELECT q.code, q.close, q.volume AS prev_volume, q.mcap_yi, b.pe_ttm, b.pb, b.float_share "
                "FROM daily_quotes q LEFT JOIN daily_basic_daily b "
                "  ON b.code = q.code AND b.trade_date = q.trade_date "
                "WHERE q.code = ANY(%(c)s) AND q.close IS NOT NULL AND q.trade_date = "
                "  (SELECT max(trade_date) FROM daily_quotes WHERE trade_date < %(d)s "
                "     AND trade_date >= %(lo)s)",
                {"c": codes6, "d": d, "lo": d - timedelta(days=_AVG5_LOOKBACK_DAYS)},
            ).fetchall()
        }
        for r in conn.execute(
            "SELECT code, avg(volume)::float8 AS avg5_vol FROM ("
            "  SELECT code, volume, row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn "
            "  FROM daily_quotes WHERE code = ANY(%(c)s) AND trade_date < %(d)s "
            "    AND trade_date >= %(lo)s AND volume > 0) t "
            "WHERE rn <= 5 GROUP BY code",
            {"c": codes6, "d": d, "lo": d - timedelta(days=_AVG5_LOOKBACK_DAYS)},
        ).fetchall():
            base.setdefault(str(r["code"]), {})["avg5_vol"] = r["avg5_vol"]
        for r in conn.execute(
            "SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes6,)
        ).fetchall():
            base.setdefault(str(r["code"]), {})["name"] = r["name"]
    for c in codes6:
        _PG_BASE_CACHE[c] = (key, base.get(c, {}))


def _sina(ths_codes: list[str]) -> list[dict[str, Any]]:
    import tushare as ts

    from src.fetch.tushare_backup import _pro

    _pro()  # 设 token(爬虫口本身不计积分)
    out: list[dict[str, Any]] = []
    for i in range(0, len(ths_codes), SINA_BATCH):
        df = ts.realtime_quote(ts_code=",".join(ths_codes[i : i + SINA_BATCH]), src="sina")
        if df is not None and len(df):
            out.extend(df.to_dict("records"))
    return out


def rt_min_call(pro: Any, ts_codes: list[str]) -> Any:
    """发一次 Pro `rt_min`(一批 ≤1000 码)· 先过日额度闸(`_rt_min_gate`)· 撞「频率超限」⇒ 闩到北京次日再原样抛."""
    _rt_min_gate()
    try:
        return pro.rt_min(ts_code=",".join(ts_codes), freq="1MIN")
    except Exception as e:
        if "频率超限" in str(e):
            _RT_MIN_DAY["exhausted"] = True
            logger.warning(
                f"quote_emergency · rt_min 今日额度撞限 ⇒ 本进程今天不再调(第 {_RT_MIN_DAY['calls']} 次)· {e!s:.100}"
            )
        raise


def _rt_min(ths_codes: list[str]) -> list[dict[str, Any]]:
    """Pro `rt_min` 当下这一分钟 · 每批经 `rt_min_call`(日额度闩)."""
    from src.fetch.tushare_backup import _pro

    pro = _pro()
    out: list[dict[str, Any]] = []
    for i in range(0, len(ths_codes), 1000):
        df = rt_min_call(pro, ths_codes[i : i + 1000])
        if df is not None and len(df):
            out.extend(df.to_dict("records"))
    return out


def hk_ts_code(ths: str) -> str:
    """iFinD 港股码(`700.HK` / `0700.HK`)→ tushare 5 位(`00700.HK`)(纯函数)."""
    raw = ths.upper().removesuffix(".HK")
    return f"{raw.zfill(5)}.HK"


def hk_to_rq_row(r: dict[str, Any], ths: str) -> dict[str, Any] | None:
    """一行 `rt_hk_k` → `ths_rq` 行形状(纯函数)· `ths` = 请求时的码(回填 · 下游按它对行)."""
    price, pre = _f(r.get("close")), _f(r.get("pre_close"))
    if price is None:
        return None
    return {
        "thscode": ths,
        "latest": price,
        "open": _f(r.get("open")),
        "high": _f(r.get("high")),
        "low": _f(r.get("low")),
        "preClose": pre,
        "changeRatio": (price / pre - 1.0) * 100.0 if pre else None,
        "volume": _f(r.get("vol")),
        "amount": _f(r.get("amount")),
        "tradeStatus": "交易" if price > 0 else "停牌",
        "tradeDate": "",
        "tradeTime": "",
        "_source": SOURCE_HK,
    }


def _rt_hk(ts_codes: list[str]) -> list[dict[str, Any]]:
    from src.fetch.tushare_backup import _pro

    pro = _pro()
    out: list[dict[str, Any]] = []
    for i in range(0, len(ts_codes), 500):
        df = pro.rt_hk_k(ts_code=",".join(ts_codes[i : i + 500]))
        if df is not None and len(df):
            out.extend(df.to_dict("records"))
    return out


def _hk_rows(hk: list[str]) -> list[dict[str, Any]]:
    back = {hk_ts_code(c): c for c in hk}
    rows: list[dict[str, Any]] = []
    try:
        for r in _rt_hk(sorted(back)):
            ths = back.get(str(r.get("ts_code") or "").upper())
            row = hk_to_rq_row(r, ths) if ths else None
            if row:
                rows.append(row)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"quote_emergency · 港股 rt_hk_k 失败 · {type(e).__name__}: {e!s:.120}")
    return rows


#: 官方涨跌停价缓存 `{yyyymmdd: (取数时刻, {6 位码: (涨停, 跌停)})}` · 空表(还没发布)隔 `_LIMIT_RETRY_S` 再试
_LIMITS: dict[str, tuple[float, dict[str, tuple[float, float]]]] = {}
_LIMIT_RETRY_S = 600.0


def _stk_limit_frame(day_ymd: str) -> Any:
    from src.fetch.tushare_backup import _pro

    return _pro().stk_limit(trade_date=day_ymd)


def official_limits(day_ymd: str, now: float | None = None) -> dict[str, tuple[float, float]]:
    """tushare `stk_limit(trade_date)` 官方涨跌停价(10-15 夜核:与 PG iFinD 写的 5,573 / 5,573 逐位一致)· 取不到返空."""
    t = now if now is not None else _time.time()
    hit = _LIMITS.get(day_ymd)
    if hit and (hit[1] or t - hit[0] < _LIMIT_RETRY_S):
        return hit[1]
    out: dict[str, tuple[float, float]] = {}
    try:
        df = _stk_limit_frame(day_ymd)
        for r in df.to_dict("records") if df is not None and len(df) else []:
            u, d = _f(r.get("up_limit")), _f(r.get("down_limit"))
            if u and d:
                out[str(r.get("ts_code") or "").split(".")[0]] = (u, d)
    except Exception as e:  # noqa: BLE001 · 取不到退板规则推算
        logger.warning(
            f"quote_emergency · 官方涨跌停价取不到 ⇒ 板规则推算 · {type(e).__name__}: {e!s:.100}"
        )
    _LIMITS[day_ymd] = (t, out)
    return out


#: 同一进程 `ROW_TTL_S` 秒内重复要的码直接复用(扳机每分钟 · 读数 / 涨速榜 / 盯盘每 5 分钟各拉全 A ⇒ 同一分钟多次全 A
#: 打到新浪,一旦被限频整盘就没价 —— `rt_min` 10 次 / 天兜不住)· 10 秒对 1 / 5 分钟两档任务都不是「旧数据」(iFinD 本身 3 秒快照)
ROW_TTL_S = 10.0
_ROW_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

#: 进程内价格留样 `{thscode: [(epoch, price)]}` · 只留最近 `_PX_KEEP_S` 秒 · 派生 `chg_5min`
_PX_HIST: dict[str, list[tuple[float, float]]] = {}
_PX_KEEP_S = 600.0
_SPEED_LO_S, _SPEED_HI_S = 240.0, 420.0


def speed_5min(hist: list[tuple[float, float]], now: float, price: float) -> float | None:
    """5 分钟涨速 %(纯函数)· 取 4~7 分钟前、离 5 分钟最近的一笔留样 · 没有 ⇒ None."""
    cand = [
        (abs(now - t - 300.0), p) for t, p in hist if _SPEED_LO_S <= now - t <= _SPEED_HI_S and p
    ]
    if not cand:
        return None
    p0 = min(cand)[1]
    return (price / p0 - 1.0) * 100.0


def _stamp_speed(rows: list[dict[str, Any]], now: float | None = None) -> None:
    t = now if now is not None else _time.time()
    for row in rows:
        px = _f(row.get("latest"))
        ths = str(row.get("thscode") or "")
        if not px or not ths:
            continue
        hist = _PX_HIST.setdefault(ths, [])
        row["chg_5min"] = speed_5min(hist, t, px)
        hist.append((t, px))
        while hist and t - hist[0][0] > _PX_KEEP_S:
            hist.pop(0)


def emergency_rows(ths_codes: list[str]) -> list[dict[str, Any]]:
    """iFinD 行情池烧穿时的报价 · `ths_rq` 行形状 · 收个股 / 沪深指数 / 港股(`.TI` 走 `synth_board_rows` · 期货不收).

    新浪失败 / 空 ⇒ 退 `rt_min`(只有个股 · 只有当下这一分钟 · **10 次 / 天**,开盘不久即用完)· 两路都失败 ⇒ 空表
    (调用方按「这一轮没价」处理)。
    """
    uniq = list(dict.fromkeys(c.upper() for c in ths_codes))
    hk = [c for c in uniq if c.endswith(".HK")]
    t_now = _time.time()
    fresh = {
        c: dict(_ROW_CACHE[c][1])
        for c in uniq
        if c in _ROW_CACHE and t_now - _ROW_CACHE[c][0] < ROW_TTL_S
    }
    hk = [c for c in hk if c not in fresh]
    wanted = [c for c in uniq if c.endswith((".SH", ".SZ", ".BJ")) and c not in fresh]
    hk_rows = _hk_rows(hk) if hk else []
    if not wanted:
        for r in hk_rows:
            _ROW_CACHE[str(r["thscode"])] = (t_now, dict(r))
        return list(fresh.values()) + hk_rows
    stock6 = [c.split(".")[0] for c in wanted if not is_index_thscode(c)]
    base, names = _pg_base(stock6)
    from src.core.time_utils import today_cn

    today = today_cn().isoformat()
    rows: list[dict[str, Any]] = []
    try:
        for r in _sina(wanted):
            code6 = str(r.get("TS_CODE") or "").split(".")[0]
            row = sina_to_rq_row(r, name=names.get(code6), base=base.get(code6), today=today)
            if row:
                rows.append(row)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"quote_emergency · 新浪实时失败 ⇒ 退 rt_min · {type(e).__name__}: {e!s:.120}"
        )
    got = {r["thscode"] for r in rows}
    rest = [c for c in wanted if c not in got and not is_index_thscode(c)]
    if rest:
        try:
            for r in _rt_min(rest):
                code6 = str(r.get("ts_code") or "").split(".")[0]
                row = rt_min_to_rq_row(r, pre_close=_f((base.get(code6) or {}).get("close")))
                if row:
                    rows.append(row)
        except RtMinExhaustedError as e:  # 撞限那一刻已告警一次 ⇒ 之后每轮只记 debug,不刷屏
            logger.debug(f"quote_emergency · rt_min 跳过 · {e}")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"quote_emergency · rt_min 也失败 · {type(e).__name__}: {e!s:.120}")
    _stamp_speed(rows)
    # 今天的涨跌停价以交易所官方为准(tushare `stk_limit` · 盘前发布);取不到的行保留板规则推算值
    lim = official_limits(today.replace("-", "")) if stock6 else {}
    for row in rows:
        hit = lim.get(str(row.get("thscode") or "").split(".")[0])
        if hit:
            row["upperLimit"], row["downLimit"] = hit
    for r in rows + hk_rows:
        _ROW_CACHE[str(r["thscode"])] = (t_now, dict(r))
    return list(fresh.values()) + rows + hk_rows


def or_emergency(fetch: Any, fallback: Any) -> tuple[Any, bool]:
    """`fetch()` 走 iFinD 行情池;闩住中 / 报 -4302 ⇒ `fallback()` → (value, used_emergency).

    其它错误原样抛(不把故障伪装成应急成功)· 各调用点的应急口都从这里分流,闩只有一把。
    """
    if is_burned():
        return fallback(), True
    try:
        return fetch(), False
    except Exception as e:
        if not is_quota_burned_error(e):
            raise
        mark_burned()
        return fallback(), True


def rq_or_emergency(fetch: Any, ths_codes: list[str]) -> tuple[list[dict[str, Any]], bool]:
    """`fetch()` 走 iFinD `ths_rq`;闩住中 / 报 -4302 ⇒ `emergency_rows` → (rows, used_emergency)."""
    return or_emergency(fetch, lambda: emergency_rows(ths_codes))


# ── 板块 = 成分合成 ───────────────────────────────────────────────────────────


def synth_board_rows(
    members: dict[str, list[str]], stock_quotes: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """`{板块码: [成分 6 位码]}` + 成分统一键报价(`ifind_realtime.normalize` 形状)→ `ths_rq` 板块行形状(纯函数).

    - `changeRatio` = 成分涨幅**等权平均** —— 🔴 10-15 夜对 PG `ths_concept_daily`(iFinD 写的同花顺板块日 K)全量核:
      等权 ⇒ 行业 90 个差值中位 0.00pp · 排名相关 0.999 · 涨幅前 10 全中;概念 389 个均差 0.03pp · 排名相关 0.979;
      首版的总市值加权 ⇒ 差值中位 0.48pp · 排名相关 0.80 / 0.70(同花顺板块涨幅就是成分等权口径)
    - `amount` = 成分成交额之和 · `riseCount` / `fallCount` = 成分涨 / 跌家数(平盘不计)
    - `latest` 空:合成的不是指数点位,只有涨幅
    成分全无报价的板块不出行(读方显示「—」,不编一个 0)。
    """
    out: list[dict[str, Any]] = []
    for board, codes in members.items():
        qs = [stock_quotes[c] for c in dict.fromkeys(codes) if c in stock_quotes]
        pcts = [(q, _f(q.get("change_pct"))) for q in qs]
        live = [(q, p) for q, p in pcts if p is not None]
        if not live:
            continue
        chg = sum(p for _, p in live) / len(live)
        weight = "equal"
        amts = [_f(q.get("amount")) for q in qs]
        days = sorted({str(q.get("trade_date") or "") for q in qs} - {""})
        times = sorted({str(q.get("trade_time") or "") for q in qs} - {""})
        out.append(
            {
                "thscode": board,
                "latest": None,
                "changeRatio": round(chg, 4),
                "amount": sum(a for a in amts if a is not None) or None,
                "riseCount": sum(1 for _, p in live if p > 0),
                "fallCount": sum(1 for _, p in live if p < 0),
                "tradeDate": days[-1] if days else "",
                "tradeTime": times[-1] if times else "",
                "n_members_quoted": len(live),
                "weight": weight,
                "_source": SOURCE_SYNTH_BOARD,
            }
        )
    return out


__all__ = [
    "CALIBER_NOTE",
    "QUOTA_BURNED_CODES",
    "RECHECK_S",
    "RT_MIN_DAILY_CALLS",
    "RtMinExhaustedError",
    "SOURCE_HK",
    "SOURCE_RT_MIN",
    "SOURCE_SINA",
    "SOURCE_SYNTH_BOARD",
    "emergency_rows",
    "hk_to_rq_row",
    "hk_ts_code",
    "official_limits",
    "or_emergency",
    "synth_board_rows",
    "is_burned",
    "is_quota_burned_error",
    "limit_pct",
    "mark_burned",
    "reset",
    "rq_or_emergency",
    "rt_min_call",
    "rt_min_to_rq_row",
    "sina_to_rq_row",
]
